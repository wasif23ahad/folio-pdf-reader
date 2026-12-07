from concurrent.futures import ProcessPoolExecutor
from datetime import date
from hashlib import sha256
import json
import math
import multiprocessing
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
import threading

from PySide6.QtCore import QProcess, QSettings, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QIcon, QKeySequence, QShortcut, QTextDocument
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFileDialog, QFrame,
    QHBoxLayout, QInputDialog, QLabel, QLineEdit, QListWidget, QListWidgetItem, QMainWindow,
    QMenu, QMessageBox, QPlainTextEdit, QProgressDialog, QPushButton, QSlider, QSpinBox,
    QStackedWidget, QVBoxLayout, QWidget,
)

from . import __version__
from .book import Book, Layout, PasswordRequired, recognize
from .documents import ChatSegment, FILE_FILTER, format_badge, is_supported, parse_paste_segments
from .player import Playback
from .runtime import ICON, ROOT, in_flatpak, reclaim_memory, worker_command
from .screens import HomeView, PasteView, SPEED_OPTIONS, SettingsView, VOICE_SAMPLE_TEXT, WelcomeView
from .style import follow_list_palette, icon, palette_for, resolve_theme, stylesheet
from .update import build, latest_release, newer, notes
from .view import Pages
from .voice import BUILTIN_VOICES, DEFAULT_VOICE, KOKORO_VOICES, PIPER_VOICE

GUIDE = ROOT / 'output/pdf/Reading by ear.pdf'


def label(text, name=''):
    item = QLabel(text)
    item.setObjectName(name)
    item.setTextFormat(Qt.PlainText)
    return item


def panel(name, vertical=False, margins=(0, 0, 0, 0), gap=8):
    widget = QFrame()
    widget.setObjectName(name)
    layout = (QVBoxLayout if vertical else QHBoxLayout)(widget)
    layout.setContentsMargins(*margins)
    layout.setSpacing(gap)
    return widget, layout


def button(text, slot, name='', glyph=None, hint=None, icon_color='#1e5642'):
    item = QPushButton(text)
    item.setObjectName(name)
    item.setCursor(Qt.PointingHandCursor)
    if glyph:
        item.setIcon(icon(glyph, '#ffffff' if name in ('primary', 'transportPlay', 'selection') else icon_color))
    item.clicked.connect(lambda checked=False: slot())
    if hint:
        item.setToolTip(hint)
        item.setAccessibleName(hint)
    return item


def release_prompt(parent, tag, page, checking):
    """What to do about a newer release. The answer is the button that was clicked."""
    box = QMessageBox(QMessageBox.Information, 'Update available',
                      f'Folio {tag.removeprefix("v")} is available. This is Folio {__version__}.', parent=parent)
    box.setInformativeText(f'Get the new version from {page}')
    box.opened = box.addButton('Open the releases page', QMessageBox.AcceptRole)
    box.skipped = box.addButton('Skip this version', QMessageBox.ActionRole)
    box.addButton('Remind me tomorrow', QMessageBox.RejectRole)
    # PySide leaves a checkbox made here owned by Python, so the box must hold on to it as well.
    box.check = QCheckBox('Check for updates when Folio starts')
    box.setCheckBox(box.check)
    box.check.setChecked(checking)
    return box


class WhatsNew(QDialog):
    """Say that Folio was updated and what changed.

    A long list of changes scrolls inside the window, which never grows past the screen.
    """

    def __init__(self, parent, description, changes):
        super().__init__(parent)
        self.setWindowTitle('Folio was updated')
        available = (self.screen() or QApplication.primaryScreen()).availableGeometry()
        width = min(560, available.width() - 80)
        heading = QLabel(description)
        heading.setWordWrap(True)
        self.changes = QPlainTextEdit(changes)
        self.changes.setReadOnly(True)
        buttons = QDialogButtonBox(QDialogButtonBox.Ok)
        buttons.accepted.connect(self.accept)
        column = QVBoxLayout(self)
        column.addWidget(heading)
        column.addWidget(self.changes)
        column.addWidget(buttons)
        if not changes:
            self.changes.hide()
            return
        # The heading, the button and the window frame keep their room on the screen.
        limit = max(120, available.height() - 240)
        # A plain text view has no text layout before it is shown, so the list is measured
        # on a document of its own that has the same text and font. The view needs a
        # pixel or two more than that document, and a little slack covers it.
        self.changes.ensurePolished()
        measure = QTextDocument(changes)
        measure.setDefaultFont(self.changes.font())
        measure.setTextWidth(width - 2 * self.changes.frameWidth())
        wanted = math.ceil(measure.size().height()) + 2 * self.changes.frameWidth() + 4
        self.changes.setFixedSize(width, min(wanted, limit))


class Reader(QMainWindow):
    release_checked = Signal(object)

    def __init__(self, path=None):
        super().__init__()
        self.settings = QSettings('FolioReader', 'Folio')
        self.book = self.resume = self.export_job = None
        self.ocr_pool = None  # Spawned lazily only when a scanned PDF page needs OCR.
        self.scans = {}
        self._paste_temp = None
        self._export_source_temp = None
        self.key = ''
        self.audio_mark = {}
        self.finished_book = False
        self._previewing = False
        self._preview_voice = None
        self.active_screen = 'home'

        self.theme_setting = self.settings.value('theme', 'light', type=str) or 'light'
        self.theme = resolve_theme(self.theme_setting)
        self.night_pages = self.settings.value('nightPages', False, type=bool)
        self.memory_mode = self.settings.value('memoryMode', 'balanced', type=str) or 'balanced'
        self.idle_unload_secs = self.settings.value('idleUnloadSecs', 180, type=int)
        self.auto_ocr = self.settings.value('autoOcr', True, type=bool)
        self.follow_default = self.settings.value('followDefault', True, type=bool)
        self.multi_voice_chat = self.settings.value('multiVoiceChat', True, type=bool)

        self.player = Playback(self, self.get_layout)
        self.player.configure_memory(low_ram=(self.memory_mode == 'low_ram'),
                                     idle_unload_secs=self.idle_unload_secs)
        self.scan_timer = QTimer(self, interval=120)
        self.scan_timer.timeout.connect(self.check_scans)
        self.ocr_idle_timer = QTimer(self, interval=30_000, singleShot=True)
        self.ocr_idle_timer.timeout.connect(self._shutdown_ocr_pool)

        self.setWindowTitle('Folio')
        app_icon = QIcon(str(ICON))
        QApplication.setWindowIcon(app_icon)
        self.setWindowIcon(app_icon)
        self.resize(1220, 840)
        self.setMinimumSize(860, 560)
        self.setAcceptDrops(True)

        root, outer = panel('root', True, gap=0)
        self.setCentralWidget(root)

        # Top navigation header
        self.header, h = panel('header', margins=(18, 9, 18, 9), gap=10)
        mark = label('')
        mark.setFixedSize(32, 32)
        mark.setAlignment(Qt.AlignCenter)
        mark.setPixmap(app_icon.pixmap(32, 32))
        h.addWidget(mark)
        h.addWidget(label('Folio', 'brand'))
        h.addSpacing(10)

        self.nav_btns = {}
        for code, title, glyph in (
            ('home', 'Home', 'home'),
            ('reader', 'Reader', 'book'),
            ('paste', 'Paste && Listen', 'paste'),
            ('settings', 'Settings', 'settings'),
        ):
            btn = button(title, lambda c=code: self.show_screen(c), 'navBtn', glyph)
            self.nav_btns[code] = (btn, glyph)
            h.addWidget(btn)

        h.addStretch(1)
        self.theme_toggle_btn = button('', self.toggle_theme, 'flat', 'moon', 'Switch light / dark theme')
        h.addWidget(self.theme_toggle_btn)
        self.open_btn = button('Open file', self.open_dialog, 'primary', 'open', 'Open PDF, Word, Markdown, or Text (Ctrl+O)')
        h.addWidget(self.open_btn)
        self.export_btn = button('Export audio', self.export_audio, glyph='export', hint='Export chaptered M4B audiobook')
        h.addWidget(self.export_btn)
        outer.addWidget(self.header)

        # Central screen stack: Welcome, Home, Reader, Paste & Listen, Settings
        self.stack = QStackedWidget()
        outer.addWidget(self.stack, 1)

        self.welcome_view = WelcomeView()
        self.welcome_view.set_app_icon(app_icon)
        self.welcome_view.themePreview.connect(self._preview_theme)
        self.welcome_view.voicePreview.connect(self.preview_voice)
        self.welcome_view.completed.connect(self._complete_welcome)

        self.home_view = HomeView()
        self.home_view.openFile.connect(self.open_dialog)
        self.home_view.openPath.connect(lambda p: (self.open_book(p), self.show_screen('reader')))
        self.home_view.openPaste.connect(self._open_paste_screen)
        self.home_view.continueListening.connect(self._continue_from_home)
        self.home_view.openGuide.connect(lambda: (self.open_book(GUIDE, remember=False), self.show_screen('reader')))
        self.home_view.openSettings.connect(lambda: self.show_screen('settings'))
        self.home_view.toggleFavorite.connect(self.toggle_favorite)
        self.home_view.removeRecent.connect(self.remove_recent)

        # Reader screen
        self.reader_page, row = panel('body', gap=0)
        side, column = panel('sidebar', True, (16, 20, 16, 16), 9)
        side.setFixedWidth(232)
        row.addWidget(side)

        doc_head = QHBoxLayout()
        doc_head.addWidget(label('DOCUMENT', 'caption'))
        doc_head.addStretch(1)
        self.format_badge = label('PDF', 'badge')
        doc_head.addWidget(self.format_badge)
        column.addLayout(doc_head)

        self.title = label('', 'booktitle')
        self.title.setWordWrap(True)
        column.addWidget(self.title)
        self.details = label('', 'muted')
        column.addWidget(self.details)
        column.addSpacing(8)
        column.addWidget(label('', 'rule'))
        column.addSpacing(8)
        column.addWidget(label('CONTENTS', 'caption'))
        self.outline = QListWidget()
        self.outline.setAccessibleName('Document contents')
        self.outline.itemClicked.connect(lambda item: self.browse_page(item.data(Qt.UserRole)))
        self.outline.itemActivated.connect(lambda item: self.browse_page(item.data(Qt.UserRole)))
        column.addWidget(self.outline, 1)
        column.addWidget(label('', 'rule'))
        column.addWidget(label('Offline narration & OCR', 'muted'))

        center, center_stack = panel('center', True, gap=0)
        row.addWidget(center, 1)
        bar, tools = panel('bar', margins=(13, 6, 14, 6))
        tools.addWidget(label('Page'))
        self.number = QSpinBox()
        self.number.setAccessibleName('Go to page')
        self.number.setKeyboardTracking(False)
        self.number.valueChanged.connect(lambda n: self.browse_page(n - 1))
        tools.addWidget(self.number)
        self.page_total = label('', 'count')
        tools.addWidget(self.page_total)
        tools.addStretch(1)
        tools.addWidget(button('−', lambda: self.pages.zoom(-.15), 'flat', hint='Zoom out'))
        self.zoom_label = button('Fit width', lambda: self.pages.zoom(0), 'flat', hint='Fit to width')
        tools.addWidget(self.zoom_label)
        tools.addWidget(button('+', lambda: self.pages.zoom(.15), 'flat', hint='Zoom in'))
        center_stack.addWidget(bar)

        self.pages = Pages()
        self.pages.set_memory_mode(self.memory_mode == 'low_ram')
        center_stack.addWidget(self.pages, 1)
        self.view_timer = QTimer(self, interval=400, singleShot=True)
        self.view_timer.timeout.connect(self.save_view)
        self.pages.verticalScrollBar().valueChanged.connect(lambda _: self.view_timer.start())
        self.selection_btn = button('Play selection', self.play_selection, 'selection', 'play')
        self.selection_btn.setParent(self.pages.viewport())
        self.selection_btn.hide()
        self.pages.selected.connect(self.selection_changed)
        self.pages.playSelection.connect(self.play_selection)
        self.pages.readHere.connect(lambda p, i: self.read_book((p, i)))
        self.pages.needsText.connect(self.get_layout)
        self.pages.browse.connect(self.manual_browse)
        self.pages.pageChanged.connect(self.page_changed)
        self.pages.zoomChanged.connect(self.zoom_label.setText)

        self.paste_view = PasteView()
        self.paste_view.set_multi_voice_default(self.multi_voice_chat)
        self.paste_view.playRequested.connect(self.play_paste)
        self.paste_view.stopRequested.connect(self.player.stop)
        self.paste_view.openAsDocument.connect(self.open_paste_as_document)
        self.paste_view.exportAudio.connect(self.export_paste_audio)

        self.settings_view = SettingsView()
        self.settings_view.settingsChanged.connect(self._apply_settings_dict)
        self.settings_view.voicePreview.connect(self.preview_voice)
        self.settings_view.importVoice.connect(self._import_piper_voice)
        self.settings_view.removeVoice.connect(self._remove_piper_voice)
        self.settings_view.freeMemory.connect(self.free_cached_memory)
        self.settings_view.rerunWelcome.connect(self._show_welcome)

        self.screens = {
            'welcome': self.welcome_view,
            'home': self.home_view,
            'reader': self.reader_page,
            'paste': self.paste_view,
            'settings': self.settings_view,
        }
        for widget in self.screens.values():
            self.stack.addWidget(widget)

        # Persistent modern audio transport bar (visible on Reader & Paste, or while audio plays)
        self.transport, controls = panel('transport', margins=(16, 9, 16, 9), gap=8)
        outer.addWidget(self.transport)
        self.prev_btn = button('', lambda: self.skip(-1), 'flat', 'prev', 'Previous sentence')
        controls.addWidget(self.prev_btn)
        self.play = button('', self.toggle, 'transportPlay', 'play', 'Play or pause')
        controls.addWidget(self.play)
        self.next_btn = button('', lambda: self.skip(1), 'flat', 'next', 'Next sentence')
        controls.addWidget(self.next_btn)
        controls.addSpacing(4)

        self.actions = QPushButton('Read aloud')
        self.actions.setCursor(Qt.PointingHandCursor)
        menu = QMenu(self)
        self.read_all_action = menu.addAction('Read whole document', self._read_all_current)
        self.read_here_action = menu.addAction('Read from this page', self._read_here_current)
        self.selection_action = menu.addAction('Play selection', self._play_selection_current)
        menu.addAction('Stop', self.player.stop)
        menu.aboutToShow.connect(self._sync_read_menu)
        self.actions.setMenu(menu)
        controls.addWidget(self.actions)

        self.resume_btn = button('Resume', self.continue_book)
        controls.addWidget(self.resume_btn)
        self.resume_btn.hide()

        self.status = label('Ready', 'secondary')
        self.status.setMinimumWidth(45)
        self.status.setWordWrap(True)
        controls.addWidget(self.status, 1)

        self.follow = QCheckBox('Follow text')
        self.follow.setChecked(self.follow_default)
        self.follow.clicked.connect(self._follow_toggled)
        controls.addWidget(self.follow)

        self.voices = QComboBox()
        self.voices.setAccessibleName('Local narration voice')
        self._populate_voices()
        self.voices.activated.connect(self.voice_selected)
        follow_list_palette(self.voices)
        controls.addWidget(self.voices)

        self.speed = QComboBox()
        self.speed.setAccessibleName('Narration speed')
        for rate in SPEED_OPTIONS:
            self.speed.addItem(f'{rate:g}×', rate)
        self.speed.setCurrentIndex(max(0, self.speed.findData(self.settings.value('speed', 1., type=float))))
        follow_list_palette(self.speed)
        self.speed.activated.connect(self.settings_changed)
        controls.addWidget(self.speed)
        self.paste_view.set_speed(self.speed.currentData())

        self.speaker_icon = label('')
        controls.addWidget(self.speaker_icon)
        self.volume = QSlider(Qt.Horizontal)
        self.volume.setAccessibleName('Volume')
        self.volume.setFixedWidth(68)
        self.volume.setRange(0, 100)
        self.volume.setValue(self.settings.value('volume', 85, type=int))
        self.player.set_volume(self.volume.value() / 100)
        self.volume.valueChanged.connect(self._volume_changed)
        controls.addWidget(self.volume)

        self.player.changed.connect(self.player_state)
        self.player.heard.connect(self.heard)
        self.player.checkpoint.connect(self.save_audio)
        self.player.finished.connect(self.completed)
        self.player.failed.connect(self.issue)

        # Shortcuts (Space is scoped to the Reader so typing in Welcome/Paste/Settings works freely)
        QShortcut(QKeySequence('Ctrl+O'), self).activated.connect(self.open_dialog)
        QShortcut(QKeySequence('Ctrl+Return'), self).activated.connect(self._ctrl_return)
        QShortcut(QKeySequence('Esc'), self).activated.connect(self.player.stop)
        space = QShortcut(QKeySequence('Space'), self.reader_page)
        space.setContext(Qt.WidgetWithChildrenShortcut)
        space.activated.connect(self.toggle)

        self.apply_theme()

        # Load document (explicit path, last document, or built-in guide)
        last = self.settings.value('lastDocument', '', type=str)
        if path:
            self.open_book(path)
        if not self.book and last and Path(last).is_file() and str(path) != last:
            self.open_book(last)
        if not self.book:
            self.open_book(GUIDE, remember=False)

        # Pick initial screen
        onboarded = self.settings.value('onboardingComplete', False, type=bool)
        if path:
            self.show_screen('reader')
        elif not onboarded:
            self._show_welcome()
        else:
            startup = self.settings.value('startupView', 'home', type=str) or 'home'
            self.show_screen('reader' if startup == 'reader' else 'home')

        self.release_checked.connect(self.release_found)
        self.announce_build()
        self.check_for_release()

    # --- Theme & Navigation ---

    def apply_theme(self, theme_override=None):
        setting = theme_override or self.theme_setting
        self.theme = resolve_theme(setting)
        dark = self.theme == 'dark'
        app = QApplication.instance()
        if app is not None:
            try:
                app.styleHints().setColorScheme(Qt.ColorScheme.Dark if dark else Qt.ColorScheme.Light)
            except Exception:
                pass
        self.setStyleSheet(stylesheet(self.theme))
        p = palette_for(self.theme)
        self.pages.set_theme(dark, self.night_pages)
        for btn, glyph in self.nav_btns.values():
            btn.setIcon(icon(glyph, p['icon'], 18))
        self.theme_toggle_btn.setIcon(icon('sun' if dark else 'moon', p['icon'], 19))
        self.open_btn.setIcon(icon('open', p['icon_inverse'], 18))
        self.export_btn.setIcon(icon('export', p['icon'], 18))
        self.prev_btn.setIcon(icon('prev', p['icon'], 18))
        self.next_btn.setIcon(icon('next', p['icon'], 18))
        self.speaker_icon.setPixmap(icon('sound', p['icon'], 18).pixmap(18, 18))
        self.play.setIcon(icon('pause' if self.player.state in ('playing', 'preparing') else 'play', '#ffffff'))
        self.welcome_view.set_preview_playing(self._previewing, self.theme)
        self.settings_view.set_preview_playing(self._previewing, self.theme)
        self.paste_view.set_theme(self.theme)
        if self.active_screen == 'home':
            self._refresh_home()

    def _preview_theme(self, choice):
        self.apply_theme(choice)

    def toggle_theme(self):
        self.theme_setting = 'light' if self.theme == 'dark' else 'dark'
        self.settings.setValue('theme', self.theme_setting)
        self.apply_theme()
        if self.active_screen == 'settings':
            self._refresh_settings()

    def _update_chrome_visibility(self):
        is_welcome = self.active_screen == 'welcome'
        self.header.setVisible(not is_welcome)
        active_audio = (self.player.state != 'idle') and not self._previewing
        show_transport = (self.active_screen in ('reader', 'paste')) or (not is_welcome and active_audio)
        self.transport.setVisible(show_transport)
        self.resume_btn.setVisible(self.active_screen == 'reader' and self.resume is not None)

    def _sync_read_menu(self):
        if self.active_screen == 'paste':
            self.read_all_action.setText('Read pasted text from start')
            self.read_here_action.setText('Read from current position')
            self.selection_action.setEnabled(bool(self.paste_view.selected_text()))
        else:
            self.read_all_action.setText('Read whole document')
            self.read_here_action.setText('Read from this page')
            self.selection_action.setEnabled(bool(self.pages.selection()))

    def _read_all_current(self):
        if self.active_screen == 'paste':
            self.paste_view._emit_play(from_cursor=False)
        else:
            self.show_screen('reader')
            self.read_book((0, 0))

    def _read_here_current(self):
        if self.active_screen == 'paste':
            text = self.paste_view.editor.toPlainText()
            offset = self.paste_view.visible_cursor_offset()
            self.play_paste(text, self.paste_view.chat_mode.isChecked(),
                            self.paste_view.multi_voice.isChecked(), offset)
        else:
            self.show_screen('reader')
            self.read_book((self.pages.page_number, 0))

    def _play_selection_current(self):
        if self.active_screen == 'paste':
            selected = self.paste_view.selected_text()
            if selected:
                self.play_paste(selected, self.paste_view.chat_mode.isChecked(),
                                self.paste_view.multi_voice.isChecked(), 0)
        else:
            self.play_selection()

    def show_screen(self, name):
        if name not in self.screens:
            return
        if self._previewing and name not in ('welcome', 'settings'):
            self.player.stop()
        if self.active_screen == 'reader' and name != 'reader':
            self.save_view()
            self.pages.clear_cache()
            if self.book:
                self.book.trim_cache()
        self.active_screen = name
        self.stack.setCurrentWidget(self.screens[name])
        self._update_chrome_visibility()
        for code, (btn, _) in self.nav_btns.items():
            btn.setProperty('active', code == name)
            btn.style().unpolish(btn)
            btn.style().polish(btn)
        if name == 'home':
            self._refresh_home()
        elif name == 'settings':
            self._refresh_settings()
        elif name == 'paste':
            self.paste_view.set_speed(self.speed.currentData())

    def preview_voice(self, voice_id, speed=1.0):
        """Play a short voice sample saying the greeting phrase, or stop if already previewing it."""
        voice = voice_id or self.saved_voice or DEFAULT_VOICE
        rate = speed or 1.0
        if self._previewing and self._preview_voice == (voice, rate) and self.player.state != 'idle':
            self.player.stop()
            return
        self.player.stop()
        self._previewing = True
        self._preview_voice = (voice, rate)
        sample = [ChatSegment('', VOICE_SAMPLE_TEXT, 0, len(VOICE_SAMPLE_TEXT))]
        self.player.start_segments(sample, voice, rate)
        playing = self.player.state != 'idle'
        self._previewing = playing
        if not playing:
            self._preview_voice = None
        self.welcome_view.set_preview_playing(playing, self.theme)
        self.settings_view.set_preview_playing(playing, self.theme)
        self._update_chrome_visibility()

    def _show_welcome(self):
        self.welcome_view.load_values(
            name=self.settings.value('userName', '', type=str),
            theme=self.theme_setting,
            voice=self.saved_voice,
            speed=self.speed.currentData(),
            memory_mode=self.memory_mode,
            voices=self._available_voices(),
        )
        self.show_screen('welcome')

    def _complete_welcome(self, values):
        if self._previewing:
            self.player.stop()
        self.settings.setValue('onboardingComplete', True)
        self._apply_settings_dict(values)
        self.show_screen('home')

    def _open_paste_screen(self, auto_play=False):
        self.show_screen('paste')
        if auto_play:
            self.paste_view.paste_and_play()

    def _continue_from_home(self):
        self.show_screen('reader')
        if self.book:
            self.continue_book()

    # --- Voices & Settings ---

    def _available_voices(self):
        items = list(BUILTIN_VOICES.items())
        for path_ in self.settings.value('extraVoices', [], type=list):
            if path_ not in BUILTIN_VOICES and Path(path_).is_file():
                items.append((path_, Path(path_).stem))
        return items

    def _populate_voices(self):
        self.voices.blockSignals(True)
        self.voices.clear()
        for voice_id, name in self._available_voices():
            self.voices.addItem(name, voice_id)
        self.voices.addItem('Import voice…', None)
        # Move the former bundled default to Heart once while keeping imported voices.
        legacy = self.settings.value('voice', DEFAULT_VOICE)
        preferred = DEFAULT_VOICE if legacy == str(PIPER_VOICE) else legacy
        self.saved_voice = self.settings.value('narrationVoice', preferred)
        chosen = self.voices.findData(self.saved_voice)
        self.voices.setCurrentIndex(max(0, chosen))
        self.saved_voice = self.voices.currentData()
        self.voices.blockSignals(False)

    def _current_settings_dict(self):
        return {
            'userName': self.settings.value('userName', '', type=str),
            'theme': self.theme_setting,
            'nightPages': self.night_pages,
            'narrationVoice': self.saved_voice,
            'speed': self.speed.currentData(),
            'volume': self.volume.value(),
            'multiVoiceChat': self.multi_voice_chat,
            'startupView': self.settings.value('startupView', 'home', type=str) or 'home',
            'followDefault': self.follow_default,
            'autoOcr': self.auto_ocr,
            'checkUpdates': self.settings.value('checkUpdates', True, type=bool),
            'memoryMode': self.memory_mode,
            'idleUnloadSecs': self.idle_unload_secs,
        }

    def _refresh_settings(self):
        self.settings_view.load_values(self._current_settings_dict(), self._available_voices())

    def _apply_settings_dict(self, values):
        if 'userName' in values:
            self.settings.setValue('userName', values['userName'])
        if 'theme' in values:
            self.theme_setting = values['theme']
            self.settings.setValue('theme', self.theme_setting)
        if 'nightPages' in values:
            self.night_pages = bool(values['nightPages'])
            self.settings.setValue('nightPages', self.night_pages)
        if 'narrationVoice' in values and values['narrationVoice']:
            idx = self.voices.findData(values['narrationVoice'])
            if idx >= 0:
                self.voices.setCurrentIndex(idx)
                self.saved_voice = values['narrationVoice']
                self.settings.setValue('narrationVoice', self.saved_voice)
        if 'speed' in values and values['speed']:
            idx = self.speed.findData(values['speed'])
            if idx >= 0:
                self.speed.setCurrentIndex(idx)
                self.settings.setValue('speed', values['speed'])
                self.paste_view.set_speed(values['speed'])
        if 'volume' in values:
            vol = int(values['volume'])
            self.volume.blockSignals(True)
            self.volume.setValue(vol)
            self.volume.blockSignals(False)
            self.player.set_volume(vol / 100)
            self.settings.setValue('volume', vol)
        if 'multiVoiceChat' in values:
            self.multi_voice_chat = bool(values['multiVoiceChat'])
            self.settings.setValue('multiVoiceChat', self.multi_voice_chat)
            self.paste_view.set_multi_voice_default(self.multi_voice_chat)
        if 'startupView' in values:
            self.settings.setValue('startupView', values['startupView'])
        if 'followDefault' in values:
            self.follow_default = bool(values['followDefault'])
            self.settings.setValue('followDefault', self.follow_default)
            self.follow.setChecked(self.follow_default)
        if 'autoOcr' in values:
            self.auto_ocr = bool(values['autoOcr'])
            self.settings.setValue('autoOcr', self.auto_ocr)
        if 'checkUpdates' in values and not in_flatpak():
            self.settings.setValue('checkUpdates', bool(values['checkUpdates']))
        if 'memoryMode' in values or 'idleUnloadSecs' in values:
            self.memory_mode = values.get('memoryMode', self.memory_mode)
            self.idle_unload_secs = int(values.get('idleUnloadSecs', self.idle_unload_secs))
            self.settings.setValue('memoryMode', self.memory_mode)
            self.settings.setValue('idleUnloadSecs', self.idle_unload_secs)
            low_ram = self.memory_mode == 'low_ram'
            self.pages.set_memory_mode(low_ram)
            self.player.configure_memory(low_ram=low_ram, idle_unload_secs=self.idle_unload_secs)
        self.apply_theme()
        self.settings.sync()
        if self.active_screen == 'home':
            self._refresh_home()

    def _volume_changed(self, value):
        self.player.set_volume(value / 100)
        self.settings.setValue('volume', value)

    def _follow_toggled(self, yes):
        if self.player.current:
            if self.player.current.page >= 0:
                self.pages.highlight(self.player.current, yes)
            else:
                self.paste_view.highlight_span(self.player.current.start, self.player.current.end,
                                               yes, self.theme == 'dark', self.player.current.text)

    # --- Library: Recents & Favorites ---

    def _load_json_list(self, key):
        raw = self.settings.value(key, '', type=str)
        if not raw:
            return []
        try:
            data = json.loads(raw)
            return data if isinstance(data, list) else []
        except ValueError:
            return []

    def _save_json_list(self, key, items):
        self.settings.setValue(key, json.dumps(items))

    def _record_recent(self, book):
        if book.path == GUIDE or (self._paste_temp and str(book.path).startswith(self._paste_temp.name)):
            return
        items = [e for e in self._load_json_list('recentDocuments')
                 if isinstance(e, dict) and e.get('path') != str(book.path) and Path(e.get('path', '')).is_file()]
        items.insert(0, {'path': str(book.path), 'title': book.title, 'pages': len(book.doc)})
        self._save_json_list('recentDocuments', items[:20])

    def _progress_label(self, path_str, total_pages=0):
        try:
            p = Path(path_str)
            stat = p.stat()
        except OSError:
            return ''
        key = 'positions/' + sha256(f'{p.resolve()}:{stat.st_size}:{stat.st_mtime_ns}'.encode()).hexdigest()
        saved = self.settings.value(key, {})
        if isinstance(saved, dict):
            if saved.get('finished'):
                return 'Finished listening'
            if 'page' in saved:
                page_no = int(saved['page']) + 1
                return f'Listening at page {page_no}' + (f' of {total_pages}' if total_pages else '')
        view = self.settings.value(key + '/view', [])
        try:
            page_no = int(view[0]) + 1
            return f'Page {page_no}' + (f' of {total_pages}' if total_pages else '')
        except (IndexError, TypeError, ValueError):
            return f'{total_pages} ' + ('page' if total_pages == 1 else 'pages') if total_pages else ''

    def toggle_favorite(self, path_str):
        favs = self._load_json_list('favoriteDocuments')
        if path_str in favs:
            favs.remove(path_str)
        else:
            favs.insert(0, path_str)
        self._save_json_list('favoriteDocuments', favs)
        self._refresh_home()

    def remove_recent(self, path_str):
        items = [e for e in self._load_json_list('recentDocuments') if e.get('path') != path_str]
        self._save_json_list('recentDocuments', items)
        favs = [f for f in self._load_json_list('favoriteDocuments') if f != path_str]
        self._save_json_list('favoriteDocuments', favs)
        self._refresh_home()

    def _refresh_home(self):
        recents = []
        for entry in self._load_json_list('recentDocuments'):
            path_str = entry.get('path', '')
            if path_str and Path(path_str).is_file():
                recents.append({
                    'path': path_str,
                    'title': entry.get('title') or Path(path_str).stem,
                    'progress': self._progress_label(path_str, entry.get('pages', 0)),
                })
        favs = [f for f in self._load_json_list('favoriteDocuments') if Path(f).is_file()]
        last_doc = None
        if self.book and self.book.path != GUIDE:
            last_doc = {'path': str(self.book.path), 'title': self.book.title}
        elif recents:
            last_doc = recents[0]
        self.home_view.refresh(
            user_name=self.settings.value('userName', '', type=str),
            voice_label=self.voices.currentText(),
            speed=self.speed.currentData() or 1.0,
            low_ram=(self.memory_mode == 'low_ram'),
            recents=recents,
            favorites=favs,
            last_doc=last_doc,
            theme=self.theme,
        )

    # --- Updates ---

    def announce_build(self):
        """Say what changed once the files in use have been replaced by a newer build."""
        current, description = build()
        known = self.settings.value('knownBuild', '', type=str)
        self.settings.setValue('knownBuild', current)
        if known and known != current:
            WhatsNew(self, description, notes()).exec()

    def check_for_release(self):
        """Ask the project's releases, at most once a day, whether a newer version exists."""
        if (in_flatpak()
                or not self.settings.value('checkUpdates', True, type=bool)
                or self.settings.value('releaseChecked') == date.today().isoformat()):
            return
        threading.Thread(target=self.fetch_release, daemon=True).start()

    def fetch_release(self):
        try:
            release = latest_release()
        except (OSError, ValueError, KeyError):
            release = None
        self.release_checked.emit(release)

    def release_found(self, release):
        if not release:
            return
        tag, page = release
        self.settings.setValue('releaseChecked', date.today().isoformat())
        checking = self.settings.value('checkUpdates', True, type=bool)
        if newer(tag) and tag != self.settings.value('skippedRelease', '', type=str):
            prompt = release_prompt(self, tag, page, checking)
            prompt.exec()
            if prompt.checkBox().isChecked() != checking:
                self.settings.setValue('checkUpdates', prompt.checkBox().isChecked())
            if prompt.clickedButton() is prompt.opened:
                QDesktopServices.openUrl(QUrl(page))
            elif prompt.clickedButton() is prompt.skipped:
                self.settings.setValue('skippedRelease', tag)

    # --- Documents & OCR ---

    def issue(self, message):
        self.status.setText('Needs attention')
        QMessageBox.warning(self, 'Folio', message)

    def open_dialog(self):
        path, _ = QFileDialog.getOpenFileName(self, 'Open document', '', FILE_FILTER)
        if path:
            self.open_book(path)
            self.show_screen('reader')

    def open_book(self, path, remember=True):
        password = ''
        while True:
            try:
                book = Book(path, password)
                break
            except PasswordRequired:
                password, ok = QInputDialog.getText(self, 'Unlock PDF', 'Document password', QLineEdit.Password)
                if not ok:
                    return
            except Exception as exc:
                self.issue(str(exc))
                return
        self.save_view()
        self.player.stop()
        for future in self.scans.values():
            future.cancel()
        self.scans.clear()
        if self.book:
            self.book.close()
            self.book = None
        self.book = book
        stat = book.path.stat()
        self.key = 'positions/' + sha256(f'{book.path}:{stat.st_size}:{stat.st_mtime_ns}'.encode()).hexdigest()
        saved = self.settings.value(self.key, {})
        # Version 0.1.0 stored only "page,character" at the start of a sentence.
        if isinstance(saved, str):
            parts = saved.split(',')
            saved = dict(zip(('page', 'start'), parts)) if len(parts) == 2 else {}
        self.audio_mark = saved if isinstance(saved, dict) else {}
        self.finished_book = bool(self.audio_mark.get('finished'))
        self.resume = None
        try:
            page, start = int(self.audio_mark['page']), int(self.audio_mark['start'])
            if 0 <= page < len(book.doc) and start >= 0:
                self.resume = (page, start)
        except (KeyError, TypeError, ValueError):
            pass
        self.resume_btn.setVisible(self.active_screen == 'reader' and self.resume is not None)
        if self.resume:
            self.resume_btn.setToolTip(f'Continue listening on page {self.resume[0] + 1}')
        view = self.settings.value(self.key + '/view', [])
        position = (self.resume[0] if self.resume else 0, 0.0)
        try:
            page, fraction = int(view[0]), float(view[1])
            if 0 <= page < len(book.doc) and 0 <= fraction <= 1:
                position = (page, fraction)
        except (IndexError, KeyError, TypeError, ValueError):
            pass
        self.format_badge.setText(book.format)
        self.title.setText(book.title)
        self.title.setToolTip(str(book.path))
        self.details.setText(f'{len(book.doc)} ' + ('page' if len(book.doc) == 1 else 'pages'))
        self.setWindowTitle(f'{book.title} · Folio')
        self.page_total.setText(f'of {len(book.doc)}')
        self.number.blockSignals(True)
        self.number.setRange(1, len(book.doc))
        self.number.blockSignals(False)
        self.outline.clear()
        for title, page in book.toc or [(f'Page {n + 1}', n) for n in range(len(book.doc))]:
            item = QListWidgetItem(title)
            item.setToolTip(f'{title} · Page {page + 1}')
            item.setData(Qt.UserRole, page)
            self.outline.addItem(item)
        self.pages.load(book, position)
        if remember:
            self.settings.setValue('lastDocument', str(book.path))
            self._record_recent(book)
        self.follow.setChecked(self.follow_default)
        if not self.scans:
            self.status.setText('Finished reading' if self.finished_book else 'Ready to read')
        if self.active_screen == 'home':
            self._refresh_home()

    def save_view(self):
        self.view_timer.stop()
        if self.book and self.key:
            position = self.pages.position()
            if position is not None:
                self.settings.setValue(self.key + '/view', list(position))

    def page_changed(self, page):
        self.number.blockSignals(True)
        self.number.setValue(page + 1)
        self.number.blockSignals(False)
        active = 0
        for i in range(self.outline.count()):
            if self.outline.item(i).data(Qt.UserRole) <= page:
                active = i
        self.outline.setCurrentRow(active)
        if self.active_screen == 'reader':
            self.get_layout(page)

    def manual_browse(self):
        if self.player.state != 'idle':
            self.follow.setChecked(False)

    def browse_page(self, page):
        self.manual_browse()
        self.pages.jump(page)

    def _ensure_ocr_pool(self):
        if self.ocr_pool is None:
            self.ocr_pool = ProcessPoolExecutor(max_workers=1, mp_context=multiprocessing.get_context('spawn'))
        self.ocr_idle_timer.stop()
        return self.ocr_pool

    def _shutdown_ocr_pool(self):
        self.ocr_idle_timer.stop()
        if self.ocr_pool is not None and not self.scans:
            pool, self.ocr_pool = self.ocr_pool, None
            pool.shutdown(wait=False, cancel_futures=True)
            reclaim_memory()

    def get_layout(self, page):
        layout = self.book.layout(page)
        if layout.text.strip() or page in self.book.ocr or not self.book.is_pdf or not self.auto_ocr:
            return layout
        if page not in self.scans:
            self.status.setText(f'Recognizing page {page + 1}…')
            self.scans[page] = self._ensure_ocr_pool().submit(recognize, self.book.path, self.book.password, page)
            self.scan_timer.start()
        return None

    def check_scans(self):
        for page, future in list(self.scans.items()):
            if not future.done():
                continue
            del self.scans[page]
            try:
                layout = future.result()
                self.status.setText('Text ready' if layout.lines else f'No text on page {page + 1}')
            except Exception as exc:
                layout = Layout('', [], [])
                self.status.setText(f'OCR unavailable on page {page + 1}')
                self.status.setToolTip(str(exc))
            self.book.ocr[page] = layout
            self.pages.viewport().update()
        if not self.scans:
            self.scan_timer.stop()
            self.ocr_idle_timer.start()

    def free_cached_memory(self):
        """Release cached bitmaps, MuPDF store, idle OCR worker, and idle ONNX narrator."""
        self.pages.clear_cache()
        if self.book:
            self.book.trim_cache()
        self._shutdown_ocr_pool()
        self.player.unload_narrator()
        reclaim_memory()
        if self.active_screen == 'settings':
            self.settings_view.refresh_ram_readout()
        self.status.setText('Cached memory freed')

    # --- Playback (Documents & Paste/Chat) ---

    def selection_changed(self, selected):
        self.selection_action.setEnabled(selected)
        self.selection_btn.setVisible(selected)
        if selected:
            self.selection_btn.adjustSize()
            self.selection_btn.move(max(8, (self.pages.viewport().width() - self.selection_btn.width()) // 2),
                                    self.pages.viewport().height() - self.selection_btn.height() - 14)
            self.selection_btn.raise_()

    def start(self, mode, start, end, elapsed_ms=0):
        self.follow.setChecked(self.follow_default)
        self.player.start(mode, start, end, self.voices.currentData(), self.speed.currentData(), elapsed_ms)

    def continue_book(self):
        if not self.resume:
            start = (0, 0) if self.finished_book else self.pages.visible_passage()
            self.read_book(start)
            return
        elapsed = 0
        if (self.audio_mark.get('voice') == self.voices.currentData()
                and self.audio_mark.get('speed') == self.speed.currentData()):
            value = self.audio_mark.get('elapsed_ms', 0)
            if isinstance(value, int) and value > 0:
                elapsed = value
        self.read_book(self.resume, elapsed)

    def read_book(self, start, elapsed_ms=0):
        if self.book:
            self.resume_btn.hide()
            self.start('book', start, (len(self.book.doc) - 1, None), elapsed_ms)

    def play_selection(self):
        span = self.pages.selection()
        if span:
            self.resume_btn.setVisible(self.active_screen == 'reader' and self.resume is not None)
            self.start('selection', span[0], span[1])

    def play_paste(self, text, chat_mode=True, multi_voice=True, cursor_pos=0):
        segments = parse_paste_segments(text, chat_mode=chat_mode, clean_markdown=chat_mode)
        if not segments:
            self.status.setText('Paste some text to listen')
            return
        start_index = 0
        if cursor_pos > 0:
            for idx, seg in enumerate(segments):
                if seg.end > cursor_pos:
                    start_index = idx
                    break
        default_voice = self.voices.currentData() or DEFAULT_VOICE
        speaker_voices = {}
        if multi_voice and str(default_voice).startswith('kokoro:'):
            # Rotate built-in Kokoro voices across distinct speakers, starting with user's choice.
            order = [default_voice] + [v for v in KOKORO_VOICES if v != default_voice]
            for seg in segments:
                if seg.speaker and seg.speaker not in speaker_voices:
                    speaker_voices[seg.speaker] = order[len(speaker_voices) % len(order)]
        self.follow.setChecked(self.follow_default)
        self.player.start_segments(segments, default_voice, self.speed.currentData(),
                                   speaker_voices=speaker_voices, start_index=start_index)

    def _write_paste_temp_file(self, text, markdown=True):
        if self._paste_temp is None:
            self._paste_temp = TemporaryDirectory(prefix='folio-paste-', ignore_cleanup_errors=True)
        ext = '.md' if markdown else '.txt'
        path = Path(self._paste_temp.name) / f'Pasted note{ext}'
        path.write_text(text, encoding='utf-8')
        return path

    def open_paste_as_document(self, text, markdown=True):
        if not text.strip():
            self.status.setText('Paste some text first')
            return
        path = self._write_paste_temp_file(text, markdown=markdown)
        self.open_book(path, remember=False)
        self.show_screen('reader')

    def export_paste_audio(self, text, markdown=True):
        if not text.strip():
            self.status.setText('Paste some text first')
            return
        path = self._write_paste_temp_file(text, markdown=markdown)
        self._export_path(path, password='', default_stem='Pasted audio', total_pages=1)

    def _ctrl_return(self):
        if self.active_screen == 'paste':
            selected = self.paste_view.selected_text()
            if selected:
                self._play_selection_current()
            else:
                self.paste_view._emit_play(from_cursor=False)
        else:
            self.play_selection()

    def toggle(self):
        if self.player.state != 'idle':
            self.player.toggle()
        elif self.active_screen == 'paste':
            self.paste_view._emit_play(from_cursor=False)
        elif self.pages.selection():
            self.play_selection()
        elif self.book:
            self.continue_book()

    def player_state(self, state):
        self.play.setIcon(icon('pause' if state in ('playing', 'preparing') else 'play', '#ffffff'))
        self.status.setText({'idle': 'Ready to read', 'preparing': 'Preparing voice…',
                             'playing': 'Reading aloud', 'paused': 'Paused'}[state])
        if state == 'idle':
            self._previewing = False
            self._preview_voice = None
            self.welcome_view.set_preview_playing(False, self.theme)
            self.settings_view.set_preview_playing(False, self.theme)
            self.pages.highlight(None, False)
            self.paste_view.highlight_span(None, None, False, self.theme == 'dark')
        self._update_chrome_visibility()

    def heard(self, passage):
        if self._previewing:
            return
        if passage.page < 0:
            self.paste_view.highlight_span(passage.start, passage.end,
                                           self.follow.isChecked(), self.theme == 'dark', passage.text)
            self.status.setText('Reading pasted text')
        else:
            self.pages.highlight(passage, self.follow.isChecked())
            self.status.setText(f'Reading page {passage.page + 1}')

    def save_audio(self, page, start, elapsed_ms):
        self.resume = (page, start)
        self.finished_book = False
        self.audio_mark = dict(page=page, start=start, elapsed_ms=elapsed_ms,
                               voice=self.player.voice, speed=self.player.speed)
        if self.key:
            self.settings.setValue(self.key, self.audio_mark)
        self.resume_btn.setToolTip(f'Continue listening on page {page + 1}')

    def completed(self, mode):
        self.status.setText('Finished reading')
        if mode == 'book':
            self.finished_book = True
            self.audio_mark = {'finished': True}
            if self.key:
                self.settings.setValue(self.key, self.audio_mark)
            self.resume = None
            self.resume_btn.hide()

    def skip(self, direction):
        player = self.player
        if player.mode == 'paste' and player.segments:
            cur_idx = max(0, player.segment_index - 1)
            if player.current:
                for i, seg in enumerate(player.segments):
                    if seg.start == player.current.start and seg.end == player.current.end:
                        cur_idx = i
                        break
            idx = max(0, min(len(player.segments) - 1, cur_idx + direction))
            player.start_segments(player.segments, player.voice, player.speed,
                                  speaker_voices=player.segment_voices, start_index=idx)
            return
        if self.active_screen == 'paste':
            self.paste_view._emit_play(from_cursor=False)
            return
        if not self.book:
            return
        mode = player.mode or 'book'
        begin, end = (player.begin, player.end) if mode == 'selection' else ((0, 0), (len(self.book.doc) - 1, None))
        current = player.current or (player.queue[0][0] if player.queue else None)
        page, offset = (current.page, current.start) if current else self.resume or (self.pages.page_number, 0)
        target = begin
        if direction > 0:
            layout = self.get_layout(page)
            if layout is None:
                return
            limit = end[1] if page == end[0] else None
            passage = next(layout.passages(page, offset, limit), None)
            target = (page, passage.end if passage else offset)
        else:
            while page >= begin[0]:
                layout = self.get_layout(page)
                if layout is None:
                    return
                first = begin[1] if page == begin[0] else 0
                previous = [s for s in layout.passages(page, first) if offset is None or s.start < offset]
                if previous:
                    target = (page, previous[-1].start)
                    break
                page, offset = page - 1, None
        self.start(mode, target, end)
        player.begin = begin

    def _import_piper_voice(self):
        path, _ = QFileDialog.getOpenFileName(self, 'Import Piper voice', '', 'Piper model (*.onnx)')
        if not path:
            return False
        if not Path(path + '.json').is_file():
            self.issue('Place the matching .onnx.json configuration beside the voice model.')
            return False
        extras = [p for p in self.settings.value('extraVoices', [], type=list) if Path(p).is_file()]
        if path not in extras and path not in BUILTIN_VOICES:
            extras.append(path)
        self.settings.setValue('extraVoices', extras)
        self.settings.setValue('narrationVoice', path)
        self._populate_voices()
        if self.active_screen == 'settings':
            self._refresh_settings()
        return True

    def _remove_piper_voice(self, voice_id):
        if not voice_id or voice_id in BUILTIN_VOICES:
            return
        extras = [p for p in self.settings.value('extraVoices', [], type=list) if p != voice_id]
        self.settings.setValue('extraVoices', extras)
        if self.saved_voice == voice_id:
            self.settings.setValue('narrationVoice', DEFAULT_VOICE)
        self._populate_voices()
        if self.active_screen == 'settings':
            self._refresh_settings()

    def voice_selected(self):
        if self.voices.currentData() is None:
            old = self.saved_voice
            if not self._import_piper_voice():
                self.voices.setCurrentIndex(max(0, self.voices.findData(old)))
                return
        self.settings_changed()

    def settings_changed(self):
        self.saved_voice = self.voices.currentData()
        self.settings.setValue('narrationVoice', self.saved_voice)
        self.settings.setValue('speed', self.speed.currentData())
        self.paste_view.set_speed(self.speed.currentData())
        player = self.player
        if player.state != 'idle':
            if player.mode == 'paste' and player.segments:
                idx = max(0, player.segment_index - 1)
                paused = player.state == 'paused'
                self.play_paste(self.paste_view.editor.toPlainText(),
                                self.paste_view.chat_mode.isChecked(),
                                self.paste_view.multi_voice.isChecked(),
                                player.segments[idx].start)
                if paused and player.state != 'idle':
                    player.toggle()
            else:
                current = player.current or (player.queue[0][0] if player.queue else None)
                start = (current.page, current.start) if current else player.cursor
                paused = player.state == 'paused'
                self.start(player.mode, start, player.end)
                if paused and player.state != 'idle':
                    player.toggle()

    # --- Audiobook Export ---

    def export_audio(self):
        if self.active_screen == 'paste' and self.paste_view.editor.toPlainText().strip():
            self.export_paste_audio(self.paste_view.editor.toPlainText(), self.paste_view.chat_mode.isChecked())
            return
        if not self.book:
            return
        self._export_path(self.book.path, self.book.password, self.book.path.stem, len(self.book.doc))

    def _export_path(self, source_path, password, default_stem, total_pages):
        if self.export_job:
            self.progress.show()
            return
        suggested = str(Path(source_path).with_name(default_stem + '.m4b'))
        destination, _ = QFileDialog.getSaveFileName(self, 'Export audiobook', suggested, 'M4B audiobook (*.m4b)')
        if not destination:
            return
        self.destination = Path(destination)
        if self.destination.suffix.lower() != '.m4b':
            self.destination = Path(destination + '.m4b')
            if self.destination.exists() and QMessageBox.question(
                    self, 'Replace audiobook?', f'Replace {self.destination.name}?') != QMessageBox.Yes:
                return
        try:
            try:
                self.export_temp = TemporaryDirectory(prefix='.folio-', dir=self.destination.parent,
                                                      ignore_cleanup_errors=True)
            except OSError:
                self.export_temp = TemporaryDirectory(prefix='folio-', ignore_cleanup_errors=True)
        except OSError as exc:
            self.issue(str(exc))
            return
        self.progress = QProgressDialog('Preparing audiobook…', 'Cancel', 0, max(1, total_pages), self)
        self.progress.setWindowTitle('Export audio')
        self.progress.setAutoClose(False)
        self.progress.setAutoReset(False)
        self.export_cancelled = False
        self.progress.canceled.connect(self.cancel_export)
        self.progress.show()
        job = self.export_job = QProcess(self)
        job.setWorkingDirectory(str(ROOT))
        job.readyReadStandardOutput.connect(self.export_progress)
        job.finished.connect(self.export_finished)
        job.start(*worker_command('folio.export'))
        if not job.waitForStarted(2000):
            self.export_finished(-1)
            return
        args = dict(path=str(source_path), password=password, voice=self.voices.currentData(),
                    speed=self.speed.currentData(), folder=self.export_temp.name)
        job.write((json.dumps(args) + '\n').encode())

    def export_progress(self):
        while self.export_job and self.export_job.canReadLine():
            page, count = map(int, bytes(self.export_job.readLine()).decode().strip().split('/'))
            self.progress.setMaximum(max(1, count))
            self.progress.setLabelText(f'Narrating page {page} of {count}')
            self.progress.setValue(page - 1)

    def cancel_export(self):
        if self.export_job:
            self.export_cancelled = True
            job = self.export_job
            job.write(b'stop\n')
            QTimer.singleShot(3000, lambda: job.kill() if self.export_job is job else None)

    def export_finished(self, code, *_):
        job, self.export_job = self.export_job, None
        if not job:
            return
        self.progress.close()
        self.progress.deleteLater()
        try:
            if not self.export_cancelled:
                if code:
                    lines = bytes(job.readAllStandardError()).decode(errors='replace').strip().splitlines()
                    raise RuntimeError(lines[-1] if lines else 'The export process could not start.')
                built = Path(self.export_temp.name) / 'book.m4b'
                try:
                    built.replace(self.destination)
                except OSError:
                    shutil.copyfile(built, self.destination)
                self.status.setText('Audiobook saved')
                self.status.setToolTip(str(self.destination))
        except Exception as exc:
            self.issue(str(exc))
        finally:
            self.export_temp.cleanup()
            job.deleteLater()

    # --- Drag & Drop / Lifecycle ---

    def dragEnterEvent(self, event):
        if any(is_supported(url.toLocalFile()) for url in event.mimeData().urls()):
            event.acceptProposedAction()

    def dropEvent(self, event):
        path = next((u.toLocalFile() for u in event.mimeData().urls() if is_supported(u.toLocalFile())), None)
        if path:
            self.open_book(path)
            self.show_screen('reader')
            event.acceptProposedAction()

    def closeEvent(self, event):
        if self.export_job:
            if QMessageBox.question(self, 'Export in progress', 'Cancel the audiobook export and quit?') != QMessageBox.Yes:
                event.ignore()
                return
            job = self.export_job
            self.cancel_export()
            if not job.waitForFinished(3000):
                job.kill()
                job.waitForFinished(1000)
                self.export_job = None
            self.export_temp.cleanup()
        self.save_view()
        self.player.close()
        self.scan_timer.stop()
        self.ocr_idle_timer.stop()
        if self.ocr_pool is not None:
            self.ocr_pool.shutdown(wait=False, cancel_futures=True)
            self.ocr_pool = None
        if self.book:
            self.book.close()
            self.book = None
        if self._paste_temp is not None:
            self._paste_temp.cleanup()
            self._paste_temp = None
        self.settings.sync()
        super().closeEvent(event)

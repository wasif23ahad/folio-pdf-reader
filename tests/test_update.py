"""Telling the reader about updates: a newer release, and a build that was replaced on this PC."""
from contextlib import redirect_stdout
from io import StringIO
import os
from pathlib import Path
import runpy
import tempfile
import unittest
from unittest.mock import MagicMock, patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from PySide6.QtCore import QSettings, Qt, QUrl  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from folio import __version__, update  # noqa: E402
from folio.app import Reader, WhatsNew, release_prompt  # noqa: E402
from folio.update import LATEST, RELEASES, build, latest_release, newer, notes, version  # noqa: E402


def reached(url):
    """What urlopen returns after the site has answered with this final address."""
    page = MagicMock(url=url)
    page.__enter__.return_value = page
    return page


class ReleaseTests(unittest.TestCase):
    def test_release_tags_compare_as_versions(self):
        self.assertEqual(version(' v0.1.0 '), (0, 1, 0))
        self.assertIsNone(version('nightly'))
        self.assertTrue(newer('v0.2.0', '0.1.0'))
        self.assertFalse(newer('v0.1.0', '0.1.0'))
        self.assertFalse(newer('v0.0.9', '0.1.0'))
        self.assertFalse(newer('nightly', '0.1.0'))
        self.assertFalse(newer('v0.2.0', 'nightly'))

    def test_the_latest_release_is_whichever_page_the_site_redirects_to(self):
        page = RELEASES + '/tag/v0.2.0'
        with patch('urllib.request.urlopen', return_value=reached(page)) as fetch:
            self.assertEqual(latest_release(timeout=3), ('v0.2.0', page))
        request = fetch.call_args.args[0]
        self.assertEqual(request.full_url, LATEST)
        self.assertEqual(fetch.call_args.kwargs, dict(timeout=3))
        self.assertTrue(request.get_header('User-agent').startswith('Folio/'))

    def test_no_published_release_counts_as_unreachable(self):
        with patch('urllib.request.urlopen', return_value=reached(RELEASES)):
            with self.assertRaises(ValueError):
                latest_release()

    def test_notes_are_the_newest_changelog_entries_as_plain_text(self):
        with tempfile.TemporaryDirectory() as tmp:
            changelog = Path(tmp)/'CHANGELOG.md'
            with patch.object(update,'ROOT',Path(tmp)):
                changelog.write_text('# Changelog\n\n## Unreleased\n\n'
                                     '- Faster **reading**, see [the guide](https://example.org) '
                                     'and `Folio.exe`.\n\n'
                                     '## 0.1.0\n\n- First release.\n', encoding='utf-8')
                self.assertEqual(notes(), '- Faster reading, see the guide and Folio.exe.')
                changelog.write_text('# Changelog\n\n## Unreleased\n\n## 0.1.0\n\n- First release.\n',
                                     encoding='utf-8')
                self.assertEqual(notes(), '- First release.')  # nothing unreleased: the release's own notes
                changelog.unlink()
                self.assertEqual(notes(), '')

    def test_a_source_checkout_is_known_by_its_version(self):
        self.assertEqual(build(), (__version__, f'Folio is now version {__version__}.'))

    def test_running_the_module_prints_the_newest_release(self):
        page = RELEASES + '/tag/v0.2.0'
        with patch('urllib.request.urlopen', return_value=reached(page)), redirect_stdout(StringIO()) as out:
            runpy.run_module('folio.update', run_name='__main__')
        self.assertEqual(out.getvalue().strip(), f'v0.2.0 {page}')

    def test_running_the_module_fails_when_the_releases_are_out_of_reach(self):
        with patch('urllib.request.urlopen', side_effect=OSError('offline')), redirect_stdout(StringIO()):
            with self.assertRaises(SystemExit) as stopped:
                runpy.run_module('folio.update', run_name='__main__')
        self.assertIn('offline', str(stopped.exception))


class ReaderTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.settings = QSettings(str(self.folder/'state.ini'), QSettings.IniFormat)
        factory = patch('folio.app.QSettings', side_effect=lambda *_: QSettings(
            str(self.folder/'state.ini'), QSettings.IniFormat))
        factory.start()
        self.addCleanup(factory.stop)
        self.allow_checks(False)

    def allow_checks(self, allowed):
        self.settings.setValue('checkUpdates', allowed)
        self.settings.sync()

    def test_a_replaced_build_is_announced_once(self):
        with patch('folio.app.build', return_value=('build 1', 'Folio now runs the build of 1 January.')), \
             patch('folio.app.WhatsNew') as said:
            Reader().close()
            said.assert_not_called()  # the first run has nothing to compare with
            Reader().close()
            said.assert_not_called()  # the same files again
        with patch('folio.app.build', return_value=('build 2', 'Folio now runs the build of 2 January.')), \
             patch('folio.app.notes', return_value='- Reads faster.'), \
             patch('folio.app.WhatsNew') as said:
            Reader().close()
        said.assert_called_once()
        self.assertEqual(said.call_args.args[1:], ('Folio now runs the build of 2 January.', '- Reads faster.'))
        said.return_value.exec.assert_called_once_with()

    def test_the_window_never_leaves_the_screen_and_leaves_nothing_out(self):
        changes = '\n'.join(f'- Change {number}.' for number in range(400))
        notice = WhatsNew(None, 'Folio now runs the build of 2 January.', changes)
        self.addCleanup(notice.deleteLater)
        screen = (notice.screen() or QApplication.primaryScreen()).availableGeometry()
        notice.show()
        self.app.processEvents()
        self.assertLessEqual(notice.frameGeometry().height(), screen.height())
        self.assertEqual(notice.changes.toPlainText(), changes)
        self.assertGreater(notice.changes.verticalScrollBar().maximum(), 0)  # it scrolls

    def test_enter_and_escape_close_the_window_from_the_list(self):
        for key in (Qt.Key_Return, Qt.Key_Enter, Qt.Key_Escape):
            with self.subTest(key=key.name):
                notice = WhatsNew(None, 'Folio now runs the build of 2 January.', '- Reads faster.')
                self.addCleanup(notice.deleteLater)
                notice.show()
                self.app.processEvents()
                self.assertIs(notice.focusWidget(), notice.changes)  # the list is where the focus starts
                QTest.keyClick(notice.focusWidget(), key)
                self.assertFalse(notice.isVisible())

    def test_a_short_list_is_shown_whole_and_no_list_is_not_shown(self):
        short = WhatsNew(None, 'Folio now runs the build of 2 January.', '- Reads faster.')
        self.addCleanup(short.deleteLater)
        short.show()
        self.app.processEvents()
        self.assertEqual(short.changes.verticalScrollBar().maximum(), 0)
        self.assertLess(short.sizeHint().height(), 300)
        none = WhatsNew(None, 'Folio now runs the build of 2 January.', '')
        self.addCleanup(none.deleteLater)
        self.assertTrue(none.changes.isHidden())
        self.assertLess(none.sizeHint().height(), 150)

    def test_the_release_check_runs_once_a_day_and_only_when_enabled(self):
        with patch('folio.app.threading.Thread') as ask:
            Reader().close()
        ask.assert_not_called()
        self.allow_checks(True)
        with patch('folio.app.threading.Thread') as ask:
            reader = Reader()
        ask.assert_called_once()
        with patch('folio.app.release_prompt'):
            reader.release_found(('v0.1.0', 'https://example.org/0.1.0'))
        with patch('folio.app.threading.Thread') as ask:
            reader.check_for_release()
        ask.assert_not_called()  # answered today
        reader.close()

    def test_the_release_check_is_skipped_inside_flatpak(self):
        self.allow_checks(True)
        with patch('folio.app.in_flatpak', return_value=True), \
             patch('folio.app.threading.Thread') as ask:
            Reader().close()
        ask.assert_not_called()

    def test_nothing_learned_is_not_remembered(self):
        self.allow_checks(True)
        with patch('folio.app.threading.Thread'):
            reader = Reader()
        reader.release_found(None)
        self.assertIsNone(reader.settings.value('releaseChecked'))  # so it asks again next time
        reader.close()

    def test_a_newer_release_is_offered_and_the_answer_is_remembered(self):
        self.allow_checks(True)
        with patch('folio.app.threading.Thread'):
            reader = Reader()
        prompt = MagicMock()
        prompt.checkBox.return_value.isChecked.return_value = False
        prompt.clickedButton.return_value = prompt.skipped
        page = 'https://example.org/releases/1.1.0'
        with patch('folio.app.release_prompt', return_value=prompt) as offer, \
             patch('folio.app.QDesktopServices.openUrl') as opened:
            reader.release_found(('v1.1.0', page))
            offer.assert_called_once_with(reader, 'v1.1.0', page, True)
            prompt.exec.assert_called_once()
            self.assertEqual(reader.settings.value('skippedRelease'), 'v1.1.0')
            self.assertFalse(reader.settings.value('checkUpdates', True, type=bool))
            reader.release_found(('v1.1.0', page))
            offer.assert_called_once()  # skipped
            reader.release_found(('v1.0.0', page))
            offer.assert_called_once()  # not newer
            prompt.clickedButton.return_value = prompt.opened
            reader.release_found(('v1.2.0', page))
            offer.assert_called_with(reader, 'v1.2.0', page, False)
            opened.assert_called_once_with(QUrl(page))
        reader.close()

    def test_the_prompt_offers_the_page_a_skip_and_a_switch(self):
        page = 'https://example.org/releases/0.2.0'
        box = release_prompt(None, 'v0.2.0', page, True)
        self.assertIn(f'Folio 0.2.0 is available. This is Folio {__version__}.', box.text())
        self.assertIn(page, box.informativeText())
        self.assertEqual({button.text() for button in box.buttons()},
                         {'Open the releases page', 'Skip this version', 'Remind me tomorrow'})
        self.assertIn(box.opened, box.buttons())
        self.assertIn(box.skipped, box.buttons())
        self.assertTrue(box.checkBox().isChecked())
        self.assertEqual(box.checkBox().text(), 'Check for updates when Folio starts')
        box.deleteLater()


if __name__ == '__main__':
    unittest.main()

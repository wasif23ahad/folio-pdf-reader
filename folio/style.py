from PySide6.QtCore import QEvent, QObject, QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPen, QPixmap, QPolygonF
from PySide6.QtWidgets import QApplication, QStyleOptionViewItem, QStyledItemDelegate

GREEN = '#1e5642'

PALETTES = {
    'light': {
        'bg': '#f5f6f2',
        'surface': '#ffffff',
        'surface_alt': '#eef2ec',
        'surface_hover': '#e3eae0',
        'surface_press': '#d3dfd0',
        'border': '#d7dfd4',
        'border_strong': '#bcc7b8',
        'text': '#1c2e27',
        'text_muted': '#556a60',
        'text_disabled': '#8c9c92',
        'accent': '#1e5642',
        'accent_hover': '#296e55',
        'accent_soft': '#e1efe8',
        'accent_text': '#ffffff',
        'warm': '#b3502f',
        'warm_hover': '#c75d39',
        'warm_text': '#fffaf2',
        'sidebar_bg': '#1b352b',
        'sidebar_text': '#f3f5ef',
        'sidebar_caption': '#9cb8a8',
        'sidebar_muted': '#b8cbbd',
        'sidebar_rule': '#355447',
        'sidebar_hover': '#28493c',
        'sidebar_selected': '#36604e',
        'combo_bg': '#ffffff',
        'combo_text': '#1c2e27',
        'combo_sel_bg': '#1e5642',
        'combo_sel_text': '#ffffff',
        'input_bg': '#ffffff',
        'scroll_bg': '#e6ebe3',
        'scroll_handle': '#b2c0b0',
        'hero_start': '#1b3d30',
        'hero_end': '#285a47',
        'hero_text': '#f6faf7',
        'hero_sub': '#c9ddd2',
        'icon': '#244739',
        'icon_inverse': '#ffffff',
    },
    'dark': {
        'bg': '#111615',
        'surface': '#19211f',
        'surface_alt': '#202a27',
        'surface_hover': '#283531',
        'surface_press': '#31413c',
        'border': '#2b3834',
        'border_strong': '#3c4d48',
        'text': '#ebf1ee',
        'text_muted': '#96aba1',
        'text_disabled': '#5f7169',
        'accent': '#388e6e',
        'accent_hover': '#44a580',
        'accent_soft': '#203b31',
        'accent_text': '#ffffff',
        'warm': '#d47447',
        'warm_hover': '#e38457',
        'warm_text': '#141210',
        'sidebar_bg': '#141b19',
        'sidebar_text': '#eaf0ec',
        'sidebar_caption': '#85a496',
        'sidebar_muted': '#99afa4',
        'sidebar_rule': '#293733',
        'sidebar_hover': '#1f2b27',
        'sidebar_selected': '#2a4b3d',
        'combo_bg': '#1c2623',
        'combo_text': '#ebf1ee',
        'combo_sel_bg': '#388e6e',
        'combo_sel_text': '#ffffff',
        'input_bg': '#151c1a',
        'scroll_bg': '#171f1d',
        'scroll_handle': '#3a4c46',
        'hero_start': '#1b352c',
        'hero_end': '#244a3c',
        'hero_text': '#f2f7f4',
        'hero_sub': '#b5cec1',
        'icon': '#cfe0d7',
        'icon_inverse': '#ffffff',
    },
}


def resolve_theme(choice, app=None):
    """Resolve 'light', 'dark', or 'system' to 'light' or 'dark'."""
    value = str(choice or 'light').strip().lower()
    if value in ('light', 'dark'):
        return value
    inst = app or QApplication.instance()
    if inst is not None:
        try:
            if inst.styleHints().colorScheme() == Qt.ColorScheme.Dark:
                return 'dark'
        except Exception:
            pass
    return 'light'


def palette_for(theme='light'):
    return PALETTES['dark' if theme == 'dark' else 'light']


def icon(name, color=GREEN, size=22):
    pix = QPixmap(size * 2, size * 2)
    pix.fill(Qt.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.Antialiasing)
    p.scale(size / 12, size / 12)
    pen = QPen(QColor(color), 1.7, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
    p.setPen(pen)
    if name in ('play', 'next', 'prev'):
        if name == 'prev':
            p.translate(24, 0)
            p.scale(-1, 1)
        p.setBrush(QColor(color))
        p.setPen(Qt.NoPen)
        p.drawPolygon(QPolygonF([QPointF(7, 4), QPointF(20, 12), QPointF(7, 20)]))
        if name != 'play':
            p.drawRoundedRect(QRectF(20, 4, 2, 16), 1, 1)
    elif name == 'pause':
        p.fillRect(QRectF(6, 4, 4, 16), QColor(color))
        p.fillRect(QRectF(15, 4, 4, 16), QColor(color))
    elif name == 'wave':
        for x, h in [(3, 3), (7, 6), (11, 10), (15, 7), (19, 4), (23, 2)]:
            p.drawLine(x, 12 - h, x, 12 + h)
    elif name == 'open':
        p.drawPolyline(QPolygonF([QPointF(3, 19), QPointF(3, 5), QPointF(9, 5), QPointF(12, 8), QPointF(20, 8)]))
        p.drawPolygon(QPolygonF([QPointF(3, 19), QPointF(6, 10), QPointF(22, 10), QPointF(19, 19)]))
    elif name == 'export':
        p.drawLine(12, 3, 12, 15)
        p.drawLine(8, 11, 12, 15)
        p.drawLine(12, 15, 16, 11)
        p.drawPolyline(QPolygonF([QPointF(4, 16), QPointF(4, 20), QPointF(20, 20), QPointF(20, 16)]))
    elif name == 'sound':
        p.drawPolygon(QPolygonF([QPointF(3, 9), QPointF(7, 9), QPointF(12, 5), QPointF(12, 19), QPointF(7, 15), QPointF(3, 15)]))
        p.drawArc(QRectF(9, 6, 10, 12), -55 * 16, 110 * 16)
        p.drawArc(QRectF(6, 3, 17, 18), -50 * 16, 100 * 16)
    elif name == 'book':
        p.drawRoundedRect(QRectF(5, 3, 14, 18), 2, 2)
        p.drawLine(9, 3, 9, 21)
    elif name == 'home':
        p.drawPolyline(QPolygonF([QPointF(3, 11), QPointF(12, 3.5), QPointF(21, 11)]))
        p.drawPolyline(QPolygonF([QPointF(5.5, 9.5), QPointF(5.5, 20), QPointF(18.5, 20), QPointF(18.5, 9.5)]))
        p.drawRect(QRectF(10, 14, 4, 6))
    elif name == 'paste':
        p.drawRoundedRect(QRectF(5, 5, 14, 16), 2, 2)
        p.drawRoundedRect(QRectF(9, 3, 6, 3.5), 1, 1)
        p.drawLine(8.5, 11, 15.5, 11)
        p.drawLine(8.5, 15, 13.5, 15)
    elif name == 'settings':
        p.drawEllipse(QPointF(12, 12), 3.3, 3.3)
        p.drawEllipse(QPointF(12, 12), 7.2, 7.2)
        for dx, dy in [(0, -9.2), (0, 9.2), (-9.2, 0), (9.2, 0), (-6.5, -6.5), (6.5, 6.5), (-6.5, 6.5), (6.5, -6.5)]:
            p.drawLine(QPointF(12 + dx * 0.78, 12 + dy * 0.78), QPointF(12 + dx, 12 + dy))
    elif name == 'sun':
        p.drawEllipse(QPointF(12, 12), 4.2, 4.2)
        for dx, dy in [(0, -8.8), (0, 8.8), (-8.8, 0), (8.8, 0), (-6.2, -6.2), (6.2, 6.2), (-6.2, 6.2), (6.2, -6.2)]:
            p.drawLine(QPointF(12 + dx * 0.72, 12 + dy * 0.72), QPointF(12 + dx, 12 + dy))
    elif name == 'moon':
        p.drawArc(QRectF(5, 4, 15, 16), 65 * 16, 235 * 16)
        p.drawArc(QRectF(9, 4, 12, 13), 100 * 16, 165 * 16)
    elif name in ('star', 'star_filled'):
        pts = [
            QPointF(12, 3.2), QPointF(14.7, 8.7), QPointF(20.8, 9.5),
            QPointF(16.4, 13.8), QPointF(17.5, 19.9), QPointF(12, 17),
            QPointF(6.5, 19.9), QPointF(7.6, 13.8), QPointF(3.2, 9.5), QPointF(9.3, 8.7),
        ]
        if name == 'star_filled':
            p.setBrush(QColor(color))
        p.drawPolygon(QPolygonF(pts))
    elif name == 'trash':
        p.drawLine(5, 7, 19, 7)
        p.drawLine(9.5, 4.5, 14.5, 4.5)
        p.drawPolyline(QPolygonF([QPointF(7, 7), QPointF(8, 20), QPointF(16, 20), QPointF(17, 7)]))
    elif name == 'sparkles':
        p.drawPolygon(QPolygonF([QPointF(12, 3), QPointF(14, 10), QPointF(21, 12), QPointF(14, 14),
                                 QPointF(12, 21), QPointF(10, 14), QPointF(3, 12), QPointF(10, 10)]))
    elif name == 'memory':
        p.drawRoundedRect(QRectF(5, 6, 14, 12), 2, 2)
        p.drawRect(QRectF(9, 9.5, 6, 5))
        for x in (8, 12, 16):
            p.drawLine(x, 3.5, x, 6)
            p.drawLine(x, 18, x, 20.5)
    p.end()
    pix.setDevicePixelRatio(2)
    return QIcon(pix)


class ListPalette(QStyledItemDelegate):
    """Paint the rows of a popup list in the list's own stylesheet colours.

    Qt paints the rows of a combobox popup with the combobox's colours instead, so
    the light text of a combobox on a dark surface would vanish on a light popup.
    """
    def __init__(self, view):
        super().__init__(view)
        self.sizer = view.itemDelegate()

    def paint(self, painter, option, index):
        option = QStyleOptionViewItem(option)
        option.palette = self.parent().palette()
        super().paint(painter, option, index)

    def sizeHint(self, option, index):
        return self.sizer.sizeHint(option, index)


class _ChevronPainter(QObject):
    """Draw a clean anti-aliased chevron inside styled rounded comboboxes."""
    def eventFilter(self, obj, event):
        if event.type() == QEvent.Paint:
            obj.removeEventFilter(self)
            try:
                QApplication.sendEvent(obj, event)
            finally:
                obj.installEventFilter(self)
            painter = QPainter(obj)
            painter.setRenderHint(QPainter.Antialiasing)
            color = obj.palette().windowText().color()
            color.setAlpha(175)
            painter.setPen(QPen(color, 1.7, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            cx = obj.width() - 15
            cy = obj.height() / 2
            painter.drawPolyline(QPolygonF([
                QPointF(cx - 4, cy - 2),
                QPointF(cx, cy + 2.2),
                QPointF(cx + 4, cy - 2),
            ]))
            painter.end()
            return True
        return False


def follow_list_palette(combo):
    view = combo.view()
    view.setItemDelegate(ListPalette(view))
    chevron = _ChevronPainter(combo)
    combo.installEventFilter(chevron)
    combo._chevron = chevron


def stylesheet(theme='light'):
    p = palette_for(theme)
    return f"""
QWidget {{
    color: {p['text']};
    font-family: Inter, Lato, "Segoe UI", sans-serif;
    font-size: 14px;
}}
QMainWindow, #root, QScrollArea, #scrollBody {{
    background: {p['bg']};
}}
QScrollArea {{
    border: 0;
}}
#header, #transport {{
    background: {p['surface']};
}}
#header {{
    border-bottom: 1px solid {p['border']};
}}
#transport {{
    border-top: 1px solid {p['border']};
}}
#brand {{
    font-family: FreeSerif, Georgia, serif;
    font-size: 26px;
    font-weight: bold;
    color: {p['text']};
}}
#descriptor, #secondary, #count, #fieldHint, #cardSub {{
    color: {p['text_muted']};
}}
#fieldHint {{
    font-size: 12.5px;
}}
#sidebar {{
    background: {p['sidebar_bg']};
}}
#sidebar QLabel {{
    color: {p['sidebar_text']};
}}
#sidebar #caption {{
    color: {p['sidebar_caption']};
    font-size: 11px;
    font-weight: bold;
    letter-spacing: 0.6px;
}}
#sidebar #booktitle {{
    font-family: FreeSerif, Georgia, serif;
    font-size: 22px;
    color: {p['sidebar_text']};
}}
#sidebar #muted {{
    color: {p['sidebar_muted']};
    font-size: 12px;
}}
#sidebar QListWidget {{
    background: transparent;
    border: 0;
    outline: none;
    color: {p['sidebar_text']};
}}
#sidebar QListWidget::item {{
    padding: 8px 8px;
    border-radius: 6px;
}}
#sidebar QListWidget::item:selected {{
    color: #ffffff;
    background: {p['sidebar_selected']};
}}
#sidebar QListWidget::item:hover:!selected {{
    background: {p['sidebar_hover']};
}}
#rule {{
    background: {p['sidebar_rule']};
    max-height: 1px;
    min-height: 1px;
}}
#divider {{
    background: {p['border']};
    max-height: 1px;
    min-height: 1px;
}}
#bar, #pasteBar {{
    background: {p['surface_alt']};
    border-bottom: 1px solid {p['border']};
}}
QPushButton, QComboBox, QSpinBox, QLineEdit {{
    border: 1px solid {p['border_strong']};
    border-radius: 8px;
    background: {p['input_bg']};
    color: {p['text']};
    padding: 7px 12px;
}}
QComboBox {{
    padding-right: 28px;
}}
QComboBox::drop-down {{
    subcontrol-origin: padding;
    subcontrol-position: top right;
    width: 26px;
    border: 0;
    border-top-right-radius: 8px;
    border-bottom-right-radius: 8px;
    background: transparent;
}}
QLineEdit:focus, QPlainTextEdit:focus, QComboBox:focus, QSpinBox:focus {{
    border: 1px solid {p['accent']};
}}
QPushButton:hover, QComboBox:hover {{
    background: {p['surface_hover']};
}}
QPushButton:pressed {{
    background: {p['surface_press']};
}}
QPushButton:disabled {{
    color: {p['text_disabled']};
}}
QComboBox QAbstractItemView {{
    color: {p['combo_text']};
    background: {p['combo_bg']};
    border: 1px solid {p['border_strong']};
    selection-background-color: {p['combo_sel_bg']};
    selection-color: {p['combo_sel_text']};
    outline: none;
}}
QPushButton#primary, QPushButton#transportPlay {{
    color: {p['accent_text']};
    background: {p['accent']};
    border: 0;
    font-weight: 600;
}}
QPushButton#primary:hover, QPushButton#transportPlay:hover {{
    background: {p['accent_hover']};
}}
QPushButton#transportPlay {{
    border-radius: 21px;
    padding: 0;
    min-width: 42px;
    max-width: 42px;
    min-height: 42px;
    max-height: 42px;
}}
QPushButton#flat {{
    background: transparent;
    border: 0;
    padding: 6px 8px;
    border-radius: 8px;
}}
QPushButton#flat:hover {{
    background: {p['surface_hover']};
}}
QPushButton#navBtn {{
    background: transparent;
    border: 0;
    border-radius: 9px;
    padding: 7px 13px;
    font-weight: 500;
    color: {p['text_muted']};
}}
QPushButton#navBtn:hover {{
    background: {p['surface_alt']};
    color: {p['text']};
}}
QPushButton#navBtn[active="true"] {{
    background: {p['accent_soft']};
    color: {p['text']};
    font-weight: 600;
}}
QPushButton#pill {{
    background: {p['surface']};
    border: 1px solid {p['border']};
    border-radius: 15px;
    padding: 5px 13px;
    font-size: 13px;
    color: {p['text_muted']};
}}
QPushButton#pill:hover {{
    background: {p['surface_hover']};
    color: {p['text']};
}}
QPushButton#pill[active="true"] {{
    background: {p['accent']};
    border-color: {p['accent']};
    color: {p['accent_text']};
    font-weight: 600;
}}
QPushButton#selection {{
    color: {p['warm_text']};
    background: {p['warm']};
    border: 0;
    border-radius: 9px;
    padding: 10px 16px;
    font-weight: 600;
}}
QPushButton#selection:hover {{
    background: {p['warm_hover']};
}}
#heroCard {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 {p['hero_start']}, stop:1 {p['hero_end']});
    border-radius: 16px;
}}
#heroGreeting {{
    color: {p['hero_text']};
    font-family: FreeSerif, Georgia, serif;
    font-size: 30px;
    font-weight: bold;
}}
#heroSub {{
    color: {p['hero_sub']};
    font-size: 14.5px;
}}
#heroMeta {{
    color: {p['hero_text']};
    background: rgba(255, 255, 255, 0.13);
    border-radius: 12px;
    padding: 4px 11px;
    font-size: 12.5px;
}}
#card, #settingsCard, #welcomeCard {{
    background: {p['surface']};
    border: 1px solid {p['border']};
    border-radius: 14px;
}}
#actionCard {{
    background: {p['surface']};
    border: 1px solid {p['border']};
    border-radius: 14px;
}}
#actionCard:hover {{
    border-color: {p['accent']};
    background: {p['surface_alt']};
}}
#cardTitle, #sectionTitle {{
    font-size: 16px;
    font-weight: 600;
    color: {p['text']};
}}
#welcomeTitle {{
    font-family: FreeSerif, Georgia, serif;
    font-size: 30px;
    font-weight: bold;
    color: {p['text']};
}}
#libraryRow {{
    background: {p['surface']};
    border: 1px solid {p['border']};
    border-radius: 11px;
}}
#libraryRow:hover {{
    border-color: {p['accent']};
    background: {p['surface_alt']};
}}
#badge {{
    background: {p['accent_soft']};
    color: {p['text']};
    border-radius: 6px;
    padding: 2px 8px;
    font-size: 11px;
    font-weight: 700;
}}
QPlainTextEdit#pasteEditor, QTextBrowser#pastePreview {{
    background: {p['surface']};
    color: {p['text']};
    border: 1px solid {p['border']};
    border-radius: 12px;
    padding: 14px;
    font-size: 15px;
    line-height: 1.6;
    selection-background-color: {p['accent']};
    selection-color: {p['accent_text']};
}}
QCheckBox {{
    spacing: 7px;
    color: {p['text']};
}}
QSlider::groove:horizontal {{
    height: 4px;
    background: {p['border_strong']};
    border-radius: 2px;
}}
QSlider::sub-page:horizontal {{
    background: {p['accent']};
    border-radius: 2px;
}}
QSlider::handle:horizontal {{
    width: 13px;
    height: 13px;
    margin: -5px 0;
    background: {p['accent']};
    border-radius: 6px;
}}
QScrollBar:vertical {{
    width: 10px;
    background: {p['scroll_bg']};
    border: 0;
}}
QScrollBar::handle:vertical {{
    min-height: 28px;
    border-radius: 5px;
    background: {p['scroll_handle']};
}}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
    height: 0;
}}
QMenu {{
    background: {p['surface']};
    color: {p['text']};
    border: 1px solid {p['border_strong']};
    border-radius: 8px;
    padding: 5px;
}}
QMenu::item {{
    padding: 7px 14px;
    border-radius: 5px;
}}
QMenu::item:selected {{
    background: {p['accent_soft']};
    color: {p['text']};
}}
QMessageBox, WhatsNew {{
    background: {p['surface']};
    color: {p['text']};
}}
WhatsNew QPlainTextEdit {{
    background: {p['surface_alt']};
    color: {p['text']};
    border: 1px solid {p['border']};
    border-radius: 8px;
    padding: 10px;
    selection-background-color: {p['accent']};
    selection-color: {p['accent_text']};
}}
"""


CSS = stylesheet('light')

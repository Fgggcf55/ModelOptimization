"""Widgets and palette shared by the desktop conversion workspace."""
from pathlib import Path

from PySide6.QtCore import Qt, Signal, QSize, QPointF
from PySide6.QtGui import QColor, QIcon, QPainter, QPalette, QPen, QPixmap, QPolygonF
from PySide6.QtWidgets import (QWidget, QFrame, QLabel, QPushButton, QButtonGroup,
    QHBoxLayout, QVBoxLayout, QSizePolicy)

from . import PRODUCT_NAME  # noqa: E402  (display name only)
LOGO_PATH = Path(__file__).resolve().with_name('assets') / 'logo.png'

# Dark surface ramp. Keep the accent pair (green = primary, orange = quantity)
# from the light theme so the product still reads the same.
BG = '#0e1418'
SURFACE = '#151d23'
SURFACE_INPUT = '#101820'
BORDER = '#26333c'
BORDER_STRONG = '#33434f'
TEXT = '#dde7ec'
TEXT_DIM = '#93a5b0'
TEXT_FAINT = '#6f8089'
ACCENT = '#2f9f74'
ACCENT_STRONG = '#38b283'
WARM = '#e0703f'

STYLE = """
QWidget { color:%(TEXT)s; font-family:"Microsoft YaHei UI","Noto Sans CJK SC","Segoe UI",sans-serif; font-size:13px; }
QMainWindow,QWidget#shell { background:%(BG)s; }
QFrame#card,QFrame#metrics { background:%(SURFACE)s; border:1px solid %(BORDER)s; border-radius:10px; }
QWidget#scrollBody,QScrollArea { background:transparent; border:0; }
QLabel#brand {font-size:25px; font-weight:750; letter-spacing:-1px; color:#eef5f7;}
QLabel#section {font-size:16px; font-weight:700; color:#e8f1f4;}
QLabel#field {font-size:13px; font-weight:650; color:#c9d7de;}
QLabel#muted,QLabel#sub {color:%(DIM)s; font-size:12px;}
QLabel#metricName {color:%(DIM)s; font-size:12px;}
QLabel#number {font-family:"Segoe UI","Noto Sans",sans-serif;font-size:23px;font-weight:700;color:#eaf6f1;}
QLabel#prior {font-size:12px;color:%(DIM)s;}
QFrame#rule {background:%(BORDER)s;max-height:1px;}
QPushButton {background:#1a242b; border:1px solid %(BORDER_STRONG)s;border-radius:5px;padding:6px 12px;font-weight:550;color:#dbe6ec;}
QPushButton:hover {background:#22303a;border-color:#4a5f6d;}
QPushButton:pressed {background:#162027;}
QPushButton:focus,QLineEdit:focus,QComboBox:focus,QDoubleSpinBox:focus,QSlider:focus {border:2px solid %(ACCENT)s;}
QPushButton:checked {background:#1f4a3a;border-color:%(ACCENT)s;color:#e8fff4;}
QPushButton:disabled {color:#5d6d76;background:#141c22;border-color:#232f38;}
QPushButton#primary {background:%(ACCENT)s;color:#06110c;border:1px solid %(ACCENT_STRONG)s;padding:10px 16px;font-size:15px;font-weight:700;}
QPushButton#primary:hover {background:%(ACCENT_STRONG)s;}
QPushButton#primary:disabled {background:#18242b;color:#5d6d76;border:1px solid #232f38;}
QPushButton#textButton {color:#8fc0aa;border:0;background:transparent;padding:5px 8px;}
QPushButton#textButton:hover,QPushButton#textButton:checked {background:#1c2a24;color:#b6e6cf;}
QPushButton#segment {padding:5px 12px;border:0;background:transparent;color:%(DIM)s;}
QPushButton#segment:checked {background:#20594a;color:#f0fff8;}
QPushButton#segment:disabled {color:#5d6d76;}
QPushButton#segment:checked:disabled {background:#2a3b36;color:#a9bdb4;}
QFrame#segments {background:#111a20;border:1px solid %(BORDER)s;border-radius:7px;}
QPushButton#inputButton {border:1px dashed #3a4c58;background:#131c22;color:#cfe6da;padding:12px;font-size:14px;}
QPushButton#inputButton:hover {background:#18242b;border-color:%(ACCENT)s;}
QLineEdit,QComboBox,QDoubleSpinBox {background:%(INPUT)s;border:1px solid %(BORDER_STRONG)s;border-radius:5px;padding:5px 8px; min-height:20px;color:%(TEXT)s;selection-background-color:%(ACCENT)s;selection-color:#06110c;}
QDoubleSpinBox#ratio {font-family:"Segoe UI","Noto Sans",sans-serif;font-size:18px;font-weight:700;color:%(WARM)s;}
QComboBox QAbstractItemView {background:%(SURFACE)s;color:%(TEXT)s;border:1px solid %(BORDER_STRONG)s;selection-background-color:%(ACCENT)s;selection-color:#06110c;outline:0;}
QComboBox::drop-down {border:0;width:16px;}
QSlider::groove:horizontal {background:%(BORDER)s;height:5px;border-radius:2px;}
QSlider::sub-page:horizontal {background:%(WARM)s;border-radius:2px;}
QSlider::handle:horizontal {background:%(WARM)s;border:2px solid #0e1418;width:16px;margin:-7px 0;border-radius:9px;}
QScrollBar:vertical {background:transparent;width:9px;margin:0;}
QScrollBar::handle:vertical {background:#3a4a55;border-radius:4px;min-height:24px;}
QScrollBar::handle:vertical:hover {background:#4b5f6c;}
QScrollBar::add-line:vertical,QScrollBar::sub-line:vertical {height:0;}
QScrollBar:horizontal {background:transparent;height:9px;}
QScrollBar::handle:horizontal {background:#3a4a55;border-radius:4px;min-width:24px;}
QScrollBar::add-line:horizontal,QScrollBar::sub-line:horizontal {width:0;}
QListWidget,QTreeWidget,QPlainTextEdit {border:1px solid %(BORDER)s;border-radius:5px;background:%(INPUT)s;color:%(TEXT)s;selection-background-color:#1f4a3a;selection-color:#e8fff4;}
QListWidget::item,QTreeWidget::item {padding:3px;}
QTreeWidget::item:hover,QListWidget::item:hover {background:#18242b;}
QTreeView::indicator,QTreeWidget::indicator,QCheckBox::indicator {width:13px;height:13px;border:1px solid #41535f;border-radius:3px;background:#0f181e;}
QTreeView::indicator:hover,QTreeWidget::indicator:hover,QCheckBox::indicator:hover {border-color:%(ACCENT)s;}
QTreeView::indicator:checked,QTreeWidget::indicator:checked,QCheckBox::indicator:checked {background:%(ACCENT)s;border-color:%(ACCENT_STRONG)s;}
QTreeView::indicator:disabled,QTreeWidget::indicator:disabled,QCheckBox::indicator:disabled {border-color:#2a3740;background:#121a20;}
QHeaderView::section {background:#111a20;color:%(DIM)s;border:0;border-bottom:1px solid %(BORDER)s;text-align:left;padding:4px 5px;font-size:12px;font-weight:650;}
QCheckBox {color:%(TEXT)s;}
QLabel#viewportNote {color:#b9cfc6;background:#16211d;padding:5px 9px;font-size:11px;}
QLabel#viewportStats {color:#eaf6f1;background:rgba(10,17,15,0.82);border:1px solid #2f423b;border-radius:7px;padding:7px 11px;font-size:12px;}
QProgressBar {background:#1a242b;border-radius:2px;border:0;min-height:4px;max-height:4px;}
QProgressBar::chunk {background:%(WARM)s;border-radius:2px;}
QToolTip {padding:4px;background:#1b252c;color:#e3edf1;border:1px solid %(BORDER_STRONG)s;}
""" % dict(TEXT=TEXT, DIM=TEXT_DIM, BG=BG, SURFACE=SURFACE, INPUT=SURFACE_INPUT,
           BORDER=BORDER, BORDER_STRONG=BORDER_STRONG, ACCENT=ACCENT,
           ACCENT_STRONG=ACCENT_STRONG, WARM=WARM)


def dark_palette():
    """Native-drawn bits (arrows, check marks, menus) follow the palette."""
    palette = QPalette()
    palette.setColor(QPalette.Window, QColor(BG))
    palette.setColor(QPalette.WindowText, QColor(TEXT))
    palette.setColor(QPalette.Base, QColor(SURFACE_INPUT))
    palette.setColor(QPalette.AlternateBase, QColor(SURFACE))
    palette.setColor(QPalette.Text, QColor(TEXT))
    palette.setColor(QPalette.Button, QColor('#1a242b'))
    palette.setColor(QPalette.ButtonText, QColor(TEXT))
    palette.setColor(QPalette.BrightText, QColor('#ffffff'))
    palette.setColor(QPalette.Highlight, QColor(ACCENT))
    palette.setColor(QPalette.HighlightedText, QColor('#06110c'))
    palette.setColor(QPalette.ToolTipBase, QColor('#1b252c'))
    palette.setColor(QPalette.ToolTipText, QColor(TEXT))
    palette.setColor(QPalette.PlaceholderText, QColor(TEXT_FAINT))
    palette.setColor(QPalette.Link, QColor(ACCENT_STRONG))
    for role in (QPalette.WindowText, QPalette.Text, QPalette.ButtonText):
        palette.setColor(QPalette.Disabled, role, QColor(TEXT_FAINT))
    palette.setColor(QPalette.Disabled, QPalette.Base, QColor('#121a20'))
    palette.setColor(QPalette.Disabled, QPalette.Button, QColor('#141c22'))
    palette.setColor(QPalette.Disabled, QPalette.Highlight, QColor('#2c3d37'))
    return palette


def apply_theme(app=None):
    """Apply the dark palette and stylesheet. Idempotent, safe to call again."""
    from PySide6.QtWidgets import QApplication
    target = app or QApplication.instance()
    if target is None:
        return
    target.setStyle('Fusion')
    target.setPalette(dark_palette())
    target.setStyleSheet(STYLE)


def label(text, role=None, wrap=False):
    item = QLabel(text)
    if role:
        item.setObjectName(role)
    item.setWordWrap(wrap)
    return item


def button(text, slot, role=None):
    item = QPushButton(text)
    if role:
        item.setObjectName(role)
    item.clicked.connect(slot)
    return item


def rule():
    item = QFrame()
    item.setObjectName('rule')
    item.setFixedHeight(1)
    return item


class Segments(QFrame):
    currentTextChanged = Signal(str)

    def __init__(self, values):
        super().__init__()
        self.setObjectName('segments')
        row = QHBoxLayout(self)
        row.setContentsMargins(3, 3, 3, 3)
        row.setSpacing(2)
        self.group = QButtonGroup(self)
        self.choices = {}
        for value in values:
            item = QPushButton(value)
            item.setObjectName('segment')
            item.setCheckable(True)
            item.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
            self.group.addButton(item)
            row.addWidget(item)
            self.choices[value] = item
            item.toggled.connect(lambda active, key=value: self.currentTextChanged.emit(key) if active else None)
        self.setCurrentText(values[0])

    def currentText(self):
        return next(key for key, button in self.choices.items() if button is self.group.checkedButton())

    def setCurrentText(self, value):
        self.choices[value].setChecked(True)


def product_icon():
    """The product logo, or an empty icon when the asset is missing."""
    return QIcon(str(LOGO_PATH)) if LOGO_PATH.is_file() else QIcon()


class BrandMark(QWidget):
    def __init__(self):
        super().__init__()
        self.setFixedSize(36, 36)
        self.pixmap = QPixmap(str(LOGO_PATH)) if LOGO_PATH.is_file() else QPixmap()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        if not self.pixmap.isNull():
            p.drawPixmap(0, 0, self.pixmap.scaled(36, 36, Qt.KeepAspectRatio,
                                                  Qt.SmoothTransformation))
            p.end()
            return
        # Fallback mark when the logo asset is unavailable.
        p.setPen(Qt.NoPen)
        p.setBrush(QColor('#1e6f52'))
        p.drawRoundedRect(0, 0, 36, 36, 7, 7)
        for color, points in [
            ('#faf5df', [(7,12),(21,6),(29,10),(15,16)]),
            ('#ccd9b9', [(7,14),(14,18),(14,29),(7,25)]),
            ('#e78b61', [(16,18),(29,12),(29,18),(16,24)])]:
            p.setBrush(QColor(color))
            p.drawPolygon(QPolygonF([QPointF(x,y) for x,y in points]))
        p.end()


class EmptyView(QWidget):
    def __init__(self, choose):
        super().__init__()
        layout = QVBoxLayout(self)
        layout.setAlignment(Qt.AlignCenter)
        layout.setSpacing(9)
        text = self.title = QLabel('拖入 STEP 模型')
        text.setAlignment(Qt.AlignCenter)
        text.setStyleSheet('font-size:23px;font-weight:650;color:#dfeaf0;')
        layout.addWidget(text)
        note = self.note = QLabel('或从本地选择 .stp / .step 文件')
        note.setAlignment(Qt.AlignCenter)
        note.setStyleSheet('color:#9db0ba;')
        layout.addWidget(note)
        self.choose = button('选择文件…', choose)
        self.choose.setStyleSheet('QPushButton{color:#d8f2e5;background:#17322a;border:1px solid #2f6a53;padding:6px 14px;} QPushButton:hover{background:#1e4636;border-color:#3f8a6a;}')
        layout.addSpacing(8)
        layout.addWidget(self.choose, 0, Qt.AlignHCenter)

    def paintEvent(self, event):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor('#0d151a'))
        p.setPen(QPen(QColor('#1d2a31'), 1))
        for x in range(18,self.width(),26):
            for y in range(18,self.height(),26):
                p.drawPoint(x,y)
        p.end()

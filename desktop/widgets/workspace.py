"""Navigation and case controls shared across all eight desktop pages."""
from PySide6.QtCore import Qt, QSize, QRectF, QPointF
from PySide6.QtGui import QColor, QIcon, QPainter, QPen, QPixmap, QShortcut, QKeySequence
from PySide6.QtWidgets import (
    QFrame, QHBoxLayout, QLabel, QMenu, QPushButton, QSizePolicy, QVBoxLayout, QWidget,
)

from desktop.version import project_version


def symbol(index):
    """Small line icons, drawn at double density without external font dependencies."""
    pix = QPixmap(44, 44)
    pix.fill(Qt.transparent)
    pix.setDevicePixelRatio(2)
    p = QPainter(pix)
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(QPen(QColor("#b6e5e5"), 1.6, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))

    def line(x, y, a, b):
        p.drawLine(QPointF(x, y), QPointF(a, b))

    def box(x, y, w, h):
        p.drawRoundedRect(QRectF(x, y, w, h), 1.5, 1.5)

    if index == 0:
        p.drawEllipse(QPointF(9, 9), 6, 6)
        line(14, 14, 19, 19)
        line(6, 9, 12, 9)
    elif index == 1:
        for x in (3, 12):
            for y in (3, 12):
                box(x, y, 6, 6)
    elif index == 2:
        for y, direction in ((7, 1), (15, -1)):
            line(3, y, 19, y)
            for dy in (-3, 3):
                line(11+8*direction, y, 11+5*direction, y+dy)
    elif index == 3:
        box(3, 4, 8, 14)
        box(11, 4, 8, 14)
    elif index == 4:
        box(3, 3, 16, 13)
        line(6, 16, 6, 19)
        line(6, 19, 10, 16)
        for x in (7, 11, 15):
            p.drawPoint(x, 10)
    elif index == 5:
        for y, x in ((5, 8), (11, 14), (17, 7)):
            line(3, y, x-2, y)
            p.drawEllipse(QPointF(x, y), 2, 2)
            line(x+2, y, 19, y)
    elif index == 6:
        for x, y in ((5, 15), (11, 5), (17, 15)):
            p.drawEllipse(QPointF(x, y), 3, 3)
        line(7, 12, 9, 8)
        line(13, 8, 15, 12)
        line(8, 15, 14, 15)
    else:
        box(3, 3, 6, 6)
        box(13, 13, 6, 6)
        line(6, 9, 6, 16)
        line(6, 16, 13, 16)
    p.end()
    return QIcon(pix)


class Workspace(QWidget):
    def __init__(self, window):
        super().__init__(window)
        self.setObjectName("workspace")
        self.window = window
        self.flow = window.research_workflow
        self.files = self.flow.case.files
        self.flow.project.config = lambda: window._config
        window.settings.config_applied.connect(self.flow.project.invalidate_answer)
        self.shortcuts = []
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        rail = QFrame()
        rail.setObjectName("rail")
        rail.setFixedWidth(174)
        column = QVBoxLayout(rail)
        column.setContentsMargins(10, 18, 10, 16)
        column.setSpacing(8)
        for text, name in (("BioResearch", "brand"), ("科研工作台", "subtitle")):
            label = QLabel(text)
            label.setObjectName(name)
            column.addWidget(label)
        column.addSpacing(12)
        nav = window.nav
        nav.setObjectName("navigation")
        nav.setIconSize(QSize(21, 21))
        nav.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        nav.setVerticalScrollMode(nav.ScrollMode.ScrollPerPixel)
        for i in range(nav.count()):
            item = nav.item(i)
            item.setIcon(symbol(i))
            item.setToolTip(f"{item.text()}   Ctrl+{i+1}")
            self.bind(f"Ctrl+{i+1}", lambda row=i: nav.setCurrentRow(row))
        column.addWidget(nav, 1)
        # Keep Ctrl+L and Ctrl+J shortcuts active without cluttering the rail with duplicate buttons.
        self.bind("Ctrl+L", lambda: self.show_tab(self.flow.project))
        self.bind("Ctrl+J", lambda: self.show_tab(self.flow.project.questions))
        self.overview = QPushButton("案例与报告  Ctrl+K")
        self.overview.setObjectName("overview")
        self.overview.clicked.connect(self.show_case)
        column.addWidget(self.overview)
        version = QLabel("本地版  " + project_version())
        version.setObjectName("version")
        column.addWidget(version)
        layout.addWidget(rail)

        main = QVBoxLayout()
        main.setSpacing(0)
        layout.addLayout(main, 1)
        head = QFrame()
        head.setObjectName("header")
        bar = QHBoxLayout(head)
        bar.setContentsMargins(18, 9, 14, 9)
        bar.setSpacing(9)
        self.title = QLabel()
        self.title.setObjectName("pageTitle")
        bar.addWidget(self.title)
        self.state = QLabel()
        self.state.setTextFormat(Qt.PlainText)
        self.state.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.state.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        bar.addWidget(self.state, 1)
        self.open_button = QPushButton("打开案例")
        self.save_button = QPushButton("保存案例")
        self.save_button.setObjectName("primary")
        self.more = QPushButton("更多")
        self.menu = QMenu(self.more)
        self._recent_menu = None
        self.menu.aboutToShow.connect(self.populate_menu)
        self.more.setMenu(self.menu)
        for button in (self.open_button, self.save_button, self.more):
            bar.addWidget(button)
        self.open_button.clicked.connect(self.open_case)
        self.save_button.clicked.connect(self.save_case)
        self.open_button.setToolTip("打开本地案例  Ctrl+O")
        self.save_button.setToolTip("只保存当前科研案例，不保存各页输入  Ctrl+S")
        self.bind("Ctrl+K", self.show_case)
        self.bind("Ctrl+O", self.open_case)
        self.bind("Ctrl+S", self.save_case)
        self.bind("Ctrl+Shift+S", self.save_as)
        self.bind("Ctrl+N", self.new_case)
        main.addWidget(head)
        main.addWidget(window.content_scroll, 1)
        window.content_scroll.setFrameShape(QFrame.NoFrame)
        window.stack.setObjectName("pages")
        window.single.analyze_button.setObjectName("primary")
        window.stack.widget(1).analyze_button.setObjectName("primary")
        nav.currentTextChanged.connect(self.title.setText)
        self.title.setText(nav.currentItem().text())
        self.files.state_changed.connect(self.update_state)
        self.files.notification.connect(self.notify)
        self.files.show_required_field.connect(self.focus_required)
        status = window.statusBar()
        status.setSizeGripEnabled(False)
        status.messageChanged.connect(lambda text: status.setVisible(bool(text)))
        status.hide()
        self.update_state(self.files.dirty())
        self.setStyleSheet(STYLE)

    def bind(self, key, callback):
        shortcut = QShortcut(QKeySequence(key), self)
        shortcut.activated.connect(callback)
        self.shortcuts.append(shortcut)

    def show_case(self):
        self.show_tab(self.flow.case)

    def show_tab(self, tab):
        if self.flow.tabs.indexOf(tab) >= 0:
            self.flow.tabs.setCurrentWidget(tab)
        elif hasattr(self.flow, "external_tabs") and self.flow.external_tabs.indexOf(tab) >= 0:
            self.flow.tabs.setCurrentWidget(self.flow.external_container)
            self.flow.external_tabs.setCurrentWidget(tab)
        self.window.nav.setCurrentRow(7)
        scroll = self.window.content_scroll
        scroll.verticalScrollBar().setValue(0)
        scroll.horizontalScrollBar().setValue(0)

    def new_case(self):
        self.show_case()
        if self.files.new_case():
            self.flow.case.case_id.setFocus()

    def open_case(self):
        if self.files.open_case():
            self.show_case()

    def focus_required(self, field):
        self.show_case()
        self.window.content_scroll.ensureWidgetVisible(field)
        field.setFocus()

    def save_case(self):
        self.files.save()

    def save_as(self):
        self.files.save_as()

    def open_recent(self, path):
        if self.files.open_path(path):
            self.show_case()

    def update_state(self, dirty):
        path = self.files.path
        name = path.name if path else "未命名案例"
        text = ("● 未保存" if dirty else "已保存") + "  ·  " + name
        if not path and not dirty:
            text = "尚未打开案例"
        self._status_text = text
        self.fit_status()
        self.state.setStyleSheet("color: #a34d05;" if dirty else "color: #52667b;")
        self.state.setAccessibleName(text)

    def fit_status(self):
        self.state.setText(self.state.fontMetrics().elidedText(
            self._status_text, Qt.ElideMiddle, max(0, self.state.width()-3)))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.fit_status()

    def notify(self, message):
        self.window.statusBar().showMessage(message, 5500)

    def populate_menu(self):
        menu = self.menu
        menu.clear()
        menu.addAction("新建案例\tCtrl+N", self.new_case)
        menu.addAction("案例另存为…\tCtrl+Shift+S", self.save_as)
        recent = QMenu("最近的案例（本次启动）", menu)
        self._recent_menu = recent
        menu.addMenu(recent)
        recent.setEnabled(bool(self.files.recent))
        for path in self.files.recent:
            label = self.fontMetrics().elidedText(str(path), Qt.ElideMiddle, 460).replace("&", "&&")
            recent.addAction(label, lambda checked=False, p=path: self.open_recent(p))
        recent.addSeparator()
        recent.addAction("清空列表", self.files.recent.clear)
        menu.addSeparator()
        for kind, title in (("docx", "导出 Word 报告…"), ("xlsx", "导出 Excel 证据台账…"),
                            ("html", "导出组会演示 HTML…"), ("md", "导出 Markdown 报告…")):
            menu.addAction(title, lambda checked=False, k=kind: self.export(k))
        menu.addSeparator()
        backup = menu.addAction("覆盖案例前保留副本（本次启动）")
        backup.setCheckable(True)
        backup.setChecked(self.files.keep_previous)
        backup.toggled.connect(self.set_backup)

    def set_backup(self, enabled):
        self.files.keep_previous = enabled
        self.notify("覆盖时会在原文件旁保留旧版副本。" if enabled else "已关闭覆盖前备份。")

    def export(self, kind):
        self.show_case()
        self.files.export(kind)

STYLE = """
#workspace, #pages {background: #f3f6fa; color: #20354b;}
#workspace QWidget {font-family: "Microsoft YaHei UI", "Microsoft YaHei", sans-serif; font-size: 13px;}
#workspace QLabel, #workspace QCheckBox, #workspace QRadioButton {color: #233952;}
#rail {background: #112941;}
#rail #brand {color: #f6fbff; font-size: 21px; font-weight: bold; padding-left: 9px;}
#rail #subtitle, #rail #version {color: #a4c3d5; padding-left: 10px;}
#rail #version {font-size: 12px; padding-top: 4px;}
#rail #navigation {background: transparent; color: #e4edf7; border: none; outline: 0;}
#navigation::item {padding: 10px 6px; margin: 2px 0; border-radius: 6px;}
#navigation::item:hover {background: #203f59;}
#navigation::item:selected {background: #116c72; color: white;}
#header {background: white; border-bottom: 1px solid #dce4ed;}
#header #pageTitle {font-weight: bold; font-size: 18px; color: #152e47;}
#workspace QPushButton {background: #fff; color: #203c55; border: 1px solid #c6d3e0;
    border-radius: 5px; padding: 5px 10px; min-height: 18px;}
#workspace QPushButton:hover {background: #ebf7f7; border-color: #208281;}
#workspace QPushButton:pressed, #workspace QPushButton:checked {background: #d4edeb;}
#workspace QPushButton:focus {border-color: #07837c;}
#workspace QPushButton:disabled {background: #edf1f5; color: #8496a7; border-color: #dbe3ea;}
#workspace QPushButton#primary:enabled {background: #087772; color: white; border: 1px solid #087772; font-weight: bold; padding: 5px 16px;}
#workspace QPushButton#primary:enabled:hover {background: #075f5e;}
#rail QPushButton#overview {background: #203e57; border-color: #33516b; color: #e2f5ff; padding: 8px 4px;}
#rail QPushButton#overview:hover {background: #28546a;}
#workspace QPushButton::menu-indicator {subcontrol-position: right center; right: 3px;}
#workspace QLineEdit, #workspace QPlainTextEdit, #workspace QTextEdit, #workspace QComboBox,
#workspace QSpinBox, #workspace QDoubleSpinBox, #workspace QTableView, #pages QListWidget {
 background: white; color: #1f3549; border: 1px solid #cdd8e4; border-radius: 5px;
 selection-background-color: #c9eeeb; selection-color: #124a50; gridline-color: #e2e9ef;}
#workspace QLineEdit, #workspace QComboBox {padding: 4px 6px;}
#workspace QPlainTextEdit, #workspace QTextEdit {padding: 4px;}
#workspace QLineEdit:focus, #workspace QPlainTextEdit:focus, #workspace QTextEdit:focus {border-color: #0a8583;}
#workspace QLineEdit:disabled, #workspace QComboBox:disabled {background: #eff3f7; color: #698097;}
#workspace QHeaderView::section {background: #e8f0f6; color: #34516b; padding: 5px; border: none; border-right: 1px solid #dae5ed;}
#workspace QGroupBox {background: white; border: 1px solid #dce4ed; border-radius: 7px; margin-top: 9px; padding-top: 11px; color:#153653; font-weight:bold;}
#workspace QGroupBox::title {subcontrol-origin: margin; left: 12px; padding: 0 4px; background: white;}
#workspace QTabWidget::pane {background: #fff; border: 1px solid #dae3ed; border-radius: 5px;}
#workspace QTabBar::tab {background: #e8eef5; color: #445f75; border-bottom: 3px solid transparent; padding: 6px 10px;}
#workspace QTabBar::tab:selected {background: #fff; color: #056864; border-bottom: 3px solid #07817c; font-weight: bold;}
#workspace QTabBar::tab:hover {background: #e2f4f2;}
#workspace QMenu {background: white; color: #1e3850; border: 1px solid #d6e1eb; padding: 5px;}
#workspace QMenu::item {padding: 7px 22px;}
#workspace QMenu::item:selected {background: #e2f4f2;}
#workspace QMenu::item:disabled {color: #8295a7;}
#workspace QMenu::separator {height: 1px; background: #e1e8ef; margin: 4px;}
#workspace #scopeNote {color: #516a80; font-size: 12px;}
#workspace #metrics {background: #edf6f7; border-radius: 5px;}
#metrics QLabel {color: #38616c;}
#metrics QLabel[metric="true"] {color: #09655e; font-weight: bold; font-size: 15px;}
"""

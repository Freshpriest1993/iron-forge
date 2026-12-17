"""Window layout and visual identity for the ROTWORKS desktop application."""
from PySide6.QtCore import QEvent, QPoint, QRect, Qt, QTimer
from PySide6.QtGui import QColor, QCursor, QGuiApplication, QIcon, QPainter, QPixmap, QPolygon
from PySide6.QtWidgets import (
    QAbstractItemView, QComboBox, QFrame, QGridLayout, QHBoxLayout, QHeaderView,
    QLabel, QLineEdit, QMainWindow, QMenu, QPlainTextEdit, QProgressBar, QPushButton,
    QScrollArea, QSizePolicy, QSpinBox, QSplitter, QTabWidget, QTableView, QVBoxLayout, QWidget,
)

from .desktop_model import GroupFilter, GroupModel


def fit_window_to_work_area(window, area, *, center=False):
    """Size the decorated window in the monitor's logical coordinate system."""
    margins = window.windowHandle().frameMargins()
    bounds = area.adjusted(8, 8, -8, -8) if center else area
    frame = QRect(window.frameGeometry())
    if not center and bounds.contains(frame):
        return
    frame.setSize(frame.size().boundedTo(bounds.size()))
    if center:
        frame.moveTo(bounds.x() + (bounds.width() - frame.width()) // 2,
                     bounds.y() + (bounds.height() - frame.height()) // 2)
    else:
        frame.moveLeft(max(bounds.left(), min(frame.left(), bounds.right() - frame.width() + 1)))
        frame.moveTop(max(bounds.top(), min(frame.top(), bounds.bottom() - frame.height() + 1)))
    window.setGeometry(frame.marginsRemoved(margins))


STYLE = """
QMainWindow, QWidget#workspace { background: #101419; }
QWidget { color: #E2E8F0; font-family: 'Segoe UI'; font-size: 13px; }
QLabel { background: transparent; }
QFrame#panel { background: #1D2530; border: 1px solid #344150; border-radius: 6px; }
QLabel#brand { font-size: 21px; font-weight: 800; letter-spacing: 2px; }
QLabel#subtitle, QLabel#label { color: #94A3B8; font-size: 12px; font-weight: 600; }
QLabel#heading { font-size: 29px; font-weight: 700; }
QLabel#section { font-size: 17px; font-weight: 650; }
QLabel#muted { color: #94A3B8; }
QLabel#metric { font-size: 28px; font-weight: 650; }
QPushButton, QLineEdit, QComboBox, QSpinBox {
 background: #151C24; border: 1px solid #46566A; border-radius: 4px; padding: 6px 9px;
}
QPushButton { font-weight: 600; padding: 7px 15px; }
QPushButton:hover, QComboBox:hover { border-color: #E5A34C; }
QPushButton#primary { background: #E5A34C; color: #101419; border: 1px solid #F1B865; }
QPushButton#primary:hover { background: #F2BA70; }
QPushButton:disabled, QPushButton#primary:disabled { background: #242C35; color: #94A3B8; border-color: #344150; }
QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QPlainTextEdit:focus, QTableView:focus { border: 1px solid #E5A34C; }
QComboBox QAbstractItemView, QMenu { background: #1D2530; color: #E2E8F0; selection-background-color: #39495A; }
QMenu::item { padding: 7px 20px; } QMenu::item:selected { background: #39495A; }
QHeaderView::section { background: #26313D; color: #B9C4D2; border: 0; padding: 7px; text-align: left; }
QTableView { background: #1D2530; alternate-background-color: #202A35; border: 0;
 selection-background-color: #3C4956; selection-color: #FFFFFF; }
QTableView::item { padding: 3px 7px; }
QPlainTextEdit { background: #111820; border: 1px solid #344150; border-radius: 3px;
 font-family: Consolas, monospace; font-size: 13px; padding: 7px; }
QSplitter::handle { background: #101419; }
QTabWidget::pane { border: 0; }
QTabBar::tab { background: #1D2530; color: #94A3B8; padding: 6px 14px; }
QTabBar::tab:selected { color: #E2E8F0; border-bottom: 2px solid #E5A34C; }
QScrollArea#body, QScrollArea#body > QWidget > QWidget { background: #101419; }
QToolTip { background: #26313D; color: #E2E8F0; border: 1px solid #46566A; }
QProgressBar { background: #344150; border: none; border-radius: 2px; }
QProgressBar::chunk { background: #E5A34C; border-radius: 2px; }
QScrollArea { background: #1D2530; border: none; }
"""


def mark(size=256):
    """Small forge anvil for the title bar and masthead."""
    pix = QPixmap(size, size)
    pix.fill(Qt.transparent)
    painter = QPainter(pix)
    painter.setRenderHint(QPainter.Antialiasing)
    painter.scale(size / 64, size / 64)
    painter.setPen(Qt.NoPen)
    painter.setBrush(QColor("#E5A34C"))
    painter.drawRoundedRect(1, 1, 62, 62, 10, 10)
    painter.setBrush(QColor("#101419"))
    points = [(8, 21), (38, 21), (38, 17), (55, 17), (55, 27), (46, 30),
              (39, 34), (37, 39), (40, 45), (47, 45), (47, 50),
              (19, 50), (19, 45), (25, 45), (29, 36), (26, 32), (17, 30)]
    painter.drawPolygon(QPolygon([QPoint(*point) for point in points]))
    # Three steel sparks above the horn stay legible at taskbar sizes.
    for x, y, dx, dy in ((19, 17, -6, -6), (25, 15, 0, -9), (31, 16, 5, -7)):
        painter.drawPolygon(QPolygon([QPoint(x-2, y), QPoint(x+dx-1, y+dy),
                                       QPoint(x+dx+1, y+dy), QPoint(x+2, y)]))
    painter.end()
    return pix


def label(text, style):
    item = QLabel(text)
    item.setTextFormat(Qt.PlainText)
    item.setObjectName(style)
    return item


def panel():
    frame = QFrame()
    frame.setObjectName("panel")
    layout = QVBoxLayout(frame)
    layout.setContentsMargins(15, 12, 15, 12)
    layout.setSpacing(8)
    return frame, layout


class DesktopView(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("ROTWORKS • HOI IV Development Kit")
        self.resize(1220, 805)
        self.compact = None
        self.setStyleSheet(STYLE)
        canvas = QWidget()
        canvas.setObjectName("workspace")
        self.setCentralWidget(canvas)
        layout = QVBoxLayout(canvas)
        layout.setContentsMargins(22, 15, 22, 12)
        layout.setSpacing(10)

        mast = self.mast = QHBoxLayout()
        emblem = mark()
        self.setWindowIcon(QIcon(emblem))
        icon = QLabel()
        icon.setPixmap(emblem.scaled(42, 42, Qt.KeepAspectRatio, Qt.SmoothTransformation))
        mast.addWidget(icon)
        brand = QVBoxLayout()
        brand.setSpacing(0)
        brand.addWidget(label("ROTWORKS", "brand"))
        brand.addWidget(label("HOI IV DEVELOPMENT KIT", "subtitle"))
        mast.addLayout(brand)
        mast.addStretch()
        self.version = label("IRON FORGE    /    0.1.16 Beta", "muted")
        self.version.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.version.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        mast.addWidget(self.version, 1)
        layout.addLayout(mast)

        toolbar = self.toolbar = QHBoxLayout()
        self.heading = label("Log diagnostics", "heading")
        toolbar.addWidget(self.heading)
        toolbar.addStretch()
        self.export_button = QPushButton("Export report")
        self.export_button.setEnabled(False)
        menu = QMenu(self.export_button)
        self.json_action = menu.addAction("JSON report…")
        self.text_action = menu.addAction("Plain-text report…")
        self.export_button.setMenu(menu)
        self.open_button = QPushButton("Open log…")
        self.open_button.setObjectName("primary")
        self.open_button.setShortcut("Ctrl+O")
        toolbar.addWidget(self.export_button)
        toolbar.addWidget(self.open_button)
        layout.addLayout(toolbar)

        # A short work area can scroll the dashboard without losing the file actions.
        self.body = QScrollArea()
        self.body.setObjectName("body")
        self.body.setWidgetResizable(True)
        content = QWidget()
        body_layout = QVBoxLayout(content)
        body_layout.setContentsMargins(0, 0, 0, 0)
        body_layout.setSpacing(10)
        self.body.setWidget(content)
        layout.addWidget(self.body, 1)
        self.source = label("Select a local HOI IV error log to begin.", "muted")
        self.source.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.source.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        source_row = QHBoxLayout()
        source_row.addWidget(self.source, 1)
        source_row.addWidget(label("Input encoding", "muted"))
        self.encoding = QComboBox()
        self.encoding.setAccessibleName("Input encoding for the next log")
        self.encoding.addItem("Automatic", None)
        for codec in ("utf-8", "utf-16-le", "utf-16-be", "utf-32-le", "utf-32-be", "cp1252"):
            self.encoding.addItem(codec, codec)
        source_row.addWidget(self.encoding)
        body_layout.addLayout(source_row)

        cards = self.cards = QGridLayout()
        cards.setSpacing(8)
        self.card_widgets = []
        self.card_columns = 5
        self.metrics = {}
        for title, key, color in [
            ("Total records", "records", "#E2E8F0"), ("Recognized", "recognized", "#4ADE80"),
            ("Explicit errors", "explicit_errors", "#F87171"), ("Unparsed", "unparsed", "#E5A34C"),
            ("Exact groups", "groups", "#E2E8F0"),
        ]:
            frame, card = panel()
            card.setSpacing(0)
            card.addWidget(label(title, "label"))
            value = label("—", "metric")
            value.setStyleSheet(f"color: {color}")
            card.addWidget(value)
            self.metrics[key] = value
            column = len(self.card_widgets)
            cards.addWidget(frame, 0, column)
            cards.setColumnStretch(column, 1)
            self.card_widgets.append(frame)
        body_layout.addLayout(cards)

        self.panes = QSplitter(Qt.Horizontal)
        self.left = QSplitter(Qt.Vertical)
        self.results = self.build_results()
        self.categories = self.build_categories()
        self.inspector = self.build_inspector()
        self.left.addWidget(self.results)
        self.left.addWidget(self.categories)
        self.panes.addWidget(self.left)
        self.panes.addWidget(self.inspector)
        self.left.setStretchFactor(0, 3)
        self.left.setStretchFactor(1, 1)
        for split in (self.left, self.panes):
            split.setHandleWidth(9)
            split.setChildrenCollapsible(False)
        self.wide_sizes = ([736, 420], [330, 145])
        self.panes.setSizes(self.wide_sizes[0])
        self.left.setSizes(self.wide_sizes[1])
        body_layout.addWidget(self.panes, 1)
        self.tabs = QTabWidget()
        self.tabs.setAccessibleName("Diagnostic workspace")
        self.tabs.hide()
        body_layout.addWidget(self.tabs, 1)
        self.table.doubleClicked.connect(self.open_inspector)

        footer = QHBoxLayout()
        self.status = label("Ready", "muted")
        self.status.setWordWrap(True)
        footer.addWidget(self.status, 1)
        self.progress = QProgressBar()
        self.progress.setRange(0, 0)
        self.progress.setFixedSize(110, 5)
        self.progress.hide()
        footer.addWidget(self.progress)
        layout.addLayout(footer)

    def open_inspector(self):
        if self.compact:
            self.tabs.setCurrentWidget(self.inspector)
            self.body.ensureWidgetVisible(self.tabs.tabBar())

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if not hasattr(self, "tabs"):
            return
        size = event.size()
        layout = self.centralWidget().layout()
        margins = layout.contentsMargins()
        available = size.width() - margins.left() - margins.right() - self.body.verticalScrollBar().sizeHint().width()
        row_width = sum(card.minimumSizeHint().width() for card in self.card_widgets) + 4 * self.cards.spacing()
        columns = 5 if available >= row_width else 3
        if columns != self.card_columns:
            for index, card in enumerate(self.card_widgets):
                self.cards.removeWidget(card)
                self.cards.addWidget(card, index // columns, index % columns)
                self.cards.setColumnStretch(index, int(index < columns))
            self.card_columns = columns
        compact = size.width() < 960 or size.height() < 590
        self.version.setVisible(not compact)
        if compact == self.compact:
            return
        if compact:
            if self.compact is False:
                self.wide_sizes = (self.panes.sizes(), self.left.sizes())
            self.panes.hide()
            for page, title in ((self.results, "Diagnostics"), (self.inspector, "Inspector"),
                                (self.categories, "Categories")):
                self.tabs.addTab(page, title)
            self.tabs.show()
            actions = self.mast
        else:
            self.tabs.hide()
            if self.compact:
                self.left.addWidget(self.results)
                self.left.addWidget(self.categories)
                self.panes.addWidget(self.inspector)
                for page in (self.results, self.categories, self.inspector):
                    page.show()
                self.panes.setSizes(self.wide_sizes[0])
                self.left.setSizes(self.wide_sizes[1])
            self.panes.show()
            actions = self.toolbar
        self.heading.setVisible(not compact)
        actions.addWidget(self.export_button)
        actions.addWidget(self.open_button)
        self.compact = compact

    def show_on_active_screen(self):
        screen = QGuiApplication.screenAt(QCursor.pos()) or QGuiApplication.primaryScreen()
        self.setScreen(screen)
        self.winId()  # Create the native window so its title bar and borders can be measured.
        self.fit_to_work_area(screen.availableGeometry(), center=True)
        self.show()
        # Native placement and per-monitor frame metrics settle on the first event turn.
        QTimer.singleShot(0, self, self.center_after_show)
        app = QGuiApplication.instance()
        for display in app.screens():
            self.watch_screen(display)
        app.screenAdded.connect(self.watch_screen)
        app.screenRemoved.connect(self.schedule_fit)

    def center_after_show(self):
        if self.isVisible() and not (self.isMaximized() or self.isMinimized()):
            self.fit_to_work_area(self.screen().availableGeometry(), center=True)

    def watch_screen(self, screen):
        screen.availableGeometryChanged.connect(self.schedule_fit)

    def schedule_fit(self):
        QTimer.singleShot(0, self, self.fit_after_restore)

    def fit_after_restore(self):
        if self.isVisible() and not (self.isMinimized() or self.isMaximized() or self.isFullScreen()):
            self.fit_to_work_area(self.screen().availableGeometry())

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() == QEvent.WindowStateChange and not (self.isMaximized() or self.isMinimized()):
            self.schedule_fit()

    def fit_to_work_area(self, area, *, center=False):
        fit_window_to_work_area(self, area, center=center)

    def build_results(self):
        frame, layout = panel()
        title = QHBoxLayout()
        title.addWidget(label("Diagnostic groups", "section"))
        title.addStretch()
        self.matches = label("0 shown", "muted")
        title.addWidget(self.matches)
        self.review_button = QPushButton("Review this error")
        self.review_button.setEnabled(False)
        title.addWidget(self.review_button)
        layout.addLayout(title)
        fields = QHBoxLayout()
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search evidence…")
        self.search.setClearButtonEnabled(True)
        self.search.setAccessibleName("Search diagnostic evidence")
        self.category = QComboBox()
        self.category.setAccessibleName("Filter by inferred category")
        self.category.addItem("All categories", None)
        self.category.setMinimumContentsLength(12)
        self.category.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.severity = QComboBox()
        self.severity.setAccessibleName("Filter by declared severity")
        self.severity.addItem("All severities", None)
        for name in ("Error", "Warning", "Info", "Unspecified"):
            self.severity.addItem(name, name.lower())
        fields.addWidget(self.search, 1)
        fields.addWidget(self.category)
        fields.addWidget(self.severity)
        layout.addLayout(fields)
        self.model = GroupModel(self)
        self.filtered = GroupFilter(self)
        self.filtered.setSourceModel(self.model)
        self.table = QTableView()
        self.table.setAccessibleName("Diagnostic groups")
        self.table.setMinimumHeight(110)
        self.table.setModel(self.filtered)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setAlternatingRowColors(True)
        self.table.setShowGrid(False)
        self.table.setWordWrap(False)
        self.table.verticalHeader().hide()
        self.table.verticalHeader().setDefaultSectionSize(33)
        header = self.table.horizontalHeader()
        header.setDefaultAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        header.setSectionResizeMode(1, QHeaderView.Stretch)
        self.table.setColumnWidth(0, 125)
        self.table.setColumnWidth(2, 55)
        layout.addWidget(self.table, 1)
        return frame

    def build_categories(self):
        frame, layout = panel()
        layout.addWidget(label("Inferred categories", "section"))
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        content = QWidget()
        content.setStyleSheet("background-color: #1D2530;")
        self.bars = QGridLayout(content)
        self.bars.setAlignment(Qt.AlignTop)
        self.bars.setContentsMargins(0, 0, 6, 0)
        self.bars.setColumnStretch(1, 1)
        scroll.setWidget(content)
        layout.addWidget(scroll)
        return frame

    def build_inspector(self):
        frame, layout = panel()
        layout.addWidget(label("Occurrence inspector", "section"))
        self.details = label("Select a diagnostic group to inspect its evidence.", "muted")
        self.details.setWordWrap(True)
        self.details.setTextInteractionFlags(Qt.TextSelectableByMouse)
        layout.addWidget(self.details)
        row = QHBoxLayout()
        row.addWidget(label("Occurrence", "label"))
        self.occurrence = QSpinBox()
        self.occurrence.setAccessibleName("Occurrence number")
        self.occurrence.setRange(1, 1)
        self.occurrence.setEnabled(False)
        row.addWidget(self.occurrence)
        row.addStretch()
        layout.addLayout(row)
        self.position = label("—", "muted")
        self.position.setWordWrap(True)
        layout.addWidget(self.position)
        layout.addWidget(label("Original evidence", "label"))
        self.evidence = QPlainTextEdit()
        self.evidence.setAccessibleName("Original diagnostic evidence")
        self.evidence.setReadOnly(True)
        layout.addWidget(self.evidence, 2)
        layout.addWidget(label("Referenced content", "label"))
        self.locations = QPlainTextEdit()
        self.locations.setAccessibleName("Referenced content filenames and lines")
        self.locations.setReadOnly(True)
        self.locations.setMaximumHeight(83)
        layout.addWidget(self.locations, 1)
        return frame

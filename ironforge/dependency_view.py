"""Dependency review with navigable source evidence."""
from collections import Counter
from PySide6.QtCore import Qt, QAbstractTableModel, QModelIndex
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QAbstractItemView, QComboBox, QHBoxLayout, QLabel, QLineEdit, QPlainTextEdit,
    QPushButton, QSplitter, QTableView, QVBoxLayout, QWidget,
)


def describe(link):
    h = link.hit
    owner = " / ".join(h.owner) if h.owner else h.file
    form = {"prerequisite": "Requires", "mutually_exclusive": "Excludes"}.get(h.form, "Calls")
    if link.alternatives > 1:
        form = f"Any of {link.alternatives}"
    return ("Possible cycle" if link.cycle else link.status, owner, form, h.value,
            f"{link.source} / {h.file}:{h.line}")


class Rows(QAbstractTableModel):
    headers = ("Target status", "From", "Relation", "Target ID", "Source / file:line")

    def __init__(self, parent):
        super().__init__(parent)
        self.rows = []

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.rows)

    def columnCount(self, parent=QModelIndex()):
        return len(self.headers)

    def headerData(self, section, orientation, role):
        if role == Qt.DisplayRole and orientation == Qt.Horizontal:
            return self.headers[section]

    def data(self, index, role):
        if index.isValid():
            cells = self.rows[index.row()][1]
            if role in (Qt.DisplayRole, Qt.ToolTipRole):
                return cells[index.column()]
            if role == Qt.ForegroundRole and not index.column():
                return QColor({"Missing": "#FF998A", "Resolved": "#78D3B0"}.get(cells[0], "#F4BF70"))


class Dependencies(QWidget):
    def __init__(self, view):
        super().__init__()
        self.view = view
        self.entries = []
        layout = QVBoxLayout(self)
        self.summary = QLabel()
        self.summary.setWordWrap(True)
        layout.addWidget(self.summary)
        bar = QHBoxLayout()
        self.scope = QComboBox()
        self.scope.addItems(["All links", "Missing", "Ambiguous", "Possible cycles", "Focus links", "Event calls"])
        self.query = QLineEdit()
        self.query.setPlaceholderText("Search IDs, file paths or relations")
        bar.addWidget(self.scope)
        bar.addWidget(self.query, 1)
        layout.addLayout(bar)
        split = QSplitter(Qt.Vertical)
        self.table = QTableView()
        self.model = Rows(self.table)
        self.table.setModel(self.model)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.verticalHeader().hide()
        self.table.setHorizontalScrollMode(QAbstractItemView.ScrollPerPixel)
        for i, width in enumerate((120, 215, 95, 185, 420)):
            self.table.setColumnWidth(i, width)
        self.context = QPlainTextEdit()
        self.context.setReadOnly(True)
        split.addWidget(self.table)
        split.addWidget(self.context)
        split.setSizes([220, 125])
        layout.addWidget(split, 1)
        actions = QHBoxLayout()
        self.owner = QPushButton("Inspect caller")
        self.target = QPushButton("Inspect target")
        actions.addWidget(self.owner)
        actions.addWidget(self.target)
        layout.addLayout(actions)
        self.scope.currentIndexChanged.connect(self.refresh)
        self.query.textChanged.connect(self.refresh)
        self.table.selectionModel().currentRowChanged.connect(self.show_link)
        self.table.doubleClicked.connect(lambda _: self.target.click())
        self.owner.clicked.connect(lambda: self.view.inspect(*self.current().hit.owner))
        self.target.clicked.connect(lambda: self.view.inspect(*self.current().target))

    def load(self, index):
        self.entries = []
        links = index.links if index else []
        counts = Counter(link.status for link in links)
        self.summary.setText(
            f"{len(links)} literal links   |   {counts['Missing']} missing from selected sources   |   "
            f"{counts['Ambiguous']} ambiguous   |   {sum(l.cycle for l in links)} links in possible cycles\n"
            "Cycles can have alternatives or conditions. See Coverage for unresolved expressions and skipped sources.")
        for link in links:
            cells = describe(link)
            self.entries.append((link, cells, " ".join(cells).casefold()))
        self.query.clear()
        self.scope.setCurrentIndex(0)
        self.refresh()

    def refresh(self):
        mode, text = self.scope.currentIndex(), self.query.text().strip().casefold()
        self.model.beginResetModel()
        self.model.rows = [row for row in self.entries if text in row[2] and
                           (not mode or (mode in (1, 2) and row[0].status == self.scope.currentText())
                            or (mode == 3 and row[0].cycle)
                            or (mode == 4 and row[0].hit.kind == "focus")
                            or (mode == 5 and row[0].hit.kind == "event"))]
        self.model.endResetModel()
        if self.model.rows:
            self.table.setCurrentIndex(self.model.index(0, 0))
        self.show_link()

    def current(self):
        i = self.table.currentIndex().row()
        return self.model.rows[i][0] if 0 <= i < len(self.model.rows) else None

    def show_link(self):
        link = self.current()
        self.owner.setEnabled(bool(link and link.hit.owner))
        self.target.setEnabled(bool(link))
        if not link:
            self.context.setPlainText("No matching links. Build an index or adjust filters.")
            return
        h = link.hit
        source = self.view.sources[link.source - 1]
        self.context.setPlainText(f"{source.label} / {h.file}:{h.line}   [{h.form}]\n{h.context}")

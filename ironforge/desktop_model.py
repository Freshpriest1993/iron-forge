"""Qt table models for exact diagnostic groups."""
from PySide6.QtCore import QAbstractTableModel, QModelIndex, QSortFilterProxyModel, Qt
from PySide6.QtGui import QBrush, QColor


def readable(value):
    return value.replace("_", " ").capitalize()


class GroupModel(QAbstractTableModel):
    headers = ("Declared severity", "Diagnostic message", "Count")

    def __init__(self, parent=None):
        super().__init__(parent)
        self.groups = []

    def set_groups(self, groups):
        self.beginResetModel()
        self.groups = groups
        self.endResetModel()

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.groups)

    def columnCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.headers)

    def headerData(self, section, orientation, role=Qt.DisplayRole):
        if orientation == Qt.Horizontal and role == Qt.DisplayRole:
            return self.headers[section]
        return None

    def data(self, index, role=Qt.DisplayRole):
        if not index.isValid():
            return None
        group = self.groups[index.row()]
        column = index.column()
        severity = group["declared_severity"] or "unspecified"
        if role == Qt.DisplayRole:
            if column == 0:
                return severity.capitalize()
            if column == 1:
                return group["message"].partition("\n")[0]
            return group["count"]
        if role == Qt.ToolTipRole:
            return group["message"]
        if role == Qt.ForegroundRole and column == 0:
            color = {"error": "#F87171", "warning": "#E5A34C"}.get(severity, "#94A3B8")
            return QBrush(QColor(color))
        if role == Qt.TextAlignmentRole and column == 2:
            return Qt.AlignCenter
        return None


class GroupFilter(QSortFilterProxyModel):
    """Filter the displayed groups while retaining the engine's original row identities."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.query = ""
        self.category = None
        self.severity = None

    def configure(self, query, category, severity):
        self.beginFilterChange()
        self.query = query.strip().casefold()
        self.category = category
        self.severity = severity
        self.endFilterChange()

    def filterAcceptsRow(self, row, parent):
        group = self.sourceModel().groups[row]
        if self.category and group["inferred_category"] != self.category:
            return False
        if self.severity and (group["declared_severity"] or "unspecified") != self.severity:
            return False
        return not self.query or any(self.query in o["raw"].casefold() for o in group["occurrences"])

"""Read-only playset configuration, symbol selection and numbered source evidence."""
from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QComboBox, QFileDialog, QGridLayout, QHBoxLayout, QLabel, QListWidget,
    QPlainTextEdit, QPushButton, QSplitter, QTabWidget, QVBoxLayout, QWidget,
)

from .desktop import Task
from .dependency_view import Dependencies
from .references import Source, build_index, snapshot_sources


class IndexTask(Task):
    progress = Signal(str)

    def __init__(self, sources, parent, keep_projects, seed=None):
        super().__init__(build_index, (), parent)
        self.args = (tuple(sources), self.progress.emit)
        if seed is not None:
            self.args += (True, seed)
        elif keep_projects:
            self.args += (True,)


class ReferenceView(QWidget):
    busy_changed = Signal(bool)
    index_changed = Signal()
    back = Signal()

    def __init__(self, parent, *, keep_projects=False, session=None):
        super().__init__(parent)
        self.keep_projects = keep_projects
        self.session = session
        self.sources = []
        self.selected_root = self.worker = self.index = self.requested = None
        self.order = "User-supplied order"
        layout = QVBoxLayout(self)
        self.pages = QTabWidget()
        layout.addWidget(self.pages, 1)

        source_page = QWidget()
        config = QVBoxLayout(source_page)
        self.order_label = QLabel()
        config.addWidget(self.order_label)
        self.folders = QListWidget()
        self.folders.setAccessibleName("Ordered source folders")
        config.addWidget(self.folders, 1)
        controls = QGridLayout()
        for number, (name, action) in enumerate((
            ("Add folder…", self.add_folder), ("Map folder…", self.map_folder),
            ("Remove", self.remove_folder), ("Move up", lambda: self.move(-1)),
            ("Move down", lambda: self.move(1)), ("Import snapshot…", self.import_snapshot),
        )):
            button = QPushButton(name)
            button.clicked.connect(action)
            controls.addWidget(button, number // 3, number % 3)
        config.addLayout(controls)
        self.build = QPushButton("Build index")
        self.build.clicked.connect(self.start)
        config.addWidget(self.build)
        self.asset_button = QPushButton("Load focus assets")
        self.asset_button.hide()
        config.addWidget(self.asset_button)
        self.pages.addTab(source_page, "Sources")

        results = QWidget()
        body = QVBoxLayout(results)
        self.symbol = QComboBox()
        self.symbol.setAccessibleName("Focus or event ID")
        body.addWidget(self.symbol)
        filters = QHBoxLayout()
        self.role = QComboBox()
        self.role.setAccessibleName("Filter by role")
        self.role.addItems(["All roles", "definition", "reference"])
        self.origin = QComboBox()
        self.origin.setAccessibleName("Filter by source position")
        for combo in (self.symbol, self.role, self.origin):
            combo.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        filters.addWidget(self.role)
        filters.addWidget(self.origin, 1)
        body.addLayout(filters)
        self.count = QLabel()
        self.count.setWordWrap(True)
        body.addWidget(self.count)
        split = QSplitter(Qt.Vertical)
        self.rows = QListWidget()
        self.rows.setAccessibleName("Definitions and references")
        self.evidence = QPlainTextEdit()
        self.evidence.setReadOnly(True)
        self.evidence.setAccessibleName("Reference source evidence")
        split.addWidget(self.rows)
        split.addWidget(self.evidence)
        body.addWidget(split, 1)
        self.pages.addTab(results, "ID results")

        self.coverage = QPlainTextEdit()
        self.coverage.setReadOnly(True)
        self.coverage.setAccessibleName("Coverage and shared paths")
        self.pages.addTab(self.coverage, "Coverage")
        self.dependencies = Dependencies(self)
        self.pages.addTab(self.dependencies, "Dependencies")
        self.message = QLabel()
        self.message.setTextFormat(Qt.PlainText)
        self.message.setWordWrap(True)
        layout.addWidget(self.message)
        self.back_button = QPushButton("Return to findings")
        self.back_button.clicked.connect(self.back)
        layout.addWidget(self.back_button)
        self.symbol.currentIndexChanged.connect(self.show_rows)
        self.role.currentIndexChanged.connect(self.show_rows)
        self.origin.currentIndexChanged.connect(self.show_rows)
        self.rows.currentRowChanged.connect(self.show_evidence)
        self.reset(None)

    def reset(self, root):
        self.sources = [Source(root.name, root)] if root else []
        self.selected_root = root
        self.order = "User-supplied order"
        self.requested = None
        self.invalidate()

    def invalidate(self, row=0):
        self.index = None
        self.symbol.clear()
        self.origin.clear()
        self.role.setCurrentIndex(0)
        self.rows.clear()
        self.count.clear()
        self.coverage.clear()
        self.dependencies.load(None)
        self.evidence.clear()
        self.display_sources(row)
        self.pages.setCurrentIndex(0)
        self.message.setText("Build the index to inspect this source order.")
        self.index_changed.emit()

    def display_sources(self, row):
        self.order_label.setText(self.order + " · configured positions only")
        self.folders.clear()
        for position, source in enumerate(self.sources, 1):
            state = self.index.status[position-1] if self.index else "pending" if source.root else "unmapped"
            selected = " · selected project" if source.root and source.root == self.selected_root else ""
            self.folders.addItem(f"{position}. {source.label}{selected} · {state}\n"
                                 f"    {source.root or 'Select Map folder to locate this entry.'}")
        self.folders.setCurrentRow(min(row, len(self.sources)-1))
        self.build.setEnabled(bool(self.sources))

    def add_folder(self):
        path = QFileDialog.getExistingDirectory(self, "Add a source directory")
        if path:
            root = Path(path)
            self.sources.append(Source(root.name, root))
            self.order = "User-supplied order"
            self.invalidate(len(self.sources)-1)

    def map_folder(self):
        row = self.folders.currentRow()
        if row >= 0:
            path = QFileDialog.getExistingDirectory(self, "Map the selected source to a folder")
            if path:
                self.sources[row] = Source(self.sources[row].label, Path(path))
                self.invalidate(row)

    def move(self, offset):
        row = self.folders.currentRow()
        target = row + offset
        if row >= 0 and 0 <= target < len(self.sources):
            self.sources.insert(target, self.sources.pop(row))
            self.order = "User-supplied order"
            self.invalidate(target)

    def remove_folder(self):
        row = self.folders.currentRow()
        if row >= 0:
            self.sources.pop(row)
            self.order = "User-supplied order"
            self.invalidate(row)

    def import_snapshot(self):
        path, _ = QFileDialog.getOpenFileName(self, "Select a dlc_load.json snapshot", "", "JSON (*.json)")
        if path:
            try:
                sources = snapshot_sources(path)
            except (OSError, ValueError, RecursionError) as exc:
                self.message.setText(f"Snapshot unreadable: {exc}")
                return
            self.sources = sources
            self.order = "Snapshot enabled_mods array order · folders mapped by developer"
            self.invalidate()

    def inspect(self, kind, value):
        self.requested = (kind, value)
        if self.index is None:
            self.start()
        else:
            self.select_requested()
            self.pages.setCurrentIndex(1)

    def resume(self):
        if self.session is not None and self.session.index is not None and tuple(self.sources) == self.session.sources:
            self.show_index(self.session.index)
        else:
            self.start(seed=self.session.project if self.session else None)

    def start(self, *, seed=None):
        if self.worker or not self.sources:
            return
        self.invalidate(self.folders.currentRow())
        if self.session:
            self.session.invalidate()
        self.pages.setEnabled(False)
        self.back_button.setEnabled(False)
        self.message.setText("Indexing selected sources…")
        self.worker = IndexTask(self.sources, self, self.keep_projects, seed)
        self.worker.progress.connect(self.message.setText)
        self.worker.finished.connect(self.finished)
        self.busy_changed.emit(True)
        self.worker.start()

    def finished(self):
        task = self.worker
        self.worker = None
        self.pages.setEnabled(True)
        self.back_button.setEnabled(True)
        self.busy_changed.emit(False)
        task.deleteLater()
        if task.error:
            self.message.setText(task.error)
            self.index_changed.emit()
            return
        if self.session:
            self.session.index = task.result
            self.session.sources = tuple(self.sources)
            self.session.scans += task.result.scan_count
        self.show_index(task.result)

    def show_index(self, index):
        self.index = index
        self.dependencies.load(index)
        self.display_sources(self.folders.currentRow())
        self.origin.addItem("All sources", 0)
        for i, source in enumerate(self.sources, 1):
            self.origin.addItem(f"{i}. {source.label}", i)
        keys = sorted(index.entries, key=lambda key: (key not in index.duplicates, key))
        for kind, value in keys:
            duplicate = "Duplicate " if (kind, value) in index.duplicates else ""
            self.symbol.addItem(f"{duplicate}{kind} · {value}", (kind, value))
        self.select_requested()
        self.pages.setCurrentIndex(1)
        details = list(index.notes)
        if index.shared_paths:
            details.append("Shared relative paths in configured order")
            for rows in index.shared_paths.values():
                details.extend(f"{i}. {self.sources[i-1].label} · {path}" for i, path in rows)
        self.coverage.setPlainText("\n".join(details) or "No scan exceptions or shared paths found.")
        self.message.setText(f"{len(index.duplicates)} duplicate IDs · {len(index.notes)} coverage notes. "
                             "Configured order alone does not establish a runtime winner.")
        if not self.symbol.count():
            self.count.setText("No supported literal IDs found in indexed sources.")
        self.index_changed.emit()

    def select_requested(self):
        if self.requested:
            key = self.requested
            row = next((i for i in range(self.symbol.count()) if self.symbol.itemData(i) == key), -1)
            if row < 0:
                self.symbol.addItem(f"{key[0]} · {key[1]}", key)
                row = self.symbol.count()-1
            self.role.setCurrentIndex(0)
            self.origin.setCurrentIndex(0)
            self.symbol.setCurrentIndex(row)
            self.requested = None

    def show_rows(self):
        self.rows.clear()
        self.evidence.clear()
        key = self.symbol.currentData()
        if self.index is None or not key:
            return
        for position, hit in self.index.matches(*key):
            if self.origin.currentData() not in (None, 0, position):
                continue
            if self.role.currentIndex() > 0 and self.role.currentText() != hit.role:
                continue
            self.rows.addItem(f"{position}. {self.sources[position-1].label} · {hit.role} · {hit.file}:{hit.line}")
            self.rows.item(self.rows.count()-1).setData(Qt.UserRole, (position, hit))
        self.count.setText(f"{self.index.describe(*key)} · {self.rows.count()} shown")
        self.rows.setCurrentRow(0)

    def show_evidence(self, row):
        item = self.rows.item(row) if row >= 0 else None
        if item:
            position, hit = item.data(Qt.UserRole)
            source = self.sources[position-1]
            self.evidence.setPlainText(f"{position}. {source.label} · {source.root}\n{hit.file}:{hit.line}"
                                       f" · {hit.role} ({hit.form})\n\n{hit.context}")

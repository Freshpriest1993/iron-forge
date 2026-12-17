"""Drill down from scan counts to source evidence and reviewed repairs."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QButtonGroup, QGridLayout, QHBoxLayout, QLabel, QLineEdit,
    QListWidget, QPlainTextEdit, QPushButton, QSplitter, QVBoxLayout, QWidget)
from .health import summarize


class HealthView(QWidget):
    hints = {
        "Not found locally": "Distinct IDs referenced here. Vanilla or other mods may supply them. Inspect the configured sources to check.",
        "Duplicate entries": "Focus and event declaration sites plus repeated localization keys within individual files.",
        "Encoding": "Signature and decoding findings. Only supported byte changes have repair previews.",
        "Repair candidates": "A subset of encoding findings. Open a preview to check current eligibility before applying.",
        "Syntax": "Script structure and localization syntax findings. Review the original lines before editing.",
        "Coverage": "Skipped paths and unresolved expressions can limit what the scan detects.",
    }

    def __init__(self, center):
        super().__init__()
        self.center = center
        self.groups = {}
        self.visible_items = []
        self.buttons = {}
        self.exclusive = QButtonGroup(self)
        layout = QVBoxLayout(self)
        self.summary = QLabel()
        self.summary.setWordWrap(True)
        self.summary.setStyleSheet("font-weight: 600; color: #B9C4D2")
        layout.addWidget(self.summary)
        grid = QGridLayout()
        for i, key in enumerate(self.hints):
            button = QPushButton()
            button.setCheckable(True)
            button.setAutoDefault(False)
            button.setStyleSheet("QPushButton {background:#1D2530; padding:6px; text-align:left;}"
                                 "QPushButton:checked {background:#382E21; color:#FFC775; border:1px solid #E5A34C;}")
            button.clicked.connect(lambda _, k=key: self.choose(k))
            self.buttons[key] = button
            self.exclusive.addButton(button)
            grid.addWidget(button, i // 3, i % 3)
        layout.addLayout(grid)
        self.hint = QLabel()
        self.hint.setWordWrap(True)
        layout.addWidget(self.hint)
        bar = QHBoxLayout()
        self.query = QLineEdit()
        self.query.setPlaceholderText("Filter by ID, file or evidence")
        self.query.textChanged.connect(self.filter_rows)
        bar.addWidget(self.query, 1)
        self.go = QPushButton("Review finding")
        self.go.setObjectName("primary")
        self.go.clicked.connect(self.open_item)
        bar.addWidget(self.go)
        layout.addLayout(bar)
        split = QSplitter(Qt.Vertical)
        self.listing = QListWidget()
        self.listing.setAccessibleName("Project health results")
        self.listing.currentRowChanged.connect(self.detail)
        self.listing.itemActivated.connect(lambda _: self.open_item())
        self.evidence = QPlainTextEdit()
        self.evidence.setReadOnly(True)
        self.evidence.setAccessibleName("Finding evidence")
        split.addWidget(self.listing)
        split.addWidget(self.evidence)
        split.setSizes([165, 100])
        layout.addWidget(split, 1)
        self.key = "Not found locally"
        self.load(None)

    def load(self, project):
        self.groups = summarize(project) if project else {}
        self.summary.setText(
            f"{len(project.files):,} indexed files   /   {len(project.findings):,} scan findings   /   "
            f"{len(self.groups['Coverage']):,} coverage notes" if project else "Select a project to scan.")
        for key, button in self.buttons.items():
            button.setText(f"  {len(self.groups.get(key, [])):,}    {key}")
        self.choose(next((k for k in self.buttons if self.groups.get(k)), "Not found locally"))

    def choose(self, key):
        self.key = key
        self.buttons[key].setChecked(True)
        self.hint.setText(self.hints[key])
        self.query.clear()
        self.filter_rows()

    def filter_rows(self):
        text = self.query.text().strip().casefold()
        self.visible_items = [x for x in self.groups.get(self.key, ())
                              if not text or text in x.title.casefold() or text in x.detail.casefold()]
        self.listing.clear()
        self.listing.addItems([x.title for x in self.visible_items])
        self.listing.setCurrentRow(0)
        self.detail(self.listing.currentRow())

    def detail(self, row):
        item = self.visible_items[row] if 0 <= row < len(self.visible_items) else None
        self.go.setEnabled(bool(item and (item.symbol or item.row >= 0)))
        self.go.setText("Inspect ID" if item and item.symbol else "Review finding")
        self.evidence.setPlainText(item.detail if item else "No matching entries in this category.")

    def open_item(self):
        row = self.listing.currentRow()
        if row < 0 or not self.go.isEnabled():
            return
        item = self.visible_items[row]
        center = self.center
        if item.symbol:
            center.tabs.setCurrentWidget(center.references)
            center.references.inspect(*item.symbol)
        else:
            center.tabs.setCurrentWidget(center.repair_page)
            center.findings.setCurrentRow(item.row)
            center.review(item.row)

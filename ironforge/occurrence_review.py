"""Read-only Repair Center view for one occurrence of an imported diagnostic."""
from pathlib import Path, PureWindowsPath
import re

from PySide6.QtCore import QSignalBlocker, Qt, QTimer
from PySide6.QtGui import QColor, QTextFormat
from PySide6.QtWidgets import (QComboBox, QDialog, QFileDialog, QHBoxLayout, QLabel,
                               QPushButton, QScrollArea, QTabWidget, QTextEdit, QVBoxLayout, QWidget)

from .desktop_model import readable
from .desktop_view import fit_window_to_work_area
from .project import source_window
from .reference_view import ReferenceView
from .repair_center import viewer


# These phrases open a read-only ID lookup. They do not establish a repair.
DUPLICATE = re.compile(r"""\bduplicate(?:d)?\s+(?:national\s+)?(focus|event)\s+id\s*[:=]?\s+["']?([\w.-]+)""", re.I)
NAMED_FILE = re.compile(r"""\bfile\s*:\s*(?:"([^"\n]+)"|'([^'\n]+)'|([^\s,;"']+\.\w+)(?=\s|,|$))""", re.I)


def reported_locations(group):
    if group["content_locations"] or group["kind"] == "unparsed":
        return group["content_locations"]
    # A file mentioned alone supplies no line to highlight.
    return [{"file": next(part for part in match.groups() if part), "line": None}
            for match in NAMED_FILE.finditer(group["message"])]


def label(text=""):
    widget = QLabel(text)
    widget.setTextFormat(Qt.PlainText)
    widget.setWordWrap(True)
    return widget


def shared_locations(audit):
    counts = {}
    for group in audit["groups"]:
        locations = {(PureWindowsPath(r["file"]), r["line"]) for r in group["content_locations"]}
        for location in locations:
            counts[location] = counts.get(location, 0) + group["count"]
    return counts


class OccurrenceReview(QDialog):
    def __init__(self, parent, group, number):
        super().__init__(parent)
        self.setWindowTitle("ROTWORKS • Repair Center • Occurrence review")
        self.resize(min(930, parent.width()), min(650, parent.height()))
        self.setStyleSheet("QDialog, QTabWidget::pane {background:#101419;}")
        self.group = group
        self.shared = shared_locations(parent.audit)
        item = group["occurrences"][number-1]
        engine = f"{group['source_file']}:{group['source_line']}" if group["source_file"] else "not reported"
        self.metadata = label(
            f"Occurrence {number} of {group['count']} · Log line {item['log_line']} · "
            f"{item['timestamp'] or 'No timestamp'}\nDeclared severity · {group['declared_severity'] or 'unspecified'}"
            f"    Inferred category · {readable(group['inferred_category'])}\nEngine logging location · {engine}")
        self.raw = viewer("Original log occurrence")
        self.raw.setMaximumHeight(96)
        self.raw.setPlainText(item["raw"])
        self.raw.setToolTip(parent.audit["input"])
        frame = QVBoxLayout(self)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        content = QWidget()
        frame.addWidget(scroll, 1)
        layout = QVBoxLayout(content)
        layout.addWidget(self.metadata)
        layout.addWidget(self.raw, 1)

        self.pages = QTabWidget()
        layout.addWidget(self.pages, 3)
        page = QWidget()
        body = QVBoxLayout(page)
        self.location = QComboBox()
        self.location.setAccessibleName("Reported content file and line")
        self.location.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        for ref in reported_locations(group):
            line = f":{ref['line']}" if ref["line"] is not None else " · no reported line"
            self.location.addItem(ref["file"] + line, ref)
        if not self.location.count():
            self.location.addItem("No content file and line reported")
        body.addWidget(self.location)
        self.candidates = QComboBox()
        self.candidates.setAccessibleName("Choose source")
        self.candidates.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        body.addWidget(self.candidates)
        self.state = label()
        body.addWidget(self.state)
        actions = QHBoxLayout()
        self.inspect = QPushButton("Inspect source")
        self.browse = QPushButton("Browse indexed file…")
        self.ids = QPushButton("Inspect references")
        for button in (self.inspect, self.browse, self.ids):
            actions.addWidget(button)
        body.addLayout(actions)
        self.context = viewer("Occurrence source context")
        body.addWidget(self.context, 1)
        self.pages.addTab(page, "Selected error")
        self.references = ReferenceView(self, keep_projects=True, session=parent.index_session)
        self.references.back_button.setText("Return to selected error")
        self.pages.addTab(self.references, "Sources and references")
        scroll.setWidget(content)
        footer = QHBoxLayout()
        self.choose = QPushButton("Select mod project…")
        self.rescan = QPushButton("Rescan")
        self.scan_count = label()
        self.done_button = QPushButton("Return to diagnostics")
        footer.addWidget(self.choose)
        footer.addWidget(self.rescan)
        footer.addWidget(self.scan_count)
        footer.addStretch()
        footer.addWidget(self.done_button)
        frame.addLayout(footer)

        self.choose.clicked.connect(self.choose_project)
        self.rescan.clicked.connect(self.references.start)
        self.done_button.clicked.connect(self.reject)
        self.location.currentIndexChanged.connect(self.resolve)
        self.candidates.currentIndexChanged.connect(self.inspect_selected)
        self.inspect.clicked.connect(self.inspect_selected)
        self.browse.clicked.connect(self.browse_source)
        self.ids.clicked.connect(self.inspect_id)
        self.references.back.connect(lambda: self.pages.setCurrentIndex(0))
        self.references.busy_changed.connect(self.busy)
        self.references.index_changed.connect(self.resolve)
        self.resolve()
        if parent.source_setup:
            root, sources, order = parent.source_setup
            self.references.selected_root = root
            self.references.sources = list(sources)
            self.references.order = order
            self.references.invalidate()
            self.references.resume()

    def choose_project(self):
        path = QFileDialog.getExistingDirectory(self, "Select the mod project directory")
        if path:
            self.references.reset(Path(path))
            self.references.start()

    def showEvent(self, event):
        super().showEvent(event)
        # Native frame margins settle after showing the modal dialog.
        QTimer.singleShot(0, self, self.fit_dialog)

    def fit_dialog(self):
        fit_window_to_work_area(self, self.parentWidget().screen().availableGeometry(), center=True)

    def busy(self, running):
        self.choose.setEnabled(not running)
        self.rescan.setEnabled(bool(self.references.sources) and not running)
        self.done_button.setEnabled(not running)
        if running:
            self.state.setText("Indexing selected sources…")
            self.references.worker.progress.connect(self.state.setText)

    def resolve(self):
        self.scan_count.setText(f"Project scans this session · {self.references.session.scans}")
        self.rescan.setEnabled(bool(self.references.sources) and not self.references.worker)
        self.context.clear()
        self.inspect.setEnabled(False)
        index = self.references.index
        ref = self.location.currentData()
        self.browse.setEnabled(bool(index and index.projects))
        self.symbol = None
        match = DUPLICATE.search(self.group["message"])
        if index and match:
            self.symbol = match[1].lower(), match[2]
        self.ids.setVisible(self.symbol is not None)
        with QSignalBlocker(self.candidates):
            self.candidates.clear()
            matches = []
            reasons = set()
            if index and ref:
                for pos, project in index.projects.items():
                    reason, names = project.resolve(ref["file"])
                    reasons.add(reason)
                    for name in names:
                        matches.append((pos, name, reason))
            choose = len(matches) > 1 or any("basename" in reason for _, _, reason in matches)
            if choose:
                self.candidates.addItem("Choose source…")
            for pos, name, _ in matches:
                self.candidates.addItem(f"{pos}. {index.projects[pos].root} · {name}", (pos, name))
        self.candidates.setVisible(bool(matches))
        if not ref:
            reason = "No content file and line reported. Browse an indexed file for manual investigation."
        elif index is None:
            reason = (self.references.message.text() if self.references.sources else "Select a mod project to inspect the reported location.")
        elif not matches:
            reason = "Reported path not found in indexed sources. Check Sources and references for coverage."
            if reasons:
                reason += " " + " / ".join(sorted(reasons))
        elif choose:
            reason = "Choose source explicitly to inspect a candidate. Configured order alone cannot establish ownership."
        else:
            reason = ""
        self.set_state(reason)
        if self.candidates.currentData():
            self.inspect_selected()

    def set_state(self, message):
        ref = self.location.currentData()
        count = self.shared.get((PureWindowsPath(ref["file"]), ref["line"]), 0) if ref else 0
        shared = f" {count} imported occurrences report this same path and line." if count > 1 else ""
        idx = self.references.index
        partial = bool(idx and any(s.startswith(("partial", "unavailable", "unmapped")) for s in idx.status))
        coverage = " Source coverage is incomplete; see Coverage." if partial else ""
        self.state.setText(f"Manual review required. {message}{shared}{coverage}".strip())

    def inspect_selected(self):
        self.context.clear()
        data = self.candidates.currentData()
        self.inspect.setEnabled(bool(data))
        if data:
            pos, name = data
            self.show_context(self.references.index.projects[pos], name, self.location.currentData()["line"])
        else:
            self.set_state("Choose source to inspect its numbered lines.")

    def show_context(self, project, name, line, *, browsing=False):
        try:
            count, first, context = source_window(project, name, line or 1)
        except (ValueError, OSError) as exc:
            self.context.clear()
            self.set_state(f"Source unavailable: {exc}")
            return
        self.context.setPlainText(f"{project.root / name}\n\n{context}")
        self.context.setExtraSelections([])
        if line is None:
            self.set_state("Showing the beginning of the developer-selected file." if browsing else
                           "The log names this file without a reported line. Showing its beginning.")
        elif not 1 <= line <= count:
            self.set_state(f"Reported line {line} is outside this {count}-line file.")
        else:
            highlight = QTextEdit.ExtraSelection()
            highlight.cursor = self.context.textCursor()
            block = self.context.document().findBlockByNumber(2 + line - first)
            highlight.cursor.setPosition(block.position())
            highlight.format.setProperty(QTextFormat.FullWidthSelection, True)
            highlight.format.setBackground(QColor("#58401F"))
            highlight.format.setForeground(QColor("#FFFFFF"))
            self.context.setExtraSelections([highlight])
            self.context.setTextCursor(highlight.cursor)
            self.context.centerCursor()
            self.set_state(f"Reported line {line} highlighted. No verified repair is linked to this diagnostic.")

    def browse_source(self):
        projects = self.references.index.projects
        path, _ = QFileDialog.getOpenFileName(self, "Inspect an indexed file", str(next(iter(projects.values())).root))
        if path:
            selected = Path(path)
            for project in projects.values():
                if selected.is_relative_to(project.root):
                    name = selected.relative_to(project.root).as_posix()
                    if name in project.files:
                        self.show_context(project, name, None, browsing=True)
                        return
            self.context.clear()
            self.set_state("Choose a file inside an indexed source folder.")

    def inspect_id(self):
        self.pages.setCurrentWidget(self.references)
        self.references.inspect(*self.symbol)

    def reject(self):
        if not self.references.worker:
            super().reject()

    def closeEvent(self, event):
        if self.references.worker:
            event.ignore()
        else:
            super().closeEvent(event)

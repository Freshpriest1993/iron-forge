"""Review project sources, exact repair proposals and local transaction history."""
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox, QDialog, QFileDialog, QHBoxLayout, QLabel, QListWidget, QMessageBox,
    QPlainTextEdit, QPushButton, QSpinBox, QSplitter, QTabWidget, QVBoxLayout, QWidget,
)

from .desktop import Task
from .workspace import SUFFIX, Workspace, capture, restore_view
from .asset_sources import inherit
from .health_view import HealthView
from .focus_view import FocusView
from .project import inspect_lines, scan_project
from .project_paths import TEXT
from .reference_view import ReferenceView
from .repair_rules import BOM_RULE, propose
from .batches import apply_batch, batch_history, rollback_batch
from .transactions import apply, export_patch, history, rollback


def viewer(name):
    box = QPlainTextEdit()
    box.setAccessibleName(name)
    box.setReadOnly(True)
    return box


class RepairCenter(QDialog):
    def __init__(self, parent):
        super().__init__(parent)
        self.setWindowTitle("ROTWORKS • Repair Center")
        self.setStyleSheet("QDialog, QTabWidget::pane {background:#101419;} "
                           "QListWidget {background:#1D2530;color:#E2E8F0;}")
        self.audit = parent.audit
        self.project = self.plan = self.worker = None
        self.rejected = set()
        self.resize(min(930, parent.width()), min(650, parent.height()))
        layout = QVBoxLayout(self)
        controls = QHBoxLayout()
        self.choose = QPushButton("Select mod project…")
        self.rescan = QPushButton("Rescan")
        controls.addWidget(self.choose)
        controls.addWidget(self.rescan)
        controls.addStretch()
        self.workspace_path = None
        self.open_config = QPushButton("Open workspace")
        self.save_config = QPushButton("Save workspace")
        self.open_config.clicked.connect(self.open_workspace)
        self.save_config.clicked.connect(self.save_workspace)
        controls.addWidget(self.open_config)
        controls.addWidget(self.save_config)
        layout.addLayout(controls)
        self.summary = QLabel("Select the mod directory to build a read-only index.")
        self.summary.setTextFormat(Qt.PlainText)
        self.summary.setWordWrap(True)
        layout.addWidget(self.summary)
        self.tabs = QTabWidget()
        layout.addWidget(self.tabs, 1)

        files = QWidget()
        files_layout = QVBoxLayout(files)
        location = QHBoxLayout()
        self.files = QComboBox()
        self.files.setAccessibleName("Indexed text files")
        self.files.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.line = QSpinBox()
        self.line.setRange(1, 2_147_483_647)
        self.line.setPrefix("Line ")
        location.addWidget(self.files, 1)
        location.addWidget(self.line)
        files_layout.addLayout(location)
        self.source = viewer("Numbered source lines")
        self.metadata = viewer("Discovered descriptors")
        files_layout.addWidget(self.source, 2)
        files_layout.addWidget(QLabel("Discovered descriptors"))
        files_layout.addWidget(self.metadata, 1)
        self.tabs.addTab(files, "Project files")

        repairs = self.repair_page = QWidget()
        review = QVBoxLayout(repairs)
        split = QSplitter(Qt.Vertical)
        self.findings = QListWidget()
        self.preview = viewer("Review, source context and unified diff")
        split.addWidget(self.findings)
        split.addWidget(self.preview)
        split.setSizes([155, 330])
        review.addWidget(split)
        buttons = QHBoxLayout()
        self.accept = QPushButton("Apply this repair")
        self.reject_plan = QPushButton("Reject")
        self.patch = QPushButton("Export patch")
        for button in (self.accept, self.reject_plan, self.patch):
            buttons.addWidget(button)
        review.addLayout(buttons)
        self.inspect_button = QPushButton("Inspect references")
        self.inspect_button.clicked.connect(self.inspect_finding)
        batch = QHBoxLayout()
        self.select_all_bom = QPushButton("Check all eligible")
        self.clear_bom = QPushButton("Clear checks")
        self.batch_button = QPushButton("Preview batch")
        self.select_all_bom.clicked.connect(lambda: self.check_all(Qt.Checked))
        self.clear_bom.clicked.connect(lambda: self.check_all(Qt.Unchecked))
        self.batch_button.clicked.connect(self.preview_batch)
        for button in (self.inspect_button, self.select_all_bom, self.clear_bom, self.batch_button):
            batch.addWidget(button)
        review.addLayout(batch)
        self.tabs.addTab(repairs, "Findings and repairs")

        journal = QWidget()
        journal_layout = QVBoxLayout(journal)
        # Qt converts nested Python integers to signed 64-bit values.
        # Keep filesystem identities in Python, including the reviewed snapshot.
        self.history_by_id = {}
        self.records = QListWidget()
        self.undo = QPushButton("Roll back selected repair…")
        journal_layout.addWidget(self.records)
        self.details = viewer("Batch files and checksums")
        self.details.hide()
        self.records.currentRowChanged.connect(self.show_batch)
        journal_layout.addWidget(self.details)
        journal_layout.addWidget(self.undo)
        self.tabs.addTab(journal, "History")
        self.references = ReferenceView(self, session=parent.index_session)
        self.tabs.addTab(self.references, "References")
        self.health = HealthView(self)
        self.tabs.addTab(self.health, "Project health")
        self.focus_map = FocusView()
        self.tabs.addTab(self.focus_map, "Focus tree")
        self.tabs.setCurrentWidget(self.health)
        self.focus_map.sources_button.clicked.connect(self.asset_sources)
        self.references.asset_button.show()
        self.references.asset_button.setText("Load focus assets  ·  Project first, then top to bottom")
        self.references.asset_button.clicked.connect(lambda: self.load_assets())
        self.references.index_changed.connect(self.clear_stale_assets)
        self.asset_order = None
        self.references.back.connect(lambda: self.tabs.setCurrentWidget(repairs))
        self.references.busy_changed.connect(self.reference_busy)
        self.status = QLabel("Ready")
        self.status.setTextFormat(Qt.PlainText)
        self.status.setWordWrap(True)
        layout.addWidget(self.status)

        self.choose.clicked.connect(self.choose_folder)
        self.rescan.clicked.connect(lambda: self.scan(self.project.root))
        self.files.currentIndexChanged.connect(self.show_source)
        self.line.valueChanged.connect(self.show_source)
        self.findings.currentRowChanged.connect(self.review)
        self.records.currentRowChanged.connect(self.actions)
        self.accept.clicked.connect(self.apply_selected)
        self.reject_plan.clicked.connect(self.reject_selected)
        self.patch.clicked.connect(self.export_selected)
        self.undo.clicked.connect(self.rollback_selected)
        self.actions()

    def asset_sources(self):
        self.tabs.setCurrentWidget(self.references)
        self.references.pages.setCurrentIndex(0)
        self.references.message.setText(
            "Add mod or HOI4 roots. The project wins, then the first matching source. "
            "Preview order does not simulate game load order.")

    def clear_stale_assets(self):
        if self.asset_order is not None and self.asset_order != tuple(self.references.sources):
            self.asset_order = None
            self.focus_map.load(self.project)

    def load_assets(self, *, restore=None):
        if not self.project or self.worker or self.references.worker:
            return
        previous_status = self.status.text() if restore else ""
        order = tuple(self.references.sources)
        self.tabs.setEnabled(False)
        self.choose.setEnabled(False)
        self.status.setText("Reading focus graphics and translations from selected sources...")
        self.worker = Task(inherit, (self.project, order), self)
        self.actions()

        def finished():
            task = self.worker
            self.worker = None
            task.deleteLater()
            self.tabs.setEnabled(True)
            self.choose.setEnabled(True)
            self.actions()
            if task.error:
                self.status.setText(task.error)
                if restore:
                    restore_view(self, restore)
                return
            overlay = task.result
            self.asset_order = order
            self.focus_map.load(self.project, overlay)
            self.tabs.setCurrentWidget(self.focus_map)
            self.status.setText(f"Asset preview: {len(overlay.sources)} sources, {len(overlay.notes)} notes."
                                + (" " + overlay.notes[0] if overlay.notes else ""))
            self.references.message.setText("Asset preview notes are in Coverage." if overlay.notes
                                            else "Focus assets loaded. Project first, then top to bottom.")
            if overlay.notes:
                self.references.coverage.appendPlainText("Asset preview\n" + "\n".join(overlay.notes))

            if restore:
                self.status.setText(previous_status + "  /  " + self.status.text())
                restore_view(self, restore)

        self.worker.finished.connect(finished)
        self.worker.start()

    def save_workspace(self):
        if not self.save_config.isEnabled():
            return
        suggested = self.workspace_path or (Path.home() / (self.project.root.name + SUFFIX))
        filename, _ = QFileDialog.getSaveFileName(
            self, "Save workspace", str(suggested), f"ROTWORKS workspace (*{SUFFIX})")
        if not filename:
            return
        path = Path(filename)
        if path.suffix.casefold() != SUFFIX:
            path = Path(filename + SUFFIX)
            if path.exists() and not self.confirm(f"Replace workspace\n{path}"):
                return
        try:
            capture(self).save(path)
            self.workspace_path = path
            self.status.setText(f"Workspace saved · {path}")
        except (OSError, ValueError) as exc:
            self.status.setText(f"Could not save workspace · {exc}")

    def open_workspace(self):
        if not self.open_config.isEnabled():
            return
        filename, _ = QFileDialog.getOpenFileName(
            self, "Open workspace", str(self.workspace_path or Path.home()),
            f"ROTWORKS workspace (*{SUFFIX})")
        if not filename:
            return
        path = Path(filename)
        try:
            state = Workspace.read(path)
        except (OSError, ValueError) as exc:
            self.status.setText(f"Could not open workspace · {exc}")
            return
        self.workspace_path = path
        self.scan(state.project, f"Workspace opened · {path.name}", restore=state)

    def choose_folder(self):
        folder = QFileDialog.getExistingDirectory(self, "Select the mod project directory")
        if folder:
            self.scan(Path(folder))

    def scan(self, folder, result="", *, restore=None):
        if self.worker or self.references.worker:
            return
        if restore is None:
            if self.project and self.project.root == Path(folder):
                restore = capture(self)
            else:
                self.workspace_path = None
        self.asset_order = None
        self.references.reset(None)
        self.references.session.invalidate()
        self.references.session.scans += 1
        self.project = self.plan = None
        self.health.load(None)
        self.focus_map.load(None)
        self.tabs.setEnabled(False)
        self.choose.setEnabled(False)
        self.summary.setText(str(folder))
        self.status.setText("Indexing project…")
        self.worker = Task(scan_project, (folder, self.audit), self)
        self.worker.finished.connect(lambda: self.scan_finished(result, restore))
        self.actions()
        self.worker.start()

    def scan_finished(self, result, restore=None):
        task = self.worker
        self.worker = None
        self.project = task.result
        task.deleteLater()
        self.choose.setEnabled(True)
        self.findings.clear()
        self.history_by_id.clear()
        self.records.clear()
        self.show_batch()
        self.files.clear()
        self.source.clear()
        self.metadata.clear()
        self.preview.clear()
        self.tabs.setEnabled(self.project is not None)
        self.actions()
        if task.error:
            self.status.setText(task.error)
            return
        project = self.project
        self.references.session.project = project
        self.references.reset(project.root)
        self.health.load(project)
        self.focus_map.load(project)
        self.summary.setText(f"{project.root}  •  {project.origin}  •  {len(project.files)} indexed files")
        metadata = []
        for name, fields in sorted(project.descriptors.items()):
            origin = "Workshop launcher descriptor" if Path(name).name.lower().startswith("ugc_") else "Mod descriptor"
            metadata.extend([f"{origin}  ·  {name}", *(f"  {key} = {value}" for key, value in fields.items())])
        self.metadata.setPlainText("\n".join(metadata) or "No .mod descriptors found.")
        self.files.addItems(sorted(p for p in project.files if Path(p).suffix.lower() in TEXT))
        self.findings.addItems([f"{f.code}  ·  {f.file or 'log evidence'}"
                                + (f":{f.line}" if f.line else "") for f in project.findings])
        self.status.setText(result or f"Scan complete • {len(project.findings)} findings")
        try:
            entries = history(project) + batch_history(project)
            for entry in sorted(entries, key=lambda r: r["time"], reverse=True):
                label = f"{len(entry['files'])} files" if "files" in entry else entry["file"]
                self.history_by_id[entry["id"]] = entry
                self.records.addItem(f"{entry['time']}  |  {entry['status']}  |  {label}")
                self.records.item(self.records.count() - 1).setData(Qt.UserRole, entry["id"])
        except (OSError, ValueError) as exc:
            self.status.setText(f"History unavailable — {exc}")
        if project.origin == "selected project" and "descriptor.mod" in project.descriptors:
            for i, f in enumerate(project.findings):
                if f.code == BOM_RULE and not any(k[:2] == (str(project.root), f) for k in self.rejected):
                    self.findings.item(i).setCheckState(Qt.Unchecked)
        self.findings.setCurrentRow(0)
        self.actions()
        if restore:
            self.references.sources = list(restore.sources)
            self.references.order = "Workspace order"
            self.references.invalidate()
            if restore.assets:
                self.load_assets(restore=restore)
            else:
                restore_view(self, restore)

    def actions(self):
        idle = not self.worker and not self.references.worker
        self.open_config.setEnabled(idle)
        self.save_config.setEnabled(bool(idle and self.project))
        row = self.findings.currentRow()
        self.inspect_button.setEnabled(bool(self.project and row >= 0 and self.project.findings[row].symbol_id))
        can_apply = self.plan is not None and self.plan.classification == "Deterministic"
        if can_apply:
            can_apply = self.decision_key() not in self.rejected
        self.accept.setEnabled(can_apply)
        self.patch.setEnabled(can_apply)
        self.reject_plan.setEnabled(can_apply)
        self.undo.setEnabled(self.project is not None and self.selected_record() is not None)
        self.rescan.setEnabled(self.project is not None and not self.worker and not self.references.worker)

    def inspect_finding(self):
        if self.inspect_button.isEnabled():
            finding = self.project.findings[self.findings.currentRow()]
            self.tabs.setCurrentWidget(self.references)
            self.references.inspect(finding.code.split(".")[1], finding.symbol_id)

    def reference_busy(self, busy):
        self.choose.setEnabled(not busy)
        for tab in range(self.tabs.count()):
            if self.tabs.widget(tab) is not self.references:
                self.tabs.setTabEnabled(tab, not busy)
        self.actions()

    def decision_key(self):
        return self.plan.root, self.plan.finding, self.plan.fingerprint

    def show_source(self):
        if not self.project or not self.files.currentText():
            return
        try:
            self.source.setPlainText(inspect_lines(self.project, self.files.currentText(), self.line.value()))
        except (OSError, ValueError) as exc:
            self.source.setPlainText(str(exc))

    def review(self, row):
        self.plan = None
        self.preview.clear()
        if self.project and row >= 0:
            finding = self.project.findings[row]
            try:
                self.plan = propose(self.project, finding)
                p = self.plan
                context = ""
                if finding.file in self.project.files and Path(finding.file).suffix.lower() in TEXT:
                    context = inspect_lines(self.project, finding.file, finding.line or 1)
                diff = p.patch().replace("\ufeff", "[UTF-8 BOM]")
                self.preview.setPlainText("\n\n".join(filter(None, (
                    f"{p.classification}  ·  {finding.code}", finding.evidence, context, p.explanation,
                    p.confidence, f"Side effects: {p.side_effects}", f"Validation: {p.validation}", diff,
                    "Rejected this session." if self.decision_key() in self.rejected else "",
                ))))
            except (OSError, ValueError) as exc:
                self.plan = None
                self.preview.setPlainText(str(exc))
        self.actions()

    def reject_selected(self):
        self.rejected.add(self.decision_key())
        self.findings.currentItem().setData(Qt.CheckStateRole, None)
        self.review(self.findings.currentRow())
        self.status.setText("Rejected • source file unchanged")

    def confirm(self, message):
        action, _, details = message.partition("\n")
        box = QMessageBox(self)
        box.setWindowTitle(action)
        box.setTextFormat(Qt.PlainText)
        box.setText(details)
        approve = box.addButton(action, QMessageBox.AcceptRole)
        box.setDefaultButton(box.addButton(QMessageBox.Cancel))
        box.exec()
        return box.clickedButton() == approve

    def protect_log(self, name):
        if self.audit and (self.project.root / name).resolve() == Path(self.audit["input"]).resolve():
            raise ValueError("The selected file is the imported log.")

    def apply_selected(self):
        if not self.accept.isEnabled() or not self.confirm(
            f"Apply this repair\nProject: {self.project.root}\nFile: {self.plan.finding.file}\n"
            f"{self.plan.finding.code} — {self.plan.explanation}\n"
            f"Reviewed SHA-256: {self.plan.fingerprint}\nA byte backup will be saved in .rotworks."
        ):
            return
        try:
            self.protect_log(self.plan.finding.file)
            record = apply(self.project, self.plan, approved=True)
            self.scan(self.project.root, f"Edited — awaiting game test • Source bytes validated • SHA-256 {record['after']}")
        except (OSError, ValueError) as exc:
            self.plan = None
            self.preview.clear()
            self.actions()
            self.status.setText(f"Repair stopped — {exc} Rescan for a fresh preview.")

    def export_selected(self):
        if not self.patch.isEnabled():
            return
        try:
            path = export_patch(self.project, self.plan, approved=True)
            self.status.setText(f"Exported patch • {path}")
        except (OSError, ValueError) as exc:
            self.status.setText(str(exc))

    def check_all(self, state):
        for i in range(self.findings.count()):
            item = self.findings.item(i)
            if item.data(Qt.CheckStateRole) is not None:
                item.setCheckState(state)

    def preview_batch(self):
        plans = []
        try:
            for i, finding in enumerate(self.project.findings):
                if self.findings.item(i).checkState() != Qt.Checked:
                    continue
                self.protect_log(finding.file)
                plan = propose(self.project, finding)
                if (plan.root, finding, plan.fingerprint) in self.rejected:
                    raise ValueError("A selected repair was rejected.")
                plans.append(plan)
        except (ValueError, OSError) as exc:
            self.status.setText(f"Preview stopped - {exc}")
            return
        if not plans:
            self.status.setText("Check one or more duplicate BOM findings first.")
            return
        dialog = QDialog(self)
        dialog.setWindowTitle(f"Review {len(plans)} duplicate BOM repairs")
        dialog.resize(800, 500)
        layout = QVBoxLayout(dialog)
        label = QLabel(f"{self.project.root}\nEach file will retain one UTF-8 BOM. Backups go in .rotworks.")
        label.setTextFormat(Qt.PlainText)
        label.setWordWrap(True)
        layout.addWidget(label)
        diff = viewer("All selected changes")
        diff.setPlainText("\n\n".join(f"{p.finding.file}\nSHA-256 {p.fingerprint}\n{p.patch()}"
                                     for p in plans).replace("\ufeff", "[UTF-8 BOM]"))
        layout.addWidget(diff)
        cancel = QPushButton("Cancel")
        cancel.setDefault(True)
        cancel.clicked.connect(dialog.reject)
        commit = QPushButton(f"Back up and apply {len(plans)} repairs")
        commit.setAutoDefault(False)
        commit.clicked.connect(dialog.accept)
        layout.addWidget(commit)
        layout.addWidget(cancel)
        if dialog.exec():
            self.run_batch(apply_batch, plans, "Batch applied and validated. Check in game.")

    def run_batch(self, operation, value, message):
        project = self.project
        self.choose.setEnabled(False)
        self.tabs.setEnabled(False)
        self.status.setText("Verifying files and processing batch...")
        self.worker = Task(lambda: operation(project, value, approved=True), (), self)
        self.actions()

        def finished():
            task = self.worker
            self.worker = None
            task.deleteLater()
            self.scan(project.root, f"Batch stopped - {task.error}" if task.error else message)

        self.worker.finished.connect(finished)
        self.worker.start()

    def selected_record(self):
        item = self.records.currentItem()
        return self.history_by_id.get(item.data(Qt.UserRole)) if item else None

    def show_batch(self):
        record = self.selected_record()
        files = record.get("files", []) if record else []
        self.details.setVisible(bool(files))
        self.details.setPlainText("\n\n".join(
            f"{e['file']}\nBefore {e['before']}\nAfter   {e['after']}" for e in files))
        self.undo.setText("Roll back entire batch" if files else "Roll back selected repair")

    def rollback_selected(self):
        item = self.records.currentItem()
        record = self.selected_record()
        if record is None:
            self.status.setText("Select a valid history entry or rescan the project.")
            return
        if "files" in record:
            if record["status"] in ("recovered", "rolled back"):
                self.status.setText("Batch already restored.")
                return
            try:
                for entry in record["files"]:
                    self.protect_log(entry["file"])
            except ValueError as exc:
                self.status.setText(str(exc))
                return
            if self.confirm(f"Restore entire batch\n{self.project.root}\n{item.text()}\nRestore the verified originals?"):
                self.run_batch(rollback_batch, record, "Batch rolled back and validated.")
            return
        if item and self.confirm(f"Roll back this repair\nRestore the verified original?\n{self.project.root}\n{item.text()}"):
            try:
                self.protect_log(record["file"])
                record = rollback(self.project, record, approved=True)
                self.scan(self.project.root, f"Rolled back and validated • SHA-256 {record['before']}")
            except (OSError, ValueError) as exc:
                self.status.setText(f"Rollback stopped — {exc}")

    def reject(self):
        if not self.worker and not self.references.worker:
            super().reject()

    def closeEvent(self, event):
        if self.worker or self.references.worker:
            event.ignore()
        else:
            super().closeEvent(event)

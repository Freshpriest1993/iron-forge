"""Local desktop audit and report export. Launch with python -m ironforge.desktop."""
import os
from pathlib import Path
import sys
from tempfile import NamedTemporaryFile

from PySide6.QtCore import QSignalBlocker, QStandardPaths, QThread, Qt, Slot
from PySide6.QtWidgets import (
    QApplication, QFileDialog, QMessageBox, QProgressBar,
)

from .audit import audit_file, review_groups
from .desktop_model import readable
from .desktop_view import DesktopView, label
from .report import render
from .references import IndexSession


def file_identity(path):
    try:
        stat = path.stat()
    except FileNotFoundError:
        return None
    return stat.st_dev, stat.st_ino, stat.st_mtime_ns, stat.st_size


def export_report(audit, destination, output_format, approved_identity):
    """Stage a complete report next to its destination before publishing it."""
    source = Path(audit["input"])
    if destination.resolve() == source.resolve() or (
        destination.exists() and source.exists() and destination.samefile(source)
    ):
        raise ValueError("Choose a different file. This destination is the input log.")
    content = render(audit, output_format)
    with NamedTemporaryFile(dir=destination.parent, delete=False) as stream:
        temporary = Path(stream.name)
    try:
        temporary.write_bytes(content.encode("utf-8"))
        if file_identity(destination) != approved_identity:
            raise FileExistsError("The destination changed. Select it again to confirm the export.")
        if approved_identity is not None:
            os.replace(temporary, destination)
        elif os.name == "nt":
            os.rename(temporary, destination)  # Windows refuses an existing destination.
        else:
            os.link(temporary, destination)
    finally:
        temporary.unlink(missing_ok=True)


class Task(QThread):
    """The GUI reads the result after Qt delivers the finished signal."""
    def __init__(self, operation, args, parent):
        super().__init__(parent)
        self.operation = operation
        self.args = args
        self.result = None
        self.error = None

    def run(self):
        try:
            self.result = self.operation(*self.args)
        except Exception as exc:
            self.error = str(exc) or type(exc).__name__


class AuditWindow(DesktopView):
    def __init__(self):
        super().__init__()
        self.audit = None
        self.group = None
        self.task = None
        self.closing = False
        self.source_setup = None
        self.index_session = IndexSession()
        self.review_button.clicked.connect(self.review_occurrence)
        self.open_button.clicked.connect(self.choose_log)
        self.json_action.triggered.connect(lambda: self.choose_export("json"))
        self.text_action.triggered.connect(lambda: self.choose_export("text"))
        self.search.textChanged.connect(self.apply_filters)
        self.category.currentIndexChanged.connect(self.apply_filters)
        self.severity.currentIndexChanged.connect(self.apply_filters)
        self.table.selectionModel().currentRowChanged.connect(self.select_group)
        self.occurrence.valueChanged.connect(self.show_occurrence)
        project_menu = self.menuBar().addMenu("&Project")
        project_menu.addAction("Repair Center…", self.open_repair_center)
        self.menuBar().setStyleSheet("QMenuBar {background:#101419; color:#E2E8F0;}"
                                     "QMenuBar::item:selected {background:#39495A;}")
        self.show_categories({})

    def open_repair_center(self):
        from .repair_center import RepairCenter
        center = RepairCenter(self)
        center.exec()
        if center.project:
            self.remember_sources(center.references)
        center.deleteLater()

    def remember_sources(self, view):
        self.source_setup = (view.selected_root, tuple(view.sources), view.order)

    def review_occurrence(self):
        if self.task or not self.group:
            return
        from .occurrence_review import OccurrenceReview
        center = OccurrenceReview(self, self.group, self.occurrence.value())
        center.exec()
        self.remember_sources(center.references)
        center.deleteLater()

    def choose_log(self):
        if self.task:
            return
        path, _ = QFileDialog.getOpenFileName(
            self, "Open HOI IV error log", str(Path(self.audit["input"]).parent) if self.audit else "",
            "Log files (*.log *.txt);;All files (*)",
        )
        if path:
            self.analyze(Path(path))

    def analyze(self, path):
        if not self.task:
            self.start_task(audit_file, (path.absolute(), self.encoding.currentData()),
                            f"Analyzing {path.name}…")

    def choose_export(self, output_format):
        if self.task or self.audit is None:
            return
        suffix = "json" if output_format == "json" else "txt"
        directory = Path(QStandardPaths.writableLocation(QStandardPaths.DocumentsLocation))
        if (Path.cwd() / ".git").is_dir() and (Path.cwd() / "ironforge").is_dir():
            directory = Path.cwd() / "reports"
        try:
            directory.mkdir(parents=True, exist_ok=True)
            filename, _ = QFileDialog.getSaveFileName(
                self, "Export full audit", str(directory / f"{Path(self.audit['input']).stem}-audit.{suffix}"),
                f"{output_format.upper()} report (*.{suffix})",
                options=QFileDialog.DontConfirmOverwrite,
            )
            if not filename:
                return
            path = Path(filename)
            identity = file_identity(path)
            if identity is not None:
                answer = QMessageBox.question(self, "Replace existing file?",
                                              f"Replace this file with the full audit report?\n\n{path}",
                                              QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
                if answer != QMessageBox.Yes:
                    return
            self.start_task(export_report, (self.audit, path, output_format, identity), "Exporting full report…")
        except (OSError, ValueError) as exc:
            self.show_status(f"Export failed — {exc}", "#F87171")

    def start_task(self, operation, args, message):
        self.task = Task(operation, args, self)
        self.task.finished.connect(self.task_finished)
        self.open_button.setEnabled(False)
        self.review_button.setEnabled(False)
        self.encoding.setEnabled(False)
        self.export_button.setEnabled(False)
        self.progress.show()
        self.show_status(message, "#E5A34C")
        self.task.start()

    @Slot()
    def task_finished(self):
        task = self.task
        self.task = None
        self.progress.hide()
        self.open_button.setEnabled(True)
        self.encoding.setEnabled(True)
        if task.error:
            if task.operation is audit_file:
                self.show_status(f"Could not analyze {task.args[0].name} — {task.error}", "#F87171")
            else:
                self.show_status(f"Export failed — {task.error}", "#F87171")
        elif task.operation is audit_file:
            self.display_audit(task.result)
        else:
            self.show_status(f"Report saved to {task.args[1]}", "#4ADE80")
        self.export_button.setEnabled(self.audit is not None)
        self.review_button.setEnabled(self.group is not None)
        task.deleteLater()
        if self.closing:
            self.close()

    def show_status(self, text, color):
        self.status.setText(text)
        self.status.setToolTip(text)
        self.status.setStyleSheet(f"color: {color}")

    def display_audit(self, audit):
        self.audit = audit
        self.source.setText(audit["input"])
        self.source.setToolTip(audit["input"])
        summary = audit["summary"]
        for key, value in self.metrics.items():
            count = audit["header_counts"]["recognized"] if key == "recognized" else summary[key]
            value.setText(str(count))
        with QSignalBlocker(self.category), QSignalBlocker(self.severity), QSignalBlocker(self.search):
            self.category.clear()
            self.category.addItem("All categories", None)
            for name in sorted(audit["category_counts"]):
                self.category.addItem(readable(name), name)
            self.severity.setCurrentIndex(0)
            self.search.clear()
        self.show_categories(audit["category_counts"])
        self.model.set_groups(review_groups(audit))
        self.apply_filters()
        message = "Analysis complete" if summary["records"] else "Empty log • Analysis complete"
        review = audit.get("review_counts", {})
        if review.get("excluded_occurrences"):
            message += (f" • {review['excluded_occurrences']} known MDCW false positives excluded"
                        f" • {review['explicit_errors']} explicit errors for review")
        self.show_status(f"{message}   /   {audit['encoding']}   /   "
                         f"{summary['engine_records']} engine-source records", "#4ADE80")

    def show_categories(self, counts):
        while self.bars.count():
            self.bars.takeAt(0).widget().deleteLater()
        if not counts:
            self.bars.addWidget(label("No category occurrences", "muted"), 0, 0)
            return
        for row, (name, count) in enumerate(sorted(counts.items(), key=lambda item: -item[1])):
            self.bars.addWidget(label(readable(name), "muted"), row, 0)
            bar = QProgressBar()
            bar.setAccessibleName(readable(name))
            bar.setRange(0, sum(counts.values()))
            bar.setValue(count)
            bar.setTextVisible(False)
            bar.setFixedHeight(5)
            self.bars.addWidget(bar, row, 1)
            self.bars.addWidget(label(str(count), "label"), row, 2)

    def apply_filters(self):
        self.filtered.configure(self.search.text(), self.category.currentData(), self.severity.currentData())
        number = self.filtered.rowCount()
        self.matches.setText(f"{number} shown")
        if number:
            self.table.selectRow(0)
        self.select_group()

    def select_group(self):
        index = self.filtered.mapToSource(self.table.currentIndex())
        self.group = self.model.groups[index.row()] if index.isValid() else None
        with QSignalBlocker(self.occurrence):
            count = self.group["count"] if self.group else 1
            self.occurrence.setRange(1, count)
            self.occurrence.setValue(1)
            self.occurrence.setSuffix(f" of {count}" if self.group else "")
            self.occurrence.setEnabled(count > 1)
        if self.group:
            g = self.group
            source = f"{g['source_file']}:{g['source_line']}" if g["source_file"] else "Unavailable"
            self.details.setText(f"Inferred category  ·  {readable(g['inferred_category'])}\n"
                                 f"Declared severity  ·  {readable(g['declared_severity'] or 'unspecified')}\n"
                                 f"Engine source  ·  {source}")
            self.locations.setPlainText("\n".join(f"{r['file']}:{r['line']}" for r in g["content_locations"])
                                        or "No content location reported")
        else:
            self.details.setText("No diagnostic group selected.")
            self.locations.clear()
        self.show_occurrence()

    def show_occurrence(self):
        self.review_button.setEnabled(self.group is not None and self.task is None)
        if self.group:
            item = self.group["occurrences"][self.occurrence.value() - 1]
            position = f"Log line {item['log_line']}   /   {item['timestamp'] or 'No timestamp'}"
            if item["game_date"]:
                position += f"   /   Game date {item['game_date']}"
            self.position.setText(position)
            self.evidence.setPlainText(item["raw"])
        else:
            self.position.setText("—")
            self.evidence.clear()

    def closeEvent(self, event):
        if self.task:
            self.closing = True
            self.show_status("Closing when the current operation finishes…", "#E5A34C")
            event.ignore()
        else:
            super().closeEvent(event)


def main():
    app = QApplication(sys.argv)
    app.setApplicationName("ROTWORKS HOI IV Development Kit")
    app.setOrganizationName("Pumpkin Rot Games")
    app.setStyle("Fusion")
    window = AuditWindow()
    window.show_on_active_screen()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())

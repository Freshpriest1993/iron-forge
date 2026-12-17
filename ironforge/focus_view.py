"""Read-only focus map and source inspector."""
from collections import Counter, defaultdict
from PySide6.QtCore import Qt, QRectF
from PySide6.QtGui import QImage, QPixmap, QColor, QPen, QBrush, QPainter, QPainterPath, QFont
from PySide6.QtWidgets import (QComboBox, QGraphicsItem, QGraphicsScene, QGraphicsView,
    QHBoxLayout, QLabel, QLineEdit, QTabWidget, QPlainTextEdit, QPushButton, QSplitter, QVBoxLayout, QWidget)

from .focus_layout import layout
from .focus_assets import thumbnail
from .project_paths import read_source, source_text

COLORS = {"require": "#70B6D9", "any": "#83D4AB", "exclude": "#F08692"}


class Canvas(QGraphicsView):
    def zoom(self, factor):
        current = self.transform().m11()
        factor = min(3, max(.005, current * factor)) / current
        self.scale(factor, factor)

    def wheelEvent(self, event):
        self.zoom(1.2 ** max(-4, min(4, event.angleDelta().y() / 120)))
        event.accept()


class Card(QGraphicsItem):
    def __init__(self, index, node, warning, counts):
        super().__init__()
        self.index = index
        self.node = node
        self.warning = warning
        self.counts = counts
        self.icon = None
        self.title = node.name
        self.setFlag(QGraphicsItem.ItemIsSelectable)
        self.setToolTip(node.name)
        self.setCursor(Qt.PointingHandCursor)

    def boundingRect(self):
        return QRectF(-98, -35, 196, 70)

    def paint(self, p, option, widget=None):
        selected = self.isSelected()
        color = "#FFC368" if selected else "#FA907F" if self.warning else "#56849A"
        p.setPen(QPen(QColor(color), 3 if selected else 1.5))
        p.setBrush(QColor("#403324" if selected else "#34242A" if self.warning else "#1C2C39"))
        p.drawRoundedRect(QRectF(-95, -32, 190, 64), 7, 7)
        font = QFont("Segoe UI")
        font.setPixelSize(13)
        font.setBold(True)
        p.setFont(font)
        p.setPen(QColor("#F1F5F9"))
        left = -84
        if self.icon:
            p.setRenderHint(QPainter.SmoothPixmapTransform)
            p.drawPixmap(-89, -self.icon.height() // 2, self.icon)
            left = -38
        p.drawText(left, -6, p.fontMetrics().elidedText(self.title, Qt.ElideRight, 88-left))
        font.setPixelSize(11)
        font.setBold(False)
        p.setFont(font)
        p.setPen(QColor("#FFAD98" if self.warning else "#A0C9DB"))
        subtitle = "Review" if self.warning else self.counts
        p.drawText(left, 16, f"{subtitle}   /   L{self.node.line}")


class FocusView(QWidget):
    def __init__(self):
        super().__init__()
        box = QVBoxLayout(self)
        tools = QHBoxLayout()
        self.files = QComboBox()
        self.files.setAccessibleName("Focus file")
        self.files.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.query = QLineEdit()
        self.query.setPlaceholderText("Name or ID · Enter")
        tools.addWidget(self.files, 2)
        tools.addWidget(self.query, 2)
        self.scene = QGraphicsScene(self)
        self.canvas = Canvas(self.scene)
        self.canvas.setAccessibleName("Focus dependency map")
        self.canvas.setDragMode(QGraphicsView.ScrollHandDrag)
        self.canvas.setTransformationAnchor(QGraphicsView.AnchorUnderMouse)
        self.canvas.setBackgroundBrush(QBrush(QColor("#101921")))
        self.canvas.setRenderHint(QPainter.Antialiasing)
        for text, slot in (("Review next", lambda: self.find(True)), ("−", lambda: self.canvas.zoom(.8)),
                           ("+", lambda: self.canvas.zoom(1.25)), ("Fit", self.fit)):
            button = QPushButton(text)
            button.setAutoDefault(False)
            button.clicked.connect(slot)
            tools.addWidget(button)
        box.addLayout(tools)
        legend = QLabel('<span style="color:#70B6D9">━━ Requires</span> &nbsp; '
                        '<span style="color:#83D4AB">┄┄ Any of</span> &nbsp; '
                        '<span style="color:#F08692">··· Excludes</span> &nbsp; '
                        'Wheel to zoom · Drag to pan · Static file positions')
        legend.setWordWrap(True)
        strip = QHBoxLayout()
        strip.addWidget(legend, 1)
        self.language = QComboBox()
        self.language.setAccessibleName("Focus language")
        self.language.currentIndexChanged.connect(self.translate_cards)
        self.sources_button = QPushButton("Asset sources")
        self.sources_button.setAutoDefault(False)
        self.sources_button.setToolTip("Choose mod and base game folders in References")
        strip.addWidget(self.sources_button)
        strip.addWidget(self.language)
        box.addLayout(strip)
        split = QSplitter(Qt.Vertical)
        self.source = QPlainTextEdit()
        self.source.setReadOnly(True)
        self.source.setAccessibleName("Selected focus source")
        split.addWidget(self.canvas)
        details = QSplitter(Qt.Horizontal)
        self.description = QPlainTextEdit()
        self.description.setReadOnly(True)
        self.description.setAccessibleName("Localized focus description")
        self.origins = QPlainTextEdit()
        self.origins.setReadOnly(True)
        self.origins.setAccessibleName("Asset origins")
        self.details_tabs = QTabWidget()
        self.details_tabs.addTab(self.description, "Description")
        self.details_tabs.addTab(self.origins, "Asset origins")
        details.addWidget(self.details_tabs)
        details.addWidget(self.source)
        details.setSizes([320, 540])
        split.addWidget(details)
        split.setSizes([325, 130])
        box.addWidget(split, 1)
        self.status = QLabel()
        self.status.setTextFormat(Qt.PlainText)
        self.status.setWordWrap(True)
        box.addWidget(self.status)
        self.files.currentIndexChanged.connect(self.draw)
        self.scene.selectionChanged.connect(self.inspect)
        self.query.returnPressed.connect(lambda: self.find(False))
        self.load(None)

    def load(self, project, overlay=None):
        same = project is not None and project is getattr(self, "project", None)
        previous = self.files.currentData() if same else None
        selected = self.scene.selectedItems()
        chosen = selected[0].index if same and selected else None
        self.project = project
        self.overlay = overlay
        self.details_tabs.setTabEnabled(1, overlay is not None)
        if overlay is None:
            self.details_tabs.setCurrentIndex(0)
        self.origins.clear()
        self.assets = overlay if overlay else project.assets if project else None
        self.sources_button.setText(f"Asset sources ({len(overlay.sources)})" if overlay else "Asset sources")
        self.language.blockSignals(True)
        preferred = self.language.currentData() if self.language.count() else "english"
        self.language.clear()
        if project:
            for lang in sorted(self.assets.languages, key=lambda k: (k != "english", k)):
                self.language.addItem(lang.replace("_", " ").title(), lang)
        self.language.addItem("Raw IDs", "")
        self.language.setCurrentIndex(max(0, self.language.findData(preferred or "english")))
        self.language.blockSignals(False)
        self.groups = defaultdict(list)
        self.totals = Counter()
        if project:
            for node in project.focuses:
                self.groups[node.file].append(node)
                self.totals[node.name] += 1
        self.files.blockSignals(True)
        self.files.clear()
        for path in sorted(self.groups):
            self.files.addItem(f"{path.split('/', 2)[-1]} ({len(self.groups[path])})", path)
        if previous:
            self.files.setCurrentIndex(max(0, self.files.findData(previous)))
        self.files.blockSignals(False)
        if not same:
            self.query.clear()
        self.draw()
        if chosen is not None and chosen < len(self.cards):
            self.select(chosen)

    def draw(self):
        self.scene.blockSignals(True)
        self.scene.clear()
        self.scene.blockSignals(False)
        self.cards, self.paths, self.lines = [], [], None
        self.origins.clear()
        self.source.clear()
        self.description.clear()
        self.canvas.resetTransform()
        self.canvas.scale(.8, .8)
        self.nodes = self.groups.get(self.files.currentData(), [])
        if not self.nodes:
            self.status.setText("No complete literal focus definitions in this project.")
            return
        self.coords, edges, self.warnings = layout(self.nodes, self.totals)
        cache = {}
        outgoing = Counter(a for a, b, kind in edges if kind != "exclude")
        for i, node in enumerate(self.nodes):
            card = Card(i, node, bool(self.warnings[i]), f"{outgoing[i]} dependent" + ("" if outgoing[i] == 1 else "s"))
            path = self.assets.texture(node)
            if path and path not in cache:
                image = thumbnail(self.overlay.texture_source(node) if self.overlay else self.project, path)
                cache[path] = None
                if image is not None:
                    qimage = QImage(image.tobytes(), image.width, image.height, QImage.Format_RGBA8888).copy()
                    cache[path] = QPixmap.fromImage(qimage).scaled(46, 46, Qt.KeepAspectRatio, Qt.SmoothTransformation)
            card.icon = cache.get(path)
            x, y = self.coords[i]
            card.setPos(x * 218, y * 126)
            self.scene.addItem(card)
            self.cards.append(card)
        for a, b, kind in edges:
            x, y = self.cards[a].x(), self.cards[a].y()
            u, v = self.cards[b].x(), self.cards[b].y()
            if y == v:
                path = QPainterPath()
                path.moveTo(x, y - 32)
                path.cubicTo(x, y - 70, u, v - 70, u, v - 32)
            else:
                sign = 1 if v > y else -1
                path = QPainterPath()
                path.moveTo(x, y + sign * 32)
                path.cubicTo(x, (y+v)/2, u, (y+v)/2, u, v - sign * 32)
            pen = QPen(QColor(COLORS[kind]), 2, {"exclude": Qt.DotLine,
                       "any": Qt.DashLine, "require": Qt.SolidLine}[kind])
            line = self.scene.addPath(path, pen)
            line.setZValue(-1)
            line.setAcceptedMouseButtons(Qt.NoButton)
            self.paths.append((a, b, line))
        self.scene.setSceneRect(self.scene.itemsBoundingRect().adjusted(-300, -200, 300, 200))
        self.summary = (f"{len(self.cards)} focuses · {len(edges)} in-file links · "
                        f"{sum(bool(w) for w in self.warnings)} to review · Conditional offsets are not evaluated.")
        self.status.setText(self.summary)
        self.translate_cards()
        self.select(min(range(len(self.nodes)), key=lambda i: self.coords[i][::-1]))

    def translate_cards(self):
        for card in self.cards:
            card.title, _ = self.assets.label(card.node, self.language.currentData())
            card.update()
        self.inspect()

    def showEvent(self, event):
        super().showEvent(event)
        selected = self.scene.selectedItems()
        if selected:
            self.canvas.centerOn(selected[0])

    def fit(self):
        if self.cards:
            self.canvas.fitInView(self.scene.itemsBoundingRect().adjusted(-20, -20, 20, 20), Qt.KeepAspectRatio)

    def select(self, i):
        self.scene.clearSelection()
        self.cards[i].setSelected(True)
        self.canvas.centerOn(self.cards[i])

    def find(self, review):
        if not self.cards:
            return
        selected = self.scene.selectedItems()
        start = selected[0].index + 1 if selected else 0
        term = self.query.text().strip().casefold()
        for step in range(len(self.nodes)):
            i = (start + step) % len(self.nodes)
            if (bool(self.warnings[i]) if review else term in self.nodes[i].name.casefold() or term in self.cards[i].title.casefold()):
                if self.canvas.transform().m11() < .6:
                    self.canvas.resetTransform()
                    self.canvas.scale(.8, .8)
                self.select(i)
                return
        self.status.setText("No review flags in this file." if review else "No matching name or ID in this file.")

    def inspect(self):
        selected = self.scene.selectedItems()
        i = selected[0].index if selected else None
        for a, b, path in self.paths:
            path.setOpacity(1 if i is None or i in (a, b) else .24)
        if i is None:
            self.origins.clear()
            self.description.clear()
            self.source.clear()
            return
        node = self.nodes[i]
        title, desc = self.assets.label(node, self.language.currentData())
        icon = node.attrs.get("icon", "No static icon")
        if node.attrs.get("fallback_icon") == icon:
            icon += " (script fallback, conditions not evaluated)"
        if not self.cards[i].icon:
            icon += " (unavailable)"
        if self.overlay:
            self.origins.setPlainText(self.overlay.provenance(node, self.language.currentData()))
        self.description.setPlainText(title + "\n\n" + (desc or "No description in this language.")
                                      + "\n\n" + icon)
        self.status.setText(self.summary)
        info = [node.name + "   /   " + node.file + f":{node.line}", *self.warnings[i]]
        try:
            if self.lines is None:
                data = source_text(read_source(self.project.root, node.file))
                self.lines = data.replace("\r\n", "\n").replace("\r", "\n").split("\n")
            info.extend(f"{n:>6}  {s}" for n, s in enumerate(
                self.lines[node.line-1:node.end], node.line))
        except (ValueError, OSError) as exc:
            info.append(str(exc))
        self.source.setPlainText("\n".join(info))

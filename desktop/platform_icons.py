"""Render the same platform SVG shapes and brand colours as the Decky UI."""

import json
from pathlib import Path
from xml.etree import ElementTree as ET

from PySide6.QtCore import QRectF, QSize, Qt
from PySide6.QtGui import QColor, QFontMetrics, QIcon, QPainterPath, QPixmap
from PySide6.QtWidgets import QStyle, QStyledItemDelegate, QStyleOptionViewItem


BRANDS = json.loads((Path(__file__).resolve().parents[1] / "src/assets/platform-icons.json").read_text("utf-8"))
TRACK_ROLE = Qt.ItemDataRole.UserRole + 1


def platform_icons(override):
    icons = {}
    for source, brand in BRANDS.items():
        color = override or brand["color"]
        svg = ET.Element("svg", xmlns="http://www.w3.org/2000/svg", width="96", height="96",
                         viewBox="0 0 24 24", fill="none", stroke=color,
                         **{"stroke-width": "1.7", "stroke-linecap": "round", "stroke-linejoin": "round"})
        for shape in brand["shapes"]:
            attrs = {key.replace("strokeWidth", "stroke-width"): color if value == "currentColor" else value
                     for key, value in shape.items() if key != "tag"}
            ET.SubElement(svg, shape["tag"], attrs)
        pixmap = QPixmap()
        if pixmap.loadFromData(ET.tostring(svg), "SVG"):
            icons[source] = pixmap
    return icons


def draw_artist(painter, rect, icons, text, *, centered=False):
    metrics = QFontMetrics(painter.font())
    size = min(rect.height(), metrics.height() + 3)
    span = (size + 4) * len(icons) - 4 if icons else 0
    gap = 7 if icons and text else 0
    label = metrics.elidedText(text, Qt.TextElideMode.ElideRight, max(0, int(rect.width() - span - gap)))
    x = rect.left()
    if centered:
        x += (rect.width() - span - gap - metrics.horizontalAdvance(label)) / 2
    for icon in icons:
        target = QRectF(x, rect.center().y() - size / 2, size, size)
        painter.drawPixmap(target, icon, QRectF(icon.rect()))
        x += size + 4
    x += gap - (4 if icons else 0)
    painter.drawText(QRectF(x, rect.top(), max(0, rect.right() - x), rect.height()),
                     Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, label)


class TrackDelegate(QStyledItemDelegate):
    """Paint only visible tracks, keeping native selection, keyboard focus and cover art."""

    def __init__(self, view, icons):
        super().__init__(view)
        self.icons = icons
        self.current = -1
        self.placeholder = QIcon()
        self.accent = QColor("#a1f7d5")

    def sizeHint(self, option, index):
        return QSize(0, 2 * option.fontMetrics.height() + 27)

    def paint(self, painter, option, index):
        track = index.data(TRACK_ROLE)
        if not track:
            return super().paint(painter, option, index)
        title, artist, sources, duration = track
        active = index.row() == self.current
        opt = QStyleOptionViewItem(option)
        self.initStyleOption(opt, index)
        opt.text = ""
        opt.features &= ~QStyleOptionViewItem.ViewItemFeature.HasDecoration
        opt.widget.style().drawControl(QStyle.ControlElement.CE_ItemViewItem, opt, painter, opt.widget)
        painter.save()
        painter.setClipRect(option.rect)
        painter.setRenderHint(painter.RenderHint.SmoothPixmapTransform)
        painter.setRenderHint(painter.RenderHint.Antialiasing)
        rect = QRectF(option.rect).adjusted(10, 8, -12, -8)
        edge = int(rect.height())
        art = QRectF(rect.left(), rect.top(), edge, edge)
        painter.save()
        path = QPainterPath()
        path.addRoundedRect(art, 8, 8)
        painter.setClipPath(path)
        if not opt.icon.isNull():
            opt.icon.paint(painter, art.toRect())
        else:
            painter.fillRect(art, QColor("#273446"))
            self.placeholder.paint(painter, art.adjusted(12, 12, -12, -12).toRect())
        painter.restore()
        rect.adjust(edge + 13, 0, 0, 0)
        font = opt.font
        font.setPixelSize(13)
        painter.setFont(font)
        if duration and rect.width() > 270:
            painter.setPen(QColor("#9aaac1"))
            painter.drawText(rect, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, duration)
            rect.adjust(0, 0, -58, 0)
        font.setPixelSize(15)
        font.setBold(True)
        painter.setFont(font)
        painter.setPen(self.accent if active else QColor("#f4f6ff"))
        text = QFontMetrics(font).elidedText(title, Qt.TextElideMode.ElideRight, max(0, int(rect.width())))
        rect.setHeight(rect.height() / 2)
        painter.drawText(rect, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, text)
        font.setPixelSize(13)
        font.setBold(False)
        painter.setFont(font)
        painter.setPen(QColor("#acb9cc"))
        images = [self.icons[key] for key in sources if key in self.icons]
        detail = " · ".join(filter(None, [*(key for key in sources if key not in self.icons), artist]))
        draw_artist(painter, rect.translated(0, rect.height() + 2), images, detail)
        painter.restore()

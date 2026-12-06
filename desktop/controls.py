"""Desktop transport icons and click-to-seek sliders."""

from PySide6.QtCore import QEvent, QSize, Qt
from PySide6.QtGui import QIcon, QPixmap
from PySide6.QtWidgets import QApplication, QListWidget, QScroller, QSlider, QStyle, QStyleOptionSlider


PATHS = {
    "play": "M7 4L20 12 7 20Z",
    "pause": "M6 5H9V19H6ZM15 5H18V19H15Z",
    "previous": "M5 5V19M19 5L8 12 19 19Z",
    "next": "M19 5V19M5 5L16 12 5 19Z",
    "order": "M4 6H20M4 12H14M4 18H10M15 15L19 18 15 21Z",
    "repeat-one": "M5 8a4 4 0 0 1 4-4h10m-3-3 3 3-3 3M19 16a4 4 0 0 1-4 4H5m3-3-3 3 3 3M10 11l2-2v6m-2 0h4",
    "shuffle": "M3 6h3c4 0 6 12 11 12h4m-3-3 3 3-3 3M3 18h3c4 0 6-12 11-12h4m-3-3 3 3-3 3",
    "expand": "M4 9V4H9M15 4H20V9M20 15V20H15M9 20H4V15",
    "back": "M19 12H5M12 5L5 12 12 19",
    "volume": "M3 9H7L12 5V19L7 15H3ZM15 9Q18 12 15 15M18 6Q24 12 18 18",
    "mute": "M3 9H7L12 5V19L7 15H3ZM16 10L21 15M21 10L16 15",
    "refresh": "M20 10A8 8 0 1 0 19 16M20 4V10H14",
    "search": "M16 16L21 21M18 10.5A7.5 7.5 0 1 1 3 10.5A7.5 7.5 0 1 1 18 10.5",
    "settings": "M4 7H9M13 7H20M4 17H13M17 17H20M9 4V10M15 14V20",
    "note": "M10 17V6L20 4V15M10 9L20 7M10 17a3.5 2.6 0 1 1-7 0a3.5 2.6 0 1 1 7 0M20 15a3.5 2.6 0 1 1-7 0a3.5 2.6 0 1 1 7 0",
}


def symbol(name, color):
    fill = color if name in ("play", "pause", "previous", "next") else "none"
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" width="72" height="72" viewBox="0 0 24 24">'
           f'<path d="{PATHS[name]}" stroke="{color}" fill="{fill}" stroke-width="1.9" '
           'stroke-linejoin="round" stroke-linecap="round"/></svg>')
    pixmap = QPixmap()
    pixmap.loadFromData(svg.encode(), "SVG")
    return QIcon(pixmap)


def set_symbol(button, name, color, label, size=20):
    button.setIcon(symbol(name, color))
    button.setIconSize(QSize(size, size))
    button.setToolTip(label)
    button.setAccessibleName(label)
    button.setCursor(Qt.CursorShape.PointingHandCursor)


class PositionSlider(QSlider):
    def __init__(self):
        super().__init__(Qt.Orientation.Horizontal)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            opt = QStyleOptionSlider()
            self.initStyleOption(opt)
            handle = self.style().subControlRect(QStyle.ComplexControl.CC_Slider, opt,
                                                 QStyle.SubControl.SC_SliderHandle, self)
            if not handle.contains(event.position().toPoint()):
                pos = QStyle.sliderValueFromPosition(self.minimum(), self.maximum(),
                                                     round(event.position().x()) - handle.width() // 2,
                                                     max(1, self.width() - handle.width()), opt.upsideDown)
                self.setSliderDown(True)
                self.setSliderPosition(pos)
        super().mousePressEvent(event)


class TrackList(QListWidget):
    """A touch tap activates a row. A drag scrolls without activating a track."""

    def __init__(self):
        super().__init__()
        self.touch_start = None
        self.touch_moved = False
        self.viewport().setAttribute(Qt.WidgetAttribute.WA_AcceptTouchEvents)

    def viewportEvent(self, event):
        kind = event.type()
        if kind not in (QEvent.Type.TouchBegin, QEvent.Type.TouchUpdate, QEvent.Type.TouchEnd, QEvent.Type.TouchCancel):
            return super().viewportEvent(event)
        scroller = QScroller.scroller(self.viewport())
        points = event.points()
        if kind == QEvent.Type.TouchCancel or len(points) != 1:
            self.touch_start = None
            scroller.stop()
        else:
            pos = points[0].position()
            stamp = event.timestamp()
            if kind == QEvent.Type.TouchBegin:
                self.touch_start = pos
                self.touch_moved = scroller.state() == QScroller.State.Scrolling
                scroller.handleInput(QScroller.Input.InputPress, pos, stamp)
            elif self.touch_start is not None:
                if (pos - self.touch_start).manhattanLength() >= QApplication.startDragDistance():
                    self.touch_moved = True
                if kind == QEvent.Type.TouchUpdate:
                    scroller.handleInput(QScroller.Input.InputMove, pos, stamp)
                else:
                    scroller.handleInput(QScroller.Input.InputRelease, pos, stamp)
                    self.touch_start = None
                    if not self.touch_moved and (item := self.itemAt(pos.toPoint())):
                        self.setCurrentItem(item)
                        self.itemActivated.emit(item)
        event.accept()
        return True

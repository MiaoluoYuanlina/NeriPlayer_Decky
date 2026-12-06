"""Animated, scalable artwork and lyrics for the desktop full-screen player."""

from math import cos, exp, pi, sin, sqrt
from random import uniform

from PySide6.QtCore import QEasingCurve, QElapsedTimer, QPointF, QRectF, Qt, QTimer, QVariantAnimation
from PySide6.QtGui import (
    QColor, QConicalGradient, QFontMetrics, QPainter, QPainterPath, QPen, QPixmap, QRadialGradient, QTextOption,
)
from PySide6.QtMultimedia import QAudioFormat
from PySide6.QtWidgets import QApplication, QWidget

from desktop.platform_icons import draw_artist


def blend(a, b, weight):
    return QColor.fromRgbF(*(x + (y - x) * weight for x, y in zip(a.getRgbF()[:3], b.getRgbF()[:3])))


def crop_square(image):
    edge = min(image.width(), image.height())
    return image.copy((image.width() - edge) // 2, (image.height() - edge) // 2, edge, edge)


def cover_lights(cover, fallback):
    # Downsampling averages a small area around each point, avoiding single-pixel noise.
    sample = None if cover.isNull() else cover.toImage().scaled(
        16, 16, Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation)
    lights = []
    for x, y in ((0.18, 0.19), (0.82, 0.19), (0.18, 0.81), (0.82, 0.81), (0.5, 0.5)):
        x, y = x + uniform(-0.11, 0.11), y + uniform(-0.11, 0.11)
        color = sample.pixelColor(int(x * 16), int(y * 16)) if sample else fallback
        tint = blend(fallback, color, color.alphaF())
        lights.append((tint, x, y, uniform(0.37, 0.64), uniform(0.42, 0.76), uniform(0, 2 * pi)))
    return lights


class AudioBands:
    """Split the mono PCM tap into bass, mid and treble without an FFT dependency."""
    def __init__(self):
        self.low = self.upper = 0.0
        self.levels = (0.0, 0.0, 0.0)
        self.average = self.attack = 0.0
        self.last_buffer = QElapsedTimer()

    def feed(self, buffer):
        fmt = buffer.format()
        if (not buffer.isValid() or fmt.sampleFormat() != QAudioFormat.SampleFormat.Int16
                or fmt.channelCount() != 1 or fmt.sampleRate() <= 0):
            return
        samples = buffer.constData().cast("h")
        if not samples:
            return
        slow = 1 - exp(-2 * pi * 220 / fmt.sampleRate())
        fast = 1 - exp(-2 * pi * 1600 / fmt.sampleRate())
        low, upper = self.low, self.upper
        bass = mid = treble = 0.0
        for sample in samples:
            low += slow * (sample - low)
            upper += fast * (sample - upper)
            bass += low * low
            mid += (upper - low) ** 2
            treble += (sample - upper) ** 2
        self.low, self.upper = low, upper
        self.levels = tuple(min(1, sqrt(power / len(samples)) / 7500) for power in (bass, mid, treble))
        # Accumulate onsets between paints. A sustained note should flow, not keep flashing.
        bass, mid, treble = self.levels
        loudness = 0.65 * bass + 0.55 * mid + 0.38 * treble
        self.attack = max(self.attack, min(1, (loudness - self.average) * 3.8))
        self.average += (loudness - self.average) * (1 - exp(-len(samples) / (fmt.sampleRate() * 0.115)))
        self.last_buffer.start()


class ImmersiveView(QWidget):
    def __init__(self):
        super().__init__()
        self.setAccessibleName("沉浸播放")
        self.setMouseTracking(True)
        self.accent = QColor("#a1f7d5")
        self.record = QColor(self.accent)
        self.cover = QPixmap()
        self.logo = QPixmap()
        self.lights = cover_lights(self.cover, self.accent)
        self.background = QPixmap(256, 160)
        self.bands = AudioBands()
        self.phase = self.energy = self.beat = 0.0
        self.render_background()
        self.title, self.artist = "", ""
        self.platform_icon = None
        self.rows = []
        self.line = -1
        self.playing = False
        self.angle = 0.0
        self.progress = 0.0
        self.control_progress = 1.0
        self.lyric_offset = 0.0
        self.controls = None
        self.close_callback = None

        self.transition = self.animation(280, self.set_transition)
        self.transition.finished.connect(self.transition_finished)
        self.control_motion = self.animation(230, self.set_control_progress)
        self.lyric_motion = self.animation(410, self.set_lyric_offset)
        self.idle = QTimer(self)
        self.idle.setSingleShot(True)
        self.idle.setInterval(4000)
        self.idle.timeout.connect(self.hide_idle_controls)
        self.rotation_clock = QElapsedTimer()
        self.rotation = QTimer(self)
        self.rotation.setInterval(40)
        self.rotation.timeout.connect(self.rotate)

    def animation(self, milliseconds, update):
        animation = QVariantAnimation(self)
        animation.setDuration(milliseconds)
        animation.setEasingCurve(QEasingCurve.Type.OutCubic)
        animation.valueChanged.connect(update)
        return animation

    @staticmethod
    def animate(animation, current, target):
        animation.stop()
        animation.setStartValue(float(current))
        animation.setEndValue(float(target))
        animation.start()

    def set_theme(self, accent, record, logo):
        self.accent, self.record, self.logo = accent, record, logo
        if self.cover.isNull():
            self.lights = cover_lights(self.cover, accent)
            self.render_background()
        self.update()

    def set_track(self, title, artist, platform_icon=None):
        self.title, self.artist = title, artist
        self.platform_icon = platform_icon
        self.update()

    def set_cover(self, cover):
        self.cover = cover
        self.lights = cover_lights(cover, self.accent)
        self.bands = AudioBands()
        self.phase = self.energy = self.beat = 0.0
        self.render_background()
        self.angle = 0.0
        self.update()

    def set_lyrics(self, rows, line):
        if self.rows is rows and self.line == line:
            return
        old = self.line
        same_track = self.rows is rows
        self.rows, self.line = rows, line
        if same_track and self.isVisible():
            offset = max(0, line) - max(0, old) + self.lyric_offset
            self.animate(self.lyric_motion, max(-3, min(3, offset)), 0)
        else:
            self.lyric_motion.stop()
            self.set_lyric_offset(0)

    def set_lyric_offset(self, offset):
        self.lyric_offset = offset
        self.update()

    def enter(self, controls):
        self.controls = controls
        controls.setParent(self)
        for widget in [controls, *controls.findChildren(QWidget)]:
            widget.setMouseTracking(True)
        self.control_motion.stop()
        self.set_control_progress(1)
        self.close_callback = None
        self.animate(self.transition, 0, 1)
        self.wake_controls()

    def leave(self, callback):
        if self.close_callback is None:
            self.close_callback = callback
            self.idle.stop()
            self.animate(self.transition, self.progress, 0)
            self.animate(self.control_motion, self.control_progress, 0)

    def transition_finished(self):
        if self.close_callback is not None:
            callback, self.close_callback = self.close_callback, None
            self.controls = None
            callback()

    def set_transition(self, progress):
        self.progress = progress
        self.update()

    def set_control_progress(self, progress):
        self.control_progress = progress
        self.position_controls()
        self.update()

    def position_controls(self):
        if self.controls is None:
            return
        width = min(920, self.width() - 44)
        height = self.controls.sizeHint().height()
        y = self.height() + 4 - (height + 24) * self.control_progress
        self.controls.setGeometry((self.width() - width) // 2, int(y), width, height)
        self.controls.setVisible(self.control_progress > 0)

    def wake_controls(self):
        if self.close_callback is not None:
            return
        if self.control_motion.endValue() != 1 and (self.control_progress < 1 or self.control_motion.endValue() == 0):
            self.animate(self.control_motion, self.control_progress, 1)
        self.idle.start()

    def hide_idle_controls(self):
        if QApplication.mouseButtons() != Qt.MouseButton.NoButton:
            self.idle.start()
        else:
            self.animate(self.control_motion, self.control_progress, 0)

    def resizeEvent(self, event):
        self.position_controls()
        super().resizeEvent(event)

    def showEvent(self, event):
        self.sync_rotation()
        self.wake_controls()
        super().showEvent(event)

    def hideEvent(self, event):
        self.idle.stop()
        self.rotation.stop()
        self.bands = AudioBands()
        super().hideEvent(event)

    def set_playing(self, playing):
        self.playing = playing
        self.sync_rotation()

    def sync_rotation(self):
        if self.playing and self.isVisible():
            self.rotation_clock.start()
            self.rotation.start()
        else:
            self.rotation.stop()
            self.bands = AudioBands()

    def analyze_audio(self, buffer):
        if self.rotation.isActive():
            self.bands.feed(buffer)

    def rotate(self):
        dt = min(0.12, self.rotation_clock.restart() / 1000)
        self.angle = (self.angle + dt * 15) % 360
        clock = self.bands.last_buffer
        target = 0.0
        if clock.isValid() and clock.elapsed() < 220:
            bass, mid, treble = self.bands.levels
            target = min(1, (0.28 * bass + 0.68 * mid + 1.55 * treble) ** 0.78)
        if target > 0.002 or self.energy > 0.002 or self.beat > 0.002:
            self.energy += (target - self.energy) * (1 - exp(-dt * (16 if target > self.energy else 5)))
            self.beat += (self.bands.attack - self.beat) * (1 - exp(-dt * (24 if self.bands.attack > self.beat else 8.5)))
            self.bands.attack = 0
            self.phase += dt * (self.energy * 2.45 + self.beat * 0.6)
            self.render_background()
        self.update()

    def render_background(self):
        # Composite at low resolution. Smooth scaling keeps the soft gradients cheap on Deck.
        self.background.fill(QColor("#10141c"))
        painter = QPainter(self.background)
        painter.scale(self.background.width(), self.background.height())
        for index, (color, x, y, rx, ry, seed) in enumerate(self.lights):
            t = seed + self.phase * (0.7 + index * 0.15)
            pulse = 1 + self.energy * 0.26 * cos(seed + self.phase) + 0.36 * self.beat
            painter.save()
            drift = 0.21 + 0.065 * self.energy
            painter.translate(x + drift * sin(t), y + drift * cos(t * 1.3))
            painter.rotate(36 * sin(t * 0.8))
            painter.scale(rx * pulse, ry * pulse)
            spot = QRadialGradient(QPointF(), 1)
            tint = blend(color, self.accent, max(0, 0.24 - color.lightnessF()))
            for stop, alpha in ((0, 158 + 40 * self.energy + 32 * self.beat), (0.48, 85 + 37 * self.beat), (1, 0)):
                tint.setAlpha(int(alpha))
                spot.setColorAt(stop, tint)
            painter.fillRect(QRectF(-1, -1, 2, 2), spot)
            painter.restore()
        painter.fillRect(QRectF(0, 0, 1, 1), QColor(6, 9, 20, 70))
        painter.end()

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        width, height = self.width(), self.height()
        painter.fillRect(self.rect(), QColor("#10141c"))
        if not self.progress:
            return
        painter.setOpacity(self.progress)
        painter.drawPixmap(self.rect(), self.background)
        panel_height = self.controls.sizeHint().height() + 20 if self.controls else 100
        body_height = max(1, height - panel_height * self.control_progress)
        diameter = min(width * 0.40, body_height * 0.65)
        shift = 56 * (1 - self.progress)
        center = QPointF(width * 0.265 - shift, body_height * 0.43)
        self.draw_record(painter, center, diameter)
        self.draw_caption(painter, center, diameter, width, body_height)
        self.draw_lyrics(painter, width, body_height, shift)

    def draw_record(self, painter, center, diameter):
        radius = diameter / 2
        halo = radius * (1.32 + self.energy * 0.12 + self.beat * 0.30)
        glow = QRadialGradient(center, halo)
        bright = QColor(self.record)
        bright.setAlpha(int(80 + self.energy * 35 + self.beat * 67))
        clear = QColor(bright)
        clear.setAlpha(0)
        glow.setColorAt(0.84 * radius / halo, bright)
        glow.setColorAt(1, clear)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(glow)
        painter.drawEllipse(center, halo, halo)

        painter.save()
        painter.translate(center)
        painter.rotate(self.angle)
        record = QConicalGradient(QPointF(), 15)
        for stop, shade in ((0, 0.40), (0.16, 0.16), (0.32, 0.46), (0.48, 0.12),
                            (0.68, 0.39), (0.86, 0.10), (1, 0.40)):
            record.setColorAt(stop, blend(self.record, QColor("#100f17"), shade))
        painter.setBrush(record)
        painter.drawEllipse(QPointF(), radius, radius)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        for ring in range(16):
            edge = radius * (0.68 + ring * 0.019)
            stroke = QColor("#180f20" if ring % 3 else "#ffffff")
            stroke.setAlpha(42 if ring % 3 else 53)
            painter.setPen(QPen(stroke, 0.9))
            painter.drawEllipse(QPointF(), edge, edge)
        edge = radius * 0.66
        target = QRectF(-edge, -edge, edge * 2, edge * 2)
        path = QPainterPath()
        path.addEllipse(target)
        painter.setClipPath(path)
        if not self.cover.isNull():
            painter.drawPixmap(target, self.cover, QRectF(self.cover.rect()))
        elif not self.logo.isNull():
            painter.fillRect(target, QColor("#202532"))
            scale = edge * 1.15 / max(self.logo.width(), self.logo.height())
            w, h = self.logo.width() * scale, self.logo.height() * scale
            painter.drawPixmap(QRectF(-w / 2, -h / 2, w, h), self.logo, QRectF(self.logo.rect()))
        painter.restore()

    def draw_caption(self, painter, center, diameter, width, height):
        font = self.font()
        font.setPixelSize(max(19, int(height * 0.047)))
        font.setBold(True)
        painter.setFont(font)
        caption = QRectF(center.x() - width * 0.203, center.y() + diameter / 2 + 16, width * 0.406, 48)
        title = QFontMetrics(font).elidedText(self.title or "未播放曲目", Qt.TextElideMode.ElideRight, int(caption.width()))
        painter.setPen(QColor("#f5f5fc"))
        painter.drawText(caption, Qt.AlignmentFlag.AlignCenter, title)
        font.setPixelSize(max(13, int(height * 0.027)))
        font.setBold(False)
        painter.setFont(font)
        painter.setPen(QColor("#b7bfd2"))
        draw_artist(painter, caption.translated(0, 41), [self.platform_icon] if self.platform_icon else [],
                    self.artist, centered=True)

    def draw_lyrics(self, painter, width, height, shift):
        x, text_width = width * 0.51 + shift, width * 0.45
        center = height * 0.49
        if not self.rows:
            painter.setPen(QColor("#b7bfd2"))
            painter.drawText(QRectF(x, center - 25, text_width, 50), Qt.AlignmentFlag.AlignCenter,
                             "暂无歌词" if self.title else "")
            return
        # Keep wrapping stable as the active line grows. Interpolate between the measured
        # row centres so translations and long lyrics scroll without colliding.
        cursor = min(len(self.rows) - 1, max(0, max(0, self.line) - self.lyric_offset))
        anchor = int(cursor)
        font = self.font()
        font.setPixelSize(min(42, max(19, int(height * 0.049))))
        font.setWeight(font.Weight.DemiBold)
        painter.setFont(font)
        option = QTextOption(Qt.AlignmentFlag.AlignCenter)
        option.setWrapMode(QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere)
        line_height = QFontMetrics(font).height()
        bounds = QRectF(0, 0, text_width, 10000)
        rows = {}
        top = 0
        for i in range(max(0, anchor - 5), min(len(self.rows), anchor + 7)):
            text = self.rows[i]["text"]
            emphasis = max(0, 1 - abs(i - cursor))
            scale = 0.76 + 0.24 * emphasis
            h = max(line_height, painter.boundingRect(bounds, text, option).height()) + 4
            rows[i] = (top + h * scale / 2, h, scale, emphasis, text)
            top += h * scale + height * 0.035
        origin = rows[anchor][0]
        if anchor + 1 in rows:
            origin += (rows[anchor + 1][0] - origin) * (cursor - anchor)
        active = blend(self.accent, QColor("#ffffff"), 0.65)
        painter.save()
        painter.setClipRect(QRectF(x, 0, text_width, height))
        for pos, h, scale, emphasis, text in rows.values():
            offset = pos - origin
            fade = max(0, 1 - (abs(offset) / (height * 0.45)) ** 1.6)
            if not fade:
                continue
            painter.save()
            painter.translate(x + text_width / 2, center + offset)
            painter.scale(scale, scale)
            painter.setOpacity(self.progress * fade * (0.64 + 0.36 * emphasis))
            painter.setPen(blend(QColor("#ecedf6"), active, emphasis))
            painter.drawText(QRectF(-text_width / 2, -h / 2, text_width, h), text, option)
            painter.restore()
        painter.restore()

"""NeriPlayer window and system tray for SteamOS Desktop Mode."""

import argparse
import asyncio
from bisect import bisect_right
from collections import OrderedDict
from concurrent.futures import CancelledError
from hashlib import sha256
import json
from pathlib import Path
from random import choice
import sys
from threading import Thread

from PySide6.QtCore import QEvent, QLockFile, QObject, QPoint, QRectF, QSettings, QSize, QStandardPaths, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QColor, QIcon, QImage, QKeySequence, QPainter, QPainterPath, QPixmap, QShortcut
from PySide6.QtMultimedia import QAudioBufferOutput, QAudioFormat, QAudioOutput, QMediaPlayer
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWidgets import (
    QApplication, QComboBox, QDialog, QFormLayout, QFrame, QHBoxLayout, QLabel, QLineEdit,
    QListWidget, QListWidgetItem, QMainWindow, QMenu, QMessageBox, QPushButton, QSlider,
    QStackedWidget, QSystemTrayIcon, QTabWidget, QVBoxLayout, QWidget,
)

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from main import (
    COMBINED_SEARCH, PLATFORM_NAMES, SEARCH_PLATFORMS, Plugin, RelayError,
    download_artwork, read_lan_settings, read_settings, save_json, save_settings,
)
from desktop.immersive import ImmersiveView, blend, crop_square
from desktop.platform_icons import TRACK_ROLE, TrackDelegate, platform_icons
from desktop.controls import PositionSlider, TrackList, set_symbol, symbol


APP_ID = "io.github.miaoluoyuanlina.NeriPlayerDecky"
APP_TITLE = "音理音理!"
PLATFORMS = {**PLATFORM_NAMES, "netease": "网易云音乐", "spotify": "Spotify", "qishui": "汽水音乐"}
ICON = ROOT / "src/assets/neriplayer-logo.svg"
COVER_SIZE = 244
PLAY_MODES = (("order", "顺序播放"), ("repeat-one", "单曲循环"), ("shuffle", "随机播放"))


def plain_label(text="", role=""):
    label = QLabel(text)
    label.setTextFormat(Qt.TextFormat.PlainText)
    if role:
        label.setObjectName(role)
    return label


def format_time(ms):
    seconds = ms // 1000
    return f"{seconds // 60}:{seconds % 60:02d}"


def track_platforms(track):
    return list(track.get("sources") or {track["platform"]: track})


class RelayWorker(QObject):
    completed = Signal(object, object, object)

    def __init__(self, settings_dir, parent):
        super().__init__(parent)
        self.backend = Plugin(settings_dir)
        self.images = OrderedDict()
        self.image_bytes = 0
        self.fetching = {}
        self.loop = asyncio.new_event_loop()
        self.thread = Thread(target=self.loop.run_forever, daemon=True)
        self.thread.start()
        self.completed.connect(self.deliver, Qt.ConnectionType.QueuedConnection)
        self.closed = False

    def submit(self, operation, success, failure):
        future = asyncio.run_coroutine_threadsafe(operation, self.loop)
        future.add_done_callback(lambda result: self.completed.emit(result, success, failure)
                                 if not self.closed else None)

    def deliver(self, future, success, failure):
        try:
            result = future.result()
        except CancelledError:
            return
        except RelayError as error:
            failure(str(error))
        except Exception:
            failure("操作失败，请检查中转连接后重试。")
        else:
            success(result)

    async def start(self):
        await self.backend._main()
        status = await self.backend.status()
        playlist = self.backend.playlist
        error = status["lanError"]
        if status["configured"] and status["connectionMode"] == "manual":
            try:
                playlist = await self.backend.get_playlist()
            except RelayError as exc:
                error = str(exc)
        return status, playlist, error

    async def reconnect(self, mode, address, key):
        if mode == "lan":
            playlist = await self.backend.connect_lan(key or "")
        else:
            playlist = await self.backend.set_connection(address, key)
        return await self.backend.status(), playlist, ""

    async def artwork(self, revision, index, platform):
        config = self.backend.config
        generation = self.backend.generation
        queue = self.backend.find_queue(revision)
        if not config or not queue:
            return None
        track = self.backend.queue_track(queue, index, platform)
        if not track:
            return None
        # Known URLs need not wait for another album's metadata lookup.
        url = track.get("cover") or await self.backend.get_artwork(revision, index, platform)
        if not url or generation != self.backend.generation:
            return None
        key = generation, platform, url
        if key in self.images:
            self.images.move_to_end(key)
            return self.images[key]
        if key not in self.fetching:
            async def fetch():
                try:
                    data = await asyncio.to_thread(download_artwork, config, platform, url)
                    if data and generation == self.backend.generation:
                        self.images[key] = data
                        self.image_bytes += len(data)
                        while self.image_bytes > 12 * 1024 * 1024 or len(self.images) > 100:
                            self.image_bytes -= len(self.images.popitem(last=False)[1])
                        return data
                finally:
                    self.fetching.pop(key, None)
            self.fetching[key] = asyncio.create_task(fetch())
        return await asyncio.shield(self.fetching[key])

    async def thumbnail(self, revision, index, sources):
        def decode(data):
            image = QImage.fromData(data)
            if not image.isNull():
                return crop_square(image).scaled(96, 96, Qt.AspectRatioMode.IgnoreAspectRatio,
                                                 Qt.TransformationMode.SmoothTransformation)
        for platform in sources:
            try:
                data = await self.artwork(revision, index, platform)
                if data and (image := await asyncio.to_thread(decode, data)):
                    return image
            except (RelayError, OSError, ValueError):
                continue
        return None

    def close(self):
        self.closed = True

        async def shutdown():
            pending = asyncio.all_tasks() - {asyncio.current_task()}
            for task in pending:
                task.cancel()
            await asyncio.gather(*pending, return_exceptions=True)
            await self.backend._unload()

        future = asyncio.run_coroutine_threadsafe(shutdown(), self.loop)
        future.add_done_callback(lambda _: self.loop.call_soon_threadsafe(self.loop.stop))
        self.thread.join(timeout=0.9)
        if not self.thread.is_alive():
            self.loop.close()


class DesktopPlayer(QMainWindow):
    def __init__(self, directory, appearance_file=None):
        super().__init__()
        self.setWindowTitle(APP_TITLE)
        self.setMinimumSize(750, 510)
        self.resize(1020, 660)
        self.settings = QSettings(str(directory / "desktop.ini"), QSettings.Format.IniFormat)
        self.play_mode = self.settings.value("playMode", 0, type=int) % len(PLAY_MODES)
        self.shuffle_history = []
        self.shuffle_seen = set()
        self.relay = RelayWorker(directory, self)
        self.media = QMediaPlayer(self)
        self.apply_repeat_mode()
        self.audio = QAudioOutput(self)
        self.media.setAudioOutput(self.audio)
        self.appearance_file = appearance_file
        self.appearance = None
        self.platform_icons = {}
        self.cover_bitmap = QPixmap()
        self.immersive = ImmersiveView()
        analysis_format = QAudioFormat()
        analysis_format.setSampleRate(16000)
        analysis_format.setChannelCount(1)
        analysis_format.setSampleFormat(QAudioFormat.SampleFormat.Int16)
        self.audio_probe = QAudioBufferOutput(analysis_format, self)
        self.audio_probe.audioBufferReceived.connect(self.immersive.analyze_audio, Qt.ConnectionType.QueuedConnection)
        self.media.setAudioBufferOutput(self.audio_probe)
        self.pointer_position = None
        self.shared = None
        self.results = None
        self.playing_queue = None
        self.index = -1
        self.source = None
        self.selection = 0
        self.loading = False
        self.lyrics = []
        self.lyric_times = []
        self.thumbnail_timer = QTimer(self)
        self.thumbnail_timer.setSingleShot(True)
        self.thumbnail_timer.timeout.connect(self.load_visible_covers)
        self.thumbnail_jobs = set()
        self.thumbnail_misses = {}
        self.build_window()
        self.build_tray()
        self.update_theme()
        if appearance_file:
            self.theme_timer = QTimer(self)
            self.theme_timer.timeout.connect(self.update_theme)
            self.theme_timer.start(1500)
        QShortcut(QKeySequence("F11"), self, activated=self.toggle_immersive)
        QShortcut(QKeySequence("Esc"), self, activated=self.close_immersive)
        QApplication.instance().installEventFilter(self)
        self.media.positionChanged.connect(self.update_position)
        self.media.durationChanged.connect(self.update_duration)
        self.media.playbackStateChanged.connect(self.update_play_button)
        self.media.mediaStatusChanged.connect(self.media_status_changed)
        self.media.errorOccurred.connect(self.media_error)
        self.set_volume(self.volume.value())
        self.set_library_busy(True)
        self.relay.submit(self.relay.start(), self.connected, self.library_error)

    def build_window(self):
        self.pages = QStackedWidget()
        self.setCentralWidget(self.pages)
        self.normal = QWidget()
        self.pages.addWidget(self.normal)
        self.pages.addWidget(self.immersive)
        page = self.normal_layout = QVBoxLayout(self.normal)
        page.setContentsMargins(21, 17, 21, 17)
        page.setSpacing(12)

        header = QHBoxLayout()
        self.logo = QLabel()
        header.addWidget(self.logo)
        header.addWidget(plain_label(APP_TITLE, "brand"))
        header.addStretch(1)
        self.connection_text = plain_label("读取连接设置…", "muted")
        self.connection_text.setMaximumWidth(390)
        header.addWidget(self.connection_text)
        self.connection_button = QPushButton("连接设置")
        header.addWidget(self.connection_button)
        self.immersive_button = QPushButton("大屏模式")
        self.immersive_button.clicked.connect(self.toggle_immersive)
        header.addWidget(self.immersive_button)
        page.addLayout(header)

        self.connection_panel = QDialog(self)
        self.connection_panel.setWindowTitle("连接设置")
        self.connection_panel.setMinimumWidth(430)
        setup = QFormLayout(self.connection_panel)
        setup.setContentsMargins(22, 22, 22, 22)
        setup.setSpacing(12)
        self.mode = QComboBox()
        self.mode.addItems(["手动配置", "局域网发现"])
        self.address = QLineEdit()
        self.address.setPlaceholderText("https://你的中转服务器")
        self.address.setMaxLength(512)
        self.key = QLineEdit()
        self.key.setEchoMode(QLineEdit.EchoMode.Password)
        self.key.setMaxLength(512)
        self.connect_button = QPushButton("连接服务器")
        self.connect_button.setObjectName("accent")
        self.connection_notice = plain_label("", "notice")
        self.connection_notice.setWordWrap(True)
        self.connection_notice.hide()
        self.connect_button.clicked.connect(self.connect_relay)
        self.key.returnPressed.connect(self.connect_relay)
        setup.addRow("连接方式", self.mode)
        setup.addRow("中转地址", self.address)
        setup.addRow("密钥", self.key)
        setup.addRow("", self.connect_button)
        setup.addRow(self.connection_notice)
        self.mode.currentIndexChanged.connect(self.connection_mode_changed)
        self.connection_mode_changed()
        self.connection_button.clicked.connect(self.connection_panel.open)

        columns = QHBoxLayout()
        columns.setSpacing(14)
        page.addLayout(columns, 1)
        now = QFrame()
        now.setObjectName("nowPlaying")
        now.setFixedWidth(302)
        current = QVBoxLayout(now)
        current.setContentsMargins(16, 16, 16, 16)
        current.setSpacing(9)
        current.addStretch(2)
        self.cover = QLabel()
        self.cover.setObjectName("artwork")
        self.cover.setAccessibleName("当前歌曲专辑封面")
        self.cover.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.cover.setFixedSize(COVER_SIZE, COVER_SIZE)
        current.addWidget(self.cover, 0, Qt.AlignmentFlag.AlignHCenter)
        current.addSpacing(8)
        self.song = plain_label("选择要播放的歌曲", "title")
        self.artist = plain_label("", "muted")
        self.artist_icon = QLabel()
        self.artist_icon.hide()
        artist_row = QHBoxLayout()
        artist_row.setAlignment(Qt.AlignmentFlag.AlignCenter)
        artist_row.addWidget(self.artist_icon)
        artist_row.addWidget(self.artist)
        self.lyric = plain_label("", "lyric")
        self.song.setMaximumHeight(58)
        self.artist.setMaximumHeight(40)
        self.lyric.setMaximumHeight(45)
        for label in (self.song, self.artist, self.lyric):
            label.setWordWrap(True)
            label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        current.addWidget(self.song)
        current.addLayout(artist_row)
        current.addWidget(self.lyric)
        current.addStretch(3)
        columns.addWidget(now)

        self.tabs = QTabWidget()
        self.tabs.tabBar().setDrawBase(False)
        columns.addWidget(self.tabs, 1)
        library = QWidget()
        library_layout = QVBoxLayout(library)
        library_header = QHBoxLayout()
        self.playlist_name = plain_label("共享歌单")
        self.playlist_name.setObjectName("libraryTitle")
        self.playlist_name.setWordWrap(True)
        self.reload_button = QPushButton("刷新")
        self.reload_button.clicked.connect(self.refresh)
        library_header.addWidget(self.playlist_name, 1)
        library_header.addWidget(self.reload_button)
        library_layout.addLayout(library_header)
        self.playlist_view = TrackList()
        library_layout.addWidget(self.playlist_view, 1)
        self.playlist_view.itemActivated.connect(lambda item: self.pick_track(self.shared, item))
        self.tabs.addTab(library, "共享歌单")

        search_page = QWidget()
        search_layout = QVBoxLayout(search_page)
        search_bar = QHBoxLayout()
        self.platform = QComboBox()
        self.platform.setIconSize(QSize(23, 23))
        self.platform.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToContents)
        self.platform.addItem("综合", COMBINED_SEARCH)
        for source in SEARCH_PLATFORMS:
            self.platform.addItem(PLATFORMS[source], source)
            index = self.platform.count() - 1
            for role in (Qt.ItemDataRole.ToolTipRole, Qt.ItemDataRole.AccessibleTextRole):
                self.platform.setItemData(index, PLATFORMS[source], role)
        self.platform.currentIndexChanged.connect(self.update_platform_hint)
        self.update_platform_hint()
        self.query = QLineEdit()
        self.query.setPlaceholderText("搜索歌曲或歌手")
        self.query.setMaxLength(100)
        self.query.setClearButtonEnabled(True)
        self.search_button = QPushButton("搜索")
        self.search_button.setObjectName("accent")
        self.search_button.clicked.connect(self.search)
        self.query.returnPressed.connect(self.search)
        search_bar.addWidget(self.platform)
        search_bar.addWidget(self.query, 1)
        search_bar.addWidget(self.search_button)
        search_layout.addLayout(search_bar)
        self.search_view = TrackList()
        for view in (self.playlist_view, self.search_view):
            view.setItemDelegate(TrackDelegate(view, self.platform_icons))
            view.setUniformItemSizes(True)
            view.setMouseTracking(True)
            view.setVerticalScrollMode(QListWidget.ScrollMode.ScrollPerPixel)
            view.verticalScrollBar().valueChanged.connect(lambda _: self.thumbnail_timer.start(70))
            self.thumbnail_misses[view] = set()
        self.search_view.itemActivated.connect(lambda item: self.pick_track(self.results, item))
        search_layout.addWidget(self.search_view, 1)
        self.tabs.addTab(search_page, "搜索")

        self.controls_panel = QFrame()
        self.controls_panel.setObjectName("playback")
        playback = QVBoxLayout(self.controls_panel)
        playback.setContentsMargins(13, 8, 13, 8)
        progress = QHBoxLayout()
        self.elapsed = plain_label("0:00", "muted")
        self.duration = plain_label("0:00", "muted")
        self.progress = PositionSlider()
        self.progress.setAccessibleName("播放进度")
        self.progress.setRange(0, 0)
        self.progress.setSingleStep(1000)
        self.progress.setPageStep(5000)
        self.progress.sliderMoved.connect(self.update_elapsed)
        self.progress.sliderReleased.connect(lambda: self.media.setPosition(self.progress.value()))
        self.progress.actionTriggered.connect(self.seek_action)
        progress.addWidget(self.elapsed)
        progress.addWidget(self.progress, 1)
        progress.addWidget(self.duration)
        playback.addLayout(progress)
        controls = QHBoxLayout()
        self.previous_button = QPushButton()
        self.next_button = QPushButton()
        self.play_button = QPushButton()
        for button in (self.previous_button, self.next_button):
            button.setObjectName("skip")
            button.setFixedSize(44, 44)
        self.play_button.setFixedSize(46, 46)
        self.play_button.setObjectName("play")
        self.previous_button.clicked.connect(lambda: self.move(-1))
        self.play_button.clicked.connect(self.toggle_play)
        self.next_button.clicked.connect(lambda: self.move(1))
        self.back_button = QPushButton("返回")
        self.back_button.clicked.connect(self.close_immersive)
        self.back_button.hide()
        left = QHBoxLayout()
        self.play_state = plain_label("等待播放", "muted")
        left.addWidget(self.back_button)
        self.mode_button = QPushButton()
        self.mode_button.setObjectName("mode")
        self.mode_button.clicked.connect(self.cycle_play_mode)
        left.addWidget(self.mode_button)
        left.addWidget(self.play_state)
        left.addStretch()
        controls.addLayout(left, 1)
        controls.setSpacing(12)
        controls.addWidget(self.previous_button)
        controls.addWidget(self.play_button)
        controls.addWidget(self.next_button)
        right = QHBoxLayout()
        right.addStretch()
        self.volume = PositionSlider()
        self.volume.setAccessibleName("音量")
        self.volume.setRange(0, 100)
        self.volume.setFixedWidth(109)
        self.volume.setValue(self.settings.value("volume", 75, type=int))
        self.volume.valueChanged.connect(self.set_volume)
        self.mute_button = QPushButton()
        self.mute_button.setObjectName("sound")
        self.mute_button.setFixedSize(42, 42)
        self.mute_button.clicked.connect(lambda: self.audio.setMuted(not self.audio.isMuted()))
        self.audio.mutedChanged.connect(self.update_volume_icon)
        self.volume_text = plain_label("", "muted")
        self.volume_text.setFixedWidth(43)
        right.addWidget(self.mute_button)
        right.addWidget(self.volume)
        right.addWidget(self.volume_text)
        controls.addLayout(right, 1)
        playback.addLayout(controls)
        self.notice = plain_label("", "notice")
        self.notice.setWordWrap(True)
        self.notice.hide()
        playback.addWidget(self.notice)
        page.addWidget(self.controls_panel)

    def update_theme(self):
        colors = {}
        if self.appearance_file:
            try:
                colors = json.loads(self.appearance_file.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                pass
        colors = colors if isinstance(colors, dict) else {}
        accent = QColor(str(colors.get("accent", "#a1f7d5")))
        if not accent.isValid():
            accent = QColor("#a1f7d5")
        record = QColor(str(colors.get("record", accent.name())))
        if not record.isValid():
            record = QColor(accent)
        override = QColor(str(colors.get("platform", "")))
        platform = override.name() if override.isValid() else ""
        appearance = (accent.name(), record.name(), platform)
        if appearance == self.appearance:
            return
        self.appearance = appearance
        icon = brand_icon(accent)
        self.setWindowIcon(icon)
        self.tray.setIcon(icon)
        self.logo.setPixmap(icon.pixmap(34, 34))
        self.immersive.set_theme(accent, record, icon.pixmap(144, 144))
        self.platform_icons.clear()
        self.platform_icons.update(platform_icons(platform))
        for index in range(1, self.platform.count()):
            source = self.platform.itemData(index)
            image = self.platform_icons.get(source)
            self.platform.setItemIcon(index, QIcon(image) if image else QIcon())
        self.update_artist_icon()
        for view in (self.playlist_view, self.search_view):
            view.viewport().update()
        self.render_cover()
        dark = QColor("#111823")
        light = QColor("#f4f6ff")
        text = dark if accent.lightnessF() > 0.5 else light
        palette = {
            "@accent": accent.name(), "@ink": text.name(), "@highlight": blend(accent, light, 0.22).name(),
            "@tint": blend(accent, light, 0.33).name(), "@active": blend(dark, accent, 0.31).name(),
            "@border": blend(dark, accent, 0.23).name(),
        }
        stylesheet = STYLE
        for token, value in palette.items():
            stylesheet = stylesheet.replace(token, value)
        self.setStyleSheet(stylesheet)
        self.ink = text.name()
        self.tint = palette["@tint"]
        for button, key, label in ((self.previous_button, "previous", "上一首"),
                                   (self.next_button, "next", "下一首"),
                                   (self.connection_button, "settings", "连接设置"),
                                   (self.immersive_button, "expand", "大屏模式（F11）"),
                                   (self.reload_button, "refresh", "刷新歌单"),
                                   (self.back_button, "back", "返回（Esc）")):
            set_symbol(button, key, self.tint, label, 20 if not button.text() else 16)
        set_symbol(self.search_button, "search", self.ink, "搜索", 16)
        self.update_volume_icon()
        self.update_mode_button()
        self.update_transport()
        for view in (self.playlist_view, self.search_view):
            view.itemDelegate().placeholder = symbol("note", self.tint)
            view.itemDelegate().accent = QColor(self.tint)

    def update_platform_hint(self):
        name = PLATFORMS.get(self.platform.currentData(), "综合")
        self.platform.setToolTip(name)
        self.platform.setAccessibleName(f"搜索平台 · {name}")

    def cycle_play_mode(self):
        self.play_mode = (self.play_mode + 1) % len(PLAY_MODES)
        self.shuffle_seen = {self.index}
        self.shuffle_history.clear()
        self.settings.setValue("playMode", self.play_mode)
        self.apply_repeat_mode()
        self.update_mode_button()

    def apply_repeat_mode(self):
        self.media.setLoops(QMediaPlayer.Loops.Infinite.value if self.play_mode == 1 else 1)

    def update_mode_button(self):
        icon, name = PLAY_MODES[self.play_mode]
        self.mode_button.setText(name)
        set_symbol(self.mode_button, icon, self.tint, name, 18)

    def update_artist_icon(self):
        icon = self.platform_icons.get(self.source)
        name = PLATFORMS.get(self.source, self.source or "")
        if icon:
            self.artist_icon.setPixmap(QIcon(icon).pixmap(21, 21))
        self.artist_icon.setVisible(icon is not None)
        self.artist_icon.setToolTip(name)
        self.artist_icon.setAccessibleName(name)
        self.artist.setVisible(bool(self.artist.text()))
        self.artist.setFixedWidth(min(225, self.artist.fontMetrics().horizontalAdvance(self.artist.text()) + 5))
        self.immersive.set_track(self.song.text() if self.source else "", self.artist.text(), icon)
        self.immersive.setAccessibleDescription(name)

    def toggle_immersive(self):
        if self.pages.currentWidget() is self.immersive:
            self.close_immersive()
            return
        self.was_maximized = self.isMaximized()
        self.normal_layout.removeWidget(self.controls_panel)
        self.back_button.show()
        self.pages.setCurrentWidget(self.immersive)
        self.showFullScreen()
        self.immersive.enter(self.controls_panel)

    def close_immersive(self):
        if self.pages.currentWidget() is not self.immersive:
            return

        def restore_window():
            self.normal_layout.addWidget(self.controls_panel)
            self.back_button.hide()
            self.pages.setCurrentWidget(self.normal)
            self.controls_panel.show()
            if self.was_maximized:
                self.showMaximized()
            else:
                self.showNormal()

        self.immersive.leave(restore_window)

    def eventFilter(self, watched, event):
        if watched is self.normal and event.type() == QEvent.Type.Resize:
            edge = min(COVER_SIZE, max(126, event.size().height() - 365))
            if edge != self.cover.width():
                self.cover.setFixedSize(edge, edge)
                self.render_cover()
        if event.type() in (QEvent.Type.Show, QEvent.Type.Resize) and watched in (
                self.playlist_view.viewport(), self.search_view.viewport()):
            self.thumbnail_timer.start(30)
        if self.immersive.isVisible():
            if event.type() == QEvent.Type.MouseMove:
                # Moving the panel under a stationary pointer may also send a mouse event.
                if event.globalPosition() != self.pointer_position:
                    self.pointer_position = event.globalPosition()
                    self.immersive.wake_controls()
            elif event.type() in (QEvent.Type.KeyPress, QEvent.Type.Shortcut, QEvent.Type.Wheel,
                                  QEvent.Type.MouseButtonPress, QEvent.Type.MouseButtonRelease, QEvent.Type.TouchBegin,
                                  QEvent.Type.TouchUpdate):
                self.immersive.wake_controls()
        return super().eventFilter(watched, event)

    def build_tray(self):
        self.tray = QSystemTrayIcon(self.windowIcon(), self)
        self.tray.setToolTip(APP_TITLE)
        menu = QMenu(self)
        menu.addAction("打开播放器", self.show_player)
        menu.addSeparator()
        self.tray_play = menu.addAction("播放", self.toggle_play)
        menu.addAction("上一首", lambda: self.move(-1))
        menu.addAction("下一首", lambda: self.move(1))
        menu.addSeparator()
        menu.addAction("退出", self.exit_app)
        self.tray.setContextMenu(menu)
        self.tray.activated.connect(self.tray_clicked)
        self.tray.show()
        QShortcut(QKeySequence("Ctrl+P"), self, activated=self.toggle_play)

    def tray_clicked(self, reason):
        if reason in (QSystemTrayIcon.ActivationReason.Trigger, QSystemTrayIcon.ActivationReason.DoubleClick):
            self.show_player()

    def show_player(self):
        if self.isMinimized():
            self.showNormal()
        else:
            self.show()
        self.raise_()
        self.activateWindow()

    def closeEvent(self, event):
        if self.tray.isVisible() and QSystemTrayIcon.isSystemTrayAvailable():
            event.ignore()
            self.hide()
        else:
            super().closeEvent(event)

    def exit_app(self):
        self.tray.hide()
        QApplication.instance().quit()

    def set_status(self, text):
        self.notice.setText(text)
        self.notice.setVisible(bool(text))
        self.immersive.position_controls()

    def connection_mode_changed(self):
        lan = self.mode.currentIndex() == 1
        self.connection_panel.layout().setRowVisible(self.address, not lan)
        self.key.clear()
        self.key.setPlaceholderText("免密服务器可留空" if lan else "输入密钥，留空可沿用已保存密钥")
        self.connect_button.setText("查找并连接" if lan else "连接服务器")

    def set_library_busy(self, busy):
        self.library_busy = busy
        for button in (self.connect_button, self.reload_button, self.search_button):
            button.setDisabled(busy)

    def library_error(self, message):
        self.set_library_busy(False)
        if self.connection_panel.isVisible():
            self.connection_notice.setText(message)
            self.connection_notice.show()
        self.set_status(message)

    def connected(self, response):
        status, queue, error = response
        self.set_library_busy(False)
        self.mode.setCurrentIndex(int(status["connectionMode"] == "lan"))
        self.address.setText(status["inputServer"])
        self.key.clear()
        if status["configured"]:
            self.connection_notice.hide()
            self.connection_panel.hide()
            self.connection_text.setText("局域网已连接" if status["connectionMode"] == "lan" else "中转已配置")
        else:
            if self.normal.isVisible():
                self.connection_panel.open()
            self.connection_text.setText("未连接中转服务器")
        self.connection_text.setToolTip(status["server"])
        self.set_playlist(queue)
        self.results = None
        self.search_view.clear()
        self.set_status(error)

    def connect_relay(self):
        if self.library_busy:
            return
        self.set_library_busy(True)
        self.connection_notice.setText("正在连接中转服务器…")
        self.connection_notice.show()
        self.set_status("正在连接中转服务器…")
        lan = self.mode.currentIndex() == 1
        key = self.key.text().strip()
        self.relay.submit(
            self.relay.reconnect("lan" if lan else "manual", self.address.text(), key or None),
            self.reconnected, self.library_error,
        )

    def reconnected(self, response):
        self.clear_playback()
        self.connected(response)

    def refresh(self):
        self.set_library_busy(True)
        self.set_status("正在读取共享歌单…")
        self.relay.submit(self.relay.backend.get_playlist(), self.playlist_loaded, self.library_error)

    def playlist_loaded(self, queue):
        if self.shared and self.playing_queue is self.shared and queue and queue["revision"] == self.shared["revision"]:
            self.playing_queue = queue
        self.set_playlist(queue)
        self.set_library_busy(False)
        self.set_status("")

    def set_playlist(self, queue):
        self.shared = queue
        self.playlist_name.setText(f'{queue["name"]} · {len(queue["tracks"])} 首' if queue else "暂无共享歌单")
        self.fill_tracks(self.playlist_view, queue)

    def search(self):
        if self.library_busy or not (query := self.query.text().strip()):
            return
        self.set_library_busy(True)
        self.set_status("正在搜索…")
        self.relay.submit(self.relay.backend.search_music(self.platform.currentData(), query),
                          self.search_loaded, self.library_error)

    def search_loaded(self, queue):
        self.results = queue
        self.fill_tracks(self.search_view, queue)
        self.set_library_busy(False)
        unavailable = queue.get("unavailablePlatforms") or []
        details = "部分平台未返回结果 · " + "、".join(PLATFORMS.get(source, source) for source in unavailable)
        self.set_status(details if unavailable else ("" if queue["tracks"] else "没有找到匹配的歌曲。"))

    def fill_tracks(self, view, queue):
        view.clear()
        self.thumbnail_misses[view].clear()
        for index, track in enumerate(queue["tracks"] if queue else []):
            platforms = " / ".join(PLATFORMS.get(source, source) for source in track_platforms(track))
            detail = " · ".join(filter(None, (platforms, track["artist"])))
            title = track["name"] or "未命名曲目"
            item = QListWidgetItem(f"{title}\n{detail}")
            item.setData(Qt.ItemDataRole.UserRole, index)
            duration = track.get("duration", 0)
            time = format_time(duration) if duration > 0 else ""
            item.setData(TRACK_ROLE, [title, track["artist"], track_platforms(track), time])
            item.setToolTip(platforms)
            view.addItem(item)
        view.itemDelegate().current = self.index if queue is self.playing_queue else -1
        self.thumbnail_timer.start(30)

    def load_visible_covers(self):
        view, queue = ((self.search_view, self.results) if self.tabs.currentIndex()
                       else (self.playlist_view, self.shared))
        if not queue or not view.isVisible() or not view.count() or self.relay.closed:
            return
        # Recompute priorities after each scroll instead of queuing the entire library.
        first = max(0, view.indexAt(QPoint(1, 1)).row())
        count = view.viewport().height() // max(1, view.sizeHintForRow(first)) + 2
        for row in range(first, min(view.count(), first + count + 2)):
            if len(self.thumbnail_jobs) >= 3:
                break
            key = (id(queue), row)
            if key in self.thumbnail_jobs or row in self.thumbnail_misses[view] or not view.item(row).icon().isNull():
                continue
            self.thumbnail_jobs.add(key)
            sources = track_platforms(queue["tracks"][row])

            def complete(image, row=row, key=key):
                self.thumbnail_jobs.discard(key)
                current = self.shared if view is self.playlist_view else self.results
                if current is queue and row < view.count() and view.item(row).icon().isNull():
                    if image is not None:
                        view.item(row).setIcon(QIcon(QPixmap.fromImage(image)))
                    else:
                        self.thumbnail_misses[view].add(row)
                if not self.thumbnail_timer.isActive():
                    self.thumbnail_timer.start(10)

            self.relay.submit(self.relay.thumbnail(queue["revision"], row, sources),
                              complete, lambda _, finish=complete: finish(None))

    def pick_track(self, queue, item):
        if queue is None:
            return
        index = item.data(Qt.ItemDataRole.UserRole)
        track = queue["tracks"][index]
        sources = track_platforms(track)
        source = sources[0]
        if len(sources) > 1:
            dialog = QDialog(self)
            dialog.setWindowTitle("选择播放平台")
            layout = QVBoxLayout(dialog)
            layout.addWidget(plain_label("选择播放平台"))
            choices = QHBoxLayout()
            layout.addLayout(choices)
            for i, key in enumerate(sources):
                name = PLATFORMS.get(key, key)
                button = QPushButton()
                if image := self.platform_icons.get(key):
                    button.setIcon(QIcon(image))
                    button.setIconSize(QSize(32, 32))
                else:
                    button.setText(name)
                button.setToolTip(name)
                button.setAccessibleName(name)
                button.clicked.connect(lambda checked=False, result=i + 1: dialog.done(result))
                choices.addWidget(button)
            selected = dialog.exec()
            dialog.deleteLater()
            if not selected:
                return
            source = sources[selected - 1]
        self.play_at(queue, index, source)

    def clear_playback(self):
        self.selection += 1
        self.media.setSource(QUrl())
        self.playing_queue = None
        self.index = -1
        self.source = None
        self.loading = False
        self.song.setText("选择要播放的歌曲")
        self.song.setToolTip("")
        self.artist.setToolTip("")
        self.update_transport()
        self.artist.clear()
        self.update_artist_icon()
        self.set_lyrics([])
        self.reset_cover()
        self.tray.setToolTip(APP_TITLE)

    def play_at(self, queue, index, source, *, remember_previous=True):
        track = queue["tracks"][index]
        if not track["supported"]:
            self.set_status("该平台暂时只支持浏览曲目信息。")
            return
        if self.playing_queue is not queue:
            self.shuffle_history.clear()
            self.shuffle_seen.clear()
        elif self.play_mode == 2 and remember_previous and self.index >= 0 and index != self.index:
            self.shuffle_history.append(self.index)
        self.shuffle_seen.add(index)
        self.clear_playback()
        self.playing_queue, self.index, self.source = queue, index, source
        self.loading = True
        self.update_transport()
        selection = self.selection
        self.song.setText(track["name"] or "未命名曲目")
        self.song.setToolTip(self.song.text())
        fallback = "" if source in self.platform_icons else PLATFORMS.get(source, source)
        self.artist.setText(" · ".join(filter(None, (fallback, track["artist"]))))
        self.artist.setToolTip(self.artist.text())
        self.update_artist_icon()
        self.tray.setToolTip(f'{APP_TITLE} · {track["name"]}')
        self.set_status("")
        args = (queue["revision"], index)
        backend = self.relay.backend

        def on_current(callback):
            def guarded(value):
                if selection == self.selection:
                    callback(value)
            return guarded

        self.relay.submit(backend.resolve_track(*args, source=source),
                          on_current(self.play_resolved), on_current(self.play_failed))
        self.relay.submit(self.relay.artwork(*args, source), on_current(self.load_cover), lambda _: None)
        self.relay.submit(backend.get_lyrics(*args, source), on_current(self.set_lyrics), lambda _: None)

    def play_resolved(self, result):
        self.loading = False
        self.update_transport()
        if error := result.get("error"):
            self.set_status(error)
            return
        self.media.setSource(QUrl(result["url"]))
        self.media.play()
        self.set_status("当前为试听音源" if result.get("preview") else "")

    def play_failed(self, error):
        self.loading = False
        self.update_transport()
        self.set_status(error)

    def toggle_play(self):
        if self.loading:
            return
        if self.media.isPlaying():
            self.media.pause()
        elif self.media.source().isEmpty() or self.media.mediaStatus() == QMediaPlayer.MediaStatus.InvalidMedia:
            if self.playing_queue:
                self.play_at(self.playing_queue, self.index, self.source)
                return
            self.move(1)
        else:
            if self.media.mediaStatus() == QMediaPlayer.MediaStatus.EndOfMedia:
                self.media.setPosition(0)
            self.media.play()

    def move(self, direction):
        queue = self.playing_queue or self.shared
        if not queue:
            return
        tracks = queue["tracks"]
        if self.play_mode == 2:
            available = [i for i, track in enumerate(tracks) if track["supported"]]
            if not available:
                return
            if direction < 0 and self.shuffle_history:
                index = self.shuffle_history.pop()
            elif direction < 0:
                return
            else:
                candidates = [i for i in available if i not in self.shuffle_seen]
                if not candidates:
                    self.shuffle_seen = {self.index}
                    candidates = [i for i in available if i != self.index] or available
                index = choice(candidates)
            track = tracks[index]
            source = self.source if self.source in track_platforms(track) else track["platform"]
            self.play_at(queue, index, source, remember_previous=direction > 0)
            return
        end = len(tracks) if direction > 0 else -1
        for index in range(self.index + direction, end, direction):
            track = tracks[index]
            if track["supported"]:
                source = self.source if self.source in track_platforms(track) else track["platform"]
                self.play_at(queue, index, source)
                return

    def media_status_changed(self, status):
        if status == QMediaPlayer.MediaStatus.EndOfMedia and self.play_mode != 1:
            self.move(1)

    def media_error(self, error, _message):
        if error != QMediaPlayer.Error.NoError and not self.media.source().isEmpty():
            self.set_status("无法播放音频，请重试或选择其他来源。")

    def update_play_button(self, state):
        self.update_transport()
        self.immersive.set_playing(state == QMediaPlayer.PlaybackState.PlayingState)

    def update_transport(self):
        playing = self.media.isPlaying()
        text = "暂停" if playing else "播放"
        set_symbol(self.play_button, "pause" if playing else "play", self.ink, text, 23)
        self.tray_play.setText(text)
        self.play_state.setText("正在播放" if playing else "正在解析音源…" if self.loading else
                                "已暂停" if self.media.playbackState() == QMediaPlayer.PlaybackState.PausedState else "等待播放")
        for view, queue in ((self.playlist_view, self.shared), (self.search_view, self.results)):
            view.itemDelegate().current = self.index if queue is self.playing_queue else -1
            view.viewport().update()

    def seek_action(self, action):
        if action != QSlider.SliderAction.SliderMove.value:
            self.media.setPosition(self.progress.sliderPosition())

    def update_duration(self, duration):
        self.progress.setRange(0, duration)
        self.duration.setText(format_time(duration))

    def update_elapsed(self, position):
        self.elapsed.setText(format_time(position))

    def update_position(self, position):
        if not self.progress.isSliderDown():
            self.progress.setValue(position)
            self.update_elapsed(position)
        index = bisect_right(self.lyric_times, position / 1000) - 1
        line = self.lyrics[index]["text"] if index >= 0 else ""
        if self.lyric.text() != line:
            self.lyric.setText(line)
            self.lyric.setToolTip(line)
        self.immersive.set_lyrics(self.lyrics, index)

    def set_volume(self, volume):
        self.audio.setVolume(volume / 100)
        self.volume_text.setText(f"{volume}%")
        self.update_volume_icon()
        self.settings.setValue("volume", volume)

    def update_volume_icon(self):
        muted = self.audio.isMuted()
        set_symbol(self.mute_button, "mute" if muted or not self.volume.value() else "volume",
                   self.tint, "取消静音" if muted else "静音")

    def set_lyrics(self, lyrics):
        self.lyrics = lyrics
        self.lyric_times = [row["at"] for row in lyrics]
        self.update_position(self.media.position())

    def reset_cover(self):
        self.cover_bitmap = QPixmap()
        self.immersive.set_cover(self.cover_bitmap)
        self.render_cover()

    def load_cover(self, data):
        image = QPixmap()
        if data and image.loadFromData(data):
            self.cover_bitmap = crop_square(image)
            self.immersive.set_cover(self.cover_bitmap)
            self.render_cover()
            view = self.playlist_view if self.playing_queue is self.shared else self.search_view
            if 0 <= self.index < view.count() and (self.playing_queue is self.shared or self.playing_queue is self.results):
                view.item(self.index).setIcon(QIcon(self.cover_bitmap.scaled(
                    96, 96, Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation)))

    def render_cover(self):
        if self.cover_bitmap.isNull():
            self.cover.setPixmap(self.windowIcon().pixmap(108, 108))
            return
        edge = self.cover.width()
        rounded = QPixmap(edge * 2, edge * 2)
        rounded.fill(Qt.GlobalColor.transparent)
        painter = QPainter(rounded)
        painter.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        path = QPainterPath()
        path.addRoundedRect(QRectF(rounded.rect()), 32, 32)
        painter.setClipPath(path)
        painter.drawPixmap(rounded.rect(), self.cover_bitmap)
        painter.end()
        rounded.setDevicePixelRatio(2)
        self.cover.setPixmap(rounded)

    def shutdown(self):
        self.thumbnail_timer.stop()
        QApplication.instance().removeEventFilter(self)
        self.media.stop()
        self.media.setSource(QUrl())
        self.tray.hide()
        self.settings.sync()
        self.relay.close()


STYLE = """
QMainWindow { background: #0e131c; }
QWidget { color: #e9eef8; font-size: 14px; }
QMenu, QDialog, QComboBox QAbstractItemView { background: #192331; color: #e9eef8; }
QMenu::item:selected { background: @active; }
QFrame#nowPlaying { background: qlineargradient(x1:0, y1:0, x2:0.5, y2:1,
    stop:0 @active, stop:0.8 #18202d, stop:1 #151d29); border-radius: 19px; }
QLabel#brand { font-size: 22px; font-weight: 700; }
QLabel#title { font-size: 20px; font-weight: 700; }
QLabel#libraryTitle { font-weight: 600; font-size: 16px; }
QLabel#artwork { background: rgba(12,18,29,95); border-radius: 16px; }
QLabel#muted { color: #aab5c7; font-size: 13px; }
QLabel#lyric, QLabel#notice { color: @tint; }
QFrame#playback { background: #192230; border-radius: 17px; }
QPushButton, QLineEdit, QComboBox {
    background: #202c3c; border: 1px solid transparent; border-radius: 10px; padding: 7px 12px;
}
QLineEdit { background: #101723; border-color: #2b3749; }
QPushButton#play { background: @accent; border-radius: 23px; padding: 0; }
QPushButton#play:hover { background: @highlight; }
QPushButton#skip, QPushButton#sound { background: transparent; padding: 0; border-radius: 16px; }
QPushButton#mode { min-height: 28px; padding: 5px 9px; font-size: 13px; }
QPushButton#skip:hover, QPushButton#sound:hover { background: @active; }
QPushButton#play:pressed, QPushButton#skip:pressed, QPushButton#sound:pressed { background: @border; }
QPushButton#play:focus, QPushButton#skip:focus, QPushButton#sound:focus { border: 2px solid @tint; }
QPushButton:hover { background: @active; }
QPushButton:disabled { color: #8390a3; background: #192331; }
QPushButton#accent { color: @ink; background: @accent; border-color: @accent; font-weight: 700; }
QPushButton#accent:hover { background: @highlight; }
QPushButton:focus, QLineEdit:focus, QComboBox:focus { border-color: @accent; }
QTabWidget::pane { background: #161e2b; border: none; border-radius: 16px; }
QTabBar::tab { color: #aab5c7; padding: 7px 21px; margin: 0 5px 9px 0; border-radius: 13px; }
QTabBar::tab:hover { background: #202b39; }
QTabBar::tab:selected { background: @active; color: @tint; font-weight: 600; }
QListWidget { background: transparent; border: none; outline: none; }
QListWidget::item { border-radius: 10px; }
QListWidget::item:hover { background: #202b3a; }
QListWidget::item:selected { background: @border; }
QScrollBar:vertical { width: 7px; background: transparent; margin: 2px 0; }
QScrollBar::handle:vertical { background: #435064; min-height: 26px; border-radius: 3px; }
QScrollBar::handle:vertical:hover { background: @tint; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical { background: transparent; }
QSlider:horizontal { min-height: 26px; }
QSlider::groove:horizontal { background: @border; height: 5px; border-radius: 2px; }
QSlider::sub-page:horizontal { background: @accent; border-radius: 2px; }
QSlider::handle:horizontal { background: @highlight; width: 12px; margin: -4px 0; border-radius: 6px; }
"""


def brand_icon(accent):
    pixmap = QPixmap()
    pixmap.loadFromData(ICON.read_bytes().replace(b"currentColor", accent.name().encode("ascii")), "SVG")
    return QIcon(pixmap)


def seed_relay_settings(source, destination):
    if source is None or any((destination / name).exists() for name in
                             ("connection.json", "connection-draft.json", "lan-connection.json")):
        return
    if config := read_settings(source / "connection.json"):
        save_settings(destination / "connection.json", config)
    lan = read_lan_settings(source / "lan-connection.json")
    if lan["active"]:
        save_json(destination / "lan-connection.json", lan)


def run():
    parser = argparse.ArgumentParser()
    parser.add_argument("--tray", action="store_true")
    parser.add_argument("--managed", type=Path)
    parser.add_argument("--relay-settings", type=Path)
    options = parser.parse_args()
    if options.managed is not None and not options.managed.is_file():
        return 0

    app = QApplication([sys.argv[0]])
    app.setApplicationName(APP_ID)
    app.setApplicationDisplayName(APP_TITLE)
    app.setDesktopFileName(APP_ID)
    config_dir = (options.managed.parent.parent if options.managed else
                  Path(QStandardPaths.writableLocation(QStandardPaths.StandardLocation.GenericConfigLocation)))
    directory = config_dir / APP_ID
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    socket_name = f"{APP_ID}-{sha256(str(directory).encode()).hexdigest()[:16]}"
    lock = QLockFile(str(directory / "instance.lock"))
    if not lock.tryLock(0):
        if options.tray:
            return 0
        socket = QLocalSocket()
        socket.connectToServer(socket_name)
        if socket.waitForConnected(1000):
            socket.disconnectFromServer()
            return 0
        QMessageBox.warning(None, APP_TITLE, "播放器已在运行。请从任务栏或系统托盘打开。")
        return 1

    server = QLocalServer()
    server.setSocketOptions(QLocalServer.SocketOption.UserAccessOption)
    QLocalServer.removeServer(socket_name)
    if not server.listen(socket_name):
        QMessageBox.critical(None, APP_TITLE, "无法创建播放器的本地窗口入口。")
        return 1
    seed_relay_settings(options.relay_settings, directory)
    appearance = options.relay_settings / "desktop-appearance.json" if options.relay_settings else None
    window = DesktopPlayer(directory, appearance)
    app.aboutToQuit.connect(window.shutdown)

    def show_running_window():
        while server.hasPendingConnections():
            connection = server.nextPendingConnection()
            connection.disconnectFromServer()
            connection.deleteLater()
        window.show_player()

    server.newConnection.connect(show_running_window)
    if options.managed is not None:
        enabled = QTimer(window)
        enabled.timeout.connect(lambda: window.exit_app() if not options.managed.is_file() else None)
        enabled.start(1500)
    if options.tray:
        def show_if_tray_unavailable():
            if not QSystemTrayIcon.isSystemTrayAvailable():
                window.show()

        QTimer.singleShot(5000, show_if_tray_unavailable)
    else:
        window.show()
    try:
        return app.exec()
    finally:
        server.close()
        lock.unlock()


if __name__ == "__main__":
    raise SystemExit(run())

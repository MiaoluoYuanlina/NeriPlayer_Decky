import React, { useEffect, useLayoutEffect, useRef, useState, useSyncExternalStore } from "react";
import { definePlugin, routerHook } from "@decky/api";
import { DialogBody, DialogButton, DialogHeader, DropdownItem, Focusable, GamepadButton, ModalRoot, Navigation, showModal,
  SliderField, TextField, ToggleField, type GamepadEvent } from "@decky/ui";
import {
  FaArrowLeft, FaArrowRight, FaCog, FaExpand, FaPause, FaPlay,
  FaRandom, FaRedo, FaSearch, FaStepBackward, FaStepForward, FaStop, FaSyncAlt, FaVolumeDown,
} from "react-icons/fa";
import { artworkKey, getLyrics, Lyric, Player, Playlist, platforms, platformQualities, qualityLabels, searchPlatforms, Track,
  type ConnectionMode, type DesktopSupport } from "./player";
import { immersiveTransitionMs, stackedPlayer, styles } from "./styles";
import { isDarkAccent, normalizeHex, themeColor, themes } from "./themes";
import { PlatformIcon } from "./platformIcons";
import { SteamSoundtrack } from "./steamSoundtrack";
import logo, { squareCover } from "./assets/neriplayer-logo.svg";

const PAGE_SIZE = 8;
const SEEK_HOLD_DELAY_MS = 300;
const SEEK_REPEAT_MS = 100;
const IMMERSIVE_IDLE_MS = 4000;
// Steam Input binds the right stick to the Scroll action in the Game Mode layout.
const STEAM_ANALOG_SCROLL = 47;
const textInput = 'input:not([type="range"]),textarea,[contenteditable="true"]';
type FullscreenEntry = { view: "immersive" } | { view: "search"; query: string };
type LibraryTab = "playlist" | "search";
const themeOptions = [...Object.entries(themes).map(([data, theme]) => ({ data, label: theme.label })),
  { data: "custom", label: "自定义颜色" }];
const followTheme = { data: "theme", label: "跟随主题" } as const;
const customColor = { data: "custom", label: "自定义颜色" } as const;
const recordOptions = [followTheme, customColor];
const platformOptions = [{ data: "default", label: "默认平台色" } as const, followTheme, customColor];
const ROUTE = "/neriplayer-decky";
const stackedLayout = window.matchMedia(stackedPlayer);
const subscribeLayout = (onChange: () => void) => {
  stackedLayout.addEventListener("change", onChange);
  return () => stackedLayout.removeEventListener("change", onChange);
};
const isStacked = () => stackedLayout.matches;
const clock = (seconds: number) => {
  const time = Math.max(0, Math.floor(Number.isFinite(seconds) ? seconds : 0));
  return `${Math.floor(time / 60)}:${String(time % 60).padStart(2, "0")}`;
};

function Logo({ color, size = 24 }: { color?: string; size?: number }) {
  return <span className="np-logo" aria-hidden="true" style={{
    display: "inline-block", flex: "none", width: size, aspectRatio: "540 / 395",
    color, backgroundColor: "currentColor", mask: `url(${logo}) center / contain no-repeat`,
  }} />;
}

function PluginLogo({ player }: { player: Player }) {
  const color = useSyncExternalStore(player.subscribe, () => themeColor(player.snapshot()));
  return <Logo color={color} />;
}

function DesktopSetup({ support }: { support: DesktopSupport }) {
  if (support.error) return <p className="np-error" role="status">{support.error}</p>;
  if (!support.busy) return support.enabled
    ? <div className="np-draft" role="status">桌面组件已就绪，切换到桌面模式后可从系统托盘打开。</div> : null;
  const { label, received, total } = support.progress ?? {
    label: support.enabled ? "正在关闭桌面支持" : "正在准备桌面组件", received: 0, total: 0,
  };
  const percent = total > 0 ? Math.min(100, Math.floor(received * 100 / total)) : undefined;
  const size = (bytes: number) => bytes < 1048576 ? `${Math.ceil(bytes / 1024)} KiB` : `${(bytes / 1048576).toFixed(1)} MiB`;
  return <div className="np-desktop-setup">
    <div role="status">{label}</div>
    <div className="np-install-track" role="progressbar" aria-label={label} aria-valuenow={percent}>
      <div style={percent === undefined ? undefined : { width: `${percent}%` }} />
    </div>
    {total > 0 ? <div className="np-draft">当前文件 {size(received)} / {size(total)} · {percent}%</div>
      : received > 0 ? <div className="np-draft">已下载 {size(received)}</div> : null}
    {!support.enabled && <div className="np-draft">请保持联网，安装完成后再切换到桌面模式。</div>}
  </div>;
}

function ColorField({ label, color, save }: { label: string; color: string; save: (color: string) => void }) {
  const [hex, setHex] = useState(color);
  const validHex = normalizeHex(hex);
  useEffect(() => { setHex(color); }, [color]);
  return <div className="np-field">
    <TextField label={label} value={hex} placeholder="#1a73e8"
      onChange={event => setHex(event.currentTarget.value.slice(0, 12))}
      onKeyDown={event => {
        if (event.key === "Enter" && !event.nativeEvent.isComposing && validHex) save(validHex);
      }} />
    <DialogButton className="np-connect np-theme-apply" disabled={!validHex || validHex === color}
      onClick={() => { if (validHex) save(validHex); }}>
      <span className="np-theme-swatch" aria-hidden="true" style={{ backgroundColor: validHex ?? color }} />应用颜色
    </DialogButton>
  </div>;
}

function TrackCredits({ track, preview, allSources }: { track: Track; preview?: boolean; allSources?: boolean }) {
  const details = [track.artist, preview ? "预览" : ""].filter(Boolean).join(" · ");
  const sources = allSources && track.sources ? Object.keys(track.sources) : [track.platform];
  return <span className="np-credit">
    {sources.map(id => <PlatformIcon key={id} platform={id} label={platforms[id] ?? id} />)}
    {details && <><span aria-hidden="true">·</span><span className="np-credit-text" title={details}>{details}</span></>}
  </span>;
}

function ArtworkImage({ src }: { src: string }) {
  const [failed, setFailed] = useState(false);
  return failed ? null : <img className="np-cover" alt="" src={src} onError={() => setFailed(true)} />;
}

function Art({ playing, cover }: { playing: boolean; cover?: string }) {
  return <span className="np-art" aria-hidden="true">
    <span className="np-disc"><span className="np-note" /></span>
    {cover && <ArtworkImage key={cover} src={cover} />}
    <span className={`np-meter ${playing ? "np-moving" : ""}`}><i /><i /><i /><i /><i /></span>
  </span>;
}

function AlbumBackdrop({ cover, player, animate }: { cover?: string; player: Player; animate: boolean }) {
  const backdrop = useRef<HTMLDivElement>(null);
  const motion = useRef({ phase: 0, energy: 0, beat: 0, average: 0 });
  const [layers, setLayers] = useState<{ active?: string; previous?: string }>({});
  const show = (url?: string) => setLayers(current => current.active === url ? current : {
    active: url, previous: current.active,
  });
  useEffect(() => { if (!cover) show(); }, [cover]);
  useEffect(() => {
    const surface = backdrop.current;
    if (!surface || !animate || matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    const bins = new Uint8Array(512);
    let frame = 0;
    let last = 0;
    function band(binHz: number, from: number, to: number) {
      const start = Math.max(1, Math.floor(from / binHz));
      const end = Math.min(bins.length, Math.max(start + 1, Math.ceil(to / binHz)));
      let energy = 0;
      for (let i = start; i < end; i++) energy += (bins[i] / 255) ** 2;
      return Math.sqrt(energy / Math.max(1, end - start));
    }
    function update(now: number) {
      frame = requestAnimationFrame(update);
      if (now - last < 30) return;
      const dt = last ? Math.min(0.1, (now - last) / 1000) : 0.033;
      last = now;
      const binHz = player.readSpectrum(bins);
      if (!binHz || !surface) return;
      const bass = band(binHz, 45, 240);
      const mids = band(binHz, 240, 1600);
      const treble = band(binHz, 1600, 6000);
      const level = bass * 0.60 + mids * 0.52 + treble * 0.32;
      const drive = Math.min(1, bass * 0.26 + mids * 0.62 + treble * 1.28);
      const state = motion.current;
      const hit = Math.max(0, Math.min(1, (level - state.average - 0.027) * 4.7));
      state.average += (level - state.average) * (1 - Math.exp(-dt * 8));
      state.beat = Math.max(hit, state.beat * Math.exp(-dt * 8.5));
      state.energy += (drive - state.energy) * (1 - Math.exp(-dt * 12));
      state.phase += dt * state.energy * 2.8;
      const travel = state.energy * 8.5 + state.beat * 3.7;
      surface.style.setProperty("--np-wave-x", `${Math.sin(state.phase) * travel}%`);
      surface.style.setProperty("--np-wave-y", `${Math.cos(state.phase * 1.3) * travel}%`);
      surface.style.setProperty("--np-wave-scale", String(1 + state.energy * 0.12 + state.beat * 0.22));
      surface.style.setProperty("--np-wave-glow", String(0.34 + state.energy * 0.22 + state.beat * 0.40));
    }
    frame = requestAnimationFrame(update);
    return () => cancelAnimationFrame(frame);
  }, [player, animate]);

  return <div ref={backdrop} className="np-album-backdrop" aria-hidden="true">
    {[...new Set([layers.previous, layers.active, cover])].map(url => url &&
      <img key={url} src={url} alt="" data-visible={layers.active === url}
        onLoad={url === cover ? () => show(url) : undefined}
        onError={url === cover ? () => show() : undefined} />)}
  </div>;
}

function PlayerRange({ label, value, max, disabled = false, step, onChange, format }: {
  label: string; value: number; max: number; disabled?: boolean; step: number;
  onChange: (value: number) => void; format: (value: number) => string;
}) {
  const [preview, setPreview] = useState<number | null>(null);
  const rail = useRef<HTMLDivElement>(null);
  const pointer = useRef<number | null>(null);
  const size = Number.isFinite(max) ? Math.max(0, max) : 0;
  const clamp = (n: number) => Math.max(0, Math.min(size, n));
  const shown = clamp(preview ?? (Number.isFinite(value) ? value : 0));
  const inactive = disabled || size === 0;
  const at = (x: number) => {
    const bounds = rail.current?.getBoundingClientRect();
    return bounds && bounds.width > 0 ? clamp((x - bounds.left) / bounds.width * size) : shown;
  };

  useEffect(() => {
    pointer.current = null;
    setPreview(null);
  }, [inactive]);

  return <div className="np-range" data-disabled={inactive}>
    <div className="np-range-native">
      <SliderField label={label} min={0} max={Math.max(1, Math.ceil(size))} step={1}
        bottomSeparator="none" childrenContainerWidth="max" showValue={false}
        value={Math.round(clamp(value))} disabled={inactive}
        minimumDpadGranularity={step} onChange={next => { if (!inactive) onChange(clamp(next)); }} />
    </div>
    <div className="np-range-pointer" aria-hidden="true"
      onPointerDown={event => {
        if (inactive || event.button !== 0 || pointer.current !== null) return;
        pointer.current = event.pointerId;
        event.currentTarget.setPointerCapture(event.pointerId);
        setPreview(at(event.clientX));
      }}
      onPointerMove={event => {
        if (pointer.current === event.pointerId) setPreview(at(event.clientX));
      }}
      onPointerUp={event => {
        if (pointer.current !== event.pointerId) return;
        pointer.current = null;
        setPreview(null);
        if (!inactive) onChange(at(event.clientX));
      }}
      onLostPointerCapture={() => {
        pointer.current = null;
        setPreview(null);
      }}>
      <div className="np-seek-rail" ref={rail}>
        <div className="np-seek-level"
          style={{ "--np-progress": `${size ? (shown / size) * 100 : 0}%` } as React.CSSProperties}>
          <div className="np-seek-fill" /><div className="np-seek-thumb" />
        </div>
      </div>
    </div>
    <div className="np-times" aria-hidden="true"><span>{format(shown)}</span><span>{format(size)}</span></div>
  </div>;
}

type ButtonProps = React.PropsWithChildren<{ title: string; onClick: () => void; active?: boolean; disabled?: boolean }>;

function Key({ title, children, onClick, active, disabled }: ButtonProps) {
  return <DialogButton className={`np-key${active ? " np-active" : ""}`}
    aria-label={title} onOKActionDescription={title} onClick={onClick} disabled={disabled} aria-pressed={active}>
    {children}
  </DialogButton>;
}

const MediaButton = React.forwardRef<HTMLDivElement, ButtonProps & { primary?: boolean }>(function MediaButton(
  { title, children, onClick, active, disabled, primary }, ref,
) {
  return <DialogButton ref={ref} className="np-media-button" data-primary={primary || undefined}
    aria-label={title} onOKActionDescription={title} onClick={onClick} disabled={disabled} aria-pressed={active}>
    <span className="np-media-face" aria-hidden="true">{children}</span>
  </DialogButton>;
});

function consumeGamepad(event: GamepadEvent) {
  event.preventDefault();
  event.stopPropagation();
}

function TrackRow({ track, cover, active, play, menu }: {
  track: Track; cover?: string; active: boolean; play: () => void; menu: () => void;
}) {
  function openMenu(event: GamepadEvent) {
    consumeGamepad(event);
    if (!event.detail?.is_repeat) menu();
  }
  return <DialogButton className={`np-track${active ? " np-selected" : ""}`} onClick={track.supported ? play : menu}
    data-browse={!track.supported || undefined} onOKActionDescription={track.supported ? "播放" : "曲目菜单"}
    onMenuActionDescription="曲目菜单" onMenuButton={openMenu}
    onButtonDown={event => { if (event.detail?.button === GamepadButton.START) openMenu(event); }}
    aria-current={active ? "true" : undefined}>
    <span className="np-track-icon" aria-hidden="true">
      <span className="np-note" />
      {cover && <ArtworkImage key={cover} src={cover} />}
    </span>
    <span className="np-track-label">
      <strong>{track.name || "未命名曲目"}</strong>
      <small><TrackCredits track={track} allSources /></small>
    </span>
    <span className="np-track-time">{track.supported ? (track.duration > 0 ? clock(track.duration / 1000) : "–") : "仅浏览"}</span>
  </DialogButton>;
}

function TrackSearchDialog({ track, search, close }: {
  track: Track; search: (term: string) => void; close: () => void;
}) {
  const [selectArtist, setSelectArtist] = useState(false);
  const artists = [...new Set(track.artists?.length ? track.artists : track.artist ? [track.artist] : [])];
  const firstArtist = useRef<HTMLDivElement>(null);
  const artistSearch = useRef<HTMLDivElement>(null);
  useLayoutEffect(() => {
    if (selectArtist) firstArtist.current?.focus({ preventScroll: true });
  }, [selectArtist]);
  const back = () => {
    if (selectArtist) {
      setSelectArtist(false);
      window.requestAnimationFrame(() => artistSearch.current?.focus({ preventScroll: true }));
    } else close();
  };

  return <ModalRoot closeModal={back} onEscKeypress={back}>
    <DialogHeader>{selectArtist ? "选择要搜索的歌手" : "曲目菜单"}</DialogHeader>
    <DialogBody>
      <div className="np-source-modal">
        <p className="np-source-title" title={track.name}>{track.name}</p>
        <Focusable className="np-source-list" flow-children="vertical">
          {selectArtist ? artists.map((artist, index) =>
            <DialogButton key={artist} ref={index === 0 ? firstArtist : undefined}
              onOKActionDescription="搜索" onClick={() => search(artist)}>{artist}</DialogButton>) : <>
            <DialogButton disabled={!track.name.trim()} onClick={() => search(track.name)}>搜索歌名</DialogButton>
            <DialogButton ref={artistSearch} disabled={artists.length === 0} onClick={() => {
              if (artists.length === 1) search(artists[0]);
              else setSelectArtist(true);
            }}>搜索歌手</DialogButton>
          </>}
          <DialogButton onClick={back}>{selectArtist ? "返回" : "取消"}</DialogButton>
        </Focusable>
      </div>
    </DialogBody>
  </ModalRoot>;
}

function PlaybackSourceDialog({ track, iconColor, select, close }: {
  track: Track; iconColor?: string; select: (platform: string) => void; close: () => void;
}) {
  return <ModalRoot closeModal={close} onEscKeypress={close}>
    <DialogHeader>选择播放平台</DialogHeader>
    <DialogBody>
      <div className="np-source-modal" style={{ "--np-platform-override": iconColor } as React.CSSProperties}>
        <p className="np-source-title" title={track.name}>{track.name}</p>
        <Focusable className="np-source-list" flow-children="vertical">
          {Object.keys(track.sources ?? {}).map(id => <DialogButton key={id} className="np-source-choice"
            preferredFocus={id === track.platform} onOKActionDescription="播放" onClick={() => select(id)}>
            <PlatformIcon platform={id} label={platforms[id] ?? id} />
            <span>{platforms[id] ?? id}</span>
            {id === "spotify" && <small>试听</small>}
          </DialogButton>)}
          <DialogButton onClick={close}>取消</DialogButton>
        </Focusable>
      </div>
    </DialogBody>
  </ModalRoot>;
}

function Lyrics({ queue, index, position, platform, showTitle = true }: {
  queue: Playlist | null; index: number; position: number; platform?: string; showTitle?: boolean;
}) {
  const [rows, setRows] = useState<Lyric[] | null>(null);
  const [failed, setFailed] = useState(false);
  const list = useRef<HTMLDivElement>(null);
  const line = useRef<HTMLParagraphElement>(null);
  const revision = queue?.revision;
  const next = rows?.findIndex(row => row.at > position) ?? -1;
  const active = rows ? (next < 0 ? rows.length - 1 : next - 1) : -1;
  useEffect(() => {
    if (!revision || index < 0) return;
    let cancelled = false;
    void getLyrics(revision, index, platform ?? null).then(lyrics => {
      if (!cancelled) setRows(lyrics);
    }).catch(() => {
      if (!cancelled) setFailed(true);
    });
    return () => { cancelled = true; };
  }, [revision, index, platform]);

  useEffect(() => {
    const container = list.current;
    if (!container) return;
    const centerLine = () => {
      const top = line.current ? line.current.offsetTop + line.current.offsetHeight / 2 - container.clientHeight / 2 : 0;
      container.scrollTop = Math.max(0, top);
    };
    centerLine();
    const observer = new ResizeObserver(centerLine);
    observer.observe(container);
    return () => observer.disconnect();
  }, [active, rows]);

  return <section className="np-lyrics" aria-label="歌词">
    {showTitle && <h3>歌词</h3>}
    {rows?.length ? <div className="np-lyric-list" ref={list}>
      {rows.map((row, i) => <p key={i} ref={i === active ? line : null} aria-current={i === active ? "true" : undefined}>
        {row.text}
      </p>)}
    </div> : <p className="np-empty">{index < 0 ? "播放曲目后显示歌词" : failed ? "歌词加载失败"
      : rows ? "暂无同步歌词" : "正在加载歌词…"}</p>}
  </section>;
}

function Screen({ player, openFullscreen, fullscreen = false, entry }: {
  player: Player; openFullscreen: (entry?: FullscreenEntry) => void; fullscreen?: boolean; entry?: FullscreenEntry;
}) {
  const state = useSyncExternalStore(player.subscribe, player.snapshot);
  const accent = themeColor(state);
  const { recordMode, recordColor, platformMode, platformColor } = state.artColors;
  const iconColor = platformMode === "default" ? undefined : platformMode === "custom" ? platformColor : accent;
  const stacked = useSyncExternalStore(subscribeLayout, isStacked);
  const browserScroll = useRef<HTMLDivElement>(null);
  const [settings, setSettings] = useState(false);
  const [address, setAddress] = useState("");
  const [secret, setSecret] = useState("");
  const [connectionMode, setConnectionMode] = useState<ConnectionMode>("manual");
  const [page, setPage] = useState(0);
  const [tab, setTab] = useState<LibraryTab>(entry?.view === "search" ? "search" : "playlist");
  const [query, setQuery] = useState(entry?.view === "search" ? entry.query : "");
  const [source, setSource] = useState("all");
  const [results, setResults] = useState<Playlist | null>(null);
  const [searchPage, setSearchPage] = useState(0);
  const [searching, setSearching] = useState(false);
  const [searchError, setSearchError] = useState("");
  const [immersive, setImmersive] = useState<"open" | "closing" | null>(entry?.view === "immersive" ? "open" : null);
  const [controlsVisible, setControlsVisible] = useState(true);
  const hideControls = useRef<number>(undefined);
  const searchSequence = useRef(0);
  const playlistTab = useRef<HTMLDivElement>(null);
  const searchTab = useRef<HTMLDivElement>(null);
  const searchPageFocus = useRef(false);
  const currentSearchPage = useRef(0);
  const libraryView = useRef<HTMLDivElement>(null);
  const immersiveView = useRef<HTMLDivElement>(null);
  const coverButton = useRef<HTMLDivElement>(null);
  const immersiveBack = useRef<HTMLDivElement>(null);
  const immersiveControls = useRef<HTMLDivElement>(null);
  const immersiveWake = useRef<HTMLDivElement>(null);
  const lastImmersiveControl = useRef<HTMLElement | null>(null);
  const restoreCoverFocus = useRef(false);
  const dialog = useRef<ReturnType<typeof showModal> | null>(null);
  const heldTrigger = useRef<{ button: GamepadButton; timer: number } | null>(null);
  const { playlist, searchQueue, artwork, index, playing, loadingTrack, currentTrack: current } = state;
  const activeQueue = searchQueue ?? playlist;
  const showSearch = fullscreen && tab === "search";
  const displayed = showSearch ? results : playlist;
  const tracks = displayed?.tracks ?? [];
  const displayedPage = showSearch ? searchPage : page;
  const setDisplayedPage = showSearch ? setSearchPage : setPage;
  const pageCount = Math.max(1, Math.ceil(tracks.length / PAGE_SIZE));
  const first = Math.min(displayedPage, pageCount - 1) * PAGE_SIZE;
  const anyPlayable = activeQueue?.tracks.some(track => track.supported) ?? false;
  const showSettings = settings || !state.configured;
  const currentKey = artworkKey(activeQueue, index, current?.platform);
  const cover = artwork[currentKey];

  useEffect(() => () => dialog.current?.Close(), []);

  const stopTrigger = React.useCallback((button?: GamepadButton) => {
    const hold = heldTrigger.current;
    if (!hold || (button !== undefined && hold.button !== button)) return;
    window.clearTimeout(hold.timer);
    heldTrigger.current = null;
  }, []);
  useEffect(() => {
    const stop = () => stopTrigger();
    const release = (event: Event) => {
      const button = (event as GamepadEvent).detail?.button;
      if (button !== undefined) stopTrigger(button);
    };
    const focusChanged = (event: FocusEvent) => {
      const target = event.target;
      if (target instanceof Node && !libraryView.current?.contains(target) && !immersiveView.current?.contains(target)) {
        stopTrigger();
      }
    };
    window.addEventListener("vgp_onbuttonup", release, true);
    window.addEventListener("focusin", focusChanged);
    window.addEventListener("blur", stop);
    window.addEventListener("gamepaddisconnected", stop);
    document.addEventListener("visibilitychange", stop);
    return () => {
      window.removeEventListener("vgp_onbuttonup", release, true);
      window.removeEventListener("focusin", focusChanged);
      window.removeEventListener("blur", stop);
      window.removeEventListener("gamepaddisconnected", stop);
      document.removeEventListener("visibilitychange", stop);
      stop();
    };
  }, [stopTrigger]);
  useLayoutEffect(() => { stopTrigger(); }, [stopTrigger, current, showSettings, immersive]);

  const closeImmersive = () => setImmersive(value => value === "open" ? "closing" : value);
  const openImmersive = () => {
    player.enableAudioAnalysis();
    lastImmersiveControl.current = null;
    setControlsVisible(true);
    setImmersive("open");
  };
  useLayoutEffect(() => {
    if (libraryView.current) libraryView.current.inert = immersive !== null;
    if (immersive === null && restoreCoverFocus.current) {
      restoreCoverFocus.current = false;
      coverButton.current?.focus({ preventScroll: true });
    }
  }, [immersive]);
  useLayoutEffect(() => {
    if (immersive !== "open") return;
    if (!controlsVisible) {
      immersiveWake.current?.focus({ preventScroll: true });
      return;
    }
    const last = lastImmersiveControl.current;
    const target = last?.isConnected && !last.matches(':disabled,[aria-disabled="true"]') ? last : immersiveBack.current;
    target?.focus({ preventScroll: true });
  }, [immersive, controlsVisible]);
  const wakeControls = React.useCallback(() => {
    setControlsVisible(true);
    window.clearTimeout(hideControls.current);
    hideControls.current = window.setTimeout(() => {
      const active = document.activeElement;
      if (active instanceof HTMLElement && immersiveControls.current?.contains(active)) {
        lastImmersiveControl.current = active;
      }
      setControlsVisible(false);
    }, IMMERSIVE_IDLE_MS);
  }, []);
  useEffect(() => {
    if (immersive !== "open") return;
    wakeControls();
    return () => window.clearTimeout(hideControls.current);
  }, [immersive, wakeControls]);
  useEffect(() => {
    if (immersive === null) return;
    const onEscape = (event: KeyboardEvent) => {
      if (event.key !== "Escape") return;
      event.preventDefault();
      event.stopImmediatePropagation();
      closeImmersive();
    };
    window.addEventListener("keydown", onEscape, true);
    return () => window.removeEventListener("keydown", onEscape, true);
  }, [immersive]);
  useEffect(() => {
    if (immersive !== "closing") return;
    const reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    const timer = window.setTimeout(() => {
      restoreCoverFocus.current = true;
      setImmersive(null);
    }, reducedMotion ? 0 : immersiveTransitionMs);
    return () => window.clearTimeout(timer);
  }, [immersive]);

  useEffect(() => { void player.initialize(); }, [player]);
  useEffect(() => { setAddress(state.inputServer); }, [state.inputServer]);
  useEffect(() => { setConnectionMode(state.connectionMode === "lan" ? "lan" : "manual"); }, [state.connectionMode]);
  useEffect(() => { if (state.hasDraft) setSettings(true); }, [state.hasDraft]);
  useEffect(() => { setPage(0); }, [playlist?.revision, state.server]);
  useLayoutEffect(() => {
    if (browserScroll.current) browserScroll.current.scrollTop = 0;
  }, [showSearch, displayed?.revision, first]);
  useLayoutEffect(() => {
    currentSearchPage.current = searchPage;
    if (!searchPageFocus.current) return;
    searchPageFocus.current = false;
    if (showSearch) browserScroll.current?.querySelector<HTMLElement>(".np-track")?.focus();
  }, [showSearch, first, searchPage]);
  useEffect(() => {
    if (!showSearch || showSettings || immersive !== null || searching || pageCount < 2) return;
    const browser = browserScroll.current;
    const input = window.SteamClient?.Input;
    let lastFlip = -Infinity;
    let lastWheel = -Infinity;
    let lastRaw = -Infinity;
    const tilted = new Set<number>();
    const allowed = (target: EventTarget | null) => !dialog.current && target instanceof Element
      && libraryView.current?.contains(target) && !target.closest(textInput);
    const flip = (direction: number) => {
      const now = performance.now();
      if (now - lastFlip < 160) return;
      const page = currentSearchPage.current;
      const next = Math.max(0, Math.min(page + direction, pageCount - 1));
      if (next === page) return;
      lastFlip = now;
      currentSearchPage.current = next;
      searchPageFocus.current = !!document.activeElement?.closest(".np-track");
      setSearchPage(next);
    };
    const handleStick = (controller: number, x: number, y: number) => {
      if (!Number.isFinite(x) || !Number.isFinite(y)) return;
      if (Math.hypot(x, y) < 0.28) tilted.delete(controller);
      if (tilted.has(controller) || Math.abs(x) < 0.58 || Math.abs(x) <= Math.abs(y) * 1.25) return;
      tilted.add(controller);
      if (allowed(document.activeElement)) flip(Math.sign(x));
    };
    const raw = input?.RegisterForControllerStateChanges?.(states => {
      if (!Array.isArray(states)) return;
      for (const { unControllerIndex, sRightStickX, sRightStickY } of states) {
        if (!Number.isFinite(sRightStickX) || !Number.isFinite(sRightStickY)) continue;
        lastRaw = performance.now();
        handleStick(unControllerIndex, sRightStickX / 32767, sRightStickY / 32767);
      }
    });
    type ScrollInput = (controller: number, action: number, pressed: boolean, x: number, y: number) => void;
    const registerAnalog = input?.RegisterForControllerAnalogInputMessages as unknown as
      | ((callback: ScrollInput) => { unregister(): void }) | undefined;
    const analog = registerAnalog?.call(input, (controller, action, _pressed, x, y) => {
      if (action === STEAM_ANALOG_SCROLL && performance.now() - lastRaw > 250) handleStick(controller, x, y);
    });
    const wheel = (event: WheelEvent) => {
      if (Math.abs(event.deltaX) <= Math.abs(event.deltaY) * 1.25 || !allowed(event.target)) return;
      event.preventDefault();
      const now = performance.now();
      if (now - lastWheel > 200 && tilted.size === 0) flip(Math.sign(event.deltaX));
      lastWheel = now;
    };
    browser?.addEventListener("wheel", wheel, { passive: false });
    return () => {
      raw?.unregister();
      analog?.unregister();
      browser?.removeEventListener("wheel", wheel);
    };
  }, [showSearch, showSettings, immersive, searching, pageCount]);
  useEffect(() => {
    if (!showSettings && activeQueue && index >= 0) void player.loadArtwork(activeQueue, index, current?.platform);
  }, [player, activeQueue, index, current?.platform, showSettings]);
  useEffect(() => {
    if (showSettings || !displayed) return;
    let cancelled = false;
    const end = Math.min(first + PAGE_SIZE, displayed.tracks.length);
    const loadPage = async () => {
      for (let row = first; !cancelled && row < end; row++) await player.loadArtwork(displayed, row);
    };
    void loadPage();
    return () => { cancelled = true; };
  }, [player, displayed, first, showSettings]);

  async function connect() {
    if (await player.configure(address, secret, connectionMode)) {
      searchSequence.current++;
      setSecret("");
      setResults(null);
      setSearchError("");
      setSearching(false);
      setSettings(false);
    }
  }

  async function runSearch(term = query, platform = source) {
    const keyword = term.trim().slice(0, 100);
    if (!keyword) return;
    const request = ++searchSequence.current;
    setSearching(true);
    setSearchError("");
    try {
      const found = await player.searchMusic(platform, keyword);
      if (searchSequence.current === request) {
        setResults(found);
        setSearchPage(0);
      }
    } catch (error) {
      if (searchSequence.current === request) {
        setSearchError(error instanceof Error ? error.message : "搜索失败，请重试。");
      }
    } finally {
      if (searchSequence.current === request) setSearching(false);
    }
  }

  useEffect(() => {
    if (entry?.view === "search") void runSearch(entry.query, "all");
  }, [entry, player]);

  function openDialog(title: string, render: (close: () => void) => React.ReactNode) {
    if (dialog.current) return;
    stopTrigger();
    const close = () => modal.Close();
    const modal = showModal(render(close), window, { strTitle: title, bNeverPopOut: true });
    dialog.current = modal;
    void modal.ClosedPromise.then(() => { if (dialog.current === modal) dialog.current = null; });
  }

  function searchFromRow(term: string) {
    const keyword = term.trim().slice(0, 100);
    if (!keyword) return;
    if (!fullscreen) {
      openFullscreen({ view: "search", query: keyword });
      return;
    }
    setQuery(keyword);
    setSource("all");
    setResults(null);
    setTab("search");
    window.requestAnimationFrame(() => searchTab.current?.focus({ preventScroll: true }));
    void runSearch(keyword, "all");
  }

  function openTrackMenu(track: Track) {
    openDialog("曲目菜单", close => <TrackSearchDialog track={track} close={close}
      search={term => { close(); searchFromRow(term); }} />);
  }

  function playRow(track: Track, row: number) {
    const queue = showSearch ? results : null;
    if (!track.sources) {
      void player.playAt(row, true, queue);
      return;
    }
    openDialog("选择播放平台", close => <PlaybackSourceDialog track={track} iconColor={iconColor} close={close}
      select={id => { close(); void player.playAt(row, true, queue, id); }} />);
  }

  function shortcutAllowed(event: GamepadEvent) {
    return !showSettings && !dialog.current && !event.defaultPrevented
      && !(event.target instanceof Element && event.target.closest(textInput));
  }

  function switchLibrarySection(direction: number, target: EventTarget | null) {
    const isPlayer = target instanceof Element && !!target.closest(".np-left");
    const section = isPlayer ? 0 : showSearch ? 2 : 1;
    const next = section + direction;
    if (next === 0) coverButton.current?.focus({ preventScroll: true });
    if (next === 1 || next === 2) {
      setTab(next === 1 ? "playlist" : "search");
      (next === 1 ? playlistTab : searchTab).current?.focus({ preventScroll: true });
    }
  }

  const canSeek = index >= 0 && !loadingTrack && state.duration > 0;
  function startTrigger(button: GamepadButton) {
    if (heldTrigger.current?.button === button) return;
    stopTrigger();
    const direction = button === GamepadButton.TRIGGER_LEFT ? -1 : 1;
    const step = () => {
      const { position, duration } = player.snapshot();
      const next = Math.max(0, Math.min(position + direction, duration));
      if (next !== position) player.seek(next);
    };
    const repeat = () => {
      const hold = heldTrigger.current;
      if (!hold || hold.button !== button) return;
      if (immersive === "open") wakeControls();
      step();
      hold.timer = window.setTimeout(repeat, SEEK_REPEAT_MS);
    };
    step();
    heldTrigger.current = { button, timer: window.setTimeout(repeat, SEEK_HOLD_DELAY_MS) };
  }

  const gamepad = {
    onSecondaryActionDescription: !showSettings ? (immersive === "open" ? "关闭大屏" : "打开大屏") : undefined,
    onOptionsActionDescription: index >= 0 && !showSettings ? (playing ? "暂停" : "继续播放") : undefined,
    onButtonDown: (event: GamepadEvent) => {
      if (!shortcutAllowed(event)) return;
      if (immersive === "open") wakeControls();
      const button = event.detail?.button;
      if (canSeek && (button === GamepadButton.TRIGGER_LEFT || button === GamepadButton.TRIGGER_RIGHT)) {
        consumeGamepad(event);
        if (!event.detail.is_repeat) startTrigger(button);
      } else if (fullscreen && (button === GamepadButton.BUMPER_LEFT || button === GamepadButton.BUMPER_RIGHT)) {
        consumeGamepad(event);
        if (!event.detail.is_repeat && immersive !== "closing") {
          stopTrigger();
          const direction = button === GamepadButton.BUMPER_LEFT ? -1 : 1;
          if (immersive === "open") void player.move(direction, false, { restartCurrent: false });
          else switchLibrarySection(direction, event.target);
        }
      }
    },
    onButtonUp: (event: GamepadEvent) => {
      const button = event.detail?.button;
      if (button === GamepadButton.TRIGGER_LEFT || button === GamepadButton.TRIGGER_RIGHT) stopTrigger(button);
    },
    onSecondaryButton: (event: GamepadEvent) => {
      if (!shortcutAllowed(event)) return;
      consumeGamepad(event);
      if (event.detail?.is_repeat || immersive === "closing") return;
      if (immersive === "open") closeImmersive();
      else if (fullscreen) openImmersive();
      else openFullscreen({ view: "immersive" });
    },
    onOptionsButton: (event: GamepadEvent) => {
      if (!shortcutAllowed(event) || index < 0 || loadingTrack) return;
      consumeGamepad(event);
      if (immersive === "open") wakeControls();
      if (!event.detail?.is_repeat) void player.toggle();
    },
  };

  function playbackControls(wide = false) {
    return <>
      <div className="np-seek">
        <PlayerRange key={currentKey} label="播放进度" value={state.position} max={state.duration} step={5}
          disabled={index < 0 || loadingTrack} onChange={value => player.seek(value)} format={clock} />
      </div>
      <Focusable className="np-transport" flow-children="horizontal">
        {wide && <MediaButton ref={immersiveBack} title="返回完整播放器" onClick={closeImmersive}><FaArrowLeft /></MediaButton>}
        <MediaButton title="随机播放" active={state.shuffle} disabled={!anyPlayable} onClick={() => player.shuffle()}><FaRandom /></MediaButton>
        <MediaButton title="上一首" disabled={index < 0} onClick={() => { void player.move(-1); }}><FaStepBackward /></MediaButton>
        <MediaButton title={playing ? "暂停" : "播放"} primary disabled={!anyPlayable || loadingTrack} onClick={() => { void player.toggle(); }}>
          {playing ? <FaPause /> : <FaPlay />}
        </MediaButton>
        <MediaButton title="下一首" disabled={!anyPlayable} onClick={() => { void player.move(1); }}><FaStepForward /></MediaButton>
        <MediaButton title={state.repeatOne ? "单曲循环" : state.repeat ? "歌单循环" : "顺序播放"}
          active={state.repeat || state.repeatOne} disabled={!anyPlayable} onClick={() => player.repeat()}>
          <FaRedo />{state.repeatOne && <small className="np-repeat-one">1</small>}
        </MediaButton>
        {wide && <MediaButton title="停止播放" disabled={index < 0} onClick={() => player.stop()}><FaStop /></MediaButton>}
      </Focusable>
      <Focusable className="np-bottom" flow-children="horizontal">
        <div className="np-volume"><FaVolumeDown aria-hidden="true" />
          <PlayerRange label="音量" value={state.volume} max={100} step={5}
            onChange={value => player.volume(value)} format={n => `${Math.round(n)}%`} />
        </div>
        {!wide && <MediaButton title="停止播放" disabled={index < 0} onClick={() => player.stop()}><FaStop /></MediaButton>}
      </Focusable>
    </>;
  }

  return <main className={`np-decky${fullscreen ? " np-fullscreen" : ""}`} data-theme={state.theme}
    data-immersive={immersive ?? undefined} data-dark-accent={isDarkAccent(accent)} aria-label="NeriPlayer"
    style={{
      "--np-accent": accent,
      "--np-record-color": recordMode === "custom" ? recordColor : accent,
      "--np-platform-override": iconColor,
    } as React.CSSProperties}>
    <style>{styles}</style>
    <Focusable ref={libraryView} className={showSettings ? "np-content np-content-settings" : "np-content"}
      {...gamepad} flow-children="vertical" noFocusRing aria-hidden={immersive !== null || undefined}>
      <div className="np-top">
        <span className="np-service"><Logo size={fullscreen ? 36 : 24} /><span>{fullscreen ? "NeriPlayer" : "服务中转"}</span></span>
        <Focusable className="np-header-actions" flow-children="horizontal">
          {fullscreen
            ? <Key title="返回" onClick={() => Navigation.NavigateBack()}><FaArrowLeft /></Key>
            : <Key title="打开完整播放器" onClick={() => openFullscreen()}><FaExpand /></Key>}
          <Key title="刷新歌单" disabled={!state.configured || state.busy} onClick={() => { void player.refresh(); }}><FaSyncAlt /></Key>
          <Key title={settings ? "关闭设置" : "设置"} active={settings} onClick={() => setSettings(!settings)}><FaCog /></Key>
        </Focusable>
      </div>

      {showSettings && <Focusable className="np-settings" flow-children="vertical">
        <h2>连接设置</h2>
        <Focusable className="np-tabs np-connection-modes" flow-children="horizontal" role="group" aria-label="连接方式">
          {([["manual", "手动配置"], ["lan", "局域网配置"]] as const).map(([mode, label]) =>
            <DialogButton key={mode} className="np-tab" aria-pressed={connectionMode === mode} disabled={state.busy}
              onClick={() => {
                if (connectionMode === mode) return;
                setConnectionMode(mode);
                setSecret("");
              }}>{label}</DialogButton>)}
        </Focusable>
        {connectionMode === "manual" && <div className="np-field"><TextField label="中转服务器地址" value={address} placeholder="https://example.com/neriplayer"
          disabled={state.busy} onChange={event => setAddress(event.currentTarget.value)} /></div>}
        <div className="np-field"><TextField label={connectionMode === "lan" ? "局域网密钥" : "中转密钥"} bIsPassword value={secret}
          placeholder={connectionMode === "lan" ? "服务器允许免密时可留空" : state.hasSavedKey ? "已保存密钥，留空即可沿用" : "粘贴中转密钥"}
          disabled={state.busy} onChange={event => setSecret(event.currentTarget.value)} /></div>
        {connectionMode === "manual" && state.hasDraft && <p className="np-draft">上次提交的连接资料已保存，可以重试。</p>}
        {connectionMode === "lan" && state.lanError && state.lanError !== state.error && <p className="np-error" role="status">{state.lanError}</p>}
        {connectionMode === "lan" && !!state.lanServers?.length && <p className="np-draft">
          已发现 {state.lanServers.length} 台设备{state.server ? ` · 已连接 ${state.server}` : ""}</p>}
        <DialogButton className="np-connect" disabled={state.busy || (connectionMode === "manual"
          && (!address.trim() || (!secret.trim() && !state.hasSavedKey)))} onClick={() => { void connect(); }}>
          {state.busy ? "正在连接…" : connectionMode === "lan" ? "查找并连接" : state.hasDraft ? "重试连接" : "验证并保存"}</DialogButton>
      </Focusable>}

      {showSettings && <Focusable className="np-settings np-playback-settings" flow-children="vertical">
        <h2>外观设置</h2>
        <div className="np-setting-row">
          <DropdownItem label="主题色" layout="below" bottomSeparator="none"
            rgOptions={themeOptions}
            selectedOption={state.theme} onChange={item => player.setTheme(item.data)} />
        </div>
        {state.theme === "custom" && <ColorField label="自定义 HEX 色值" color={state.customAccent}
          save={color => player.setCustomAccent(color)} />}
        <div className="np-setting-row">
          <DropdownItem label="沉浸唱片颜色" layout="below" bottomSeparator="none" rgOptions={recordOptions}
            selectedOption={recordMode} onChange={item => player.setArtColors({ recordMode: item.data })} />
        </div>
        {recordMode === "custom" && <ColorField label="唱片 HEX 色值" color={recordColor}
          save={color => player.setArtColors({ recordColor: color })} />}
        <div className="np-setting-row">
          <DropdownItem label="平台 Logo 颜色" layout="below" bottomSeparator="none" rgOptions={platformOptions}
            selectedOption={platformMode} onChange={item => player.setArtColors({ platformMode: item.data })} />
        </div>
        {platformMode === "custom" && <ColorField label="平台 Logo HEX 色值" color={platformColor}
          save={color => player.setArtColors({ platformColor: color })} />}
        <h2>播放设置</h2>
        <div className="np-setting-row">
          <ToggleField label="桌面支持（实验性）"
            description="在 KDE 系统托盘自动启动播放器，首次启用需联网下载组件"
            checked={state.desktopSupport.enabled} disabled={!state.desktopSupport.available || state.desktopSupport.busy}
            onChange={enabled => player.setDesktopSupport(enabled)} bottomSeparator="none" />
        </div>
        <DesktopSetup support={state.desktopSupport} />
        <div className="np-setting-row">
          <ToggleField label="Steam 原生音轨支持" description="在游戏库音轨分类中显示「音理音理!」，通过 Steam 音乐面板控制播放（实验功能）"
            checked={state.steamSoundtrack} onChange={enabled => player.setSteamSoundtrack(enabled)} bottomSeparator="none" />
        </div>
        {state.steamSoundtrackIssue && <p className="np-error" role="status">{state.steamSoundtrackIssue}</p>}
        <div className="np-setting-row">
          <ToggleField label="预加载下一曲" description="本曲距结束约 30 秒时，提前缓存下一首的开头"
            checked={state.preloadNext} onChange={enabled => player.setPreloadNext(enabled)} bottomSeparator="none" />
        </div>
        {Object.entries(platformQualities).map(([platform, choices]) =>
          <div className="np-setting-row" key={platform}>
            {choices.length > 1 ? <DropdownItem label={platforms[platform]} layout="below" bottomSeparator="none"
              rgOptions={choices.map(data => ({ data, label: qualityLabels[data] }))}
              selectedOption={state.quality[platform]} onChange={item => player.setQuality(platform, item.data)} />
              : <div className="np-fixed-quality"><span>{platforms[platform]}</span><span>{qualityLabels[choices[0]]}</span></div>}
          </div>)}
        <h2>综合搜索包含平台</h2>
        {searchPlatforms.map(id => <div className="np-setting-row" key={id}>
          <ToggleField label={platforms[id]} checked={state.combinedPlatforms.includes(id)}
            onChange={enabled => player.setCombinedPlatform(id, enabled)} bottomSeparator="none" />
        </div>)}
      </Focusable>}

      {state.error && <div className="np-error" role="alert">{state.error}</div>}

      {!showSettings && <Focusable className="np-library" flow-children={fullscreen && !stacked ? "horizontal" : "vertical"} noFocusRing>
        <Focusable className="np-left" flow-children="vertical" noFocusRing>
        <section className="np-player" aria-label="播放控制">
          <div className="np-player-intro">
            {fullscreen ? <DialogButton ref={coverButton} className="np-art-open" aria-label="打开沉浸播放"
              onOKActionDescription="打开沉浸播放" onClick={openImmersive}>
              <Art playing={playing} cover={cover} />
            </DialogButton> : <Art playing={playing} cover={cover} />}
            <div className="np-now">
              <div className="np-state"><i className={playing ? "np-live" : ""} />
                {loadingTrack ? "获取音源" : state.buffering ? "正在缓冲" : playing ? "正在播放"
                  : current ? (state.error ? "播放未开始" : "已暂停") : "服务器歌单"}
              </div>
              <h2 title={current?.name ?? playlist?.name}>{current?.name || playlist?.name || "随时听歌"}</h2>
              <p>{current ? <TrackCredits track={current} preview={state.preview} />
                : state.busy ? "正在读取歌单…" : playlist ? `${playlist.tracks.length} 首曲目` : "服务器还没有共享歌单"}</p>
            </div>
          </div>
          {playbackControls()}
        </section>
        {fullscreen && <Lyrics key={currentKey} queue={activeQueue} index={index} position={state.position} platform={current?.platform} />}
        </Focusable>

        {(fullscreen || playlist) && <Focusable className="np-queue" flow-children="vertical" noFocusRing
          role="region" aria-label={showSearch ? "搜索音乐" : "服务器歌单"}>
          {fullscreen && <Focusable className="np-tabs" flow-children="horizontal">
            <DialogButton ref={playlistTab} className="np-tab" aria-pressed={!showSearch} onClick={() => setTab("playlist")}>歌单</DialogButton>
            <DialogButton ref={searchTab} className="np-tab" aria-pressed={showSearch} onClick={() => setTab("search")}>搜索</DialogButton>
          </Focusable>}
          <div className="np-browser-scroll" ref={browserScroll}>
          {showSearch && <Focusable className="np-search-fields" flow-children="vertical">
            <DropdownItem label="搜索平台" layout="below" bottomSeparator="none"
              rgOptions={[{ data: "all", label: "综合" }, ...searchPlatforms.map(data => ({ data,
                label: <span className="np-platform-choice"
                  style={{ "--np-platform-override": iconColor } as React.CSSProperties}>
                  <PlatformIcon platform={data} label={platforms[data]} /><span>{platforms[data]}</span>
                </span>,
              }))]}
              selectedOption={source} onChange={item => setSource(item.data)} />
            <TextField label="关键词" value={query} placeholder="歌名或歌手" disabled={searching}
              onChange={event => setQuery(event.currentTarget.value.slice(0, 100))}
              onKeyDown={event => { if (event.key === "Enter" && !event.nativeEvent.isComposing) void runSearch(); }} />
            <DialogButton className="np-connect np-search-submit" disabled={searching || !query.trim()}
              onClick={() => { void runSearch(); }}><FaSearch />{searching ? "正在搜索…" : "搜索歌曲"}</DialogButton>
          </Focusable>}
          {showSearch && searchError && <p className="np-error" role="alert">{searchError}</p>}
          {showSearch && !searching && !searchError && !!results?.unavailablePlatforms?.length &&
            <p className="np-error" role="status">
              {results.unavailablePlatforms.map(id => platforms[id] ?? id).join("、")}暂未返回结果，已显示其他平台的结果。
            </p>}
          {displayed && <header><div><h3>{displayed.name}</h3>
            <span>{tracks.length} 首{showSearch ? "" : " · 只读"}</span></div></header>}
          {tracks.length === 0 && <div className="np-empty">{showSearch
            ? results ? "没有找到匹配的歌曲。" : "输入歌名或歌手以搜索。"
            : displayed ? "歌单里还没有曲目。" : "服务器还没有共享歌单。"}</div>}
          <Focusable className="np-track-list" flow-children="vertical">
            {tracks.slice(first, first + PAGE_SIZE).map((track, i) =>
              <TrackRow key={artworkKey(displayed, first + i)} track={track} cover={artwork[artworkKey(displayed, first + i)]}
                active={displayed?.revision === activeQueue?.revision && first + i === index}
                play={() => playRow(track, first + i)} menu={() => openTrackMenu(track)} />)}
          </Focusable>
          {pageCount > 1 && <Focusable className="np-pages" flow-children="horizontal">
            <Key title="上一页" disabled={displayedPage === 0} onClick={() => setDisplayedPage(displayedPage - 1)}><FaArrowLeft /></Key>
            <span>{Math.min(displayedPage + 1, pageCount)} / {pageCount}</span>
            <Key title="下一页" disabled={displayedPage >= pageCount - 1} onClick={() => setDisplayedPage(displayedPage + 1)}><FaArrowRight /></Key>
          </Focusable>}
          </div>
        </Focusable>}
      </Focusable>}
    </Focusable>
    {immersive && <Focusable ref={immersiveView} className="np-immersive" {...gamepad} flow-children="vertical" noFocusRing
      data-controls={controlsVisible ? "visible" : "hidden"}
      onPointerMove={immersive === "open" ? wakeControls : undefined}
      onPointerDown={immersive === "open" ? wakeControls : undefined}
      onClick={immersive === "open" ? wakeControls : undefined}
      onKeyDownCapture={immersive === "open" ? wakeControls : undefined}
      onGamepadDirection={immersive === "open" ? wakeControls : undefined}
      role="dialog" aria-modal="true" aria-label="沉浸播放" onCancelActionDescription="返回播放器"
      onCancelButton={event => { consumeGamepad(event); closeImmersive(); }}>
      <AlbumBackdrop cover={cover} player={player} animate={immersive === "open" && playing && !state.buffering} />
      <div className="np-immersive-body">
        <div className="np-immersive-cover">
          <div className="np-immersive-art">
            <div className="np-record" data-playing={playing}>
              <div className="np-record-spin"><Art playing={playing} cover={cover} /></div>
            </div>
          </div>
          <div className="np-immersive-caption"><h2>{current?.name || "未播放曲目"}</h2>
            {current && <p><TrackCredits track={current} preview={state.preview} /></p>}</div>
        </div>
        <div className="np-immersive-lyrics">
          <Lyrics key={currentKey} queue={activeQueue} index={index} position={state.position} platform={current?.platform} showTitle={false} />
        </div>
      </div>
      {!controlsVisible && <DialogButton ref={immersiveWake} className="np-immersive-wake" aria-label="显示播放控件"
        onOKActionDescription="显示播放控件" onClick={wakeControls} />}
      <div className="np-immersive-controls" inert={!controlsVisible} aria-hidden={!controlsVisible || undefined}>
        <div className="np-immersive-controls-clip">
          <Focusable ref={immersiveControls} className="np-immersive-controls-panel" flow-children="vertical" noFocusRing>
            {playbackControls(true)}
          </Focusable>
        </div>
      </div>
    </Focusable>}
  </main>;
}

export default definePlugin(() => {
  const player = new Player();
  const soundtrack = new SteamSoundtrack(player, squareCover);
  if (player.snapshot().steamSoundtrack) void player.initialize();
  let nextEntry: FullscreenEntry | undefined;
  const openFullscreen = (entry?: FullscreenEntry) => {
    if (entry?.view === "immersive") player.enableAudioAnalysis();
    nextEntry = entry;
    Navigation.Navigate(ROUTE);
    Navigation.CloseSideMenus();
  };
  const FullscreenPlayer = () => {
    const [entry] = useState(() => nextEntry);
    useEffect(() => { nextEntry = undefined; }, []);
    return <Screen player={player} openFullscreen={openFullscreen} fullscreen entry={entry} />;
  };
  routerHook.addRoute(ROUTE, FullscreenPlayer);
  return {
    name: "NeriPlayer Decky",
    titleView: <div className="Title">NeriPlayer</div>,
    icon: <PluginLogo player={player} />,
    content: <Screen player={player} openFullscreen={openFullscreen} />,
    onDismount: () => {
      soundtrack.dispose();
      routerHook.removeRoute(ROUTE);
      player.dispose();
    },
  };
});

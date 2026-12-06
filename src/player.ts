import { callable, getExternalResourceURL } from "@decky/api";
import { ArtColors, defaultArtColors, isTheme, normalizeHex, Theme, themeColor, themes } from "./themes";

export interface Track {
  id: string;
  name: string;
  artist: string;
  artists?: string[];
  album: string;
  platform: string;
  duration: number;
  supported: boolean;
  sub_audio_id?: string;
  sources?: Record<string, Track>;
}

export interface Playlist {
  name: string;
  revision: string;
  tracks: Track[];
  unavailablePlatforms?: string[];
}

export type ConnectionMode = "manual" | "lan";

interface ConnectionStatus {
  server: string;
  configured: boolean;
  inputServer: string;
  hasSavedKey: boolean;
  hasDraft: boolean;
  connectionMode: ConnectionMode;
  lanError: string;
  lanServers: string[];
}

export interface DesktopSupport {
  available: boolean;
  enabled: boolean;
  busy: boolean;
  error: string;
  progress?: { label: string; received: number; total: number } | null;
}

const status = callable<[], ConnectionStatus>("status");
const desktopSupportStatus = callable<[], DesktopSupport>("desktop_support_status");
const changeDesktopSupport = callable<[enabled: boolean], DesktopSupport>("set_desktop_support");
const saveDesktopAppearance = callable<[accent: string, record: string, platform: string], void>("save_desktop_appearance");
const getPlaylist = callable<[], Playlist | null>("get_playlist");
const restoreTrack = callable<[server: string, track: Track], Playlist | null>("restore_track");
const saveConnection = callable<[server: string, key: string | null], Playlist | null>("set_connection");
const connectLan = callable<[key: string], Playlist | null>("connect_lan");
const getArtwork = callable<[revision: string, index: number, platform: string | null], string | null>("get_artwork");
export type Lyric = { at: number; text: string };
export const getLyrics = callable<[revision: string, index: number, platform: string | null], Lyric[]>("get_lyrics");
const search = callable<[platform: string, query: string, includedPlatforms?: readonly SearchPlatform[]], Playlist>("search_music");

export const artworkKey = (queue: Playlist | null, index: number, platform?: string) => {
  if (!queue) return "";
  const alternate = platform && platform !== queue.tracks[index]?.platform ? `:${platform}` : "";
  return `${queue.revision}:${index}${alternate}`;
};
export const searchPlatforms = ["netease", "qq", "kugou", "kuwo", "spotify", "youtube", "bilibili"] as const;
type SearchPlatform = typeof searchPlatforms[number];
const defaultCombinedPlatforms = searchPlatforms.filter(id => id !== "bilibili");
type Playback = { url: string; preview: boolean } | { error: string };
const resolve = callable<[revision: string, index: number, quality: string, warm: boolean, platform: string], Playback>("resolve_track");

export const platforms: Record<string, string> = {
  netease: "网易云", bilibili: "哔哩哔哩", youtube: "YouTube Music", qq: "QQ 音乐",
  kugou: "酷狗音乐", kuwo: "酷我音乐", qishui: "汽水音乐", spotify: "Spotify",
};

const qualityLevels = ["standard", "exhigh", "lossless", "hires"];
export const platformQualities: Record<string, readonly string[]> = {
  netease: qualityLevels, bilibili: ["high", "standard"], youtube: ["high", "standard"],
  qq: qualityLevels, kugou: qualityLevels, kuwo: qualityLevels.slice(0, 3),
  qishui: ["browse"], spotify: ["preview"],
};
export const qualityLabels: Record<string, string> = {
  standard: "标准", exhigh: "高音质", lossless: "无损", hires: "Hi-Res",
  high: "高音质", preview: "公开预览", browse: "仅浏览",
};

const SETTINGS_KEY = "neriplayer-decky.playback";
const LAST_TRACK_KEY = "neriplayer-decky.last-track";
function loadPreferences(): { quality: Record<string, string>; preloadNext: boolean; steamSoundtrack: boolean;
  combinedPlatforms: SearchPlatform[]; theme: Theme; customAccent: string; artColors: ArtColors } {
  const defaults = Object.fromEntries(Object.entries(platformQualities).map(([id, choices]) => [id, choices[0]]));
  try {
    const saved = JSON.parse(localStorage.getItem(SETTINGS_KEY) ?? "{}");
    for (const [platform, options] of Object.entries(platformQualities)) {
      if (options.includes(saved?.quality?.[platform])) defaults[platform] = saved.quality[platform];
    }
    return { quality: defaults, preloadNext: saved?.preloadNext === true, theme: isTheme(saved?.theme) ? saved.theme : "mint",
      steamSoundtrack: saved?.steamSoundtrack === true,
      combinedPlatforms: Array.isArray(saved?.combinedPlatforms)
        ? searchPlatforms.filter(id => saved.combinedPlatforms.includes(id)) : defaultCombinedPlatforms,
      customAccent: normalizeHex(saved?.customAccent) ?? themes.mint.color,
      artColors: {
        recordMode: saved?.artColors?.recordMode === "custom" ? "custom" : "theme",
        recordColor: normalizeHex(saved?.artColors?.recordColor) ?? defaultArtColors.recordColor,
        platformMode: saved?.artColors?.platformMode === "theme" || saved?.artColors?.platformMode === "custom"
          ? saved.artColors.platformMode : "default",
        platformColor: normalizeHex(saved?.artColors?.platformColor) ?? defaultArtColors.platformColor,
      } };
  } catch {
    return { quality: defaults, preloadNext: false, steamSoundtrack: false, combinedPlatforms: defaultCombinedPlatforms,
      theme: "mint", customAccent: themes.mint.color, artColors: defaultArtColors };
  }
}

interface PreloadedTrack {
  revision: string;
  index: number;
  platform: string;
  quality: string;
  started: number;
  result: Promise<Playback | null>;
}

interface State extends ConnectionStatus {
  busy: boolean;
  error: string;
  playlist: Playlist | null;
  searchQueue: Playlist | null;
  artwork: Record<string, string>;
  index: number;
  currentTrack: Track | null;
  loadingTrack: boolean;
  buffering: boolean;
  playing: boolean;
  volume: number;
  position: number;
  duration: number;
  preview: boolean;
  shuffle: boolean;
  repeat: boolean;
  repeatOne: boolean;
  quality: Record<string, string>;
  preloadNext: boolean;
  steamSoundtrack: boolean;
  steamSoundtrackIssue: string;
  desktopSupport: DesktopSupport;
  combinedPlatforms: SearchPlatform[];
  theme: Theme;
  customAccent: string;
  artColors: ArtColors;
}

function message(error: unknown): string {
  const text = typeof error === "string" ? error
    : error && typeof error === "object" && "message" in error && typeof error.message === "string" ? error.message : "";
  return text.replace(/^.*?RelayError:\s*/, "").trim().slice(0, 240)
    || "Decky 未返回错误详情，请重试或重新加载插件。";
}

/** Its lifetime follows the plugin, even if the Quick Access Menu unmounts its content. */
export class Player {
  private audio = new Audio();
  private context?: AudioContext;
  private analyser?: AnalyserNode;
  private analysisAvailable = location.origin === "https://steamloopback.host" && typeof AudioContext !== "undefined";
  private listeners = new Set<() => void>();
  private selection = 0;
  private history: number[] = [];
  private failed = new Set<number>();
  private started = false;
  private disposed = false;
  private desktopPoll?: ReturnType<typeof setTimeout>;
  private desktopAppearance = Promise.resolve();
  private controllerMedia = false;
  private preloaded: PreloadedTrack | null = null;
  private warming = false;
  private artworkPending = new Map<string, Promise<void>>();
  private sourceChoices = new Map<number, string>();
  private lastRemembered: Track | null = null;
  private state: State = {
    server: "", configured: false, inputServer: "", hasSavedKey: false, hasDraft: false,
    connectionMode: "manual", lanError: "", lanServers: [],
    busy: true, error: "", playlist: null, searchQueue: null, artwork: {}, index: -1, currentTrack: null,
    loadingTrack: false, buffering: false, playing: false, volume: 75, position: 0,
    duration: 0, preview: false, shuffle: false, repeat: false, repeatOne: false, steamSoundtrackIssue: "",
    desktopSupport: { available: false, enabled: false, busy: false, error: "" },
    ...loadPreferences(),
  };

  constructor() {
    this.configureAudio();
  }

  private configureAudio() {
    const audio = this.audio;
    audio.preload = "auto";
    audio.volume = this.state.volume / 100;
    if (this.analysisAvailable) audio.crossOrigin = "anonymous";
    audio.addEventListener("timeupdate", () => { if (audio === this.audio) this.timing(); });
    audio.addEventListener("durationchange", () => { if (audio === this.audio) this.timing(); });
    audio.addEventListener("playing", () => {
      if (audio !== this.audio) return;
      this.rememberCurrentTrack();
      this.update({ playing: true, buffering: false });
      this.warmNext();
    });
    audio.addEventListener("pause", () => {
      if (audio === this.audio) this.update({ playing: false, buffering: false });
    });
    audio.addEventListener("waiting", () => {
      if (audio === this.audio && !audio.paused) this.update({ buffering: true });
    });
    audio.addEventListener("ended", () => {
      if (audio !== this.audio) return;
      this.update({ playing: false, buffering: false });
      if (this.state.repeatOne) {
        this.seek(0);
        void this.toggle();
      } else void this.move(1, true);
    });
    audio.addEventListener("error", () => {
      if (audio !== this.audio || !audio.getAttribute("src")) return;
      if (this.analysisAvailable && this.state.loadingTrack) return; // startAudio handles this retry.
      this.trackError("音频加载失败。可重试该曲目，或播放下一首。");
    });
  }

  enableAudioAnalysis() {
    if (!this.analysisAvailable || this.disposed) return;
    try {
      const context = this.context ??= new AudioContext();
      void context.resume().then(() => {
        if (context !== this.context || this.analyser) return;
        const analyser = context.createAnalyser();
        analyser.fftSize = 1024;
        analyser.smoothingTimeConstant = 0.45;
        analyser.connect(context.destination);
        context.createMediaElementSource(this.audio).connect(analyser);
        this.analyser = analyser;
      }).catch(() => {});
    } catch {
      // Audio keeps using the normal element output if analysis cannot be started.
    }
  }

  readSpectrum(bins: Uint8Array<ArrayBuffer>) {
    if (!this.analyser || this.context?.state !== "running") return 0;
    this.analyser.getByteFrequencyData(bins);
    return this.context.sampleRate / this.analyser.fftSize;
  }

  private closeAudioAnalysis() {
    this.analyser?.disconnect();
    if (this.context) void this.context.close().catch(() => {});
    this.analyser = undefined;
    this.context = undefined;
  }

  snapshot = () => this.state;

  subscribe = (listener: () => void) => {
    this.listeners.add(listener);
    return () => { this.listeners.delete(listener); };
  };

  private update(change: Partial<State>) {
    if (this.disposed) return;
    this.state = { ...this.state, ...change };
    for (const callback of this.listeners) callback();
    if (typeof navigator.mediaSession !== "undefined" && this.controllerMedia) {
      navigator.mediaSession.playbackState = this.state.playing ? "playing" : "paused";
    }
  }

  private timing() {
    const time = this.audio.currentTime;
    const duration = this.audio.duration;
    this.update({ position: Number.isFinite(time) ? time : 0,
      duration: Number.isFinite(duration) ? duration : this.state.duration });
    this.warmNext();
  }

  async initialize() {
    if (this.started) return;
    this.started = true;
    this.syncDesktopAppearance();
    void this.checkDesktopSupport(desktopSupportStatus());
    try {
      const config = await status();
      this.update(config);
      if (config.configured) {
        try {
          this.replacePlaylist(await getPlaylist());
        } finally {
          await this.restoreLastTrack(config.server);
        }
      }
    } catch (error) {
      this.update({ error: message(error) });
    } finally {
      this.update({ busy: false });
    }
  }

  private rememberCurrentTrack() {
    const { currentTrack, server, preview } = this.state;
    if (!server || !currentTrack || currentTrack === this.lastRemembered || !this.audio.getAttribute("src")) return;
    const { sources, ...track } = currentTrack;
    try {
      localStorage.setItem(LAST_TRACK_KEY, JSON.stringify({ server, track, preview }));
      this.lastRemembered = currentTrack;
    } catch {
      // Playback still works when Steam's local storage is unavailable.
    }
  }

  private async restoreLastTrack(server: string) {
    const request = this.selection;
    if (this.disposed || this.state.currentTrack || this.state.server !== server) return;
    try {
      const saved = JSON.parse(localStorage.getItem(LAST_TRACK_KEY) ?? "null");
      if (saved?.server !== server || typeof saved.track?.platform !== "string" || typeof saved.track?.id !== "string") return;
      const track: Track = saved.track;
      const playlist = this.state.playlist;
      let index = playlist?.tracks.findIndex(item => item.supported && item.platform === track.platform && item.id === track.id
        && (item.sub_audio_id || "") === (track.sub_audio_id || "")) ?? -1;
      const searchQueue = index < 0 ? await restoreTrack(server, track) : null;
      if (searchQueue) index = 0;
      const currentTrack = (searchQueue ?? playlist)?.tracks[index];
      if (!currentTrack?.supported || request !== this.selection || this.disposed || this.state.server !== server) return;
      const preview = saved.preview === true;
      this.update({ searchQueue, index, currentTrack, preview, position: 0,
        duration: preview ? 30 : Math.max(0, currentTrack.duration / 1000) });
    } catch {
      // A missing or obsolete snapshot must not prevent the player from loading.
    }
  }

  private replacePlaylist(playlist: Playlist | null, force = false) {
    if (force || !this.state.searchQueue && playlist?.revision !== this.state.playlist?.revision) {
      this.stop();
      this.history = [];
      this.failed.clear();
    }
    if (force) {
      this.artworkPending = new Map();
      this.sourceChoices.clear();
    }
    this.update(force ? { playlist, searchQueue: null, artwork: {} } : { playlist });
  }

  async searchMusic(platform: string, query: string) {
    const included = this.state.combinedPlatforms;
    if (platform === "all" && !included.length) throw new Error("请在设置中为综合搜索至少开启一个平台。");
    try {
      return platform === "all" ? await search(platform, query, included) : await search(platform, query);
    } catch (error) {
      throw new Error(message(error));
    }
  }

  async loadArtwork(playlist: Playlist, index: number, platform?: string) {
    const key = artworkKey(playlist, index, platform);
    if (!playlist.tracks[index] || key in this.state.artwork || this.disposed) return;
    const pending = this.artworkPending;
    const existing = pending.get(key);
    if (existing) return existing;
    const task = getArtwork(playlist.revision, index, platform ?? null).then(url => {
      if (this.disposed || this.artworkPending !== pending) return;
      const src = url ? getExternalResourceURL(url) : "";
      const artwork = { ...this.state.artwork, [key]: src };
      if (Object.keys(artwork).length > 1500) delete artwork[Object.keys(artwork)[0]];
      this.update({ artwork });
    }).catch(() => {
      // Artwork is optional. Keep the placeholder and retry on a later visit.
    }).finally(() => { pending.delete(key); });
    pending.set(key, task);
    return task;
  }

  async refresh() {
    if (this.state.busy || !this.state.configured) return;
    this.update({ busy: true, error: "" });
    try {
      this.replacePlaylist(await getPlaylist());
    } catch (error) {
      this.update({ error: message(error) });
    } finally {
      this.update({ busy: false });
    }
  }

  async configure(server: string, key: string, mode: ConnectionMode) {
    if (this.state.busy) return false;
    this.update({ busy: true, error: "" });
    try {
      const playlist = mode === "lan" ? await connectLan(key) : await saveConnection(server, key.trim() ? key : null);
      const config = await status();
      this.replacePlaylist(playlist, true);
      this.update(config);
      return true;
    } catch (error) {
      this.update({ error: message(error) });
      try {
        this.update(await status());
      } catch {
        // The current form can still be retried if the backend is unavailable.
      }
      return false;
    } finally {
      this.update({ busy: false });
    }
  }

  private resetAudio() {
    this.audio.pause();
    this.audio.removeAttribute("src");
    this.audio.load();
  }

  stop() {
    this.selection++;
    this.preloaded = null;
    this.resetAudio();
    this.releaseMediaSession();
    this.update({ index: -1, currentTrack: null, playing: false, loadingTrack: false, buffering: false, position: 0,
      duration: 0, preview: false });
  }

  async playAt(index: number, manual = true, searchQueue = this.state.searchQueue, platform?: string) {
    const playlist = searchQueue ?? this.state.playlist;
    const changedQueue = searchQueue?.revision !== this.state.searchQueue?.revision;
    const listed = playlist?.tracks[index];
    const chosen = platform ?? (changedQueue ? undefined : this.sourceChoices.get(index));
    const selected = chosen ? listed?.sources?.[chosen] ?? (listed?.platform === chosen ? listed : undefined) : listed;
    if (!playlist || !listed || !selected?.supported) return;
    const track = { ...selected, name: listed.name, artist: listed.artist };
    const quality = this.state.quality[track.platform] ?? "standard";
    const warm = this.preloaded;
    this.preloaded = null;
    if (manual || changedQueue) this.failed.clear();
    if (changedQueue) {
      this.history = [];
      this.sourceChoices.clear();
    }
    else if (index !== this.state.index && this.state.index >= 0) this.history.push(this.state.index);
    if (platform) this.sourceChoices.set(index, platform);
    const request = ++this.selection;
    this.resetAudio();
    this.releaseMediaSession();
    this.update({ searchQueue, index, currentTrack: track, loadingTrack: true, buffering: false, playing: false, error: "", preview: false,
      position: 0, duration: Math.max(0, track.duration / 1000) });
    try {
      let playback: Playback | null = null;
      if (warm && warm.revision === playlist.revision && warm.index === index && warm.platform === track.platform && warm.quality === quality
        && Date.now() - warm.started < 60_000) {
        const result = await warm.result;
        if (result && "url" in result) playback = result;
      }
      if (request !== this.selection || this.disposed) return;
      const prefetched = playback !== null;
      playback ??= await resolve(playlist.revision, index, quality, false, track.platform);
      if (request !== this.selection || this.disposed) return;
      if ("error" in playback) {
        this.trackError(playback.error);
        return;
      }
      try {
        await this.startAudio(playback, track);
      } catch (error) {
        if (!prefetched || request !== this.selection || this.disposed
          || error instanceof DOMException && error.name === "NotAllowedError") throw error;
        this.failed.delete(index);
        this.resetAudio();
        this.update({ loadingTrack: true, error: "", position: 0, duration: Math.max(0, track.duration / 1000) });
        const fresh = await resolve(playlist.revision, index, quality, false, track.platform);
        if (request !== this.selection || this.disposed) return;
        if ("error" in fresh) this.trackError(fresh.error);
        else await this.startAudio(fresh, track);
      }
    } catch (error) {
      if (request !== this.selection || this.disposed) return;
      if (error instanceof DOMException && error.name === "NotAllowedError") {
        this.update({ error: "再按一次「播放」开始播放。" });
      } else {
        this.trackError(message(error));
      }
    } finally {
      if (request === this.selection) this.update({ loadingTrack: false });
    }
  }

  private async startAudio(playback: Extract<Playback, { url: string }>, track: Track) {
    const url = getExternalResourceURL(playback.url);
    const request = this.selection;
    this.audio.src = url;
    this.update({ preview: playback.preview, ...(playback.preview ? { duration: 30 } : {}) });
    this.installMediaSession(track);
    try {
      await this.audio.play();
    } catch (error) {
      if (request !== this.selection || this.disposed || !this.analysisAvailable
          || !(error instanceof DOMException) || error.name !== "NotSupportedError") throw error;
      // Some older Decky proxies do not serve media with CORS headers. Retry ordinary streaming.
      this.analysisAvailable = false;
      this.audio.removeAttribute("src");
      this.audio.load();
      this.closeAudioAnalysis();
      this.audio = new Audio();
      this.configureAudio();
      this.audio.src = url;
      await this.audio.play();
    }
  }

  private trackError(error: string) {
    this.failed.add(this.state.index);
    this.preloaded = null;
    this.update({ error, loadingTrack: false, buffering: false, playing: false });
  }

  async toggle() {
    if (this.context) this.enableAudioAnalysis();
    if (this.state.loadingTrack) return;
    if (this.audio.getAttribute("src") && !this.audio.paused) {
      this.audio.pause();
      return;
    }
    if (this.state.index < 0 || !this.audio.getAttribute("src") || this.audio.error) {
      const queue = this.state.searchQueue ?? this.state.playlist;
      const index = this.state.index >= 0 ? this.state.index : queue?.tracks.findIndex(track => track.supported) ?? -1;
      if (index >= 0) await this.playAt(index);
      return;
    }
    const selected = this.selection;
    try {
      await this.audio.play();
      if (selected === this.selection) this.update({ error: "" });
    } catch (error) {
      if (selected === this.selection) this.trackError(message(error));
    }
  }

  async move(direction: 1 | -1, automatic = false, { restartCurrent = true } = {}) {
    const { playlist, searchQueue, repeat, shuffle } = this.state;
    const tracks = (searchQueue ?? playlist)?.tracks ?? [];
    if (!tracks.length) return;
    if (restartCurrent && direction < 0 && this.audio.currentTime > 3 && this.audio.getAttribute("src")) {
      this.seek(0);
      return;
    }
    const canPlay = (i: number) => tracks[i]?.supported && (!automatic || !this.failed.has(i));
    if (shuffle && direction < 0) {
      const previous = this.history.pop();
      if (previous !== undefined && canPlay(previous)) {
        await this.playAt(previous);
        // playAt records the song we just moved back from.
        this.history.pop();
        return;
      }
    }
    const select = async (next: number) => {
      const nextSelection = this.selection + 1;
      await this.playAt(next, !automatic);
      if (automatic && nextSelection === this.selection && this.failed.has(next)) {
        await this.move(direction, true);
      }
    };
    if (shuffle && direction > 0) {
      const next = this.nextIndex(1, automatic);
      if (next < 0) return;
      if (repeat && this.history.includes(next)) this.history = [];
      await select(next);
      return;
    }
    const next = this.nextIndex(direction, automatic);
    if (next >= 0) await select(next);
  }

  private nextIndex(direction: 1 | -1, automatic: boolean) {
    const { playlist, searchQueue, index, repeat, shuffle } = this.state;
    const tracks = (searchQueue ?? playlist)?.tracks ?? [];
    const canPlay = (i: number) => tracks[i]?.supported && (!automatic || !this.failed.has(i));
    if (shuffle && direction > 0) {
      const available = tracks.map((_, i) => i).filter(i => i !== index && canPlay(i));
      const fresh = available.filter(i => !this.history.includes(i));
      const choices = fresh.length || !repeat ? fresh : available;
      if (!choices.length) return repeat && canPlay(index) ? index : -1;
      if (this.preloaded && choices.includes(this.preloaded.index)) return this.preloaded.index;
      return choices[Math.floor(Math.random() * choices.length)];
    }
    for (let count = 1; count <= tracks.length; count++) {
      let next = index + direction * count;
      if (next < 0 || next >= tracks.length) {
        if (!repeat) return -1;
        next = ((next % tracks.length) + tracks.length) % tracks.length;
      }
      if (canPlay(next)) return next;
    }
    return -1;
  }

  private warmNext() {
    const { preloadNext, searchQueue, playing, buffering, duration, position, index } = this.state;
    const playlist = searchQueue ?? this.state.playlist;
    if (!preloadNext || this.state.repeatOne || !playlist || !playing || buffering || index < 0 || duration <= 0 || duration - position > 30
      || this.preloaded || this.warming) return;
    const next = this.nextIndex(1, true);
    const listed = playlist.tracks[next];
    const chosen = this.sourceChoices.get(next);
    const track = chosen ? listed?.sources?.[chosen] ?? listed : listed;
    if (!track || next === index) return;
    this.warming = true;
    const quality = this.state.quality[track.platform] ?? "standard";
    this.preloaded = {
      revision: playlist.revision, index: next, platform: track.platform, quality, started: Date.now(),
      result: resolve(playlist.revision, next, quality, true, track.platform)
        .catch(() => null)
        .finally(() => { this.warming = false; }),
    };
  }

  private savePreferences() {
    try {
      localStorage.setItem(SETTINGS_KEY, JSON.stringify({
        quality: this.state.quality, preloadNext: this.state.preloadNext, theme: this.state.theme,
        customAccent: this.state.customAccent, artColors: this.state.artColors, steamSoundtrack: this.state.steamSoundtrack,
        combinedPlatforms: this.state.combinedPlatforms,
      }));
    } catch {
      // Playback settings remain available for the current session.
    }
  }

  setQuality(platform: string, value: string) {
    if (!platformQualities[platform]?.includes(value) || this.state.quality[platform] === value) return;
    this.preloaded = null;
    this.update({ quality: { ...this.state.quality, [platform]: value } });
    this.savePreferences();
    this.warmNext();
  }

  setTheme(theme: string) {
    if (!isTheme(theme) || this.state.theme === theme) return;
    this.update({ theme });
    this.savePreferences();
    this.syncDesktopAppearance();
  }

  setCustomAccent(input: string) {
    const color = normalizeHex(input);
    if (!color || this.state.customAccent === color) return;
    this.update({ customAccent: color });
    this.savePreferences();
    this.syncDesktopAppearance();
  }

  setArtColors(change: Partial<ArtColors>) {
    this.update({ artColors: { ...this.state.artColors, ...change } });
    this.savePreferences();
    this.syncDesktopAppearance();
  }

  private syncDesktopAppearance() {
    const accent = themeColor(this.state);
    const { recordMode, recordColor, platformMode, platformColor } = this.state.artColors;
    const platform = platformMode === "default" ? "" : platformMode === "theme" ? accent : platformColor;
    this.desktopAppearance = this.desktopAppearance
      .then(() => saveDesktopAppearance(accent, recordMode === "custom" ? recordColor : accent, platform))
      .catch(() => { /* Desktop appearance sync is independent of playback. */ });
  }

  setPreloadNext(enabled: boolean) {
    this.preloaded = null;
    this.update({ preloadNext: enabled });
    this.savePreferences();
    this.warmNext();
  }

  setSteamSoundtrack(enabled: boolean) {
    this.update({ steamSoundtrack: enabled, steamSoundtrackIssue: "" });
    this.savePreferences();
  }

  setSteamSoundtrackIssue(issue: string) {
    if (this.state.steamSoundtrackIssue !== issue) this.update({ steamSoundtrackIssue: issue });
  }

  setDesktopSupport(enabled: boolean) {
    const support = this.state.desktopSupport;
    if (!support.available || support.busy) return;
    this.update({ desktopSupport: { ...support, busy: true, error: "", progress: null } });
    void this.checkDesktopSupport(changeDesktopSupport(enabled));
  }

  private async checkDesktopSupport(request: Promise<DesktopSupport>) {
    try {
      const desktopSupport = await request;
      if (this.disposed) return;
      this.update({ desktopSupport });
      if (desktopSupport.busy) {
        this.desktopPoll = setTimeout(() => { void this.checkDesktopSupport(desktopSupportStatus()); }, 600);
      }
    } catch (error) {
      this.update({ desktopSupport: { ...this.state.desktopSupport, busy: false, error: message(error) } });
    }
  }

  setCombinedPlatform(platform: SearchPlatform, enabled: boolean) {
    this.update({ combinedPlatforms: searchPlatforms.filter(id => id === platform ? enabled : this.state.combinedPlatforms.includes(id)) });
    this.savePreferences();
  }

  seek(seconds: number) {
    if (this.audio.readyState === 0 || !Number.isFinite(seconds)) return;
    this.audio.currentTime = Math.max(0, Math.min(seconds, this.state.duration));
    this.timing();
  }

  volume(value: number) {
    this.audio.volume = Math.max(0, Math.min(100, value)) / 100;
    this.update({ volume: value });
  }

  shuffle() {
    this.history = [];
    this.preloaded = null;
    const shuffle = !this.state.shuffle;
    this.update({ shuffle, ...(shuffle ? { repeatOne: false } : {}) });
    this.warmNext();
  }

  repeat() {
    this.preloaded = null;
    this.update({
      repeatOne: !this.state.repeat && !this.state.repeatOne,
      repeat: this.state.repeatOne,
      shuffle: false,
    });
    this.history = [];
    this.warmNext();
  }

  setRepeatMode(mode: number) {
    this.preloaded = null;
    this.update({ repeat: mode === 1, repeatOne: mode === 2 });
    this.warmNext();
  }

  private installMediaSession(track: Track) {
    if (!navigator.mediaSession || typeof MediaMetadata === "undefined") return;
    navigator.mediaSession.metadata = new MediaMetadata({ title: track.name, artist: track.artist, album: track.album });
    const actions: Partial<Record<MediaSessionAction, MediaSessionActionHandler>> = {
      play: () => { if (this.audio.paused) void this.toggle(); },
      pause: () => this.audio.pause(),
      previoustrack: () => { void this.move(-1); }, nexttrack: () => { void this.move(1); },
      stop: () => this.stop(),
      seekto: action => { if (action.seekTime !== undefined) this.seek(action.seekTime); },
    };
    this.controllerMedia = true;
    for (const [event, callback] of Object.entries(actions)) {
      try { navigator.mediaSession.setActionHandler(event as MediaSessionAction, callback); } catch { /* OS action unavailable */ }
    }
  }

  private releaseMediaSession() {
    if (!this.controllerMedia) return;
    navigator.mediaSession.metadata = null;
    navigator.mediaSession.playbackState = "none";
    const events: MediaSessionAction[] = ["play", "pause", "previoustrack", "nexttrack", "stop", "seekto"];
    for (const event of events) {
      try { navigator.mediaSession.setActionHandler(event, null); } catch { /* OS action unavailable */ }
    }
    this.controllerMedia = false;
  }

  dispose() {
    this.stop();
    this.disposed = true;
    this.closeAudioAnalysis();
    clearTimeout(this.desktopPoll);
    this.listeners.clear();
  }
}

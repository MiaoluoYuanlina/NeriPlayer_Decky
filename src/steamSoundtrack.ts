import { toaster } from "@decky/api";
import { findClassModule, findModuleExport } from "@decky/ui";
import { artworkKey, type Player, type Playlist, type Track } from "./player";

const ALBUM_NAME = "音理音理!";
// Local to SteamUI. This ID is never written to the Steam library or sent to the relay.
const ALBUM_ID = 0x7f4e4552;
const MUSIC_ALBUM = 1 << 13;
const PLAYING = 1;
const PAUSED = 2;
const IDLE = 3;
const COVER_SIZE = 512;
const MAX_CACHED_COVERS = 12;
type Music = Window["SteamClient"]["Music"];
type Playback = Exclude<Parameters<Parameters<Music["RegisterForMusicPlaybackChanges"]>[0]>[0], boolean>;
type PositionListener = Parameters<Music["RegisterForMusicPlaybackPosition"]>[0];
type Overview = NonNullable<ReturnType<Window["appStore"]["m_mapApps"]["get"]>>;
type AppStore = Window["appStore"] & { GetAlbumCoverURLsForApp?: (app: Overview) => string[] };
type AppDetailsStore = {
  GetAppDetails(id: number): unknown;
  RegisterForAppData(id: number, callback?: (value: unknown) => void): { unregister(): void };
};
type MusicStore = { playbackState?: Playback; updatePlaybackState(value: Playback | undefined): void };
type SoundtrackStore = {
  m_mapSoundtrackDetailsData: Map<number, unknown>;
  FetchSoundtrackDetails(id: number): Promise<void>;
  GetTrackDetails(id: number, index: number): { displayName: string; durationSeconds: number } | null;
};

const escapeHtml = (text: string) => text.replace(/[&<>"']/g, char =>
  ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[char]!);

function trackDetails(track: Track) {
  return {
    displayName: escapeHtml([track.name || "未命名曲目", track.artist].filter(Boolean).join(" · ")),
    durationSeconds: Math.max(0, Math.round(track.duration / 1000)),
  };
}

async function cropAlbumArtwork(source: string, signal: AbortSignal): Promise<string> {
  const response = await fetch(source, { credentials: "include", signal });
  if (!response.ok) throw new Error("Album artwork unavailable");
  const image = await createImageBitmap(await response.blob());
  try {
    const size = Math.min(image.width, image.height);
    const canvas = document.createElement("canvas");
    canvas.width = canvas.height = COVER_SIZE;
    const context = canvas.getContext("2d");
    if (!context || !size) throw new Error("Album artwork cannot be cropped");
    context.imageSmoothingQuality = "high";
    context.drawImage(image, (image.width - size) / 2, (image.height - size) / 2, size, size,
      0, 0, COVER_SIZE, COVER_SIZE);
    return canvas.toDataURL("image/jpeg", 0.9);
  } finally {
    image.close();
  }
}

/** Connect the existing player to the SteamUI soundtrack views. All changes are confined to this UI session. */
export class SteamSoundtrack {
  private teardown: (() => void)[] = [];
  private readonly unsubscribe: () => void;
  private active = false;
  private failed = false;
  private retry = 0;
  private retryTimer?: number;
  private appStore?: AppStore;
  private makeOverview?: () => Overview;
  private app?: Overview;
  private store?: MusicStore;
  private tracks?: SoundtrackStore;
  private realPlayback?: Playback;
  private pauseReal?: () => void;
  private preferred = false;
  private owns = false;
  private lastTrack: Track | null = null;
  private lastPlaying = false;
  private list: Playlist | null | undefined;
  private artwork = "";
  private artworkSource = "";
  private artworkRequest?: AbortController;
  private squareArtwork = new Map<string, string>();
  private lastPosition = -1;
  private stateKey = "";
  private volumeBeforeMute = 75;
  private listeners = new Set<PositionListener>();

  constructor(private readonly player: Player, private readonly fallbackArt: string) {
    this.unsubscribe = player.subscribe(() => this.sync());
    this.sync();
  }

  dispose() {
    this.unsubscribe();
    this.detach();
    this.listeners.clear();
  }

  private patch<T extends object, K extends keyof T>(target: T, key: K, wrap: (original: T[K]) => T[K]) {
    const original = target[key];
    if (typeof original !== "function") throw new Error(`SteamUI method ${String(key)} unavailable`);
    const descriptor = Object.getOwnPropertyDescriptor(target, key);
    const value = wrap(original);
    Object.defineProperty(target, key, descriptor?.configurable === false ? { value }
      : { value, configurable: true, writable: true, enumerable: descriptor?.enumerable ?? false });
    this.teardown.push(() => {
      if (target[key] !== value) return;
      if (descriptor) Object.defineProperty(target, key, descriptor);
      else Reflect.deleteProperty(target, key);
    });
  }

  private installLibraryCoverStyles() {
    const classes = findClassModule(value => value.LibraryItemBox && value.InCollection
      && value.PortraitImage && value.Capsule && value.SoundtrackCollection);
    if (!classes) return;

    const image = `img[alt=${JSON.stringify(ALBUM_NAME)}]`;
    const portrait = `.${CSS.escape(classes.PortraitImage)}.${CSS.escape(classes.Capsule)}`;
    const card = `.${CSS.escape(classes.LibraryItemBox)}.${CSS.escape(classes.InCollection)}:has(> ${portrait} ${image})`;
    const cover = `${card} > ${portrait}`;
    // The native collection grid can give a soundtrack a portrait-sized slot.
    // Size the visible card and its artwork independently of that slot.
    const style = document.createElement("style");
    style.textContent = `
      ${card} {
        box-sizing: border-box !important;
        width: 100% !important;
        height: auto !important;
        min-height: 0 !important;
        aspect-ratio: 1 / 1 !important;
        margin-top: 0 !important;
        border-width: 0 !important;
      }
      ${cover} {
        position: absolute !important;
        inset: 0 !important;
        box-sizing: border-box !important;
        width: 100% !important;
        height: 100% !important;
        padding: 0 !important;
        overflow: hidden;
      }
      ${cover} ${image} {
        display: block;
        width: 100% !important;
        height: 100% !important;
        object-fit: cover !important;
      }
    `;
    document.head.append(style);
    this.teardown.push(() => style.remove());
  }

  private attach(appStore: AppStore, music: Music) {
    const bridge = this;
    const apps = window.SteamClient.Apps;
    const appDetails = window.appDetailsStore as unknown as AppDetailsStore | undefined;
    const store = findModuleExport(value => typeof value?.updatePlaybackState === "function"
      && typeof value?.Init === "function" && "m_playbackState" in value) as MusicStore | undefined;
    const tracks = findModuleExport(value => typeof value?.FetchSoundtrackDetails === "function"
      && typeof value?.GetTrackDetails === "function" && value?.m_mapSoundtrackDetailsData?.delete) as SoundtrackStore | undefined;
    const classes = findClassModule(value => value.SoundtrackPanel && value.TrackListing
      && value.AlbumName && value.PlayButton && value.TrackListContainer);
    const controls = findClassModule(value => value.ControlBlock && value.Controls && value.IconButton && value.Large && value.QuickAccess);
    const example = appStore.m_mapApps.values().next().value;
    const hasAlbumCovers = typeof appStore.GetAlbumCoverURLsForApp === "function";
    const hasAlbumCover = typeof appStore.GetAlbumCoverURLForApp === "function";
    if (!appDetails || !store || !tracks || !classes || !controls || !example || appStore.m_mapApps.has(ALBUM_ID)
        || !(hasAlbumCovers || hasAlbumCover)) throw new Error("Soundtrack view API unavailable");
    if (Array.from(appStore.m_mapApps.values()).some(app => app?.display_name === ALBUM_NAME)) {
      throw new Error("Local soundtrack name conflict");
    }

    const Constructor = Object.getPrototypeOf(example).constructor as new () => Overview;
    this.makeOverview = () => Object.assign(new Constructor(), {
      appid: ALBUM_ID, display_name: ALBUM_NAME, sort_as: ALBUM_NAME,
      visible_in_game_list: true, subscribed_to: true, app_type: MUSIC_ALBUM, canonicalAppType: MUSIC_ALBUM,
      optional_parent_app_id: 0, owner_account_id: 0, local_cache_version: 0,
      m_setStoreCategories: new Set(), m_setStoreTags: new Set(), m_setContentDescriptors: new Set(),
      per_client_data: [{ clientid: "0", installed: true, is_available_on_current_platform: true,
        display_status: 11, status_percentage: 100, bytes_total: "0", bytes_downloaded: "0", cloud_status: 0 }],
      remote_per_client_data: [], most_available_clientid: "0", selected_clientid: "0",
    });
    this.appStore = appStore;
    this.store = store;
    this.tracks = tracks;
    this.realPlayback = store.playbackState?.uSoundtrackAppId !== ALBUM_ID ? store.playbackState : undefined;
    this.pauseReal = music.TogglePlayPause.bind(music);

    if (hasAlbumCovers) {
      this.patch(appStore, "GetAlbumCoverURLsForApp", original => function(this: AppStore, app) {
        return app?.appid === ALBUM_ID ? [bridge.artwork || bridge.fallbackArt] : original!.call(this, app);
      });
    }
    if (hasAlbumCover) {
      this.patch(appStore, "GetAlbumCoverURLForApp", original => function(this: AppStore, app) {
        return app?.appid === ALBUM_ID ? bridge.artwork || bridge.fallbackArt : original.call(this, app);
      });
    }

    const details = { unAppID: ALBUM_ID, strDisplayName: ALBUM_NAME, eDisplayStatus: 11 };
    this.patch(appDetails, "GetAppDetails", original => function(this: AppDetailsStore, id) {
      return id === ALBUM_ID ? details : original.call(this, id);
    });
    this.patch(appDetails, "RegisterForAppData", original => function(this: AppDetailsStore, id, callback) {
      if (id !== ALBUM_ID) return original.call(this, id, callback);
      callback?.(details);
      return { unregister() {} };
    });
    this.patch(apps, "GetSoundtrackDetails", original => async function(this: typeof apps, id) {
      if (id !== ALBUM_ID) return original.call(this, id);
      return {
        tracks: (bridge.player.snapshot().playlist?.tracks ?? []).map((track, index) => {
          const info = trackDetails(track);
          return { discNumber: 1, trackNumber: index + 1, durationSeconds: info.durationSeconds,
            trackDisplayName: info.displayName };
        }),
        metadata: { artist: "NeriPlayer" }, vecAdditionalImageAssetURLs: [],
        strCoverImageAssetURL: bridge.artwork || bridge.fallbackArt,
      };
    });
    this.patch(tracks, "GetTrackDetails", original => function(this: SoundtrackStore, id, index) {
      const { currentTrack } = bridge.player.snapshot();
      if (id === ALBUM_ID && index === -1) return currentTrack ? trackDetails(currentTrack) : null;
      return original.call(this, id, index);
    });

    this.installLibraryCoverStyles();
    this.installMusicControls(music);
    const playback = music.RegisterForMusicPlaybackChanges(value => {
      const real = typeof value === "object" && value?.uSoundtrackAppId > 0 && value.uSoundtrackAppId !== ALBUM_ID ? value : undefined;
      this.realPlayback = real;
      if (real?.ePlaybackStatus === PLAYING && this.owns) {
        this.owns = this.preferred = false;
        const state = this.player.snapshot();
        if (state.loadingTrack) this.player.stop();
        else if (state.playing) void this.player.toggle();
      }
      queueMicrotask(() => { if (this.active) this.publish(); });
    });
    this.teardown.push(() => playback.unregister());

    const albumSelector = `.${CSS.escape(classes.SoundtrackPanel)}`;
    const nameSelector = `.${CSS.escape(classes.AlbumName)}`;
    const trackSelector = `.${CSS.escape(classes.TrackListing)}`;
    const playSelector = `.${CSS.escape(classes.PlayButton)}`;
    const transportSelector = `.${CSS.escape(controls.Controls)}`;
    const largeTransportButton = `.${CSS.escape(controls.IconButton)}.${CSS.escape(controls.Large)}`;
    const activate = (event: Event) => {
      if (event.defaultPrevented || !(event.target instanceof Element)) return;
      const target = event.target;
      const panel = target.closest(albumSelector);
      if (!panel || panel.querySelector(nameSelector)?.textContent?.trim() !== ALBUM_NAME) return;
      const pathname = (window as Window & { tempNavStore?: { m_locationPathname?: string } }).tempNavStore?.m_locationPathname
        ?? window.location.pathname;
      const openAppId = pathname.match(/\/library\/app\/(\d+)/)?.[1];
      if (openAppId && Number(openAppId) !== ALBUM_ID) return;
      const row = target.closest(trackSelector) ?? (event.type === "vgp_onok" ? target.querySelector(`:scope > ${trackSelector}`) : null);
      const albumAction = target.closest(playSelector);
      const playControl = !this.owns && target.closest(largeTransportButton)?.closest(transportSelector);
      if (!row && (!albumAction || albumAction.closest("a")) && !playControl) return;
      event.preventDefault();
      event.stopImmediatePropagation();
      const index = row ? Array.from(panel.querySelectorAll(trackSelector)).indexOf(row) : undefined;
      if (index === -1) return;
      this.playAlbum(index);
    };
    window.addEventListener("click", activate, true);
    window.addEventListener("vgp_onok", activate, true);
    this.teardown.push(() => {
      window.removeEventListener("click", activate, true);
      window.removeEventListener("vgp_onok", activate, true);
    });
    this.active = true;
    this.refreshArtwork();
  }

  private installMusicControls(music: Music) {
    const bridge = this;
    this.patch(music, "RegisterForMusicPlaybackPosition", original => function(this: Music, callback) {
      const native = original.call(this, position => { if (!bridge.owns) callback(position); });
      bridge.listeners.add(callback);
      if (bridge.owns) callback(Math.round(bridge.player.snapshot().position * 1000));
      return { unregister: () => { bridge.listeners.delete(callback); native.unregister(); } };
    });
    const control = <K extends keyof Music>(key: K, invoke: (...args: Parameters<Music[K]>) => void) => {
      this.patch(music, key, original => function(this: Music, ...args: Parameters<Music[K]>) {
        if (bridge.owns) invoke(...args);
        else Reflect.apply(original, this, args);
      } as Music[K]);
    };
    control("TogglePlayPause", () => {
      if (!this.player.snapshot().currentTrack) this.playAlbum();
      else void this.player.toggle();
    });
    control("PlayNext", () => {
      if (!this.player.snapshot().currentTrack) this.playAlbum();
      else void this.player.move(1);
    });
    control("PlayPrevious", () => { void this.player.move(-1, false, { restartCurrent: false }); });
    control("SetPlaybackPosition", position => this.player.seek(position / 1000));
    control("SetVolume", volume => this.setVolume(volume));
    control("IncreaseVolume", () => this.setVolume(this.player.snapshot().volume + 10));
    control("DecreaseVolume", () => this.setVolume(this.player.snapshot().volume - 10));
    control("ToggleMuteVolume", () => {
      const volume = this.player.snapshot().volume;
      if (volume > 0) this.volumeBeforeMute = volume;
      this.setVolume(volume > 0 ? 0 : this.volumeBeforeMute);
    });
    control("SetPlayingShuffled", enabled => {
      if (this.player.snapshot().shuffle !== enabled) this.player.shuffle();
    });
    control("SetPlayingRepeatStatus", mode => this.player.setRepeatMode(mode));
  }

  private setVolume(value: number) {
    if (Number.isFinite(value)) this.player.volume(Math.min(100, Math.max(0, value)));
  }

  private playAlbum(requested?: number) {
    const playlist = this.player.snapshot().playlist;
    const index = requested ?? playlist?.tracks.findIndex(track => track.supported) ?? -1;
    if (!playlist?.tracks[index]?.supported) {
      toaster.toast({ title: ALBUM_NAME, body: "所选曲目没有可用的播放来源。" });
      return;
    }
    void this.player.playAt(index, true, null);
  }

  private refreshArtwork() {
    const state = this.player.snapshot();
    const queue = state.searchQueue ?? state.playlist;
    const activeArt = state.artwork[artworkKey(queue, state.index, state.currentTrack?.platform)];
    const source = (state.currentTrack ? activeArt : state.artwork[artworkKey(state.playlist, 0)]) || "";
    if (source !== this.artworkSource) {
      this.artworkSource = source;
      this.artworkRequest?.abort();
      this.artworkRequest = undefined;
      if (source && !this.squareArtwork.has(source)) {
        const request = this.artworkRequest = new AbortController();
        void cropAlbumArtwork(source, request.signal).then(cover => {
          if (request.signal.aborted || !this.active) return;
          if (this.squareArtwork.size >= MAX_CACHED_COVERS) this.squareArtwork.delete(this.squareArtwork.keys().next().value!);
          this.squareArtwork.set(source, cover);
          this.sync();
        }).catch(() => { /* Steam keeps the square placeholder when a cover fails. */ });
      }
    }
    const cover = this.squareArtwork.get(source) ?? this.fallbackArt;
    const registered = this.appStore!.m_mapApps.get(ALBUM_ID);
    if (registered && registered !== this.app) throw new Error("Local soundtrack ID conflict");
    if (!registered || cover !== this.artwork) {
      this.artwork = cover;
      this.stateKey = "";
      const next = this.makeOverview!();
      this.appStore!.m_mapApps.set(ALBUM_ID, next);
      this.app = next;
    }
  }

  private publish() {
    const state = this.player.snapshot();
    const track = state.currentTrack;
    const started = track && ((state.loadingTrack && track !== this.lastTrack) || (state.playing && !this.lastPlaying));
    this.lastTrack = track;
    this.lastPlaying = state.playing;
    if (started && !this.preferred) {
      this.preferred = this.owns = true;
      if (this.realPlayback?.ePlaybackStatus === PLAYING) this.pauseReal?.();
    }
    if (!track) this.preferred = false;
    const owns = this.preferred || !this.realPlayback?.uSoundtrackAppId;
    if (!owns) {
      this.owns = false;
      if (this.store?.playbackState?.uSoundtrackAppId === ALBUM_ID) this.store.updatePlaybackState(this.realPlayback);
      this.stateKey = "";
      this.lastPosition = -1;
      return;
    }
    this.owns = true;
    const list = state.playlist?.tracks ?? [];
    const index = track ? (state.searchQueue ? list.findIndex(item => item.platform === track.platform && item.id === track.id)
      : state.index) : list.findIndex(item => item.supported);
    const next: Playback = {
      uSoundtrackAppId: ALBUM_ID, ePlaybackStatus: state.playing ? PLAYING : track ? PAUSED : IDLE,
      eRepeatStatus: state.repeatOne ? 2 : state.repeat ? 1 : 0, bShuffle: state.shuffle, nVolume: state.volume,
      nActiveTrack: index, nLengthInMsec: Math.round(state.duration * 1000) || list[index]?.duration || 0,
    };
    const key = JSON.stringify([next, track?.id, state.playlist?.revision]);
    if (key !== this.stateKey || this.store?.playbackState?.uSoundtrackAppId !== ALBUM_ID) {
      this.stateKey = key;
      this.store?.updatePlaybackState(next);
    }
    const position = Math.round(state.position * 1000);
    if (this.lastPosition !== position) {
      this.lastPosition = position;
      for (const listener of this.listeners) listener(position);
    }
  }

  private sync() {
    const state = this.player.snapshot();
    if (!state.steamSoundtrack) {
      this.failed = false;
      if (this.active || this.retryTimer !== undefined) this.detach();
      return;
    }
    if (this.failed || this.retryTimer !== undefined) return;
    try {
      if (!this.active) {
        const apps = window.appStore as AppStore | undefined;
        const music = window.SteamClient?.Music;
        if ((!apps?.m_mapApps?.size || !music) && this.retry++ < 8) {
          this.retryTimer = window.setTimeout(() => { this.retryTimer = undefined; this.sync(); }, 1000);
          return;
        }
        if (!apps || !music) throw new Error("SteamUI not available");
        this.attach(apps, music);
      }
      if (this.list?.revision !== state.playlist?.revision || this.list === undefined) {
        this.list = state.playlist;
        void this.tracks?.FetchSoundtrackDetails(ALBUM_ID).then(() => {
          if (!this.active) this.tracks?.m_mapSoundtrackDetailsData.delete(ALBUM_ID);
        }).catch(() => { if (this.active) this.player.setSteamSoundtrackIssue("Steam 暂时无法刷新音轨列表。"); });
        if (state.playlist?.tracks.length) void this.player.loadArtwork(state.playlist, 0);
      }
      const queue = state.searchQueue ?? state.playlist;
      if (queue && state.currentTrack && state.currentTrack !== this.lastTrack) {
        void this.player.loadArtwork(queue, state.index, state.currentTrack.platform);
      }
      this.refreshArtwork();
      this.publish();
    } catch (error) {
      this.failed = true;
      this.detach();
      console.warn("NeriPlayer Steam soundtrack unavailable", error);
      this.player.setSteamSoundtrackIssue("当前 Steam 客户端的音轨接口不兼容。");
    }
  }

  private detach() {
    this.active = this.owns = this.preferred = false;
    window.clearTimeout(this.retryTimer);
    this.retry = 0;
    this.retryTimer = undefined;
    this.list = undefined;
    this.stateKey = "";
    this.lastPosition = -1;
    this.lastTrack = null;
    this.lastPlaying = false;
    this.artwork = "";
    this.artworkSource = "";
    this.artworkRequest?.abort();
    this.artworkRequest = undefined;
    this.squareArtwork.clear();
    if (this.app && this.appStore?.m_mapApps.get(ALBUM_ID) === this.app) this.appStore.m_mapApps.delete(ALBUM_ID);
    this.app = undefined;
    this.tracks?.m_mapSoundtrackDetailsData.delete(ALBUM_ID);
    if (this.store?.playbackState?.uSoundtrackAppId === ALBUM_ID) this.store.updatePlaybackState(this.realPlayback);
    for (const undo of this.teardown.splice(0).reverse()) {
      try { undo(); } catch (error) { console.warn("NeriPlayer failed to restore a Steam soundtrack hook", error); }
    }
  }
}

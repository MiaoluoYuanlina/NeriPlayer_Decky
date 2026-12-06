export const stackedPlayer = "(max-width: 600px) and (min-height: 521px)";
export const immersiveTransitionMs = 300;

export const styles = `
.np-decky {
  --np-bg: #101922;
  --np-edge: #2d414c;
  --np-text: #f1f7f6;
  --np-muted: #a7bdc3;
  --np-accent-text: var(--np-accent);
  --np-on-accent: #101922;
  --np-accent-surface: color-mix(in srgb, var(--np-accent) 22%, var(--np-bg));
  --np-focus: color-mix(in srgb, var(--np-accent) 55%, white);
  display: block; align-self: stretch; width: 100%; max-width: 100%; min-width: 0;
  box-sizing: border-box; padding: 3px 8px 20px; color: var(--np-text);
  container-type: inline-size;
  font-family: Inter, system-ui, sans-serif;
}
.np-decky[data-dark-accent="true"] {
  --np-accent-text: color-mix(in srgb, var(--np-accent) 40%, white);
  --np-on-accent: #fff;
}
.np-decky * { box-sizing: border-box; }
.np-decky .np-content, .np-decky .np-library, .np-decky .np-top, .np-decky .np-player,
.np-decky .np-queue, .np-decky .np-seek, .np-decky .np-bottom, .np-decky .np-settings,
.np-decky .np-track-list, .np-decky .np-transport, .np-decky .np-pages {
  width: 100%; max-width: 100%; min-width: 0;
}
.np-decky .np-settings {
  display: grid; gap: 9px; padding: 12px; margin: 0;
  background: var(--np-bg); border: 1px solid var(--np-edge); border-radius: 12px;
}
.np-decky .np-playback-settings { margin-block: 9px 0; }
.np-decky .np-setting-row, .np-decky .np-setting-row > * { width: 100%; min-width: 0; max-width: 100%; }
.np-decky .np-fixed-quality { display: flex; align-items: center; justify-content: space-between; gap: 8px; padding: 8px 0; }
.np-decky .np-fixed-quality :last-child { color: var(--np-muted); }
.np-decky .np-field, .np-decky .np-field > *, .np-decky .np-field input,
.np-decky .np-seek > *, .np-decky .np-volume > * {
  min-width: 0 !important; max-width: 100%;
}
.np-decky .np-field input { width: 100%; }
.np-decky .np-theme-apply { display: flex; align-items: center; justify-content: center; gap: 8px; margin-top: 6px; }
.np-decky .np-theme-swatch { width: 14px; height: 14px; border-radius: 50%; border: 1px solid var(--np-muted); }
.np-decky .np-draft { color: var(--np-muted); font-size: 11px; line-height: 1.4; }
.np-decky .np-desktop-setup {
  display: grid; gap: 5px; min-width: 0; font-size: 12px; overflow-wrap: anywhere;
  color: var(--np-accent-text); font-variant-numeric: tabular-nums;
}
.np-decky .np-install-track { height: 5px; border-radius: 5px; background: var(--np-edge); overflow: hidden; }
.np-decky .np-install-track > div { height: 100%; background: var(--np-accent-text); border-radius: inherit; transition: width .35s; }
.np-decky .np-install-track:not([aria-valuenow]) > div { width: 32%; animation: np-install-wait 1.4s ease-in-out infinite alternate; }
@keyframes np-install-wait { from { transform: translateX(0); } to { transform: translateX(212%); } }
.np-decky .np-connect {
  min-width: 0 !important; width: 100%; max-width: 100%; margin: 0;
  background: var(--np-accent-surface); border-radius: 8px; color: var(--np-text); padding: 8px;
}
.np-decky .np-top, .np-decky .np-header-actions, .np-decky .np-transport,
.np-decky .np-times, .np-decky .np-bottom, .np-decky .np-pages {
  display: flex; align-items: center; gap: 5px;
}
.np-decky .np-top { justify-content: space-between; padding: 2px 1px 9px; }
.np-decky .np-service { min-width: 0; display: flex; align-items: center; gap: 6px; color: var(--np-muted); font-size: 12px; }
.np-decky .np-service span { overflow-wrap: anywhere; }
.np-decky .np-header-actions { flex: 0 0 auto; }
.np-decky .np-service .np-logo { color: var(--np-accent); }
.np-decky .np-player {
  background: radial-gradient(ellipse at 6% 0%, var(--np-accent-surface), transparent 67%), var(--np-bg);
  border: 1px solid var(--np-edge); border-radius: 16px; padding: 12px;
}
.np-decky .np-player-intro { display: flex; align-items: center; gap: 12px; }
.np-decky .np-art {
  flex: 0 0 76px; height: 76px; position: relative; overflow: hidden;
  border-radius: 11px; color: var(--np-accent); display: grid; place-items: center;
  background: linear-gradient(145deg, var(--np-accent-surface), var(--np-bg) 75%);
}
.np-decky .np-cover { position: absolute; inset: 0; display: block; width: 100%; height: 100%; object-fit: cover; object-position: center; }
.np-decky .np-disc {
  width: 56px; height: 56px; border-radius: 50%; display: grid; place-items: center;
  border: 1px solid var(--np-accent);
  background: repeating-radial-gradient(circle, var(--np-accent-surface) 0 3px, var(--np-bg) 4px 5px);
  transform: translate(-5px,-4px);
}
.np-decky .np-disc .np-note { font-size: 19px; }
.np-decky .np-note {
  display: block; position: relative; width: 1em; height: 1em; flex: none;
  background:
    linear-gradient(currentColor,currentColor) .29em .06em / .12em .74em no-repeat,
    linear-gradient(currentColor,currentColor) .76em .06em / .12em .59em no-repeat,
    linear-gradient(currentColor,currentColor) .29em .06em / .59em .13em no-repeat;
}
.np-decky .np-note::before, .np-decky .np-note::after {
  content: ""; position: absolute; width: .41em; height: .28em; border-radius: 50%;
  background: currentColor; transform: rotate(-24deg);
}
.np-decky .np-note::before { left: 0; bottom: .10em; }
.np-decky .np-note::after { left: .47em; bottom: .25em; }
.np-decky .np-meter { display: flex; gap: 2px; position: absolute; right: 6px; bottom: 5px; height: 17px; align-items: end; }
.np-decky .np-meter i { width: 2px; height: 90%; background: var(--np-accent); border-radius: 3px; transform-origin: bottom; }
.np-decky .np-meter i:nth-child(odd) { height: 55%; }
.np-decky .np-meter i:nth-child(3n) { height: 32%; }
.np-decky .np-moving i { animation: np-wave 650ms infinite alternate ease-in-out; }
.np-decky .np-moving i:nth-child(2n) { animation-delay: -320ms; }
.np-decky .np-moving i:nth-child(3n) { animation-delay: -490ms; }
@keyframes np-wave { to { transform: scaleY(.37); } }
@media (prefers-reduced-motion: reduce) { .np-decky .np-moving i { animation: none; } }
.np-decky .np-now { min-width: 0; flex: 1; }
.np-decky .np-state { color: var(--np-accent-text); font-size: 10px; display: flex; align-items: center; gap: 5px; }
.np-decky .np-state i { display: inline-block; height: 5px; width: 5px; border-radius: 50%; background: #8bb3ae; }
.np-decky .np-state .np-live { background: var(--np-focus); box-shadow: 0 0 9px var(--np-accent); }
.np-decky h2, .np-decky h3, .np-decky p { margin: 0; min-width: 0; }
.np-decky h2 { font-weight: 750; font-size: 20px; line-height: 1.2; margin: 4px 0; overflow-wrap: anywhere; }
.np-decky .np-now p { color: var(--np-muted); font-size: 11px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.np-decky .np-credit { display: inline-flex; max-width: 100%; align-items: center; gap: .4em; vertical-align: top; }
.np-decky .np-platform-icon, .np-source-modal .np-platform-icon {
  width: 1.35em; height: 1.35em; flex: none; color: var(--np-platform-override, var(--np-platform-brand));
}
.np-platform-choice { display: inline-flex; align-items: center; gap: .55em; }
.np-platform-choice .np-platform-icon {
  width: 1.35em; height: 1.35em; flex: none; color: var(--np-platform-override, var(--np-platform-brand));
}
.np-decky .np-repeat-one {
  position: absolute; right: .35em; bottom: .15em; font-size: 10px; font-weight: 700;
}
.np-decky .np-media-face { position: relative; }
.np-source-modal .np-source-title { margin: 0 0 10px; overflow-wrap: anywhere; }
.np-source-modal .np-source-list { display: grid; gap: 6px; max-height: 52vh; overflow-y: auto; padding: 3px; }
.np-source-modal .np-source-choice { display: flex; align-items: center; justify-content: flex-start; gap: 9px; }
.np-source-modal .np-source-choice small { margin-inline-start: auto; opacity: .75; }
.np-decky .np-credit-text { min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.np-decky .np-seek { display: grid; gap: 0; margin: 7px 0 4px; }
.np-decky .np-range { position: relative; min-width: 0; width: 100%; }
.np-decky .np-range-native {
  position: absolute; inset: 0 0 auto; height: 28px;
  display: flex; align-items: center; overflow: hidden;
  opacity: .001;
}
.np-decky .np-range-native > * { width: 100%; min-width: 0; margin: 0; }
.np-decky .np-range-pointer {
  position: relative; z-index: 1; height: 28px; border-radius: 5px;
  background: transparent; color: var(--np-accent); cursor: pointer; touch-action: pan-y;
}
.np-decky .np-range[data-disabled="true"] .np-range-pointer { opacity: .48; cursor: default; }
.np-decky .np-range:focus-within .np-range-pointer,
.np-decky .np-range:has(.gpfocus) .np-range-pointer {
  outline: 2px solid var(--np-focus); outline-offset: -2px;
}
.np-decky .np-seek-rail {
  position: absolute; inset-inline: 7px; top: 50%; transform: translateY(-50%);
  height: 4px; border-radius: 8px; background: transparent;
  box-shadow: inset 0 0 0 1px #77919b99; pointer-events: none;
}
.np-decky .np-seek-level { position: absolute; inset: 0; }
.np-decky .np-seek-fill { height: 100%; width: var(--np-progress); border-radius: 8px; background: currentColor; }
.np-decky .np-seek-thumb {
  position: absolute; top: 50%; left: var(--np-progress); transform: translate(-50%,-50%);
  width: 10px; height: 10px; border-radius: 50%; background: currentColor;
}
.np-decky .np-times {
  padding-inline: 7px; color: var(--np-muted); justify-content: space-between;
  line-height: 1.2; font-size: 10px; font-variant-numeric: tabular-nums;
}
.np-decky .np-transport {
  --np-media-size: 38px;
  display: grid; align-items: center; justify-content: center; gap: clamp(5px, 1.25vw, 12px);
  grid-template-columns: repeat(2, minmax(0, var(--np-media-size))) minmax(0, calc(1.5 * var(--np-media-size)))
    repeat(2, minmax(0, var(--np-media-size)));
  margin: 8px 0;
}
.np-decky .np-media-button {
  position: relative; isolation: isolate; display: grid; place-items: center;
  width: 100%; height: var(--np-media-size, 38px);
  min-width: 0 !important; min-height: 0 !important; max-width: 100%;
  padding: 0 !important; margin: 0; border: 0; border-radius: 999px;
  background: transparent !important; box-shadow: none !important; transform: none !important;
  outline: 0; color: var(--np-accent-text);
}
.np-decky .np-media-face {
  position: absolute; inset: 0; display: grid; place-items: center; pointer-events: none;
  border-radius: inherit; border: 1px solid color-mix(in srgb, var(--np-accent) 30%, var(--np-edge));
  background: linear-gradient(150deg, color-mix(in srgb, var(--np-accent) 14%, #233440), var(--np-bg));
  color: var(--np-accent-text); font-size: 14px;
  transition: background-color 160ms ease, border-color 160ms ease, box-shadow 160ms ease, transform 160ms ease;
}
.np-decky .np-media-button[data-primary] { height: calc(var(--np-media-size) + 6px); }
.np-decky .np-media-button[data-primary] .np-media-face {
  border-color: var(--np-accent);
  background: linear-gradient(155deg, #ffffff24, transparent 65%), var(--np-accent);
  color: var(--np-on-accent); font-size: 17px;
  box-shadow: 0 4px 15px color-mix(in srgb, var(--np-accent) 26%, transparent);
}
.np-decky .np-media-button[aria-pressed="true"] .np-media-face {
  border-color: var(--np-accent); background: var(--np-accent-surface);
  box-shadow: inset 0 0 0 1px color-mix(in srgb, var(--np-accent) 24%, transparent);
}
.np-decky .np-media-button:not(:disabled):hover .np-media-face { border-color: var(--np-accent); }
.np-decky .np-media-button:is(:focus, .gpfocus) .np-media-face {
  outline: 2px solid var(--np-focus); outline-offset: 2px;
}
.np-decky .np-media-button:not(:disabled):active .np-media-face { transform: scale(.93); }
.np-decky .np-media-button:disabled { opacity: .4; }
.np-decky .np-key {
  min-width: 0 !important; width: 100%; max-width: 100%; min-height: 34px; padding: 0; margin: 0; border-radius: 8px;
  display: grid; place-items: center; color: var(--np-text); background: #22343d;
}
.np-decky .np-key:not(:disabled):hover, .np-decky .np-key:focus, .np-decky .np-key.gpfocus,
.np-decky .np-track:focus, .np-decky .np-track.gpfocus {
  outline: 2px solid var(--np-focus); outline-offset: -2px; background: var(--np-accent-surface);
}
.np-decky .np-key:disabled { opacity: .38; }
.np-decky .np-key.np-active { color: var(--np-accent-text); background: var(--np-accent-surface); }
.np-decky .np-header-actions .np-key, .np-decky .np-pages .np-key { width: 34px; }
.np-decky .np-bottom { border-top: 1px solid var(--np-edge); padding-top: 4px; justify-content: space-between; }
.np-decky .np-bottom .np-media-button { flex: 0 0 34px; height: 34px; }
.np-decky .np-volume { min-width: 0; flex: 1; align-items: center; display: grid; grid-template-columns: 16px minmax(0,1fr); gap: 3px; color: var(--np-muted); }
.np-decky .np-error { color: #ffd6b8; background: #3b2924; border: 1px solid #75564a; border-radius: 9px; padding: 8px 10px; font-size: 12px; margin: 5px 0 9px; overflow-wrap: anywhere; }
.np-decky .np-queue { margin-top: 14px; }
.np-decky .np-queue header { margin: 0 3px 8px; }
.np-decky .np-queue h3 { font-size: 16px; font-weight: 730; overflow-wrap: anywhere; }
.np-decky .np-queue header span, .np-decky .np-empty { color: var(--np-muted); font-size: 11px; }
.np-decky .np-track-list { display: flex; flex-direction: column; gap: 4px; }
.np-decky .np-track {
  min-height: 45px; padding: 5px 7px; min-width: 0 !important; width: 100%; max-width: 100%; margin: 0; border-radius: 7px;
  background: #1b2831; display: grid; grid-template-columns: 24px minmax(0,1fr) 35px;
  align-items: center; gap: 6px; text-align: left; color: var(--np-text);
}
.np-decky .np-track[data-browse] { opacity: .72; }
.np-decky .np-track.np-selected { background: var(--np-accent-surface); }
.np-decky .np-track-icon {
  width: 24px; height: 24px; display: grid; place-items: center; border-radius: 6px;
  color: #c7dbdc; background: #30474e; font-size: 13px; position: relative; overflow: hidden;
}
.np-decky .np-selected .np-track-icon { color: var(--np-accent); background: var(--np-accent-surface); }
.np-decky .np-track-time { color: var(--np-muted); font-size: 10px; font-variant-numeric: tabular-nums; text-align: right; }
.np-decky .np-track-label { min-width: 0; }
.np-decky .np-track-label strong, .np-decky .np-track-label small { display: block; overflow: hidden; white-space: nowrap; text-overflow: ellipsis; }
.np-decky .np-track-label strong { font-size: 12px; font-weight: 650; }
.np-decky .np-track-label small { font-size: 10px; color: var(--np-muted); margin-top: 1px; }
.np-decky .np-pages { justify-content: space-between; margin-top: 8px; color: var(--np-muted); font-size: 11px; }
.np-decky .np-key:focus, .np-decky .np-track:focus, .np-decky .np-connect:focus,
.np-decky .np-key.gpfocus, .np-decky .np-track.gpfocus, .np-decky .np-connect.gpfocus {
  transform: none !important;
}
@container (max-width: 300px) {
  .np-decky .np-art { flex-basis: 60px; height: 60px; }
  .np-decky .np-disc { width: 43px; height: 43px; }
  .np-decky .np-player-intro { gap: 8px; }
  .np-decky .np-player { padding: 9px; }
  .np-decky .np-now h2 { font-size: 17px; }
  .np-decky .np-header-actions .np-key { width: 30px; }
}
.np-decky.np-fullscreen {
  --np-inset: calc(clamp(38px, 5.5vh, 48px) + 5px);
  --np-cover-size: clamp(46px, 12vh, 96px);
  --np-immersive-duration: ${immersiveTransitionMs}ms;
  position: relative; height: 100vh; height: 100dvh; overflow: clip;
  padding: max(var(--np-inset), env(safe-area-inset-top, 0px)) clamp(9px, 2.6vw, 34px)
    max(var(--np-inset), env(safe-area-inset-bottom, 0px));
}
.np-decky.np-fullscreen .np-content {
  height: 100%; max-width: 1400px; margin-inline: auto;
  display: flex; flex-direction: column; overflow: clip;
}
.np-decky.np-fullscreen .np-content-settings { display: block; overflow-y: auto; }
.np-decky.np-fullscreen .np-top, .np-decky.np-fullscreen .np-content > .np-error { flex: none; }
.np-decky.np-fullscreen .np-service { color: var(--np-text); font-weight: 750; font-size: 23px; }
.np-decky.np-fullscreen .np-settings { max-width: 440px; margin: 12px auto 0; }
.np-decky.np-fullscreen .np-library {
  display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); grid-template-rows: minmax(0, 1fr);
  flex: 1; min-height: 0; gap: clamp(8px, 1.8vw, 22px); margin-top: 4px;
}
.np-decky.np-fullscreen .np-queue, .np-decky.np-fullscreen .np-left {
  display: flex; flex-direction: column; min-height: 0; min-width: 0; margin-top: 0;
}
.np-decky.np-fullscreen .np-left { gap: 8px; }
.np-decky.np-fullscreen .np-player { flex: none; padding: clamp(8px, 1.2vw, 16px); }
.np-decky.np-fullscreen .np-art {
  flex-basis: var(--np-cover-size); height: var(--np-cover-size);
}
.np-decky .np-art-open {
  flex: 0 0 var(--np-cover-size); width: var(--np-cover-size) !important;
  height: var(--np-cover-size) !important; min-width: 0 !important; min-height: 0 !important;
  display: grid; place-items: center; padding: 0 !important; margin: 0;
  border-radius: 11px; background: transparent;
}
.np-decky.np-fullscreen .np-art-open .np-art {
  width: var(--np-cover-size); height: var(--np-cover-size); aspect-ratio: 1;
}
.np-decky .np-art-open:focus, .np-decky .np-art-open.gpfocus {
  outline: 2px solid var(--np-focus); outline-offset: 3px; transform: none !important;
}
.np-decky.np-fullscreen .np-now h2 { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.np-decky.np-fullscreen .np-browser-scroll {
  flex: 1; min-height: 0; overflow-y: auto; overscroll-behavior: contain;
  scrollbar-width: thin; scrollbar-color: var(--np-edge) transparent; padding-inline-end: 4px;
}
.np-decky .np-lyrics {
  display: flex; flex-direction: column; flex: 1; min-height: 0;
  background: var(--np-bg); border: 1px solid var(--np-edge); border-radius: 16px; padding: 10px 12px;
}
.np-decky .np-lyrics h3 { margin: 0 0 6px; font-size: 14px; color: var(--np-text); }
.np-decky .np-lyric-list {
  position: relative; flex: 1; min-height: 0; overflow-y: auto; overflow-wrap: anywhere;
  overscroll-behavior: contain; scrollbar-width: none; scroll-behavior: smooth;
}
@media (prefers-reduced-motion: reduce) { .np-decky .np-lyric-list { scroll-behavior: auto; } }
.np-decky .np-lyric-list::-webkit-scrollbar { display: none; }
.np-decky .np-lyric-list p { margin: 0; padding: 5px 0; line-height: 1.5; color: var(--np-muted); }
.np-decky .np-lyric-list p[aria-current=true] { color: var(--np-accent-text); font-weight: 700; }
.np-decky .np-tabs {
  flex: none; display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 6px; margin-bottom: 8px;
  border-bottom: 1px solid var(--np-edge); padding-bottom: 8px;
}
.np-decky .np-connection-modes { margin-bottom: 0; padding-bottom: 0; border-bottom: 0; }
.np-decky .np-tab {
  min-width: 0 !important; padding: 8px 10px; margin: 0; text-align: center;
  background: #1b2831; color: var(--np-text); font-size: 13px; border-radius: 8px;
}
.np-decky .np-tab[aria-pressed=true] { background: var(--np-accent-surface); color: var(--np-accent-text); font-weight: 700; }
.np-decky .np-tab:focus, .np-decky .np-tab.gpfocus {
  outline: 2px solid var(--np-accent); outline-offset: -2px; transform: none !important;
}
.np-decky .np-search-fields { display: grid; gap: 7px; margin-bottom: 12px; }
.np-decky .np-search-submit { display: flex; align-items: center; justify-content: center; gap: 7px; }
.np-decky.np-fullscreen :is(.np-left, .np-queue, .np-top) {
  transition: transform var(--np-immersive-duration) ease, opacity var(--np-immersive-duration) ease;
}
.np-decky[data-immersive="open"] :is(.np-left, .np-queue, .np-top) { opacity: 0; }
.np-decky[data-immersive="open"] .np-left { transform: translateX(-105%); }
.np-decky[data-immersive="open"] .np-queue { transform: translateX(105%); }
.np-decky[data-immersive="open"] .np-top { transform: translateY(-75%); }
.np-decky[data-immersive] > .np-content > .np-error { visibility: hidden; }
.np-decky .np-immersive {
  position: absolute; inset: 0; padding: inherit; z-index: 2; isolation: isolate; overflow: clip;
  display: flex; flex-direction: column; align-items: center;
}
.np-decky .np-album-backdrop {
  position: absolute; inset: 0; z-index: -1; overflow: hidden; pointer-events: none; background: #0c131d;
  animation: np-backdrop-fade-in var(--np-immersive-duration) ease both;
}
.np-decky .np-album-backdrop img {
  position: absolute; inset: -12%; width: 124%; height: 124%; max-width: none; max-height: none;
  object-fit: cover; filter: blur(clamp(28px, 5vw, 75px)) saturate(1.25);
  opacity: 0; transition: opacity 600ms ease;
  transform: translate3d(var(--np-wave-x, 0%), var(--np-wave-y, 0%), 0) scale(var(--np-wave-scale, 1));
}
.np-decky .np-album-backdrop img[data-visible="true"] { opacity: .8; }
.np-decky .np-album-backdrop::before {
  content: ""; position: absolute; inset: -16%; z-index: 1;
  opacity: var(--np-wave-glow, .34);
  transform: translate3d(var(--np-wave-x, 0%), var(--np-wave-y, 0%), 0) scale(var(--np-wave-scale, 1));
  background: radial-gradient(ellipse at 28% 44%, var(--np-record-color), transparent 52%),
    radial-gradient(ellipse at 71% 22%, color-mix(in srgb, var(--np-accent) 55%, #274774), transparent 45%);
}
.np-decky .np-album-backdrop::after {
  content: ""; position: absolute; inset: 0; z-index: 2;
  background: radial-gradient(ellipse at 24% 44%, color-mix(in srgb, var(--np-record-color) 24%, transparent), transparent 51%),
    linear-gradient(105deg, #0c132159, #0b121ec7 78%), linear-gradient(0deg, #0b121dec, transparent 64%);
}
.np-decky[data-immersive="closing"] .np-album-backdrop { animation-name: np-backdrop-fade-out; }
@keyframes np-backdrop-fade-in { from { opacity: 0; } }
@keyframes np-backdrop-fade-out { to { opacity: 0; } }
.np-decky .np-immersive-body, .np-decky .np-immersive-controls { width: 100%; max-width: 1250px; }
.np-decky .np-immersive-body {
  flex: 1; min-height: 0; display: grid; grid-template-columns: minmax(0, 1.15fr) minmax(0, 1fr);
  gap: clamp(8px, 2vw, 24px);
}
.np-decky .np-immersive-cover {
  position: relative; min-width: 0; min-height: 0; display: flex; flex-direction: column;
  justify-content: center; align-items: center; gap: 6px;
  --np-slide-in: translateX(-20%) scale(.66); transform-origin: left center;
}
.np-decky .np-immersive-art {
  flex: 1; min-height: 0; width: 100%; display: grid; place-items: center; container-type: size;
}
.np-decky .np-record {
  position: relative; isolation: isolate; display: grid; place-items: center; border-radius: 50%;
  width: min(100cqw, 100cqh); aspect-ratio: 1;
  background: color-mix(in srgb, var(--np-record-color) 62%, #121824);
  box-shadow: 0 0 clamp(18px, 5vw, 68px) color-mix(in srgb, var(--np-record-color) 43%, transparent), 0 16px 35px #0007;
}
.np-decky .np-record-spin {
  position: absolute; inset: 0; display: grid; place-items: center; border-radius: inherit;
  border: 1px solid color-mix(in srgb, var(--np-record-color) 65%, #111824);
  background:
    radial-gradient(circle closest-side, transparent 61%, #0c14243d 61.4%, #ffffff30 62%, transparent 62.6%,
      transparent 76%, #0c142453 76.5%, #ffffff26 77.2%, transparent 77.8%,
      transparent 93%, #0c142435 94%, #ffffff20 96%, #0c14246b 100%),
    repeating-radial-gradient(circle, #0c142444 0 .65px, #ffffff29 .8px 1.25px, transparent 1.4px 2.8px),
    conic-gradient(from -24deg, #ffffff55, #0a101e62 12%, transparent 24%, #ffffff35 47%, #0a101e68 68%, #ffffff55);
  animation: np-record-turn 22s linear infinite paused;
}
.np-decky .np-record[data-playing="true"] .np-record-spin { animation-play-state: running; }
@keyframes np-record-turn { to { transform: rotate(360deg); } }
.np-decky .np-immersive-art .np-art {
  width: 68%; height: auto; aspect-ratio: 1; border-radius: 50%;
  box-shadow: 0 0 0 1px #10182799, 0 0 0 4px color-mix(in srgb, var(--np-record-color) 45%, #1b2332);
}
.np-decky .np-immersive-caption { max-width: 100%; text-align: center; }
.np-decky .np-immersive-caption h2, .np-decky .np-immersive-caption p {
  overflow: hidden; text-overflow: ellipsis; white-space: nowrap;
}
.np-decky .np-immersive-caption p { color: var(--np-muted); font-size: 12px; }
.np-decky .np-immersive-lyrics { min-height: 0; min-width: 0; display: flex; --np-slide-in: translateX(30%); }
.np-decky.np-fullscreen .np-immersive-lyrics .np-lyrics {
  flex: 1; height: auto; min-width: 0; text-align: center; background: #10192420; border-color: #ffffff13;
}
.np-decky .np-immersive-lyrics .np-lyric-list {
  container-type: size; mask-image: linear-gradient(transparent, #000 14%, #000 86%, transparent);
}
.np-decky .np-immersive-lyrics .np-lyric-list::before, .np-decky .np-immersive-lyrics .np-lyric-list::after {
  content: ""; display: block; height: 50cqh;
}
.np-decky .np-immersive-lyrics .np-empty { margin: auto 0; }
.np-decky .np-immersive-lyrics .np-lyric-list p { font-size: clamp(13px, 1.65vw, 22px); padding-block: .55em; }
.np-decky .np-immersive-lyrics .np-lyric-list p { transition: color 220ms ease; }
.np-decky .np-immersive-controls {
  flex: none; display: grid; grid-template-rows: 1fr; margin-top: clamp(6px, 2vh, 16px);
  transition: grid-template-rows 260ms ease, margin-top 260ms ease;
  --np-slide-in: translateY(45%);
}
.np-decky .np-immersive-controls-clip { min-height: 0; }
.np-decky .np-immersive-controls-panel {
  padding: 6px clamp(5px, 1.5vw, 18px);
  background: var(--np-bg); border: 1px solid var(--np-edge); border-radius: 12px;
  transition: transform 260ms ease, opacity 230ms ease;
}
.np-decky .np-immersive[data-controls="hidden"] .np-immersive-controls {
  grid-template-rows: 0fr; margin-top: 0; pointer-events: none;
}
.np-decky .np-immersive[data-controls="hidden"] .np-immersive-controls-panel {
  transform: translateY(110%); opacity: 0;
}
.np-decky .np-immersive-wake {
  position: absolute; inset: 50% auto auto 50%; width: 1px !important; height: 1px !important;
  min-width: 0 !important; min-height: 0 !important; padding: 0 !important;
  opacity: 0; pointer-events: none;
}
.np-decky .np-immersive-controls .np-transport {
  --np-media-size: clamp(32px, 6vh, 48px);
  grid-template-columns: repeat(3, minmax(0, var(--np-media-size))) minmax(0, calc(1.5 * var(--np-media-size)))
    repeat(3, minmax(0, var(--np-media-size)));
}
.np-decky .np-immersive-controls .np-seek { margin-top: 0; }
.np-decky :is(.np-browser-scroll, .np-lyric-list) { touch-action: pan-y; }
.np-decky .np-range-pointer { touch-action: none; }
.np-decky :is(.np-media-button, .np-key, .np-tab, .np-track, .np-connect) { touch-action: manipulation; }
@media (any-pointer: coarse) {
  .np-decky :is(.np-range-pointer, .np-range-native) { height: 36px; }
  .np-decky :is(.np-tab, .np-key, .np-search-submit) { min-height: 40px; }
  .np-decky .np-track { min-height: 44px; }
}
.np-decky .np-immersive :is(.np-immersive-cover, .np-immersive-lyrics, .np-immersive-controls) {
  animation: np-immersive-slide var(--np-immersive-duration) cubic-bezier(.2,.7,.25,1) both;
}
.np-decky[data-immersive="closing"] .np-immersive :is(.np-immersive-cover, .np-immersive-lyrics, .np-immersive-controls) {
  animation-name: np-immersive-slide-out;
}
@keyframes np-immersive-slide { from { transform: var(--np-slide-in); opacity: 0; } }
@keyframes np-immersive-slide-out { to { transform: var(--np-slide-in); opacity: 0; } }
@media (prefers-reduced-motion: reduce) {
  .np-decky .np-media-face { transition: none; }
  .np-decky.np-fullscreen :is(.np-left, .np-queue, .np-top) { transition: none; }
  .np-decky .np-immersive :is(.np-immersive-cover, .np-immersive-lyrics, .np-immersive-controls) { animation: none; }
  .np-decky .np-immersive :is(.np-album-backdrop, .np-record-spin) { animation: none; }
  .np-decky .np-immersive :is(.np-album-backdrop img, .np-lyric-list p, .np-immersive-controls, .np-immersive-controls-panel) { transition: none; }
}
@media ${stackedPlayer} {
  .np-decky.np-fullscreen .np-library { grid-template-columns: minmax(0, 1fr); grid-template-rows: auto minmax(0, 1fr); }
  .np-decky.np-fullscreen .np-lyrics { flex: none; height: clamp(46px, 12vh, 90px); }
}
@media (max-height: 550px) {
  .np-decky.np-fullscreen .np-top { padding-bottom: 5px; }
  .np-decky.np-fullscreen .np-range-native, .np-decky.np-fullscreen .np-range-pointer { height: 20px; }
  .np-decky.np-fullscreen .np-key { min-height: 28px; }
  .np-decky.np-fullscreen .np-lyrics { padding-block: 5px; }
}
`;

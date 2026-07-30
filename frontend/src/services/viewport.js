/**
 * Viewport service — the single source of truth for device class and software
 * keyboard state. Nothing else in the app may read window.innerWidth directly:
 * one owner means one set of breakpoints, and CSS/JS can never disagree.
 *
 * Breakpoints are duplicated in styles/tokens.css media queries; BREAKPOINTS is
 * exported so a test can assert the two stay in sync.
 */

export const BREAKPOINTS = { tablet: 640, desktop: 1024 };

/** Minimum occlusion (px) counted as a keyboard rather than browser-chrome jitter. */
const KEYBOARD_NOISE_FLOOR = 120;

export function deviceClassFor(width) {
  if (width >= BREAKPOINTS.desktop) return "desktop";
  if (width >= BREAKPOINTS.tablet) return "tablet";
  return "phone";
}

export function keyboardHeightFor(windowHeight, viewportHeight, offsetTop) {
  const occluded = windowHeight - viewportHeight - offsetTop;
  if (occluded < KEYBOARD_NOISE_FLOOR) return 0;
  return Math.round(occluded);
}

class Viewport {
  constructor() {
    // null (not "desktop") so the first _syncDeviceClass() call always writes
    // data-device to the DOM, even when the detected class is desktop — the
    // "no-op because it matches the initial value" bug would otherwise leave
    // dataset.device unset on the most common load (desktop-width page load).
    this._deviceClass = null;
    this._keyboardHeight = 0;
    this._changeSubs = new Set();
    this._keyboardSubs = new Set();
    this._started = false;
  }

  start() {
    if (this._started) return;
    this._started = true;

    this._syncDeviceClass();
    window.addEventListener("resize", () => this._syncDeviceClass(), { passive: true });
    window.addEventListener("orientationchange", () => this._syncDeviceClass(), { passive: true });

    const vv = window.visualViewport;
    if (vv) {
      const sync = () => this._syncKeyboard();
      vv.addEventListener("resize", sync);
      vv.addEventListener("scroll", sync);
      this._syncKeyboard();
    }
  }

  _syncDeviceClass() {
    const next = deviceClassFor(window.innerWidth);
    if (next === this._deviceClass) return;
    this._deviceClass = next;
    document.documentElement.dataset.device = next;
    this._changeSubs.forEach((cb) => cb(next));
  }

  _syncKeyboard() {
    const vv = window.visualViewport;
    if (!vv) return;
    const next = keyboardHeightFor(window.innerHeight, vv.height, vv.offsetTop);
    if (next === this._keyboardHeight) return;
    this._keyboardHeight = next;
    document.documentElement.style.setProperty("--kb-height", `${next}px`);
    document.documentElement.classList.toggle("kb-open", next > 0);
    const payload = { open: next > 0, height: next };
    this._keyboardSubs.forEach((cb) => cb(payload));
  }

  get deviceClass() { return this._deviceClass; }
  isPhone() { return this._deviceClass === "phone"; }
  isTablet() { return this._deviceClass === "tablet"; }
  isDesktop() { return this._deviceClass === "desktop"; }

  get keyboardHeight() { return this._keyboardHeight; }
  get keyboardOpen() { return this._keyboardHeight > 0; }

  onChange(cb) {
    this._changeSubs.add(cb);
    return () => this._changeSubs.delete(cb);
  }

  onKeyboard(cb) {
    this._keyboardSubs.add(cb);
    return () => this._keyboardSubs.delete(cb);
  }
}

export default new Viewport();

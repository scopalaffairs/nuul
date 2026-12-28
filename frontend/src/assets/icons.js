/**
 * Local icon sprite.
 *
 * Replaces the Font Awesome CDN stylesheet that index.html loaded from
 * cdnjs.cloudflare.com: it was render-blocking, it fails on a Tailscale network
 * with no internet route, and a precached PWA shell cannot fetch it — offline,
 * every iconed control in the app would have rendered blank.
 *
 * Only the icons the app actually uses ship, which is also why writing an
 * `<i class="fa-…">` back into a component now renders nothing at all: the
 * class has no stylesheet behind it any more. icons.test.js scans source for
 * those classes and fails on them rather than letting a blank control through.
 *
 * The path data lives in icon-paths.js and is generated — see
 * scripts/gen-icons.mjs. This file is the hand-written part.
 */

import { ICONS } from "./icon-paths.js";

export { ICONS };

/**
 * An `<svg>` string for `name`, or "" if the sprite does not have it.
 *
 * Returning "" rather than throwing keeps one typo from blanking a whole panel
 * built by template literal — but it also makes the typo silent, which is why
 * icons.test.js scans source for every `icon("…")` call and checks it resolves.
 *
 * Decorative by default: an icon inside a button that already carries a text
 * label or a `title` would otherwise be announced twice. Pass `label` only when
 * the icon *is* the control's accessible name.
 *
 * Sizing has two modes, and the difference is load-bearing:
 *
 *  - Left alone, the size lands in `width`/`height` **attributes**, which CSS
 *    outranks. That is what lets shell.css shrink every icon to 16px on
 *    desktop from a single rule, per the spec's 20/16 icon sizing.
 *  - Passed explicitly, it is *also* written as an inline `style`, which that
 *    desktop rule cannot override. A caller that asks for a size means it —
 *    the upload modal's 2rem drop icon is not a 16px icon on a wide screen.
 *    Under Font Awesome such sites set `font-size` in CSS; an SVG ignores
 *    `font-size`, so the intent has to be carried here instead.
 *
 * `size` is the height. Width follows the glyph's own aspect ratio, which is
 * what Font Awesome's renderer did too — forcing a 320-wide glyph into a
 * square box stretches it.
 */
export function icon(name, options = {}) {
  const { size = 20, label = "", className = "" } = options;
  const glyph = ICONS[name];
  if (!glyph) return "";
  const width = Math.round((size * glyph.w) / 512);
  const a11y = label
    ? `role="img" aria-label="${escapeAttr(label)}"`
    : 'aria-hidden="true"';
  const classes = `icon icon-${name}${className ? ` ${className}` : ""}`;
  const pinned = "size" in options ? ` style="width:${width}px;height:${size}px"` : "";
  return (
    `<svg class="${classes}" width="${width}" height="${size}"${pinned} ` +
    `viewBox="0 0 ${glyph.w} 512" fill="currentColor" ${a11y}>` +
    `<path d="${glyph.d}"/></svg>`
  );
}

/**
 * The `<symbol>` block, for callers that would rather `<use href="#i-name">`
 * than inline a path per occurrence.
 *
 * Nothing injects this yet — every current call site builds markup with
 * `icon()` inside a template literal, where a `<use>` reference breaks the
 * moment that markup is moved into a shadow root or a detached fragment. It is
 * here because the sprite is the cheaper shape once one icon appears hundreds
 * of times in a list; inject it once into `<body>` if that day comes.
 */
export function spriteMarkup() {
  const symbols = Object.entries(ICONS)
    .map(
      ([name, { w, d }]) =>
        `<symbol id="i-${name}" viewBox="0 0 ${w} 512"><path d="${d}"/></symbol>`
    )
    .join("");
  return `<svg xmlns="http://www.w3.org/2000/svg" style="display:none">${symbols}</svg>`;
}

/** Labels are German UI strings and occasionally note titles, which are user
 *  data — an unescaped `"` would end the attribute and the rest would parse as
 *  markup. */
function escapeAttr(value) {
  return String(value)
    .replace(/&/g, "&amp;")
    .replace(/"/g, "&quot;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;");
}

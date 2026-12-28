/**
 * Minimal i18n: browser-language detection (German stays the default for
 * anything not English), flat dotted keys, {placeholder} interpolation.
 * No framework — this app has no other runtime dependency for UI strings.
 */

import { strings } from "./locales/index.js";

export function detectLocale(nav = navigator) {
  const lang = (nav.language || nav.userLanguage || "de").toLowerCase();
  return lang.startsWith("en") ? "en" : "de";
}

export const locale = detectLocale();

export function translate(dict, key, loc, vars) {
  const entry = dict[key];
  if (!entry) {
    console.warn(`[i18n] missing key: ${key}`);
    return key;
  }
  let text = entry[loc] ?? entry.de ?? key;
  if (vars) {
    for (const [name, value] of Object.entries(vars)) {
      text = text.replaceAll(`{${name}}`, value);
    }
  }
  return text;
}

export function t(key, vars) {
  return translate(strings, key, locale, vars);
}

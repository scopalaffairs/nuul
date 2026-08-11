/**
 * Session identity — one rule, in one place.
 *
 * Notes are grouped into a "session", stored under `agentic_session_id`. There
 * are two ways a session id comes into being, and they are deliberately
 * different formats:
 *
 *   - the DEFAULT, one per day:  `focus_YYYY-MM-DD`  (dailySessionId)
 *   - an EXPLICIT new session:   `focus_<epoch-ms>`  (freshSessionId)
 *
 * The daily form is what you get by just starting to write; the timestamp form
 * is what the "Neue Session" button mints when you want a second thread on the
 * same day.
 *
 * This module exists because that rule used to live in two `getSessionId()`
 * implementations — one in `main-focus.js`, one in `focus-writer.js` — which
 * disagreed: on a browser with no stored id, whichever save path fired first
 * decided whether the day's notes were grouped daily or under a one-off
 * timestamp. Same key, two formats, silent divergence.
 */

const KEY = "agentic_session_id";

/** The default session for today: `focus_YYYY-MM-DD`. */
export function dailySessionId(now = new Date()) {
  return `focus_${now.toISOString().split("T")[0]}`;
}

/** A deliberately-new session: `focus_<epoch-ms>`. Used by "Neue Session". */
export function freshSessionId(now = Date.now()) {
  return `focus_${now}`;
}

/**
 * Read the current session id, creating today's default if none is stored.
 * Every read path must go through this — creating an id inline is how the two
 * formats diverged in the first place.
 */
export function getOrCreateSessionId(storage = localStorage) {
  let id = storage.getItem(KEY);
  if (!id) {
    id = dailySessionId();
    storage.setItem(KEY, id);
  }
  return id;
}

/** Start a new session now and return its id. */
export function startNewSession(storage = localStorage) {
  const id = freshSessionId();
  storage.setItem(KEY, id);
  return id;
}

export const SESSION_KEY = KEY;

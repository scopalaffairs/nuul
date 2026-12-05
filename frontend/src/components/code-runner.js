/**
 * code-runner.js — browser-sandboxed mini runtime for editor code blocks.
 *
 * Security model (deliberate): code NEVER runs on the server and NEVER on the
 * main thread. JS runs in a throwaway Web Worker (no DOM, no app state, hard
 * timeout, terminated after every run). Python runs via Pyodide/WASM in a
 * persistent worker (lazy-loaded from CDN on first run, ~10MB, then cached).
 * Notes contain imported/web content — that content must stay one sandbox
 * away from the app and two away from the server.
 */

import { t } from "../i18n.js";

export const RUNNABLE_LANGS = new Set(["javascript", "python"]);

export function isRunnable(lang) {
  return RUNNABLE_LANGS.has(String(lang || "").toLowerCase());
}

const JS_TIMEOUT_MS = 5000;
const PY_TIMEOUT_MS = 20000;
const PY_BOOT_TIMEOUT_MS = 120000; // first run includes the runtime download
const PYODIDE_URL = "https://cdn.jsdelivr.net/pyodide/v0.26.2/full/pyodide.js";

// ------------------------------------------------------------------ JS ------

const JS_WORKER_SRC = `
self.onmessage = async (e) => {
  const logs = [];
  const fmt = (a) => a.map((x) => {
    if (typeof x === "string") return x;
    try { return JSON.stringify(x); } catch (_) { return String(x); }
  }).join(" ");
  ["log", "info", "warn", "error", "debug"].forEach((k) => {
    console[k] = (...a) => logs.push(fmt(a));
  });
  try {
    const AsyncFunction = Object.getPrototypeOf(async function () {}).constructor;
    const value = await new AsyncFunction(e.data.code)();
    self.postMessage({
      ok: true, logs,
      result: value === undefined ? undefined : fmt([value]),
    });
  } catch (err) {
    self.postMessage({ ok: false, logs, error: String(err) });
  }
};`;

let jsWorkerUrl = null;

/** Run JS in a fresh, throwaway worker. Timeout kills the worker. */
export function runJS(code, { timeoutMs = JS_TIMEOUT_MS } = {}) {
  if (!jsWorkerUrl) {
    jsWorkerUrl = URL.createObjectURL(
      new Blob([JS_WORKER_SRC], { type: "application/javascript" })
    );
  }
  return new Promise((resolve) => {
    const started = performance.now();
    const worker = new Worker(jsWorkerUrl);
    const timer = setTimeout(() => {
      worker.terminate();
      resolve({ ok: false, logs: [], error: t("widgets.jsTimeout", { seconds: timeoutMs / 1000 }) });
    }, timeoutMs);
    worker.onmessage = (e) => {
      clearTimeout(timer);
      worker.terminate();
      resolve({ ...e.data, durationMs: Math.round(performance.now() - started) });
    };
    worker.onerror = (e) => {
      clearTimeout(timer);
      worker.terminate();
      resolve({ ok: false, logs: [], error: e.message || t("widgets.workerError") });
    };
    worker.postMessage({ code });
  });
}

// ---------------------------------------------------------------- Python ----

const PY_WORKER_SRC = `
importScripts("${PYODIDE_URL}");
let ready = loadPyodide();
self.onmessage = async (e) => {
  const { id, code } = e.data;
  try {
    const py = await ready;
    self.postMessage({ id, booted: true });
    let out = "";
    py.setStdout({ batched: (s) => { out += s + "\\n"; } });
    py.setStderr({ batched: (s) => { out += s + "\\n"; } });
    const value = await py.runPythonAsync(code);
    self.postMessage({
      id, ok: true,
      logs: out ? [out.trimEnd()] : [],
      result: value === undefined || value === null ? undefined : String(value),
    });
  } catch (err) {
    self.postMessage({ id, ok: false, logs: [], error: String(err) });
  }
};`;

let pyWorker = null;
let pyBooted = false;
let pyChain = Promise.resolve(); // serialize runs against the shared runtime
let pySeq = 0;

function resetPyWorker() {
  try { pyWorker?.terminate(); } catch (_) {}
  pyWorker = null;
  pyBooted = false;
}

/** Run Python via the shared Pyodide worker. onStatus gets progress strings. */
export function runPython(code, { onStatus = null } = {}) {
  const task = () => new Promise((resolve) => {
    if (!pyWorker) {
      if (onStatus) onStatus(t("widgets.pyLoadingRuntime"));
      pyWorker = new Worker(URL.createObjectURL(
        new Blob([PY_WORKER_SRC], { type: "application/javascript" })
      ));
    } else if (onStatus) {
      onStatus(t("widgets.pyRunning"));
    }

    const id = ++pySeq;
    const started = performance.now();
    const timeoutMs = pyBooted ? PY_TIMEOUT_MS : PY_BOOT_TIMEOUT_MS;
    const timer = setTimeout(() => {
      // Terminating loses the loaded runtime — next run boots fresh.
      resetPyWorker();
      resolve({ ok: false, logs: [], error: t("widgets.pyTimeout", { seconds: Math.round(timeoutMs / 1000) }) });
    }, timeoutMs);

    const onMsg = (e) => {
      if (e.data.id !== id) return;
      if (e.data.booted && e.data.ok === undefined) {
        pyBooted = true;
        if (onStatus) onStatus(t("widgets.pyRunning"));
        return; // boot signal only, result follows
      }
      clearTimeout(timer);
      pyWorker?.removeEventListener("message", onMsg);
      resolve({ ...e.data, durationMs: Math.round(performance.now() - started) });
    };
    pyWorker.addEventListener("message", onMsg);
    pyWorker.onerror = (e) => {
      clearTimeout(timer);
      resetPyWorker();
      resolve({ ok: false, logs: [], error: e.message || t("widgets.pyWorkerError") });
    };
    pyWorker.postMessage({ id, code });
  });

  const p = pyChain.then(task);
  pyChain = p.catch(() => {});
  return p;
}

// ------------------------------------------------------------------ API -----

/** Unified entry: run(lang, code, {onStatus}) → {ok, logs, result?, error?, durationMs} */
export function run(lang, code, opts = {}) {
  const l = String(lang || "").toLowerCase();
  if (l === "javascript") return runJS(code, opts);
  if (l === "python") return runPython(code, opts);
  return Promise.resolve({ ok: false, logs: [], error: t("widgets.languageNotRunnable", { lang }) });
}

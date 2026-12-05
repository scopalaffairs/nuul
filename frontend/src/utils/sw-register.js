/**
 * Service worker registration.
 *
 * registerType is "prompt", not "autoUpdate": a knowledge base silently
 * swapping its shell under an open editor is worse than one that asks. That
 * makes the toast below the only path to activating a new version — if it
 * fails to appear, or appears without a working button, the app can never
 * update itself. It is load-bearing, not decoration.
 *
 * Hence `toast.action()` and not `toast.info()`. The convenience methods are
 * `info(message, duration = 3000)` — a *number* second argument — and there is
 * no top-level `onClick` anywhere in toast.js. Passing `{ duration: 0, onClick }`
 * to `info()` type-coerces its way to something that looks right: `duration > 0`
 * is false for an object so the toast happens to persist, while `onClick` is
 * dropped and the toast is untappable. That ships a PWA that can never update.
 */
import toast from "./toast.js";
import { t } from "../i18n.js";

export function registerServiceWorker() {
  // Dev has no service worker: vite serves modules unbundled and a precaching
  // worker in front of that caches a graph that changes on every save.
  if (!import.meta.env.PROD) return;

  // Dynamic, because `virtual:pwa-register` is a build-time virtual module.
  // A static import would make every test that touches main-focus.js resolve
  // it, and vitest does not run the PWA plugin.
  import("virtual:pwa-register")
    .then(({ registerSW }) => {
      // onNeedRefresh is not once-only: registerSW re-checks periodically and
      // on navigation, and each check that finds a waiting worker calls it
      // again. Without this handle the persistent (duration: 0) toasts stack
      // into a column of identical prompts that nothing dismisses — observed
      // with two, and it grows for as long as the tab stays open.
      let updatePrompt = null;

      const updateSW = registerSW({
        onNeedRefresh() {
          // Still on screen? Nothing to add. Dismissed with the ✕? Its element
          // has left the document, and the user gets to be asked again — the
          // alternative is a session that can never take the update.
          if (updatePrompt?.el?.isConnected) return;
          updatePrompt = toast.action(t("misc.newVersionAvailable"), {
            type: "info",
            title: t("misc.updateReady"),
            duration: 0, // persistent — this is the only way to take the update
            actions: [
              {
                label: t("misc.reload"),
                primary: true,
                // updateSW(true) activates the waiting worker and reloads, so
                // the toast goes away with the page. Returning true keeps it up
                // in the meantime rather than letting it close first and leave
                // the reload looking unprompted.
                onClick: () => {
                  updateSW(true);
                  return true;
                },
              },
            ],
          });
        },
        onOfflineReady() {
          toast.success(t("misc.offlineReady"));
        },
      });
    })
    .catch((error) => {
      // A failed registration must not take the app down with it: everything
      // here is an enhancement over a working page.
      console.warn("[sw] registration failed:", error);
    });
}

export default registerServiceWorker;

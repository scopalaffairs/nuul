/**
 * confirmAction — replaces window.confirm().
 *
 * Native dialogs are unstyleable, look wrong inside an installed PWA, and block
 * browser automation (which the QA pass needs). This renders the same decision
 * as a sheet.
 */
import { openSheet } from "../components/sheet.js";
import { t } from "../i18n.js";

export async function confirmAction({
  title,
  message = "",
  confirmLabel = t("misc.delete"),
  cancelLabel = t("misc.cancel"),
  danger = true,
} = {}) {
  const body = document.createElement("p");
  body.className = "sheet-message";
  body.textContent = message;

  const choice = await openSheet({
    title,
    content: body,
    items: [
      { id: "confirm", label: confirmLabel, danger },
      { id: "cancel", label: cancelLabel },
    ],
  });

  return choice === "confirm";
}

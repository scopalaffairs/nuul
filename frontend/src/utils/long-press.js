/**
 * Long-press recognizer.
 *
 * On touch there is no right-click, so a press-and-hold opens the action menu.
 * The movement tolerance is what separates a press from the start of a scroll —
 * without it, every flick through a list fires a menu.
 *
 * A long press must also consume the tap it grew out of. See
 * armClickSuppressor below: both current consumers bind a click handler to the
 * very same element they long-press, so without suppression one hold performs
 * two actions.
 */

const DEFAULT_DELAY = 500;
const DEFAULT_MOVE_TOLERANCE = 10;

/**
 * Swallow the compatibility click that a touch long-press leaves behind.
 *
 * Touch pointers get implicit pointer capture to the pointerdown target, so
 * the pointerup and the click that follow are dispatched to that element — not
 * to the .sheet-backdrop the handler just inserted on top of it. Both
 * consumers bind a click to the same element they long-press
 * (context-panel's .ctx-graph-node via an inline onclick= attribute,
 * timeline-view's .tl-item via a delegated click on the list), so on a phone
 * the finger-lift after a long press used to ALSO open the pressed item behind
 * the sheet. In Kontext that produced a backlink inserted into the note it
 * pointed at.
 *
 * Capture phase on `document` + stopPropagation() is what makes this work for
 * the inline onclick= case too: an event handler content attribute registers a
 * bubble-phase listener on the target element, and stopping propagation at
 * document during capture means the event never reaches the target at all.
 *
 * Disarming is event-driven, never timed. A timeout cannot be chosen safely:
 * when the UA suppresses the compatibility click (iOS commonly does when the
 * hold starts a callout or a selection) a timed blocker stays armed for the
 * whole window and eats the user's deliberate tap on a sheet item instead,
 * which reads as a dead sheet. Disarming on either the click OR the next
 * pointerdown is correct in both branches, because a compatibility click
 * always precedes any new pointerdown:
 *   - click arrives          -> swallowed, disarmed.
 *   - click suppressed by UA -> the user's next tap fires pointerdown before
 *                               its own click, disarming without eating it.
 * For the same reason the blocker can never over-eat: the only click that can
 * reach it is the one belonging to the gesture that armed it.
 */
function armClickSuppressor() {
  const onClick = (e) => { e.preventDefault(); e.stopPropagation(); disarm(); };
  const onNextDown = () => disarm();
  const disarm = () => {
    document.removeEventListener("click", onClick, true);
    document.removeEventListener("pointerdown", onNextDown, true);
  };
  document.addEventListener("click", onClick, true);
  document.addEventListener("pointerdown", onNextDown, true);
}

export function onLongPress(element, handler, { delay = DEFAULT_DELAY, moveTolerance = DEFAULT_MOVE_TOLERANCE, selector = null } = {}) {
  let timer = null;
  let startX = 0;
  let startY = 0;

  const cancel = () => {
    clearTimeout(timer);
    timer = null;
  };

  const onDown = (event) => {
    const target = selector ? event.target.closest?.(selector) : element;
    if (!target) return;
    startX = event.clientX ?? 0;
    startY = event.clientY ?? 0;
    cancel();
    timer = setTimeout(() => {
      timer = null;
      event.longPressTarget = target;
      // Mouse never emits a compatibility click, so arming for it would be
      // pure regression: holding the button >500ms on a .tl-item and releasing
      // fires the handler, the consumer bails out via viewport.isPhone(), and
      // the click still opens the note. Keep that path working.
      // Armed before handler(), not after, so the suppression still holds if
      // the handler throws.
      if (event.pointerType !== "mouse") armClickSuppressor();
      handler(event);
    }, delay);
  };

  const onMove = (event) => {
    if (!timer) return;
    const dx = (event.clientX ?? 0) - startX;
    const dy = (event.clientY ?? 0) - startY;
    if (Math.hypot(dx, dy) > moveTolerance) cancel();
  };

  element.addEventListener("pointerdown", onDown);
  element.addEventListener("pointermove", onMove);
  element.addEventListener("pointerup", cancel);
  element.addEventListener("pointercancel", cancel);
  element.addEventListener("pointerleave", cancel);

  return () => {
    cancel();
    element.removeEventListener("pointerdown", onDown);
    element.removeEventListener("pointermove", onMove);
    element.removeEventListener("pointerup", cancel);
    element.removeEventListener("pointercancel", cancel);
    element.removeEventListener("pointerleave", cancel);
  };
}

/**
 * Long-press recognizer.
 *
 * On touch there is no right-click, so a press-and-hold opens the action menu.
 * The movement tolerance is what separates a press from the start of a scroll —
 * without it, every flick through a list fires a menu.
 */

const DEFAULT_DELAY = 500;
const DEFAULT_MOVE_TOLERANCE = 10;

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

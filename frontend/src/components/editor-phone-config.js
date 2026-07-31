/**
 * Pure decisions that FocusWriter's Tiptap setup makes based on device class.
 * Extracted out of focus-writer.js so they can be unit-tested directly —
 * constructing a real Tiptap `Editor` in jsdom is impractical (it needs a
 * live contenteditable + Selection/Range APIs jsdom does not fully
 * implement), so the *decision* is isolated from the *construction*.
 *
 * focus-writer.js calls this once, at Editor-construction time, with
 * `viewport.isPhone()` — Tiptap's extension list is fixed for the lifetime
 * of an Editor instance, so this is only ever evaluated once per FocusWriter.
 */
export function buildEditorPhoneConfig(isPhone) {
  return {
    // BubbleMenu (floating popover) fights the native selection handles and
    // system callout menu (Copy/Look Up/Share) on phone, so it is not
    // registered as an extension there at all.
    registerBubbleMenu: !isPhone,
    // Table column-resize drag handles are a few px wide — unusable, and
    // easy to trigger by accident while scrolling, by touch.
    tableResizable: !isPhone,
    // On phone the existing #bubbleMenu element is reused as a bar docked
    // above the software keyboard instead of a floating popover; this is
    // the class that turns it into that bar. `null` means "don't add one".
    bubbleMenuElementClass: isPhone ? "format-bar" : null,
  };
}

export default buildEditorPhoneConfig;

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
    // The Mathematics extension renders `$…$` through katex — 259 kB, the
    // second largest chunk in the build. Tiptap fixes its extension list at
    // Editor construction, so katex cannot be deferred per math node: it is
    // either registered before `new Editor()` or not at all. Formula entry is
    // not realistic on a phone keyboard, so the phone editor is built without
    // it and never fetches the chunk. Consequence, which the QA report records
    // as a limitation: `$…$` in an existing note stays plain text on phone.
    loadMathematics: !isPhone,
    // Same trade as `loadMathematics`, same reason. The lowlight-backed code
    // block costs 67 kB of grammars plus an extension bundle that inlines the
    // highlight.js engine, and Tiptap fixes the extension list at Editor
    // construction, so it is registered before `new Editor()` or not at all.
    // Authoring a fenced code block on a phone keyboard is as unlikely as
    // authoring a formula. Off-phone this loads through `import()`; on phone
    // the plain `CodeBlock` is registered instead, carrying the same node view
    // (language selector, run button, copy chrome). Consequence, which the QA
    // report records as a limitation: code blocks display, edit and save on
    // phone, but are not syntax-highlighted.
    loadLowlight: !isPhone,
  };
}

export default buildEditorPhoneConfig;

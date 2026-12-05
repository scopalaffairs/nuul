// jsdom defaults navigator.language to "en-US"; pin it to German so existing
// tests that assert on UI text keep seeing the app's default locale.
Object.defineProperty(window.navigator, "language", {
  value: "de-DE",
  configurable: true,
});

/**
 * Shared string table for: drawing-modal.js, lookup-card.js,
 * file-upload-modal.js, sheet.js, code-runner.js, tiptap-pdf-extension.js.
 */
export default {
  // shared across several components
  "widgets.close": { de: "Schließen", en: "Close" },
  "widgets.cancel": { de: "Abbrechen", en: "Cancel" },
  "widgets.delete": { de: "Löschen", en: "Delete" },

  // drawing-modal.js
  "widgets.drawingTitle": { de: "Zeichnen", en: "Draw" },
  "widgets.toolsLabel": { de: "Werkzeuge", en: "Tools" },
  "widgets.brushesGroupLabel": { de: "Pinsel", en: "Brushes" },
  "widgets.brushPencil": { de: "Bleistift", en: "Pencil" },
  "widgets.brushBallpoint": { de: "Kugelschreiber", en: "Ballpoint pen" },
  "widgets.brushMarker": { de: "Marker", en: "Marker" },
  "widgets.brushArtPen": { de: "Art Pen", en: "Art Pen" },
  "widgets.eraserLabel": { de: "Radierer", en: "Eraser" },
  "widgets.clearAllLabel": { de: "Alles löschen", en: "Clear all" },
  "widgets.colorLabel": { de: "Farbe:", en: "Color:" },
  "widgets.widthLabel": { de: "Dicke:", en: "Width:" },
  "widgets.insert": { de: "Einfügen", en: "Insert" },
  "widgets.confirmClearDrawingTitle": { de: "Zeichnung löschen?", en: "Delete drawing?" },
  "widgets.confirmClearDrawingMessage": { de: "Alle Zeichnungen werden entfernt.", en: "All drawings will be removed." },

  // lookup-card.js
  "widgets.lookupFailed": { de: "Nachschlagen fehlgeschlagen: {message}", en: "Lookup failed: {message}" },
  "widgets.lookingUp": { de: "Schlage nach…", en: "Looking up…" },
  "widgets.lookingUpAgain": { de: "Schlage neu nach…", en: "Looking up again…" },
  "widgets.lookupRefreshFailed": { de: "Neu nachschlagen fehlgeschlagen: {message}", en: "Refresh lookup failed: {message}" },
  "widgets.sourceKindDictionary": { de: "Wörterbuch", en: "Dictionary" },
  "widgets.sourceKindWeb": { de: "Web", en: "Web" },
  "widgets.sourceKindLlmOnly": { de: "nur LLM", en: "LLM only" },
  "widgets.refreshLookupTitle": { de: "Cache umgehen, neu nachschlagen", en: "Bypass cache, look up again" },
  "widgets.savedToKbButton": { de: "✓ In KB", en: "✓ In KB" },
  "widgets.saveToKbButton": { de: "⊕ In KB übernehmen", en: "⊕ Save to KB" },
  "widgets.alreadySavedToKb": { de: "Bereits als Lexikon-Notiz gespeichert.", en: "Already saved as a lexicon note." },
  "widgets.savingToKb": { de: "Speichere…", en: "Saving…" },
  "widgets.savedToKbToast": { de: "„{term}“ ist jetzt Teil der Knowledge Base", en: "“{term}” is now part of the Knowledge Base" },
  "widgets.saveToKbFailed": { de: "Speichern fehlgeschlagen: {message}", en: "Save failed: {message}" },

  // file-upload-modal.js
  "widgets.uploadDialogLabel": { de: "Dateien hochladen", en: "Upload files" },
  "widgets.importFilesTitle": { de: "Dateien importieren", en: "Import files" },
  "widgets.tapToSelectFiles": { de: "Tippen, um Dateien auszuwählen", en: "Tap to select files" },
  "widgets.dropFilesHere": { de: "Dateien hier ablegen", en: "Drop files here" },
  "widgets.importHint": {
    de: ".md · .txt · .json — ChatGPT- &amp; Claude-Exporte (conversations.json) werden automatisch erkannt",
    en: ".md · .txt · .json — ChatGPT and Claude exports (conversations.json) are detected automatically",
  },
  "widgets.chooseFiles": { de: "Dateien wählen", en: "Choose files" },
  "widgets.autoTagging": { de: "Auto-Tagging", en: "Auto-tagging" },
  "widgets.clustering": { de: "Clustering", en: "Clustering" },
  "widgets.upload": { de: "Hochladen", en: "Upload" },
  "widgets.unsupportedFiles": { de: "Nicht unterstützt: {names}", en: "Not supported: {names}" },
  "widgets.removeFile": { de: "Entfernen", en: "Remove" },
  "widgets.uploadingInProgress": { de: "Lädt hoch…", en: "Uploading…" },
  "widgets.filesUploadingOne": { de: "Datei wird hochgeladen…", en: "file uploading…" },
  "widgets.filesUploadingMany": { de: "Dateien wird hochgeladen…", en: "files uploading…" },
  "widgets.uploadFailed": { de: "Upload fehlgeschlagen: {message}", en: "Upload failed: {message}" },
  "widgets.importStillRunning": { de: "Import läuft noch im Hintergrund weiter.", en: "Import is still running in the background." },
  "widgets.filesImportedWithErrorsOne": { de: "{processed} Datei importiert, {errors} Fehler.", en: "{processed} file imported, {errors} errors." },
  "widgets.filesImportedWithErrorsMany": { de: "{processed} Dateien importiert, {errors} Fehler.", en: "{processed} files imported, {errors} errors." },
  "widgets.filesImportedSuccessOne": { de: "{processed} Datei erfolgreich importiert.", en: "{processed} file imported successfully." },
  "widgets.filesImportedSuccessMany": { de: "{processed} Dateien erfolgreich importiert.", en: "{processed} files imported successfully." },
  "widgets.processingFilesGeneric": { de: "Verarbeite Dateien…", en: "Processing files…" },
  "widgets.conversationsImportedOne": { de: "{count} Konversation importiert…", en: "{count} conversation imported…" },
  "widgets.conversationsImportedMany": { de: "{count} Konversationen importiert…", en: "{count} conversations imported…" },
  "widgets.processingFiles": { de: "Verarbeite {processed}/{total} Dateien…", en: "Processing {processed}/{total} files…" },
  "widgets.importFailedMessage": { de: "Import fehlgeschlagen. Bitte prüfe die Dateien.", en: "Import failed. Please check the files." },

  // code-runner.js
  "widgets.jsTimeout": { de: "Timeout nach {seconds}s — Worker beendet.", en: "Timeout after {seconds}s — worker terminated." },
  "widgets.workerError": { de: "Worker-Fehler", en: "Worker error" },
  "widgets.pyLoadingRuntime": { de: "Lade Python-Runtime (einmalig, ~10 MB)…", en: "Loading Python runtime (one-time, ~10 MB)…" },
  "widgets.pyRunning": { de: "Führe aus…", en: "Running…" },
  "widgets.pyTimeout": { de: "Timeout nach {seconds}s — Runtime zurückgesetzt.", en: "Timeout after {seconds}s — runtime reset." },
  "widgets.pyWorkerError": { de: "Python-Worker-Fehler (CDN erreichbar?)", en: "Python worker error (CDN reachable?)" },
  "widgets.languageNotRunnable": { de: "Sprache „{lang}“ ist nicht ausführbar.", en: "Language “{lang}” is not runnable." },

  // tiptap-pdf-extension.js
  "widgets.pdfLabel": { de: "PDF: {filename}", en: "PDF: {filename}" },
  "widgets.pdfDocumentLabel": { de: "PDF-Dokument", en: "PDF document" },
  "widgets.open": { de: "Öffnen", en: "Open" },
};

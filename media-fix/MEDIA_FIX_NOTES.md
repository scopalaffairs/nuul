# Medien im Editor – Fix & Wiederherstellung

Stand: 2026-06-17

## Was kaputt war

Im Editor wird TiddlyWiki‑Syntax `[img[datei]]` serverseitig zu Markdown umgewandelt
(`api/utils/tiddlywiki_converter.py`, aufgerufen aus `api/routes/messages.py` und
`conversations.py`). Bisher zeigte der Converter **jede** Datei auf
`/api/media/external/<datei>` — und dieser Endpoint liefert Dateien **ausschließlich**
aus dem read‑only Mount `…/wiki/wiki/tiddlers/images`.

Folge: Ein Bild erschien nur, wenn die Datei physisch in genau diesem Ordner lag.
Lag sie nur im Media‑Store (DB/`volumes/media`) oder gar nicht vor, blieb es leer.

- **Walter Giers** zeigt Bilder, weil Dateien wie `Screenshot 2022-10-24 at 12.43.37.png`
  vorhanden sind.
- **Roemischer Turm** zeigt nichts, weil `ZKM000163617.jpg` / `ZKM000163618.jpg` nirgends liegen.

Messung aus dem aktuellen DB‑Backup: von **248 eindeutigen Bild‑Links lösten nur 75 auf,
173 waren kaputt (~70 %)**.

Drei zusätzliche Schwachstellen: (1) `/api/media/{ref}/url` matchte nur sha256 → der
Filename‑basierte Pfad (PresignedImage, conversation‑viewer) lieferte immer 404;
(2) Refs, die bereits ein sha256‑Hash sind, gingen fälschlich nach `/external/` statt `/render/`;
(3) Audio/Video wurden vom Converter gar nicht behandelt.

## Was geändert wurde (2 Dateien, keine DB‑Migration nötig)

**`api/routes/media.py`**
- Neuer robuster Resolver `GET /api/media/by-name/{ref}`. Er löst eine Referenz
  (sha256, Originaldateiname **oder** Alias) auf die echten Bytes auf und probiert der Reihe nach:
  Media‑Store per sha256 → Store per Dateiname (case‑insensitive) → `media_aliases` → externer
  Wiki‑Mount. Damit funktioniert ein Link, egal in welcher Quelle die Datei liegt.
- `GET /api/media/{ref}/url` gibt für alles, was kein direkter sha256‑Treffer ist, eine
  `by-name`‑URL zurück (statt 404). Damit funktioniert auch der PresignedImage‑/Card‑Pfad.

**`api/utils/tiddlywiki_converter.py`**
- `[img[…]]` wird nach **Dateityp** ausgegeben: Bilder als `![](…)`, Audio als
  `<audio controls>`, Video als `<video controls>`, PDF als `<div data-type="pdf">` —
  genau die Markup‑Formen, die die vorhandenen Tiptap‑Extensions rendern.
- Alle Referenzen laufen jetzt über `/api/media/by-name/…` (Store **und** externer Mount),
  sha256‑Refs landen korrekt im Store, absolute URLs bleiben unverändert.
- Konservative Transklusion `{{datei.ext}}` (nur reiner Dateiname mit Medien‑Endung) wird
  zum Player; Template‑Makros wie `{{!!title}}` oder `{{Foo||template}}` bleiben unangetastet.

Verifiziert mit Unit‑Tests für Converter‑Ausgabe (Bild/Audio/Video/PDF/sha256/URL/Transklusion);
beide Dateien kompilieren; Modul‑Selbsttest grün.

## Deployment

```bash
docker-compose build api && docker-compose up -d api
```

Keine Schema‑Änderung, keine Daten‑Migration. Der Originaltext in der DB bleibt unverändert
(`[img[…]]`); konvertiert wird weiterhin nur beim Ausliefern.

## Wirkung

Nach dem Deploy rendern **alle** Bilder, deren Bytes entweder im Media‑Store **oder** im
Wiki‑Mount liegen (vorher nur Mount). Das repariert sofort u.a. Dateien, die hochgeladen, aber
aus dem Wiki‑Ordner entfernt wurden. Audio/Video/PDF aus Alt‑Notizen werden abspielbar/zeigbar.

**Noch fehlende Originaldateien** (Roemischer Turm u.a.) erscheinen erst, wenn die Datei
bereitgestellt ist — siehe nächster Abschnitt.

## Fehlende Dateien wiederherstellen (171 Stück, Liste anbei)

`MISSING_MEDIA_unique.csv` = Einkaufsliste (eindeutige Dateinamen + Anzahl betroffener Notizen).
`MISSING_MEDIA.csv` = jede Referenz einzeln (Dateiname → Notiztitel → Quelldatei → message_id).

Sobald du die Originale hast, reicht **eine** der beiden Varianten:

1. **Einfach in den Wiki‑Bilderordner legen** (der gemountete Quellordner):
   `…/wiki/wiki/tiddlers/images/` — `by-name` findet sie dann automatisch über den Mount.
2. **In den Media‑Store importieren** (dann unabhängig vom Mount):
   ```bash
   docker-compose exec api python -m scripts.tiddlywiki_image_migration --analyze
   docker-compose exec api python -m scripts.tiddlywiki_image_migration --upload
   ```
   Das liest aus `/app/external_media` (= o.g. Wiki‑Ordner) und lädt in den Store.

Tipp: Du wolltest Zugriff/Pfad geben — verbinde den Ordner mit den Originalen (oder ein
TiddlyWiki‑Backup), dann kann ich die fehlenden Dateien direkt zuordnen und einspielen.

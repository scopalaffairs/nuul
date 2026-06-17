# Medien-Wiederherstellung – Status (2026-06-17)

Der alte `tiddlers`-Ordner ist verbunden. Ergebnis der Prüfung.

## Warum es nie ganz lief (eigentliche Ursache)

TiddlyWiki speichert ein Bild als **Binärdatei + `.meta`-Sidecar**. Der Dateiname
auf der Platte ist oft `Titel.ext.jpg` (z.B. `IMG_3940.jpeg.jpg`), während die
Notiz den **Tiddler-Titel** referenziert (`[img[IMG_3940.jpeg]]`). Die alte
Migration verglich mit dem **Dateinamen** statt mit dem **Titel** – deshalb wurde
ein Großteil nie gefunden. Der neue Resolver + Importer arbeiten über den Titel.

## Zahlen (246 eindeutige Bild-Referenzen)

- **75** werden bereits ausgeliefert (Media-Store oder `images/`-Mount).
- **87** sind **wiederherstellbar** – Bytes liegen im tiddlers-Ordner, nur unter
  abweichendem Namen. Liste: `RECOVERABLE_media.csv`.
- **41** sind **verwaist** – nur noch `.meta`-Stub, Bytes fehlen (nicht aus diesem
  Ordner rettbar). Darunter `IMG_3940.jpeg`, `IMG_3941.jpeg` und die fünf
  Walter-Giers-Screenshots `Screenshot 2022-10-24 at 12.30.21/12.39.14/12.41.49/
  12.44.36/16.42.42.png`.
- **43** sind Rauschen / Doku-Beispiele (sha256-Hashes, `<sha256>`, `test.jpg` …).

## Erledigt: alle 87 wiederherstellbaren Medien gestaged

Per `import_tiddlywiki_media.py --mode mount --execute` wurden **139 Binärdateien**
titel-korrekt in den `images/`-Mount kopiert (Ordner: 122 → 261 Dateien).
Verifiziert: **87 von 87** zuvor kaputten Referenzen liegen jetzt im Mount
(inkl. der Titel-≠-Dateiname-Fälle und z.B. `Thoughts.pdf`).

Sobald der API-Container den Mount liest (läuft live, **kein Rebuild nötig**),
rendern diese Bilder/PDFs. Zusammen mit den 75 bereits funktionierenden sind das
**162 von 246** Referenzen. Wenn schon ein Container lief: einmal
`docker-compose restart api` erzwingt das Neu-Einlesen sofort.

### Optional: dauerhaft in den Media-Store

`mount` reicht zum Anzeigen, hängt aber am Wiki-Ordner. Für die saubere,
dauerhafte Variante (Thumbnails/OCR, unabhängig vom Ordner) zusätzlich:

```bash
python3 api/scripts/import_tiddlywiki_media.py "<pfad>/wiki/tiddlers" --mode store --execute
```

## Die 41 verwaisten Dateien

Bytes sind in diesem Ordner nicht vorhanden (nur Metadaten). Quelle nötig:
Originalfotos/Backups (iCloud/Foto-Mediathek, älteres TiddlyWiki-HTML, o.ä.).
Bis dahin bleiben genau diese Bilder leer. Volle Zuordnung in `MISSING_MEDIA.csv`.

## Kleinigkeit

Beim Schreibtest habe ich `tiddlers/.cowork_write_test` angelegt und konnte es
nicht wieder löschen (Mount erlaubt Anlegen, kein Löschen). Bitte einmal manuell
entfernen.

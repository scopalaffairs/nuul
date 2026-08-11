---
title: Pi Data Migration — pgvector + Qdrant (Mac → Raspberry Pi)
date: 2026-06-28
status: implemented
implemented: 2026-06-28 — cutover verified GREEN; the stack runs on the Pi (scopallab).
correction: this document pins Qdrant 1.14.1; the Pi actually runs qdrant/qdrant:latest (1.18.2).
track: pi-migration (sub-project #1 of 5)
owner: scopalaffairs
---

# Pi Data Migration — pgvector + Qdrant

## Kontext & Ziel

Das Knowledge-Base-Repository (`apps/agentic`) zieht vom Mac auf einen Raspberry
Pi um. Der Pi hat eine 200 GB SD-Karte (Root + Container-Stack) und eine 10 TB
WD Red (DB-Volumes + Backups). **Dieses Teilprojekt deckt ausschließlich die
verlustfreie, beweisbar korrekte Migration der bestehenden Daten ab** — die
PostgreSQL-/pgvector-Datenbank und die Qdrant-Vektor-Datenbank.

Oberstes Kriterium: **Die bestehenden Daten dürfen unter keinen Umständen
verloren, korrumpiert oder verändert werden.**

Cutover-Modell: **kurzes Wartungsfenster, harter Cutover.** Nach erfolgreicher,
verifizierter Migration ist der Pi die alleinige Quelle der Wahrheit; der Mac
wird zur Dev-Umgebung. Bis zum bestandenen Verify bleibt der Mac autoritativ.

## Nicht-Ziele (out of scope für #1)

- Pi-Grundsystem, Storage-Layout-Provisionierung, WD-Red-Mount (→ Teilprojekt #2).
- Backup-Strategie auf dem Pi / Offsite-Backups (→ Teilprojekt #3).
- Agent-/RAG-Runtime, Hermes-Gateway (→ Teilprojekt #4).
- Tailnet-Serving an Clients, Mac-Dev-Setup (→ Teilprojekt #5).
- **Aufräumen toter Tabellen/Collections.** Die Migration kopiert originalgetreu;
  Pruning gehört zum Refactor-Track.

## Schlüssel-Beobachtung: same-architecture Migration

Der Mac läuft auf Apple Silicon, die Docker-Container sind bereits **ARM64**
(`aarch64-unknown-linux-gnu`). Der Pi ist ebenfalls ARM64. Quelle und Ziel haben
damit **dieselbe Architektur und Endianness** — die gesamte „x86→ARM"-
Risikoklasse entfällt. Trotzdem wird der **logische** Pfad (pg_dump/pg_restore +
Qdrant-Snapshots) gewählt, weil er Indizes gegen die glibc/Collation des Pi
neu aufbaut und einzeln verifizierbar ist.

## Verifikations-Baseline (Beweismaßstab)

Die Migration gilt nur als erfolgreich, wenn der Pi diese Werte **exakt**
reproduziert. Die hier gelisteten Postgres-Zahlen sind `n_live_tup`-Schätzungen
vom 2026-06-28; die **exakten `COUNT(*)`** werden beim Quiesce eingefroren und
in `manifest.json` geschrieben (siehe Schritt 1).

### PostgreSQL
- Version: **15.13**, Extension `vector` **0.8.0**, `uuid-ossp` 1.1, `plpgsql` 1.0
- DB-Größe: ~1099 MB

| Tabelle | Rows (est.) | Vektor-Spalte |
|---|---:|---|
| kb_edge | 431.634 | — |
| messages | 48.219 | `embedding` (1536) |
| classifications | 19.110 | — |
| conversations | 14.577 | `summary_embedding` (1536) |
| classification_tags | 3.301 | — |
| embedding_cache | 306 | `embedding` |
| media_renditions | 52 | — |
| media | 28 | — |
| kb_edge_update_log | 16 | — |

Zusätzlich existieren mehrere 0-Row-Tabellen (`*_backup`, diverse cache/memory-
Tabellen, `classification_centroids`). **Diese werden vollständig mitmigriert**
(kein selektives Filtern) — Schema wird verbatim erhalten.

### Qdrant
- Version: **1.14.1**
- 5 Collections, **18.220 Points** gesamt

| Collection | Points | Dim | Distance |
|---|---:|---:|---|
| agentic_dynamic_knowledge | 14.443 | 1536 | Cosine |
| conversation_memory | 3.467 | 1536 | Cosine |
| production_knowledge_clusters | 200 | 1000 | Cosine |
| agentic_tfidf_knowledge | 110 | 1000 | Cosine |
| knowledge_graph | 0 | 384 | Cosine |

## Architektur-Entscheidungen

| Entscheidung | Wahl | Begründung |
|---|---|---|
| Postgres-Transport | `pg_dump -Fc` (custom) → `pg_restore` | Logisch, architektur-/collation-sicher; identisch zum bestehenden `pg_backup`-Format; Indizes werden auf dem Ziel neu gebaut. |
| Qdrant-Transport | Per-Collection-Snapshots → `snapshots/recover` | Einzeln verifizierbar, dokumentierter portabler Pfad; kein Roh-Storage-Copy. |
| Image-Pinning Postgres | `pgvector/pgvector@sha256:7c3bd411071aec600f60ecdae6a1ecbfb54e8e3f1e75ff200c3dcd0c1be70af7` | Garantiert pgvector ≥ 0.8.0 auf dem Pi; gegen `:pg15`-Tag-Drift. |
| Image-Pinning Qdrant | `qdrant/qdrant:v1.14.1` (Digest `sha256:419d72603f5346ee22ffc4606bdb7beb52fcb63077766fab678e6622ba247366`) | Snapshots zwischen Versionen kompatibel halten; weg von `:latest`. |
| Quell-Seite | strikt read-only | Mac-Daten werden nie verändert; Mac bleibt Fallback. |
| Ziel-Seite | startet leer | Restore in frische Volumes, kein Merge. |
| Transfer | rsync über Tailscale | Pi ist im Tailnet; klein (~<1 GB), schnell. |

## Vorbedingungen (geliefert durch #2, hier als Annahme)

1. Pi mit OS + Docker + Docker Compose + Tailscale (im selben Tailnet wie der Mac).
2. WD Red gemountet; Mountpoint gewählt (Spec-Platzhalter: `/mnt/wdred`).
3. Leere DB-Volume-Verzeichnisse auf der WD Red:
   `/mnt/wdred/agentic/pgdata`, `/mnt/wdred/agentic/qdrant`.
4. Pi-`docker-compose.yml` mit den **gepinnten** Postgres-/Qdrant-Images, Volumes
   auf die WD-Red-Pfade gemappt, gleiche Credentials/DB-Namen
   (`agent` / `secret` / `agentic`) wie auf dem Mac.

Das Hochfahren der **leeren** gepinnten Postgres-/Qdrant-Container auf dem Pi
ist Teil dieses Spec (Schritt 6/7), damit die Migration end-to-end lauffähig und
testbar ist.

## Ablauf

Jeder Schritt hat genau eine Aufgabe und ist für sich prüfbar. Befehle sind
konkret, aber als Referenz gedacht; der Implementierungsplan macht daraus
Skripte mit Fehlerbehandlung.

### 1. freeze-baseline (read-only, auf dem Mac)
Exakte Werte einfrieren → `manifest.json`:
- `COUNT(*)` je Tabelle (alle Tabellen, nicht nur die nicht-leeren).
- pgvector-/Postgres-Version, `pg_database_size`.
- Qdrant Collections: `points_count`, `vector size`, `distance` je Collection.
- Image-Digests (oben gepinnt).
Manifest wird zum Vergleichsmaßstab in Schritt 8.

### 2. quiesce (Mac)
Nur die **Schreiber** stoppen; postgres + qdrant bleiben für den Export oben:
```bash
docker compose stop api frontend
```
(`pg_backup` liest nur — optional ebenfalls pausieren, um IO zu minimieren.)

### 3. export-postgres (Mac)
```bash
docker exec agentic-postgres pg_dump -U agent -d agentic -Fc \
  > artifacts/agentic_pg.dump
sha256sum artifacts/agentic_pg.dump > artifacts/agentic_pg.dump.sha256
```

### 4. export-qdrant (Mac)
Je Collection ein Snapshot über die API erzeugen, herunterladen, prüfsummen:
```bash
for c in agentic_dynamic_knowledge conversation_memory \
         production_knowledge_clusters agentic_tfidf_knowledge knowledge_graph; do
  curl -s -X POST "http://localhost:6333/collections/$c/snapshots"   # erzeugt Snapshot
  # Snapshot-Namen aus der Antwort lesen, dann:
  # GET /collections/$c/snapshots/{snapshot_name}  → Datei speichern + sha256
done
```
(knowledge_graph ist leer, wird aber zur Strukturtreue mitgenommen.)

### 5. transfer (Mac → Pi über Tailscale)
```bash
rsync -avP artifacts/ <pi-tailscale-host>:/mnt/wdred/agentic/migration_artifacts/
# auf dem Pi: sha256sum -c gegen die mitgelieferten .sha256-Dateien
```
**Gate:** jeder Checksum-Mismatch → Abbruch, neu transferieren.

### 6. restore-postgres (Pi)
Gepinnten, **leeren** Postgres hochfahren (Volume `/mnt/wdred/agentic/pgdata`),
dann restoren:
```bash
docker exec -i pi-agentic-postgres \
  pg_restore -U agent -d agentic --no-owner --exit-on-error \
  < /mnt/wdred/agentic/migration_artifacts/agentic_pg.dump
```
(`CREATE EXTENSION vector` ist im Dump enthalten; Indizes werden neu gebaut.)

### 7. restore-qdrant (Pi)
Gepinnten, **leeren** Qdrant hochfahren (Volume `/mnt/wdred/agentic/qdrant`),
dann je Collection aus Snapshot recovern:
```bash
for c in ...; do
  curl -s -X PUT "http://localhost:6333/collections/$c/snapshots/recover" \
    -H 'Content-Type: application/json' \
    -d '{"location":"file:///qdrant/snapshots/<snapshot-file>"}'
done
```

### 8. verify (Pi) — Pass/Fail-Report gegen manifest.json
- `COUNT(*)` je Tabelle == Manifest.
- pgvector-Extension vorhanden, Version ≥ 0.8.0.
- Stichprobe Vektor-Dimensionen (z. B. `messages.embedding` → 1536).
- Qdrant: Collection-Liste == Manifest; `points_count`, `size`, `distance` je
  Collection == Manifest.
- Je eine Sample-Similarity-Query pro Store liefert plausible Nachbarn.
- `pg_database_size` im erwarteten Bereich (~1099 MB ± Toleranz durch Repack).

### 9. cutover-gate
Clients / Agent zeigen **erst** auf den Pi, wenn der Verify-Report **vollständig
grün** ist. Andernfalls bleibt der Mac autoritativ.

## Fehlerbehandlung & Rollback

| Fehler | Reaktion |
|---|---|
| Checksum-Mismatch (Transfer) | Abbruch, neu transferieren. |
| Count-/Dim-/Distance-Mismatch | **Kein Cutover.** Mac bleibt autoritativ, Ursache klären. |
| pgvector auf Pi < 0.8.0 | Stopp; passendes Image wählen, bevor's weitergeht. |
| Restore-Fehler | Pi-Volumes droppen, Schritt 6/7 wiederholen. Mac unangetastet. |
| Genereller Abbruch | Mac-Stack wieder hochfahren (`docker compose start api frontend`); kein Datenverlust, weil quell-seitig read-only. |

Weil die Quelle nie verändert wird, ist **jeder Versuch gefahrlos und beliebig
wiederholbar**.

## Trockenlauf / Test

Vor dem echten Cutover läuft der komplette Flow (Schritte 3–8) einmal in einen
**Wegwerf-Ziel-Stack** (eigene Volumes), um die Skripte zu validieren. Das
Verify-Skript aus Schritt 8 **ist** der Test: es behauptet Counts, Dimensionen,
Versionen und schlägt bei Abweichung fehl.

## Artefakte & Aufbewahrung

Dump + 5 Snapshots + `manifest.json` + Verify-Report werden als Point-in-Time-
Kalt-Kopie auf der WD Red archiviert
(`/mnt/wdred/agentic/migration_artifacts/2026-06-28/`). Diese Kopie ist
unabhängig vom späteren laufenden Backup-Service (#3).

## Offene Punkte / später

- Offsite-Backups (→ #3).
- Pinning auch auf der Mac-Seite nachziehen, damit Dev nicht driftet (optional).

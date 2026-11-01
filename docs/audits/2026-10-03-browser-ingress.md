# nuul Browser Ingress Embeddings und Nutzbarkeit

Stand 3. Oktober 2026. Grundlage sind Live Abfragen auf scopallab, der laufende API Dienst und der Code in /opt/knowledge/agentic. Der neue Browser Ingress enthält 4.998 Brave History Einträge vom Import am 1. Oktober. Die tatsächlichen Besuche liegen zwischen 15. September und 1. Oktober. Das Ziel ist eine Rechercheoberfläche mit nachvollziehbaren Quellen, passenden Zeitangaben und begrenzter Interpretation.

Die wesentliche Schlussfolgerung: Der neue Ingress hat kein Embedding Defizit. Alle 4.998 neuen Einträge sind eingebettet. Mehr Nutzen entsteht zuerst durch Quellentypen, Datumssemantik, zusammengefasste URL Varianten und thematische Einstiege. Die aktuelle automatische Deep Analysis verarbeitet dagegen auch Navigationsspuren und produziert daraus teils unbegründete Interpretationen.

## Umfang und belastbare Befunde

Vor dieser Aufbereitung gab es 58.001 Messages, davon 48.311 mit Embedding. Alle 5.082 Browser Einträge einschließlich des älteren Imports sind eingebettet. Bei User Messages fehlen keine Embeddings für Inhalte mit mindestens zehn Zeichen; 134 nicht eingebettete User Messages sind kürzer. Bei Assistant Messages fehlen 9.551 Embeddings für Inhalte ab zehn Zeichen; drei Bookmark Messages sind ebenfalls nicht eingebettet. Das ist kein Auftrag, alle Assistant Antworten pauschal nachzuarbeiten.

Der neue Ingress enthält 4.998 verschiedene rohe URLs und 1.330 verschiedene Titel. Eine vorsichtige Normalisierung ergibt 2.429 URL oder Navigationsgruppen. Google Maps Familien werden dabei nach gleichem Titel gruppiert. Das bedeutet ähnliche Navigation, nicht identische Dokumente oder nachgewiesene Mehrfachbesuche. History Zeilen geben auch keine verlässliche Gesamtzahl von Besuchen oder Verweildauer wieder.

Die regelbasierte Einordnung identifiziert 2.363 Karten Einträge, 478 allgemeine Navigationsseiten, 325 Kontonavigationen, 153 lokale Navigationen, 97 Transaktionsnavigationen und 201 Suchspuren. 1.381 Zeilen bleiben potenzielle Ressourcen. Diese Einordnung basiert nur auf URL und Titel; sie ist keine inhaltliche Bewertung der besuchten Seite.

Alle neuen History Einträge hatten vor der Aufbereitung null Classifications. Bereits 819 waren hingegen durch Deep Analysis gelaufen. Die API Logs zeigen am 3. Oktober eine Interpretation geographical_exploration_as_personal_journey aus der History. Dieser Befund illustriert eine Qualitätslücke: Karten und Kontenaufrufe können schwache Signale liefern, begründen aber keine Aussage über psychische Prozesse, Überzeugungen oder Entscheidungen.

Die Live Daten enthalten 491.395 Graph Kanten. Alle haben Source und Target Revision IDs. Bei 35 älteren Messages unterscheiden sich Content Projektion und aktuelle Revision; keine dieser 35 gehört zum neuen Browser Ingress. Die Revisionen sind die autoritative Historie, daher muss diese Abweichung vor einem breiten Backfill einzeln untersucht werden.

## Aufbereitung innerhalb von nuul

Die Aufbereitung ist gespeichert: zwölf Themennotizen, eine Übersicht und dieser Audit, zwölf Quellen Works, ein Übersicht Work mit 14 Referenzen sowie ein Canvas mit 14 Karten. Ein Readback aller Works bestätigt genau 4.998 verschiedene Quelleneinträge in 2.429 Gruppen, ohne Lücke oder Mehrfachzuordnung.

Zwölf Themen bündeln Praxis und Mail Infrastruktur, Agenten und Softwareprojekte, Homelab, Neuroscience, Baupraxis und Plots, Flugzeuge, Kunst und Genealogie, Medien, Alltag, Konten, Karten sowie weitere Recherche zur Durchsicht.

Jeder neue Quelleneintrag erhält im Manifest genau eine Zuordnung mit Original ID, Besuchsdatum, Importdatum, Quellentyp und Gruppenschlüssel. Die Themennotizen bieten ausgewählte Originalreferenzen und einen konkreten nächsten Arbeitsschritt. Die Ressourcen bleiben in ihrer bisherigen Session erhalten. Research Works ordnen die Gruppen als Referenzen auf bestehende Notizen; ihre Metadaten führen die übrigen IDs einer Gruppe mit. Ein Canvas dient als thematische Übersicht.

Das ist eine kuratierte Schicht über den Originalen. Die globale Suche enthält weiterhin rohe Navigation und bevorzugt diese nicht automatisch schwächer. Eine künftige Ranking Änderung ist unten als Upgrade beschrieben. Seiteninhalte wurden für diese Aufbereitung weder abgerufen noch als gelesen oder verstanden dargestellt.

## Datum und Herkunft

created_at aller 5.082 Browser Imports entspricht jetzt dem timezonebewussten Besuchszeitpunkt aus meta.ts. Der bisherige created_at Wert ist als meta.imported_at gesichert. Live geprüft: 5.082 von 5.082 Zeitangaben stimmen überein, und alle 5.082 Importzeiten sind erhalten. Dadurch funktionieren die vorhandenen Timeline und Datumsfilter mit dem Besuchsdatum. Revisionszeiten bleiben die Speicherzeit der Revision und werden nicht rückdatiert.

Für künftige Ingress Läufe muss die gleiche Regel im tatsächlichen Producer gelten. POST /api/messages setzt created_at derzeit selbst und MessageCreate bietet kein visited_at Feld. Der Quellcode des externen Browser Importers wurde in diesem Repository nicht gefunden. Die Datumsänderung am vorhandenen Bestand allein verhindert daher keine erneute falsche Datierung. Eine dauerhafte Lösung muss Producer und API gemeinsam abgleichen: visited_at als Ereigniszeit, imported_at als Empfangszeit, aktuelle API Speicherzeit separat; ungültige Zeiten werden sichtbar abgewiesen.

Der Inhaltsvergleich zur Idempotenz hängt heute am vollständigen Content innerhalb einer Conversation. Weil der Content Titel, URL und Zeit enthält, führen geänderte Titel oder Besuchszeiten zu neuen Zeilen. Vorschlag: expliziter Ingress Schlüssel aus Quelle und stabiler Browser URL Identität; Ereignisse nur dann getrennt speichern, wenn der Export tatsächlich einzelne Visits liefert. Eine Content Normalisierung ist kein Ersatz für ein Quellidentitätsmodell.

## Batch Embeddings

Der Endpoint /api/analytics/messages/batch-embed ist aktuell eine serielle Schleife. MessageIntelligenceService.batch_embed_messages ruft embed_message für jede Message auf; _generate_message_embedding sendet jeweils einen einzelnen Input. Bei großen Texten werden Chunks ebenfalls einzeln gesendet. Das ist Auswahl in einem Batch, aber weder ein Multi Input Embedding Request noch die asynchrone OpenAI Batch API.

Das aktive Save Embedding verwendet MessageIntelligenceService direkt. Die dortigen Kommentare behaupten Cache Einsparungen, im Implementierungspfad gibt es aber keinen Content Hash Cache Zugriff. Der vorhandene EmbeddingCacheService wird unter anderem für Suchqueries verwendet. Für einen Backfill sollte der Cache Schlüssel Modell, Dimension, normalisierten Inhalt und Version des Aufbereitungsalgorithmus enthalten.

Das Skript api/scripts/embed_all_messages.py fragt embedding IS NULL mit LIMIT und OFFSET ab und erhöht OFFSET um die verarbeitete Zahl. Erfolgreiche Updates entfernen Zeilen aus dieser Auswahl. So springt der nächste Batch über noch fehlende Einträge. Reproduzierbares Beispiel: Aus 200 fehlenden Einträgen verarbeitet der erste Batch 100; danach findet OFFSET 100 auf den verbleibenden 100 nichts. Das Completion Banner ist damit kein Vollständigkeitsnachweis. Vorschlag: feste Job Item IDs oder Keyset Pagination mit stabiler Reihenfolge; ein bloßes OFFSET 0 braucht zusätzlich einen Umgang mit dauerhaft fehlschlagenden Zeilen.

Der aktuelle Batch Endpoint schreibt Fortschritt in eine einzelne Datei in /tmp. Parallel laufende Jobs überschreiben sie; API Neustarts verlieren den Arbeitsstand. Es gibt keinen belastbaren Job Status mit eindeutiger ID, vollständigem Fehlerverzeichnis oder Wiederaufnahme. Der Endpoint baut außerdem nicht selbst die Graph Kanten nach dem Embed. Ein gültiger Job muss Embedding Erfolg, aktuelle Revision und Edge Aufbau getrennt bestätigen.

embed_message prüft die aktuelle Revision vor der Generierung und schreibt mit Revision Bedingung. Bei einem Edit während des Requests kann das UPDATE null Zeilen treffen; trotzdem wird danach status embedded zurückgegeben. Empfehlung: Write Ergebnis prüfen und obsolete als eigenen Zustand führen. Nur der tatsächlich gespeicherte aktuelle Vektor zählt als erfolgreich.

Bei langen Texten werden erfolgreiche Chunk Vektoren gemittelt; fehlgeschlagene Chunks werden übersprungen. Damit kann ein partielles Dokument als fertig eingebettet gelten. Empfehlung: Chunks einzeln mit Revision und Inhaltsgrenzen speichern, Fehler sichtbar nacharbeiten und Dokumentstatus erst bei vollständiger Abdeckung setzen. Mittelwerte verdecken einzelne Themen und schwächen präzises Retrieval.

## Zwei Arten von Batch

Für unmittelbar nutzbare neue Notizen empfehle ich kleine Multi Input Requests. Der öffentliche Embedding Endpoint unterstützt mehrere Inputs pro Request, maximal 8.192 Tokens je Input und 300.000 Tokens insgesamt. Als eigene Startkonfiguration eignen sich 32 bis 128 kurze Inputs bei einem deutlich kleineren Tokenbudget; die Werte müssen mit den konkreten Limits des Accounts und Messungen abgestimmt werden. Antworten über response index eindeutig zu Job Items zurückführen, nicht nur auf eine angenommene Reihenfolge vertrauen. Quelle: [OpenAI Embedding Referenz](https://developers.openai.com/api/reference/ruby/resources/embeddings/methods/create).

Für nicht dringende Backfills ist die asynchrone Batch API eine zweite Option. Sie bietet 50 Prozent niedrigere Kosten und ein Verarbeitungsfenster von 24 Stunden. Embedding Batches sind auf insgesamt 50.000 Inputs begrenzt. custom_id sollte Job Item und Revision identifizieren; Ergebnisse und Fehler können unabhängig eintreffen und dürfen nicht als geordnete Liste vorausgesetzt werden. Quelle: [OpenAI Batch Guide](https://developers.openai.com/api/docs/guides/batch).

Vor beiden Wegen stehen Auswahl und Normalisierung: Kartenpositionen, Authentifizierung, Checkout und reine App Navigation standardmäßig nicht weiter interpretieren. Ein bestehender Vektor muss nicht gelöscht werden; Retrieval kann die Quelle schwächer gewichten. Re Embedding erst für ein anderes fachliches Dokument, einen neuen Modellraum oder eine belegte Qualitätsverbesserung.

Der Live Budgetzähler stand vor dieser Aufbereitung für Oktober bei 1.196.738 Tokens, 7.689 Calls und ungefähr EUR 0,0239 bei einem Monatslimit von EUR 10. Das entspricht im Mittel etwa 156 Tokens pro Call; es umfasst alle erfassten Embedding Calls, nicht nur diesen Ingress. Die größere Einsparung liegt derzeit in weniger Requests, DB Arbeit und Interpretationsrauschen. Der Zähler erfasst keine Chat oder Deep Analysis Kosten.

Der Budget Guard prüft vor dem Call und verbucht danach; parallele Calls können gemeinsam über das Limit hinauslaufen. Bei Store Fehlern erlaubt er Calls weiter. Ein Batch Submit über /v1/batches umgeht außerdem den bestehenden embeddings.create Wrapper. Ein neuer Jobpfad braucht daher Budgetreservierung vor Submit, Auflösung anhand tatsächlicher Usage, Wiederholungsschutz und eine ausdrücklich berechnete Batch Preisbasis. Die vorhandene Guard Implementierung ist eine weiche Monatsgrenze, kein atomarer Ausgabenrahmen.

## Suche und allgemeine Nutzbarkeit

Heute sind Browser History Zeilen User Messages in einer einzigen Conversation namens New Conversation. In der Suche gibt es Datum, Rolle, Tags und Session, aber keine allgemeine Source oder Source Kind Auswahl. Das volle Öffnen der History Conversation lädt alle Messages. Ein Themenindex und kleinere Referenz Works reduzieren den Weg zu Quellen, beheben aber noch nicht die Belastung der globalen Suchrangliste.

Vorschlag für das Retrieval: Quellenart sichtbar machen und nach Ressource, Suchspur, Navigation und eigener Notiz filtern können. Kanonische Varianten innerhalb einer Ergebnisliste zusammenfassen. Pro Domain und Gruppe eine Diversitätsbegrenzung testen. Kuratierte Einstiege und eigene Aussagen bevorzugen, Navigation bei Bedarf weiterhin erreichbar lassen. Diese Gewichte sind Produktentscheidungen und müssen gegen konkrete Suchaufgaben geprüft werden.

History zeigt bisher Titel, URL und Zeit. Um Webquellen fachlich nutzbarer zu machen, benötigt nuul für ausgewählte Ressourcen einen Snapshot oder eine extrahierte Textfassung mit Abrufzeit, Original URL und Zitierstellen. Suchanfragen dienen als Recherchefragen; ein Inhaltssnapshot ist ein anderes Objekt. Login und private App Seiten sollten keine automatischen Crawl Kandidaten sein.

Auf dem Server existieren zwei HNSW Indizes auf messages.embedding. Beide sind etwa 304 MB groß. Seit dem gemessenen Statistikfenster hatte idx_messages_embedding null Scans und idx_messages_embedding_hnsw 4.988 Scans. Ein doppelter Index kostet Speicher und Schreibarbeit. Vor einer Entfernung Planner Verhalten, Definitionen und mehrere repräsentative Queries prüfen; die Statistik allein ist kein Beweis, dass der Index dauerhaft entbehrlich ist.

Die existierende Supermemory Spec vom 28. Juli fordert getrennte Observations und Interpretations sowie ereignisbasierte Konsolidierung. Der stündliche Deep Analysis Loop ist weiter aktiv und liest rohe User Messages mit Kanten. Ein Import Complete Ereignis für eine begrenzte, kuratierte Quellenmenge würde dieser Richtung entsprechen. Bis dahin ist eine Quellen Eligibility Regel die kleinste sinnvolle Änderung.

## Priorisierte Upgrades und Abnahmekriterien

1. Datenqualität zuerst: Besuchs und Importzeit dauerhaft im Producer führen; Navigation von Ressourcen unterscheiden; Deep Analysis Eligibility einführen. Abnahme: alle neu importierten Zeiten stimmen mit der Quelle überein, kein Karten oder Login Beispiel löst eine personenbezogene Interpretation aus.
2. Backfill zuverlässig machen: OFFSET Fehler ersetzen, revisiongebundene Job Items, eindeutige Status IDs, Retry Limits und obsolete Status. Abnahme: 200 fehlende Embeddings werden vollständig abgearbeitet; parallele Jobs bearbeiten ein Item nicht doppelt; ein Edit während der Generierung erzeugt keinen falschen Erfolg.
3. Requests bündeln: Multi Input Embeddings für kurze Ressourcen und asynchrone Batch Jobs für historische Auswahl, beide mit Budgetreservierung und korrekter Ergebniszuordnung. Abnahme: simulierte ungeordnete Ergebnisse, Rate Limits, partielle Fehler und Prozessneustart verlieren keine Items.
4. Retrieval auf Quellen ausrichten: Quellentypfilter, Gruppen und Domain Diversität, kleinere paginierte History Ansicht. Abnahme mit 20 konkreten Suchaufgaben aus Praxis, PubMed, Homelab und Bau; pro Query Quellenrelevanz der ersten fünf Ergebnisse, Anzahl Navigationstreffer und Latenz vergleichen.
5. Fachliche Webquellen aufwerten: ausgewählte öffentliche Ressourcen mit Snapshot und Zitierstellen erfassen; interpretationsbasierte Konsolidierung nur auf belegte Quellen. Abnahme: jede neue Synthese enthält erreichbare Evidenz, Unsicherheit und eine sichtbare Trennung von Beobachtung und Hypothese.
6. Betrieb vereinfachen: redundante Indizes erst nach Planmessung entfernen und Dokumentation zu Cache und Batch korrigieren. Ein Modellwechsel kommt erst nach dem Retrieval Vergleich; er braucht einen separaten Indexraum und eine Rückfallmöglichkeit.

Diese Empfehlungen sind keine bereits implementierten Backend oder UI Änderungen. Der aktuelle Durchgang organisiert Daten mit vorhandenen Notiz, Work und Canvas APIs und korrigiert die Browser Zeitangaben. Er löst keine erneute Vollkorpus Analyse oder Re Embedding aus.

## Prüfung und beobachtete Betriebsgrenzen

Die großen Datumsupdates überschritten zunächst das gesetzte Statement Limit und wurden zurückgerollt. Danach erfolgte die Korrektur in kleinen Transaktionen. Ein gemessenes Update von fünf Zeilen benötigte etwa 69 ms und mehr als 6.000 Buffer Hits. Da created_at indiziert ist und zwei HNSW Indizes vorhanden sind, ist zusätzliche Index Schreibarbeit ein plausibler Teil der Last; deren Anteil wurde nicht getrennt gemessen.

Beim Anlegen der kuratierten Notizen wurden zwei Hintergrund Embedding Tasks mit asyncio CancelledError abgebrochen, nachdem die Notizen bereits gespeichert waren. Die übrigen zwölf waren erfolgreich. Das bestätigt die allgemeine Schwäche nicht persistierter BackgroundTasks; eine genaue Zuordnung des Abbruchs zu Client Disconnect oder Middleware ist noch offen. Die beiden fehlenden Embeddings wurden über den wartenden Einzel Endpoint erfolgreich nachgearbeitet.

Die Prüfung umfasst Live Datenbankwerte und API Readbacks. Eine visuelle Prüfung der Oberfläche war mangels verfügbarem Browser Control nicht möglich. Globale Ranking Änderungen, permanentes Ingress Timestamp Handling und Änderungen am stündlichen Deep Analysis Job bleiben vorgeschlagene Upgrades.

Der vollständige Vorher Nachher Vergleich bestätigt bei allen 5.082 Browser Einträgen unveränderten Originalinhalt, erhaltene ursprüngliche Metadaten, identische Besuchszeit aus meta.ts und den gesicherten vorherigen Importzeitpunkt. Beide Conversations tragen jetzt verständliche Titel: Browser History Quellen und Browser Recherche Oktober 2026.

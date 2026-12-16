# Dashboard – Stand & Referenz

Stand 19. November 2026. Kurzreferenz für neue Sessions. Details stehen in `CLAUDE.md`.

## Überblick

Web-UI unter `http://127.0.0.1:8000`, deutsch, nur Desktop (Handy kommt später). Es gibt keine Seitenleiste.

- **Kopfzeile (52 px):** links Logo und Status-Punkt, in der Mitte Datum und Uhrzeit, rechts Verbindung (LAN/WLAN-Icon + aktueller Download, rot bei offline/eingeschränkt) und CPU/RAM (Klick zeigt Details: CPU, RAM, GPU + VRAM mit Temperatur/Leistung, Disk, Netzwerk mit Ping/IP, Prozesse), dann die Seiten-Icons (Dashboard, Notizen, Verlauf, Einstellungen) und die Lupe (`/` oder `Strg+K` öffnet die Befehlseingabe).
- **Dashboard:** Kacheln fester Höhe, mittig (max. 1570 px breit, gleiche Kachelgröße wie früher neben der linken Spalte). Passt die Seite nicht in die Fensterhöhe, zoomt `dashboard/fit.js` den Kachelbereich automatisch heraus (wie Strg+Minus, nur nie unter 70 %, nie größer als 100 %), damit alles ohne Scrollen sichtbar ist. Kacheln, die nur „Keine …“ zeigen, werden blass (50 %) mit mittigem Hinweis; beim Darüberfahren wieder voll sichtbar. Links oben neben „Kompanion ●“ stehen die Schnell-Kacheln: zuerst „🎮 Gaming“ (immer sichtbar, grün + „An“ wenn aktiv, Details im Tooltip), dann die eigenen Kacheln als kleine Knöpfe (Klick führt den Befehl aus; was bis zur Uhr nicht passt, steckt hinter „+N“, das das Lupen-Panel öffnet). Bearbeiten/Sortieren von „Meine Kacheln" und „Oft benutzt" (📌 pinnt einen Befehl als Kachel) stehen im **Panel unter der Lupe** (öffnet mit Lupe, `/` oder `Strg+K`, auf jeder Seite). Ein Klick auf eine Befehls-Kachel führt sie aus und schließt das Panel; CPU/RAM werden ausgeblendet, solange die Befehlszeile offen ist. Drei Zonen:
  - Die drei Bereiche haben keine sichtbaren Überschriften mehr (nur `aria-label`), sie sind als Reihen mit gleichem Abstand angeordnet.
  - **Jetzt:** Bewerbungen (2 Spalten, mit Stelle und Zähler für neue Bewerbungsmails), Fokus & Timer, Wetter
  - **Heute:** Kalender (oben eine Zeile „Als Nächstes“: nächster Termin mit Uhrzeit und Live-Countdown, ganztägige Termine zählen nicht; ohne Termin entfällt die Zeile), Aufgaben, Gewohnheiten, Öffis
  - Medien fragt nur noch alle 10 s ab, während Musik läuft, sonst alle 60 s. Kommst du zum Dashboard zurück (Tab, Alt+Tab, Seitenwechsel), wird sofort aktualisiert (`refreshOn: ["show"]`).
  - **Eingang:** Posteingang (2 Spalten; oben ein 📦-Abschnitt mit max. 2 Paketen, nur wenn etwas unterwegs ist, alle Pakete mit Verlauf in der Großansicht), Medien (2 Spalten: läuft gerade links; rechts drei Zeilen: Ton + Ausgabegerät, Mikro + Eingabegerät, Helligkeit links/rechts. Gerätewechsel setzt das Standardgerät und verschiebt laufende Streams)
- **Großansicht:** Ein Klick auf den Kartentitel oder auf ⤢ öffnet ein Overlay (`#expand-dialog`).
- **Sprechblasen** unten rechts zeigen Ergebnisse und Sprachbefehle. Das Backend führt dafür ein Aktivitätsprotokoll (`/api/activity`), der Listener schickt `source: "voice"` mit.

## Frontend (`static/`)

| Pfad | Zweck |
|---|---|
| `js/dashboard/registry.js` | Liste aller Widgets; Reihenfolge = Reihenfolge auf dem Bildschirm |
| `js/dashboard/scheduler.js` | ein Takt für alle: lädt fällige Widgets, `tick` jede Sekunde; Karten pausieren auf anderen Seiten und bei verstecktem Tab |
| `js/dashboard/card.js`, `expand.js` | Kartenrahmen und Großansicht |
| `js/widgets/<id>.js` | ein Widget pro Datei |
| `css/dashboard/`, `css/widgets/<id>.css` | Layout/Zonen bzw. Styles pro Widget |
| `js/tiles.js`, `mailViewer.js`, `activity.js`, `ui.js` | Kacheln, Mail-Fenster, Sprechblasen, Toasts |

**Aufbau eines Widgets:** Es exportiert `{id, title, zone|mount, span, refreshMs, refreshOn, load, render(ctx,data), tick?, bind?, renderExpanded?}` und greift nur auf `ctx` zu (`body`, `setMeta`, `setActions`, `update`, `reload`, `expand`). **Neue Karte** = Widget-Datei, Eintrag in `registry.js` und eine CSS-Datei, die in `style.css` importiert wird.

Die Module reden über DOM-Events miteinander: `command-executed` sorgt dafür, dass Widgets mit `refreshOn:["command"]` neu laden; `mail-changed` entsprechend für Mail.

## Backend

- **Endpunkte** liegen in `backend/api/` (`controls`, `productivity`, `info`, `mail`, `content`). In `main.py` kommen keine neuen Feature-Endpunkte. Die Router bleiben dünn, die Logik steckt in `backend/capabilities/`.
- **Neue Capabilities:** `focus/`, `habits/` (eigene Tabellen in `memory.db`), `transit/`, `parcels/` und `mail/`. Der Kalender liest alle in Google eingeblendeten Kalender (nur Termine).
- **Aufgaben** = Kompanion-Aufgaben (`memory.db`) + Google Tasks (`capabilities/tasks/google.py`, Cache 30 s). `/api/tasks` liefert beide plus `google.access` (write/read/none) und `enable_url`. Vorlesen und „Aufgabe N erledigt“ nutzen dieselbe gemischte Reihenfolge (`_combined_open_tasks`). Im Dashboard neu angelegte Aufgaben landen in Google Tasks („Meine Aufgaben“, mit Fälligkeitsdatum); nur ohne Schreibrecht oder bei Google-Fehler lokal, mit Hinweis-Toast. Per Sprache angelegte Aufgaben bleiben lokal. Beide Quellen lassen sich abhaken und in der Großansicht löschen.
- **Sprachbefehle, Reihenfolge in `parser.py`:** spotify → app_volume → focus → timer → audio → … → mail → transit → habit → task. Focus/Timer stehen vor Audio („stopp den Timer“), aber nach Spotify („Playlist Deep Focus“). Der Gewohnheiten-Parser greift nur bei existierenden Gewohnheitsnamen.
- **Timer:** Dauer wird überall im Satz gefunden und summiert, der Rest wird zum Namen. Am Ende: kritische Benachrichtigung (auch bei „Nicht stören“) + Weckerton 2× (`TIMER_SOUND`, `off` schaltet aus). „Timer abbrechen“ bricht den zuletzt gestellten ab.
- **Caches:** Öffis 20 s, Mails 60 s, Wetter und Pakete 10 min, Kalenderliste 10 min.

## Externe Dienste & Konfiguration

| Was | Wie | Konfiguration |
|---|---|---|
| Mails | IMAP über Gmail mit App-Passwort; Mailabruf mit `BODY.PEEK`; der Gelesen-Status ändert sich über die Aktionen „Als gelesen markieren“ und „Alle als gelesen markieren“ | `MAIL_*` in `.env` |
| Kalender + Aufgaben | Google OAuth (`/calendar/auth`); Scopes sind calendar + `tasks` (lesen/schreiben). Die Tasks API muss im Cloud-Projekt aktiviert sein (ist aktiviert). | `GOOGLE_CLIENT_*` |
| Öffis | Echtzeit-API der Wiener Linien (OGD, ohne Key); U2 Donauspital (RBL 4252/4271), 25 Trondheimgasse beide Richtungen (RBL 2593/2591), 92A Seidelbastgasse beide Richtungen (RBL 8560/67) | `config/transit.json` |
| Bewerbungen | Hauptpostfach (IMAP, nur lesen); LinkedIn „your application was sent to“ = beworben, Antworten kommen von den Firmen-Systemen (SuccessFactors, softgarden, onlyfy …) | `JOBS_FOLLOW_UP_DAYS` (Standard 14) |
| Wetter | wttr.in | `WEATHER_LOCATION=Donaustadt,Wien`, `WEATHER_NAME` |
| Fokus stumm | KDE „Nicht stören" über `kwriteconfig6 --file plasmanotifyrc --group DoNotDisturb --key Until … --notify` | `FOCUS_MINUTES`, `BREAK_MINUTES` |
| Medien | `playerctl` (MPRIS), `pactl`/`wpctl` (Geräte, Mikro), `ddcutil` (ca. 1 s pro Monitor) | – |

## Offen / bekannt

- **Google Tasks:** API aktiviert, Aufgaben erscheinen in der Aufgaben-Karte (mit „G“). Zum Abhaken muss der Kalender noch einmal neu verbunden werden (Schreibrecht); bis dahin ist der Haken gestrichelt und die Karte zeigt einen Hinweis. Die Tasks-API liefert nur das Datum, keine Uhrzeit.
- **Pakete:** Liest Versandmails aus dem Hauptpostfach (`MAIL_*`) und optional aus einem zweiten Paket-Postfach (`PARCEL_*`, Einstellungen → „Paket-Postfach“), in dem fast alle Bestellungen landen. Das zweite Postfach erscheint nicht im Posteingang. „Mail“ öffnet die Mail im richtigen Postfach (`?account=parcels`). Fällt ein Postfach aus, zeigt die Karte die Pakete des anderen mit ⚠-Hinweis. Erkennung: alle Shops (nicht nur Amazon/Paketdienste), der Betreff bestimmt den Status (Amazon schreibt auch in „Dispatched“-Mails „will be delivered“), Bestell- und Sendungsnummer werden zu einem Paket verbunden, Werbung/Erinnerungen/Rechnungen und Essenslieferungen fliegen raus. Ohne Neuigkeit seit 14 Tagen verschwindet ein Paket (Amazon schickt oft keine Zustellmail). Live-Tracking bräuchte Browser-Steuerung (später).
- **Bewerbungen:** Regeln in `capabilities/jobs/classifier.py` erkennen Status (Beworben, Eingang, In Prüfung, Nachricht, Gespräch, Absage, Zusage) aus Betreff *und* Text, weil Firmen oft denselben Betreff für Eingang und Absage nutzen. Das LLM wird nur gefragt, wenn Status oder Firma unklar sind. Mails einer Firma werden zu einer Bewerbung zusammengefasst (Firmenname, Mail-Domain, Stelle); ein später „Eingang“ stuft ein Gespräch/eine Absage nie zurück. Kachel: Aktuelles, „Nachfassen?“ ab 14 Tagen ohne Antwort, nach 45 Tagen „Keine Antwort“ (nur noch Großansicht), Absagen 7 Tage sichtbar. Großansicht: Verlauf mit Mail-Links, Status korrigieren, Archivieren, „Keine Bewerbung“. Scan im Hintergrund höchstens alle 10 min (erster Lauf 120 Tage zurück), jede Mail nur einmal; nach PC-Pause wird ab dem letzten Scan nachgeholt. Werden die Regeln verbessert (`RULES_VERSION`), liest der nächste Scan alles neu ein; Korrekturen aus der Großansicht bleiben dabei erhalten. „Neu einlesen“ in der Großansicht macht das von Hand. „Seit deinem letzten Besuch“ steht oben in der Großansicht und zeigt neue Bewerbungsmails mit Mail-Link. Der Besuchsstand bleibt im jeweiligen Browser gespeichert. Beim ersten Öffnen werden die letzten zwei Tage gezeigt. Der Sprachbefehl „Was gibt's Neues bei meinen Bewerbungen?“ blickt sieben Tage zurück. Noch nicht: Interviewtermin automatisch in den Kalender.
- **Posteingang:** Der Zähler „heute“ zählt ungelesene Mails von heute. „Alle als gelesen markieren“ erfasst nach Rückfrage sämtliche ungelesenen Mails im Hauptposteingang, einschließlich der Mails außerhalb der Vorschau. Die Kachel lädt den aktuellen Stand danach neu.

## Gaming-Modus

Die Kachel „🎮 Gaming“ links oben stoppt die konfigurierten lokalen `llama-server`- und `whisper-server`-Prozesse (reagiert einer 8 s nicht, wird er hart beendet). Der Bewerbungs-Scan stellt Mails, für die er das LLM bräuchte, währenddessen bis zu 7 Tage zurück, statt zu raten. Er prüft Benutzer, ausführbare Datei und Port; Cloud-Endpunkte und OpenWhispr bleiben unberührt. Beim Ausschalten startet er nur zuvor laufende Server mit denselben Argumenten und demselben Arbeitsverzeichnis. Diese laufen in einer eigenen Sitzung (überleben einen Backend-Neustart) und werden in `data/gaming-mode.json` unter `launched` vermerkt (PID + Startzeit + Programm); `run.sh` beendet beim Stoppen genau diese (`stop_launched()`), auch beim Schließen des Terminalfensters (SIGHUP) und wenn das Backend von selbst endet. Nach dem Stoppen startet er die Programme aus `GAMING_LAUNCH` in `.env` (`;`-getrennt, z. B. `steam -silent` = Steam minimiert im Tray), sofern sie nicht schon laufen; beim Ausschalten bleiben sie offen. Der Abschluss wird über `/health` geprüft; Start-/Stoppfehler erscheinen als Hinweis mit Wiederholungsmöglichkeit.

Der Zustand und die Wiederherstellungsdaten liegen in `data/gaming-mode.json` (nur für den Besitzer lesbar). `run.sh` respektiert den eingeschalteten Modus beim Neustart. Beim Start beendet `run.sh` außerdem verwaiste `llama-server`/`whisper-server`, die den Port nicht bedienen (hielten sonst unbemerkt VRAM), und eskaliert beim Stoppen nach ~3 s auf SIGKILL. Server-Logs nach Wiederherstellung: `data/gaming-llama.log`, `data/gaming-whisper.log`. Die Sprachaufnahme/Wake-Word-Erkennung selbst bleibt laufen; lokale Transkription und LLM-Anfragen sind während des Gaming-Modus nicht verfügbar.

API: `GET /api/gaming` liefert Zustand und tatsächlichen Serverstatus; `POST /api/gaming` mit `{"enabled": true|false}` schaltet um. Das Wiederanlaufen kann bis zu 45 Sekunden dauern. Ein fehlgeschlagener Neustart behält die Wiederherstellungsdaten für einen weiteren Versuch.

## Notizen

Im Tab „Notizen“ legt „+ Neue Notiz“ einen Entwurf an. Eine Markdown-Überschrift (`# Titel`) dient als Titel. „Speichern“ übernimmt Inhalt, Themenbereich, Wichtig-Markierung und Archivstatus. „Vom Assistenten einordnen“ schlägt Thema und Wichtigkeit vor, ohne den Text zu verändern; ohne verfügbares LLM greifen lokale Stichwörter. Die Ansicht lässt sich auf wichtige oder archivierte Notizen beschränken. Archivierte Notizen bleiben für die Assistentensuche erhalten.

API: `GET|POST /api/notes`, `GET|PUT|DELETE /api/notes/{name}`, `POST /api/notes/organize`. Änderungen und Löschen bestehender Notizen erfordern die zuletzt gelesene `revision` (bei DELETE als Query-Parameter).

## Nächste Schritte (aus ficos Aufgabenliste)

- Kacheln per Drag & Drop anordnen (statt ↑/↓ im Bearbeiten-Modus)
- ~~Medien: Mikrofon und Audio-Ausgabe umschalten~~ → erledigt (`capabilities/audio/devices.py`)
- Gewohnheiten überdenken: aktuell nur nützlich, wenn man täglich am PC sitzt – Idee noch offen (fico überlegt sich etwas)
- ~~Pakete-Kachel kleiner machen~~ → erledigt: Pakete sind jetzt ein Abschnitt im Posteingang
- Öffis erweitern (mehr Stationen/Linien, evtl. per UI statt `config/transit.json`)
- Notizen: Erstellen/Bearbeiten, Markdown-Vorschau, Löschen und Archivieren sind im Notizen-Tab umgesetzt. Themenbereiche werden automatisch anhand von Stichwörtern vorbelegt, der konfigurierte Assistent kann eine Einordnung vorschlagen. Wichtig markierte Notizen stehen gemeinsam oben. Suche umfasst Inhalt und Themenbereich. Metadaten liegen als versteckte `.NAME.md.json` neben den Markdown-Dateien; Dashboard-Änderungen aktualisieren den Suchindex. Versionsprüfung schützt vor Überschreiben paralleler Änderungen.
- Später (größeres Projekt): Second Brain für die Uni – Unterlagen (Folien, Übungen, Aufnahmen, Links) pro Fach/Semester einlesen, lokaler Suchindex (FTS5 + Vektoren, Abschnitte mit Seite/Zeitstempel), Fragen mit Antwort + Quellenangabe; Obsidian nur als Viewer. Start klein: ein Fach, nur PDFs
- Später: Handy-Zugang über Tailscale + Token, Paket-Live-Tracking per Browser-Steuerung

## Arbeitsweise

- **Tests:** `python3 -m unittest discover -s tests -p "test_*.py"` (einschließlich Tests für Befehlsfolgen und Gaming-Modus).
- **UI-Test:** eine zweite Instanz mit `python3 backend/main.py --port 8001` starten, dann Firefox headless über WebDriver BiDi (`--remote-debugging-port`, Python `websockets` in einer Scratch-venv) ansteuern und Screenshots machen. Demo-Daten mit `[DEMO]` markieren und danach löschen, die Instanz per PID beenden (nicht `pkill -f`).
- Das Backend sendet `Cache-Control: no-cache` für statische Dateien; nach Änderungen an der UI reicht ein Neuladen der Seite.
- Commits nur auf Nachfrage. Der Nutzer ist fico und spricht Deutsch.

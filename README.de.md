# freestudio

![freestudio · 飞球 logo](docs/assets/logo.svg)

> **freestudio · Leichter React-Coding-Agent** – lokale große Modelle, Coding-Tools, Berechtigungsfreigaben und eine visuelle Desktop-Workbench in einer leichten, auditierbaren und offline lauffähigen Anwendung.

![freestudio badges](docs/assets/badges.svg)

[简体中文](README.md) · [繁體中文](README.zh-TW.md) · [English](README.en.md) · [日本語](README.ja.md) · [한국어](README.ko.md) · **Deutsch** · [Français](README.fr.md) · [Español](README.es.md) · [Português (Brasil)](README.pt-BR.md) · [Русский](README.ru.md) · [Polski](README.pl.md) · [Nederlands](README.nl.md) · [Svenska](README.sv.md) · [Türkçe](README.tr.md) · [العربية](README.ar.md) · [فارسی](README.fa.md)

> **Status**: Die aktuelle Vorschauversion ist `0.2.2` (nicht v1.0); Web- und Electron-Desktop-Versionen decken die Kern-Coding-Schleife vollständig ab, sind bei den P1-Fähigkeiten des OpenCode-2.6.7-`code`-Templates ausgerichtet und unterstützen den SDD-Workflow auf Basis der offiziellen Spec-Kit-Befehle sowie den System Prompt der integrierten Templates `1.3.0`.

> **Unabhängigkeitserklärung**: freestudio ist ein unabhängiges Open-Source-Projekt und steht in keiner Zugehörigkeits-, Lizenz- oder Kooperationsbeziehung zu OpenCode, Cherry Studio, LangChain / LangGraph oder ähnlichen Projekten. OpenCode 2.6.7 dient lediglich als Referenzbasis für die Funktionen des `code`-Templates; Cherry Studio dient lediglich als Referenz für UI-Interaktion und Informationsarchitektur. Code, Oberfläche, Icons und Dokumentation von freestudio sind eigenständig implementiert. Maßgeblich für Funktionsunterschiede ist `COMPAT.md` im Repository-Stammverzeichnis.

| Öffentliches Versprechen | Bedeutung |
|---|---|
| **Lokal zuerst** | Die Kern-Runtime lauscht ausschließlich auf `127.0.0.1`; Sitzungen, Konfigurationen, Anmeldedaten und Agent-Daten werden lokal unter `~/.freestudio/` gespeichert und sind nicht von externen Datenbanken, Vektordatenbanken oder einer Cloud-Kontrollinstanz abhängig |
| **Leicht und fokussiert** | Ausschließlich ein React-Coding-Agent; **keine RAG-Wissensdatenbank, Vektorsuche, Embedding-/Reranker-Anbindung oder Notizfunktionen**; läuft allein auf der CPU |
| **Sicher und kontrollierbar** | Tool-Aufrufe werden nach `action + resource + effect` bewertet; standardmäßig fail-closed; nicht umkehrbare Aktionen müssen von einem Menschen in der Hauptsitzung freigegeben werden; Anmeldedaten werden verschlüsselt gespeichert, Logs werden maskiert |
| **Offen und unabhängig** | MIT-Lizenz; aufgebaut auf dem eigenen Open-Source-Ökosystem freegraph / freechain (eigenständige Implementierung, kein LangChain-Produkt) |

## Warum freestudio

- **Coding-Aufgaben wirklich lokal erledigen**: Das Standard-`code`-Template umfasst Dateilesen/-schreiben/-bearbeiten, Verzeichnis- sowie Regex-/Stichwortsuche, Mehrdatei-Patches, Vordergrund-/Hintergrund-Shell, Todo-Planung, Subagent-Delegation, Skills, Worktrees und das Laden von `AGENTS.md`-Projektanweisungen.
- **Native Spec-Kit-SDD-Unterstützung**: Verwendet direkt die vom offiziellen `specify`-CLI generierten `speckit.*`-Befehls-Prompts und initialisiert `.specify/`-Skripte, Templates und die Projekt-Constitution; unterstützt den vollständigen Ablauf mit `/speckit.constitution`, `/speckit.specify`, `/speckit.plan`, `/speckit.tasks`, `/speckit.implement` usw., **ohne den Text der offiziellen Befehle neu zu schreiben**.
- **Vollständige Workbench für Einzelentwickler**: Web und Electron nutzen dieselbe React-UI und unterstützen GUI-Konfiguration von Modellanbietern, Sitzungsverwaltung, Tool-Freigaben, Kontextkomprimierung, Detailstufen der Timeline, fünf Timeline-Presets sowie einen integrierten Chromium-Browser; die System Prompts aller vier integrierten Templates wurden auf `1.3.0` aktualisiert und legen Coding-Workflow, Tool-Richtlinien, Freigabe-/Sicherheitsgrenzen und Ausgabeanforderungen fest.
- **Menschen behalten die Kontrolle über riskante Aktionen**: Verlassen des Arbeitsbereichs, sensible Dateien, nicht umkehrbare Lösch-/Verschiebevorgänge, dynamische Shell-Befehle, externe MCP-Server und schreibende/auswertende Browser-Aktionen erfordern standardmäßig eine menschliche Freigabe; eine „automatische Freigabe durch das Modell“ wird nicht unterstützt.
- **Freundlich für private Modelle**: Zuerst wird das OpenAI-compatible-Protokoll unterstützt; angebunden werden können OpenAI, DeepSeek, Qwen, Kimi, vLLM, Ollama, LM Studio und weitere Endpunkte; API Keys werden im System-Sicherheitsspeicher oder lokal verschlüsselt abgelegt; unterstützt werden Lokal-/Remote-Kennzeichnung, Bestätigung beim Senden an Remote-Anbieter, `local_only` und Fallback-Modellketten.
- **Erweiterbar, aber nicht schwergewichtig**: Agent-private Skills, benutzerdefinierte `@tool`-Python-Tools (Sandbox/vertrauenswürdig), MCP (stdio / HTTP-SSE), benutzerdefinierte Subagent-Konfigurationsdateien, Hintergrund-Sitzungen von Unteragenten und Git-Worktree-Tools lassen sich je Agent separat konfigurieren.
- **Transparenter, überprüfbarer Prozess**: Das Projekt pflegt die Projekt-Constitution `AGENTS.md`, die Fähigkeitsmatrix `COMPAT.md`, Recherche-/Abnahme-/Wochenberichte unter `harness/` sowie mehrschichtige Tests mit Python + TypeScript + Playwright.

## Was Sie damit tun können

| Was Sie bauen möchten … | Was freestudio bietet |
|---|---|
| Lokaler persönlicher Coding-Assistent | Standard-`code`-Agent: Datei-/Suche-/Patch-/Shell-/Todo-/Subagent-/Skills-/Browser-/Netzwerk-Tools, Arbeitsbereichs-Isolation und menschliche Freigabe |
| Spec-Driven Development (SDD) | Offizielle Spec-Kit-Integration: `.freestudio/commands/speckit.*.md`, `.specify/`-Skripte/Templates/Constitution, Slash-Menü und Argument-Expansion; Tool-Berechtigungen und menschliche Freigaben bleiben unverändert |
| Private oder interne große Modelle anbinden | GUI-Konfiguration für OpenAI-compatible Provider, Verbindungstest, Modellfähigkeitsdeklaration, erweiterte Sampling-Parameter, Kontext- und Max-Output-Konfiguration, Fallback-Kette |
| Sicherheitssensible Aufgaben automatisieren | Standard-/Strikt-Berechtigungs-Presets, geordnete Ausnahmeregeln, integrierte harte Grenzen, eng gefasste „Immer erlauben“-Regeln, Einzelfreigabe für nicht umkehrbare Aktionen, Audit-Ereignisse |
| Mehrere Aufgaben/Sitzungen | Mehrere Sitzungen desselben Agents, parallele Sitzungen, streng serielle Runs innerhalb einer Sitzung, steer/queue während der Ausführung, Checkpoint-Wiederherstellung nach Abbruch |
| Geplante Aufgaben | Fünfteiliges Cron + Zeitzone + Haupt-Agent/Hauptsitzung + Prompt; Hinweise auf verpasste Aufgaben, skip/queue bei Überlappung, begrenzte Wiederholungen und Pause nach Fehlern |
| Desktop-Browser-Automatisierung | Integrierter Chromium BrowserHost (nutzt nach dem Packaging die mitgelieferte Electron-App) oder Chrome-MV3-Erweiterungsbrücke; Tabs/Snapshots/Suchen/Warten/Auswerten/Konsole/Netzwerk/Upload & Download/Performance-Trace |
| Echte Timeline & Browser | Tool-Aufrufe werden während der Ausführung live angezeigt; der Kompaktmodus faltet aufeinanderfolgende Tool-Aufrufe in eine erweiterbare Zusammenfassungszeile; `browser_open()` öffnet ohne Argumente direkt das integrierte Browserfenster und akzeptiert auch URL oder Arbeitsbereichsdatei; die Desktop-App aktualisiert ihre aktive Browser-Bridge automatisch, ohne Ports oder Tokens zu sondieren |
| Büro- und Forschungsaufgaben | Integrierte `office`- und `research`-Templates sowie erweiterbare Skills/benutzerdefinierte Tools |
| Entwicklung für mehrere Clients | Ein gemeinsamer Runtime-HTTP-REST-+-SSE-Vertrag für Web, Electron, CLI, responsive Mobile-Web/PWA und VSCode-WebView-Thin-Clients |

## Architekturüberblick

```mermaid
flowchart TB
    subgraph Client["Client (gemeinsame React + TypeScript + Vite UI)"]
        WEB["Web-Browser"]
        DESK["Electron-Desktop-Shell<br/>preload / minimales IPC / sandbox"]
    end
    subgraph Runtime["Lokale Python-Runtime (lauscht nur auf 127.0.0.1)"]
        API["FastAPI + uvicorn<br/>REST + SSE (protocol v1)"]
        RUNNER["Agent Runner<br/>freechain create_agent + Middleware"]
        POL["Tool-Berechtigungsrichtlinie<br/>action + resource + effect"]
        CTX["Kontextverwaltung<br/>Kürzung von Tool-Ausgaben + rollierende Zusammenfassung"]
        STORE["SQLite (WAL)<br/>Sitzungen / Ereignisse / Checkpoints / Snapshots"]
    end
    subgraph Upstream["Open-Source-Pakete upstream (Versionen fixiert)"]
        FC["freechain==0.1.4"]
        FG["freegraph==0.0.7"]
    end
    subgraph Model["Modelle und externe Fähigkeiten"]
        LLM["OpenAI-compatible Provider<br/>Cloud- oder lokales Endpoint"]
        MCP["MCP-Server<br/>stdio / HTTP-SSE"]
        BROWSER["Electron Chromium /<br/>Chrome-Erweiterungsbrücke"]
    end
    WEB --> API
    DESK --> API
    API --> RUNNER
    RUNNER --> POL
    RUNNER --> CTX
    RUNNER --> STORE
    RUNNER --> FC --> FG
    RUNNER --> LLM
    RUNNER --> MCP
    RUNNER --> BROWSER
```

### Repository-Struktur

```text
apps/
  web/                  React + TypeScript(strict) + Vite-Frontend (gemeinsam für Web und Electron)
  desktop/              Electron-Hauptprozess, preload, BrowserHost, Chrome-Erweiterungsbrücke
packages/
  core/                 Runtime-API-Client und Typverträge zwischen Frontend und Backend
  shared/               Protokollversion und gemeinsame Konstanten
  ui/                   Gemeinsame UI-Komponenten
runtime/                Lokale Python-Runtime (FastAPI / Agent Runner / SQLite)
scripts/                Plattformübergreifende Vorbereitungsskripte für die eigenständige Python-Runtime
.freestudio/commands/   Benutzerdefinierte Slash-Befehle des Arbeitsbereichs (inkl. offizieller Spec-Kit-Befehle)
.specify/               Gemeinsames Spec-Kit-Gerüst (Skripte / Templates / Constitution / Workflows)
tests/e2e/              Playwright-Kernszenarien und P1-Fähigkeitsabnahme
harness/                Projekt-Constitution, Vorschläge, Rechercheberichte, Abnahmeprotokolle und Wochenberichte (vereinfachtes Chinesisch)
```

**Technologie-Stack**

- Frontend: React 19 + TypeScript strict + Vite + Zustand, natives CSS-Variablen-Designsystem
- Desktop: Electron 45 + electron-builder; `contextIsolation` / `sandbox` aktiviert, `nodeIntegration` deaktiviert, nur eine minimale preload-IPC-Whitelist exponiert
- Runtime: Python ≥ 3.11 + FastAPI + uvicorn + SQLite (Standardbibliothek `sqlite3`, WAL)
- Agent-Kern: `freechain==0.1.4` (Agent Loop / Middleware) + `freegraph==0.0.7` (Graph-Runtime / Checkpoints / Unterbrechungs-Wiederaufnahme)
- Protokoll: lokales HTTP REST + SSE, versioniertes Ereignis-Protokoll; das Frontend kommuniziert ausschließlich über den einheitlichen API-Vertrag
- Tests: pytest, Vitest, Node test, Playwright; CI unterstützt Windows / macOS / Linux

## Kernfunktionen

### Standard-`code`-Template (ausgerichtet auf OpenCode 2.6.7 P1)

| Kategorie | Fähigkeiten |
|---|---|
| Dateien und Patches | `ls`, `read_file` (standardmäßig 2000 Zeilen / 50 KiB, liest Bilder/PDFs, wenn das Modell Vision unterstützt), `write_file`, `edit_file`, `delete_file`, `move_file`, `apply_patch` (Hinzufügen/Aktualisieren/Löschen/Umbenennen/atomarer Commit) |
| Suche | `glob_search` (limit/hidden/timeout), `grep_search` (Regex/Literal/Groß-/Kleinschreibung/limit/timeout/versteckte Dateien/drei Ausgabemodi) |
| Shell | `run_command`, `run_background_command`, `wait_background_command`; `workdir` innerhalb des Arbeitsbereichs, Timeouts, Hintergrundstatus und Ausgabe auf Datenträger; nicht umkehrbare/dynamische Befehle erfordern Freigabe |
| Planung und Interaktion | `write_todos`, `ask_user_question`, `@`-Dateireferenzen in der Eingabe (mit `#L10-L20`-Zeilenbereichen), `!`-Shell-Kurzbefehle, `/btw` für Zwischenfragen außerhalb des Verlaufs, `Ctrl/Cmd+K`-Befehlspalette; Bildanhänge (max. 4, je ≤ 5 MB, Modell mit Vision-Unterstützung erforderlich) |
| Spec-Driven (SDD) | Benutzerdefinierte Slash-Befehle unter `.freestudio/commands/*.md` im Arbeitsbereich (inkl. offizieller Spec-Kit-`speckit.*`); sichtbar in `/`-Menü, `/help` und Befehlspalette; liest Frontmatter-`description`, expandiert `$ARGUMENTS` zu einer normalen Benutzernachricht und nutzt vorhandene Queue/Steer- sowie Berechtigungsfreigabeabläufe |
| Anweisungen und Kontext | `AGENTS.md` auf globaler/Arbeitsbereich-/übergeordneter Verzeichniskette, `CLAUDE.md`-Fallback, Agent-`instructions` Datei/Glob/`~/`/URL, verschachtelte bedarfsgesteuerte Erkennung und Hot-Reload; Kontextbudget, Kürzung alter Tool-Ausgaben, rollierende Zusammenfassung und `/compact` |
| Skills und Tool-Erweiterung | Agent-private Skills (progressive Offenlegung, beigefügte Dateibeispiele, `autoinvoke`/`disable-model-invocation`), Agent-private `tools/*.py` mit benutzerdefinierten `@tool`, MCP (stdio / HTTP-SSE) |
| Unteragenten und Worktrees | Integrierte `general`-/`explore`-Unteragenten und benutzerdefinierte Subagent-Konfigurationsdateien; Hintergrund-Child-Sessions, Rückmeldung/Weiterchat, Parallelitäts- und Tiefenlimits, Routing von Freigaben an die Hauptsitzung; `worktree_create/list/remove` und Sitzungsmigration |
| Netzwerk und Browser | `web_fetch` (direktes HTTP + markdown/text/html), `web_search` (DuckDuckGo/Brave/Tavily/SearXNG, API-Key verschlüsselt, Rate-Limits, deaktivierbar); 15 Browser-Tools für mehrere Tabs, Snapshots, Suchen, Warten, Auswerten, Konsole, Netzwerk, Upload/Download und Performance-Trace |
| Snapshots und Wiederherstellung | Datei-Snapshots pro Modellschritt, eigenständiges `/undo` / `/redo` (inkl. interner Blob-Backend für Nicht-Git-Arbeitsbereiche), Rollback bei Bearbeiten-und-Neusenden sowie bei Git-Snapshots, Fortsetzung ab Checkpoint |

Eine detaillierte Gegenüberstellung finden Sie in `COMPAT.md`; Statusangaben sind `SAME` / `PARTIAL` / `STRICTER` / `DIFF` / `DEFERRED`.

### Integrierte Agent-Templates

| Template | Version | Ausrichtung und Standard-System-Prompt |
|---|---|---|
| `code` | `1.3.0` | Standard-Coding-Agent: Kern-Coding-Schleife, Dateien/Suche/Patch/Shell/Browser/Netzwerk/Unteragenten/Worktree; der Prompt betont erst prüfen, dann ändern, minimale Änderungen, Tool-Auswahlstrategie, nach Prüfung berichten, nicht vertrauenswürdige Web-/Tool-Ausgaben, nicht umgehbare Freigaben und den Spec-Kit-`.specify/`-Workflow |
| `general` | `1.3.0` | Allround-Agent: Alltagsfragen, Tool-Aufrufe und Aufgabenzerlegung; der Prompt betont Klärung von Mehrdeutigkeiten, Todo-Planung, Faktenprüfung und Zusammenfassung der Ausgabe |
| `office` | `1.3.0` | Büro-Agent: Dokument-, Tabellen- und Präsentationsaufgaben; der Prompt betont Bestätigung von Format/Zielgruppe, Schutz der Originaldateien und Prüfung der Wiederöffnbarkeit nach dem Erzeugen |
| `research` | `1.3.0` | Forschungs-Agent: Forschung, Berechnung und Arbeiten an Papern; der Prompt betont Unterscheidung von Fakten/Hypothesen, Quellenangaben, Darstellung von Rechenschritten und keine erfundenen Zitate |

Integrierte Templates sind schreibgeschützt und versioniert; sie können als benutzerdefinierte Templates geforkt oder auf die Standardkonfiguration zurückgesetzt werden. Jeder Agent besitzt eigene Modellkonfiguration, System-Prompt, Skills, benutzerdefinierte Tools, MCP, Subagents und einen Standard-Arbeitsbereich. Der System Prompt eines Agents kann eingesehen, bearbeitet und mit Versionshistorie geführt werden (Variablen wie `{{workspace_path}}` und Ein-Klick-Wiederherstellung werden unterstützt); bestehende Agents werden bei Template-Upgrades nicht automatisch überschrieben – erst nach „Template-Standard wiederherstellen“ oder bei einem neuen Agent wird der `1.3.0`-Prompt verwendet.

### Spec-Kit-(SDD)-Anpassung

- Initialisierung des Projekts mit der offiziellen GitHub-Spec-Kit-`generic`-Integration; die offiziellen Befehls-Prompts werden unverändert nach `.freestudio/commands/` erzeugt (`speckit.constitution`, `speckit.specify`, `speckit.clarify`, `speckit.plan`, `speckit.tasks`, `speckit.analyze`, `speckit.checklist`, `speckit.implement`, `speckit.converge`, `speckit.taskstoissues`), **ohne die offiziellen Abläufe neu zu schreiben oder zu kürzen**.
- `.specify/` stellt offizielle Skripte (Python/Bash), Templates, Workflows und die Projekt-Constitution bereit; `.specify/memory/constitution.md` im freestudio-Repository bleibt mit `AGENTS.md` im Stammverzeichnis konsistent.
- In anderen Arbeitsbereichen aktivieren:

```bash
specify init . --force --non-interactive \
  --integration generic \
  --script py \
  --integration-options="--commands-dir .freestudio/commands/"
```

- Nach Eingabe von `/` können Sie im Menü Befehle wie `/speckit.specify` wählen und Argumente eingeben; die Runtime lädt Befehle anhand des aktuellen Sitzungs-Arbeitsbereichs (inkl. externer Arbeitsbereiche und Git-Worktrees), expandiert `$ARGUMENTS` und führt sie als normale Benutzernachricht in die vorhandenen Queue/Steer-, Remote-Modell-Bestätigungs- und Tool-Freigabeflüsse ein.
- Aktuelle Grenzen: UI-Übergabeschaltflächen der Spec-Kit-Befehls-Frontmatter-`handoffs` sowie die automatische Ausführung von mandatory hooks in extensions sind noch nicht angebunden; der nächste Befehl muss explizit vom Benutzer gestartet werden oder von der Hauptsitzung im Rahmen der Berechtigungsfreigabe ausgeführt werden.

### Tool-Berechtigungen und Freigaben

- Einheitliches Modell: geordnete Regeln aus `action + resource + effect` (`allow` / `ask` / `deny`), **die letzte Übereinstimmung gilt**; ohne Übereinstimmung oder bei nicht auflösbaren Regeln standardmäßig `ask` (fail-closed)
- Drei Presets: **Standard** (schreibgeschützter Zugriff im Arbeitsbereich, umkehrbare Schreibvorgänge und nachweislich schreibgeschütztes Shell werden automatisch erlaubt), **Strikt** (alles außer schreibgeschützten Aktionen erfordert menschliche Freigabe) und **Freier Modus** (standardmäßig deaktiviert; erfordert Risikohinweis und ausdrückliche Bestätigung auf der Tool-Berechtigungsseite; hebt alle Freigabedialoge auf, lässt jedoch die Datei-/Arbeitsbereichsgrenzen der Tools bestehen; jeder Aufruf wird weiterhin protokolliert)
- Integrierte harte Grenzen können nur verschärft, nicht durch Presets, Benutzerregeln oder Freigabeprotokolle überschrieben werden: sensible Dateien, Überschreiten der Arbeitsbereichsgrenzen, nicht umkehrbare Aktionen, dynamische/nicht auflösbare Shell-Befehle usw. (außer der ausdrücklichen Ausnahme im freien Modus)
- Für nicht umkehrbare Aktionen gibt es kein „Immer erlauben“ und keine automatische Freigabe durch das Modell; Freigabeoptionen sind einmal erlauben / immer erlauben (nur enges Resource-Pattern) / ablehnen (außer der ausdrücklichen Ausnahme im freien Modus)
- Sub Agents haben keinen eigenen Berechtigungsmodus und erben Preset und Regeln der übergeordneten Sitzung; Freigaben/Fragen werden einheitlich an die Root-Hauptsitzung geroutet
- Jede Berechtigungsentscheidung wird in einem persistenten Ereignisprotokoll für Audits gespeichert und gibt keine Anmeldedaten preis
- Standardmäßig gibt es keinen Plan/Build-Modus-Schalter; Arbeit und Dialog sind in einem Agent vereint, die Fähigkeitsgrenzen werden über Tool-Berechtigungsrichtlinien gesteuert

### Modelle und Datenschutz

- Erstes Protokoll: **OpenAI-compatible**; GUI-Konfiguration von Base URL, API Key, Modellliste, Kontextlänge, maximaler Ausgabe, Tool-Calling-/Streaming-/Vision-/Reasoning-Fähigkeiten, Denkintensität und erweiterten Sampling-Parametern (standardmäßig eingeklappt)
- Unterstützt globale Standards, Template-Empfehlungen, Agent-/Unteragent-/Sitzungsbezogene Modellüberschreibungen und Fallback-Modellketten
- Jeder Provider wird eindeutig als lokal/remote gekennzeichnet; das erste Senden an einen Remote-Provider erfordert Bestätigung und lässt sich je Agent/Anbieter merken; unterstützt „nur lokale Modelle zulassen“ auf Agent-Ebene
- **Keine Token-Kostenschätzung und -statistik**: Tokenizer unterscheiden sich je Anbieter, Schätzungen haben große Abweichungen; den tatsächlichen Verbrauch entnehmen Sie der Provider-Konsole
- API-Key-/Header-Anmeldedaten werden verschlüsselt gespeichert und maskiert; exportierte Agent-Pakete enthalten keine Provider-Anmeldedaten

### Speicher, Wiederherstellung und Backup

- Zeigerdatei: `~/.freestudio.toml` (Berechtigung `0600`, speichert Speicherverzeichnis, Instanz-UUID, Authentifizierungs-Token, Runtime-Host/Port und Erstellungszeit)
- Standard-Speicherverzeichnis: `~/.freestudio/`
  - `agents/<agent-id>/`: Agent-private Konfiguration, Skills, benutzerdefinierte Tools, Subagents, `default_workspace/`
  - `data/freestudio.db`: einzelne SQLite-Hauptdatenbank (WAL, logische Isolation nach `agent_id`)
  - `data/snapshots/`: Manifeste der Schritt-Snapshots und inhaltsadressierte Blobs
  - `config/`, `logs/`, `cache/`, `tmp/`
- Alle persistenten Strukturen tragen `schemaVersion`; vor Upgrades wird automatisch gesichert; Datenbanken mit höherer Version verweigern das stille Downgrade
- Wechsel des Speicherverzeichnisses wird unterstützt (Berechtigungs-/Speicherplatzprüfung, Blockade während laufender Aufgaben, atomares Verschieben im selben Dateisystem oder Kopieren mit Prüfung zwischen Dateisystemen, automatischer Runtime-Neustart)
- Aufräumen und Log-Rotation, Verschlüsselung und Audit von Anmeldedaten, ZIP-Import/-Export von Agent-Definitionen/vollständigen Migrationen
- S3-kompatibler Speicher und WebDAV für Remote-Backup und -Wiederherstellung (Anmeldedaten verschlüsselt, `logs/`, `cache/`, `tmp/` ausgeschlossen)
- Zentrale Verwaltung auf der Einstellungsseite: Modellverwaltung, Netzwerk und Anweisungen, Speichersicherheit (Ändern des Speicherverzeichnisses, Aufräumen und Log-Sicherheit, Anmeldedaten-Sicherheit, Synchronisierung und Remote-Backup)

### Geplante Aufgaben

- Streng nach Linux-Crontab mit fünf Feldern `Minute Stunde Tag Monat Wochentag`, lokale oder explizite Zeitzone
- Tripel-Semantik: `cron - Haupt-Agent-ID (Hauptsitzung) + Prompt`
- Eingebauter, dauerhaft laufender Scheduler in der Runtime; verpasste Aufgaben werden als `missed` markiert und beim nächsten Start gemeldet; skip/queue-Überlappungsstrategien, begrenzte Wiederholungen, Pause nach wiederholten Fehlern und Systembenachrichtigungen
- Sub Agents dürfen keine geplanten Aufgaben erstellen oder binden (gleichzeitige Beschränkung auf API- und Datenbankebene)

## Schnellstart

### Systemanforderungen

- Node.js ≥ 24, pnpm 12.30.1 (`corepack enable`)
- Python ≥ 3.11, uv
- Windows 10+ / macOS 12+ / gängige Linux-Distributionen oder ein moderner Browser
- Für den Build der Electron-Desktop-App sind die Electron-Abhängigkeiten der jeweiligen Plattform erforderlich

### Lokale Entwicklung

```bash
# 1. Frontend-Abhängigkeiten installieren
pnpm install

# 2. Python-Runtime-Abhängigkeiten installieren
cd runtime && uv sync

# 3. Lokale Runtime starten (standardmäßig 127.0.0.1:20001, bei belegtem Port automatisch +1)
uv run python -m freestudio_runtime serve --host 127.0.0.1 --port 20001

# 4. In einem weiteren Terminal das Web-Frontend (Vite) starten
pnpm --filter @freestudio/web dev
```

Öffnen Sie die im Terminal genannte lokale Adresse (standardmäßig `http://127.0.0.1:5173/`). Der Web-Entwicklungsmodus liest die Runtime-Verbindungsdaten aus `~/.freestudio.toml`.

Electron-Desktop-Entwicklung:

```bash
pnpm --filter @freestudio/web build
pnpm --filter @freestudio/desktop dev
```

### Erste Schritte

1. Öffnen Sie **Einstellungen → Modellverwaltung**, wählen Sie ein Preset oder geben Sie eine benutzerdefinierte OpenAI-compatible Base URL, API Key und Modellinformationen ein, und klicken Sie auf „Verbindung testen“
2. Erstellen Sie unter **Agenten** einen Agent und wählen Sie Template, Modell und Arbeitsbereich (Standard-Arbeitsbereich oder externer Arbeitsbereich)
3. Erstellen Sie eine neue Sitzung und geben Sie eine Aufgabe ein; der Agent liest `AGENTS.md` im Arbeitsbereich und ruft bei Bedarf Tools auf
4. Bei riskanten Aktionen erscheint in der Sitzung ein Freigabeformular; unter **Einstellungen → Speichersicherheit** können Sie Berechtigungsrichtlinien, Anmeldedaten und Speicherstatus einsehen
5. Unterstützte integrierte Slash-Befehle wie `/new`, `/stop`, `/compact`, `/model`, `/undo`, `/redo`, `/btw`, `/help` sowie `@`-Dateireferenzen, `!`-Shell-Kurzbefehle und die `Ctrl/Cmd+K`-Befehlspalette
6. Enthält der Arbeitsbereich `.freestudio/commands` (z. B. nach Spec-Kit-Initialisierung wie oben), zeigt das Slash-Menü Befehle wie `/speckit.*`; mit `/speckit.specify Anforderungsbeschreibung` starten Sie den SDD-Ablauf

### Build und Packaging

```bash
# Frontend + Electron-Desktop bauen
pnpm build

# Linux: eigenständige Python-Runtime vorbereiten, dann deb / rpm packen
./scripts/prepare-linux-runtime.sh
pnpm --filter @freestudio/desktop package:linux

# Windows (PowerShell)
./scripts/prepare-windows-runtime.ps1
pnpm --filter @freestudio/desktop package:win

# macOS
./scripts/prepare-macos-runtime.sh
pnpm --filter @freestudio/desktop package:mac
```

Die Build-Artefakte liegen unter `apps/desktop/release/`; die Desktop-App enthält eine eigenständige Python-Runtime und Electron Chromium und hängt nicht vom System-Python des Benutzers ab. Der gepackte Electron-Browserhost startet über `--freestudio-browser-host` mit dem mitgelieferten Chromium der Anwendung.

### Tests und Code-Prüfung

```bash
# JS/TS
pnpm lint
pnpm typecheck
pnpm lint:e2e
pnpm typecheck:e2e
pnpm test
pnpm build

# Python
cd runtime
uv run --frozen ruff check .
uv run --frozen ruff format --check .
uv run --frozen pytest

# End-to-End (echte Runtime + lokales Fake-Modell + Playwright)
pnpm test:e2e
```

## Klare Grenzen und Nicht-Ziele

- **Keine RAG-/Vektorsuche-/Embedding-/Reranker-/Notizfunktionen**: Für die Codesuche werden bevorzugt `grep`, Regex und Stichwortsuche verwendet; diese sind kostengünstig, schnell und CPU-tauglich und vermeiden die Komplexität von Dokumentparsing, Chunking, Embedding, Reranking und Indexpflege
- **Keine Token-Kostenstatistik oder -Schätzung** (Klausel 56)
- **Keine Echtzeit-Mehrbenutzerzusammenarbeit, kein öffentlicher Plugin-Markt, keine Cloud-Hosting-Dienste**
- **Nicht in der Prototypenphase**: Code Mode (`execute`-JS-Sandbox), Kompatibilität mit dem OpenCode-Plugin-Ökosystem, multimodale Generierung wie `generate_image`/Videogenerierung, Enterprise-Management-Richtlinien/MDM, vollständiges Remote-Pairing/Console
- **Protokollgrenzen**: Zunächst nur OpenAI-compatible; native Anthropic/Gemini-Protokolle werden später bewertet
- **Plattformgrenzen**: Fokus zunächst auf Web und Electron GUI; CLI, responsive Mobile-PWA und VSCode-Plugin folgen in späteren Meilensteinen mit Teilfunktionen
- **Spec-Kit-Erweiterungsgrenzen**: Offizielle Kernbefehle und benutzerdefinierte `.freestudio/commands` sind angepasst; UI-Übergabeschaltflächen von Befehl-`handoffs` und die automatische Ausführung von mandatory hooks in extensions sind noch nicht angebunden, der nächste Befehl muss explizit vom Benutzer gestartet werden
- **Upstream-Abhängigkeitsprinzip**: freegraph / freechain sind unabhängige Upstream-Repositories und werden über feste Versionen eingebunden; Upstream-Quellcode wird nicht im freestudio-Repository geändert, Probleme werden in den jeweiligen Upstreams behoben und die Versionen anschließend aktualisiert

## Roadmap

- **Abgeschlossen**: v0.1 Kern-Coding-Schleife (Web + Electron GUI, Python-Runtime, Standard-`code`-Template); Speichersicherheit/Synchronisierungsbackup/geplante Aufgaben/Agent-Import und -Export; `0.2.2` schloss P1-Fähigkeitsanpassung, Integration der Einstellungsseite, GitHub-Icons und die Reparatur des Chromium-Hosts nach dem Packaging ab; Anpassung der offiziellen Spec-Kit-SDD-Befehle und Aktualisierung der System Prompts aller vier Templates auf `1.3.0`
- **Nächste Meilensteine**: offizieller CLI-Client, responsive mobile PWA mit Hochformat-Priorität, VSCode-WebView-Thin-Client, vollständige README in 16 Sprachen, chinesisch/englische Benutzerdokumentation, Themes und Internationalisierung, Release-Abnahme auf Windows/macOS/Linux
- **Zurückgestellt (P2)**: Code Mode, Plugin-Markt/Plugin-Runtime, Bild-/Videogenerierung, Enterprise-Management-Richtlinien, vollständiges Remote-Pairing/Console

## Verwandte Dokumentation

| Dokument | Inhalt |
|---|---|
| `COMPAT.md` | Detaillierter Funktionsvergleich des freestudio-`code`-Templates mit OpenCode 2.6.7 und Statusmatrix (inkl. Spec-Kit-Anpassungsprotokoll) |
| `AGENTS.md` | Projekt-Constitution und Entwicklungsrichtlinien (vereinfachtes Chinesisch) |
| `harness/reports/spec_kit_integration.md` | Spec-Kit-SDD-Anpassungskonzept, Mechanismus der Befehls-Expansion, System-Prompt-Beschränkungen und Grenzen |
| `harness/reports/` | Recherche- und Abnahmeberichte zu Architektur, Browser, Berechtigungen, Speicher, Packaging, Tests usw. (vereinfachtes Chinesisch) |
| `harness/weekly/` | Wöchentliche Entwicklungs- und Abnahmechronik (vereinfachtes Chinesisch) |
| [`LICENSE`](LICENSE) | MIT-Lizenz |

Verwandte Open-Source-Projekte:

- [freegraph](https://github.com/yangjiacheng1996/freegraph/blob/main/README.en.md) – Graph-Runtime ohne Laufzeitabhängigkeiten von Drittanbietern
- [freechain](https://github.com/yangjiacheng1996/freechain) – leichtgewichtiges Agent-Framework auf Basis von freegraph

## Mitwirken

- Lesen Sie zuerst `AGENTS.md` (Projekt-Constitution und Entwicklungsrichtlinien)
- Befolgen Sie Conventional Commits (`feat/fix/docs/chore`) und den dreistufigen Branch-Workflow (kurze Hilfsbranches → Modulbranches → Release-Integrationsbranch → main)
- Vor dem Commit müssen lint, typecheck, relevante Unit-Tests und E2E bestehen; CI darf nicht durch Überspringen oder Löschen von Tests grün gemacht werden
- Bei Änderungen an Berechtigungen, Tools, Speicher, Protokoll oder plattformübergreifendem Verhalten sind `COMPAT.md`, Tests und `harness/`-Dokumente mitzuaktualisieren
- Keinen Quellcode, Marken oder urheberrechtlich geschützte Materialien von OpenCode / Cherry Studio / LangChain usw. kopieren

## License

[MIT](LICENSE) © 2026 杨家成

[GitHub-Repository](https://github.com/yangjiacheng1996/freestudio)

![freestudio star history](docs/assets/star-history.svg)

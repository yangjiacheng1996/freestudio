# freestudio

![freestudio · 飞球 logo](docs/assets/logo.svg)

> **freestudio · lichtgewicht React-programmeeragent** —— lokale grote modellen, programmeertools, goedkeuring van permissies en een visuele desktopwerkruimte in één lichtgewicht, auditbare applicatie die offline kan draaien.

![freestudio badges](docs/assets/badges.svg)

[简体中文](README.md) · [繁體中文](README.zh-TW.md) · [English](README.en.md) · [日本語](README.ja.md) · [한국어](README.ko.md) · [Deutsch](README.de.md) · [Français](README.fr.md) · [Español](README.es.md) · [Português (Brasil)](README.pt-BR.md) · [Русский](README.ru.md) · [Polski](README.pl.md) · **Nederlands** · [Svenska](README.sv.md) · [Türkçe](README.tr.md) · [العربية](README.ar.md) · [فارسی](README.fa.md)

> **Status**: de huidige previewversie is `0.3.0` (niet v1.0); de web- en Electron-desktopversies hebben de kernprogrammeerlus werkend, zijn afgestemd op de P1-mogelijkheden van het OpenCode 2.6.7 `code`-sjabloon en ondersteunen een SDD-workflow op basis van officiële Spec Kit-opdrachten en `1.3.0` ingebouwde sjabloon-System Prompts.

> **Verklaring van onafhankelijke implementatie**: freestudio is een onafhankelijk open-sourceproject en heeft geen ondergeschiktheids-, licentie- of samenwerkingsrelatie met OpenCode, Cherry Studio, LangChain / LangGraph enz. OpenCode 2.6.7 dient alleen als referentiebasis voor de mogelijkheden van het `code`-sjabloon; Cherry Studio dient alleen als referentie voor UI-interactie en informatiearchitectuur; de code, interface, iconen en documentatie van freestudio zijn eigen implementaties. Capability-verschillen zijn te vinden in `COMPAT.md` in de hoofdmap van de repository.

| Openbare toezegging | Betekenis |
|---|---|
| **Lokaal eerst** | De kernruntime luistert alleen op `127.0.0.1`; sessies, configuratie, inloggegevens en Agent-gegevens worden lokaal opgeslagen in `~/.freestudio/`, zonder externe database, vectordatabase of cloud-controlelaag |
| **Lichtgewicht en gericht** | Alleen een React-programmeeragent; **biedt geen RAG-kennisbank, vectorzoekopdracht, Embedding/Reranker-integratie of notitiefuncties**; draait alleen op CPU |
| **Veilig en beheersbaar** | Tool-aanroepen worden beoordeeld op `action + resource + effect`; standaard fail-closed; onomkeerbare acties moeten door een mens in de hoofdsessie worden goedgekeurd; inloggegevens versleuteld opgeslagen, logs geanonimiseerd |
| **Open source en autonoom** | MIT-licentie; gebouwd op eigen open-source-ecosysteem freegraph / freechain (onafhankelijke implementatie, geen LangChain-product) |

## Waarom freestudio

- **Voert programmeertaken echt lokaal uit**: het standaard `code`-sjabloon dekt bestanden lezen/schrijven/bewerken, zoeken in mappen en met regex/sleutelwoorden, patches over meerdere bestanden, Shell op de voorgrond en achtergrond, Todo-planning, Subagent-delegatie, Skills, Worktree en het laden van `AGENTS.md`-projectinstructies.
- **Native afstemming op Spec Kit SDD**: gebruikt direct de officiële `speckit.*`-opdrachtprompts die door de officiële `specify` CLI worden gegenereerd, initialiseert `.specify/`-scripts, -sjablonen en projectconstitution; ondersteunt de volledige workflow `/speckit.constitution`, `/speckit.specify`, `/speckit.plan`, `/speckit.tasks`, `/speckit.implement` enz., **zonder de officiële opdrachtteksten te herschrijven**.
- **Volledige werkruimte voor individuele ontwikkelaars**: Web en Electron delen dezelfde React-UI, ondersteunen GUI-configuratie van modelproviders, sessiebeheer, toolgoedkeuring, contextcompressie, detailniveaus van de tijdlijn, vijf tijdlijnpresets en ingebouwde Chromium-browser; de System Prompts van alle vier ingebouwde sjablonen zijn bijgewerkt naar `1.3.0`, met duidelijke programmeerworkflow, toolstrategie, goedkeurings-/veiligheidsgrenzen en outputvereisten.
- **Mensen houden altijd controle over hoogrisicoacties**: grensoverschrijding van de werkruimte, gevoelige bestanden, onomkeerbaar verwijderen/verplaatsen, dynamische Shell, externe MCP, schrijf-/evaluatie-acties in de browser enz. gaan standaard naar menselijke goedkeuring; "automatische goedkeuring door grote modellen" wordt niet ondersteund.
- **Vriendelijk voor privémodel**: ondersteunt vanaf de eerste release het OpenAI-compatible-protocol, met endpoints zoals OpenAI, DeepSeek, Qwen, Kimi, vLLM, Ollama en LM Studio; API Key's worden opgeslagen in systeemopslag of lokaal versleuteld; ondersteunt lokaal/remote-markering, bevestiging van remote verzending, `local_only` en fallback-modellenketens.
- **Uitbreidbaar maar niet zwaar**: Agent-eigen Skills, aangepaste Python-tools met `@tool` (sandbox/vertrouwd tweestatus), MCP (stdio / HTTP-SSE), aangepaste Subagent-configuratiebestanden, achtergrondsessies van subagenten en Git Worktree-tools kunnen per Agent afzonderlijk worden geconfigureerd.
- **Transparant en verifieerbaar proces**: het project onderhoudt de projectconstitution `AGENTS.md`, capability-matrix `COMPAT.md`, `harness/` onderzoeks-/acceptatie-/weekrapportages en meerlaagse tests met Python + TypeScript + Playwright.

## Wat kun je ermee doen

| Wat je wilt bouwen… | Wat freestudio biedt |
|---|---|
| Lokale persoonlijke programmeerassistent | Standaard `code` Agent: bestanden/zoeken/patches/Shell/Todo/Subagent/Skills/browser/internettools, werkruimte-isolatie en menselijke goedkeuring |
| Specificatiegedreven ontwikkeling (SDD) | Officiële Spec Kit-integratie: `.freestudio/commands/speckit.*.md`, `.specify/` scripts/sjablonen/constitution, slashmenu en argumentuitbreiding, toolpermissies en menselijke goedkeuring blijven ongewijzigd |
| Privé- of interne grote modellen aansluiten | GUI-configuratie van OpenAI-compatible Provider, verbindingstest, declaratie van modelmogelijkheden, geavanceerde samplingparameters, context- en maximale outputconfiguratie, fallback-keten |
| Automatisering van beveiligingsgevoelige taken | Standaard/strikte permissiepresets, geordende uitzonderingsregels, ingebouwde harde grenzen, smalle "altijd toestaan", eenmalige goedkeuring voor onomkeerbare acties, auditgebeurtenissen |
| Samenwerking bij meerdere taken/sessies | Meerdere sessies per Agent, verschillende sessies parallel, Run binnen een sessie strikt serieel, steer/queue tijdens uitvoering, checkpoint-herstel na annuleren |
| Geplande taken | Vijfdelige cron + tijdzone + hoofd-Agent/hoofdsessie + Prompt; ondersteuning voor herinnering aan gemiste taken, skip/queue bij overlap, beperkte herhaling en pauze bij fouten |
| Desktop-browserautomatisering | Ingebouwde Chromium BrowserHost (gebruikt na packaging de eigen Electron van de app) of Chrome MV3-extensiebrug; tabbladen/snapshots/zoeken/wachten/evalueren/console/netwerk/upload/download/prestatie-trace |
| Live tijdlijn en browser | Toolaanroepen worden tijdens uitvoering live getoond; de compacte modus vouwt opeenvolgende toolaanroepen samen tot één uitklapbare samenvattingsregel; `browser_open()` zonder argumenten opent direct het ingebouwde browservenster en accepteert ook een URL of werkruimtebestand; de desktop-app vernieuwt de actieve browserbridge automatisch zonder poorten of tokens te peilen |
| Kantoor- en onderzoekstaken | Ingebouwde `office`-, `research`-sjablonen en uitbreidbare Skills/aangepaste tools |
| Evolutie naar meerdere clients | Hetzelfde runtime HTTP REST + SSE-contract voor Web, Electron, CLI, mobiele responsieve Web/PWA en VSCode WebView-dunne client |

## Architectuuroverzicht

```mermaid
flowchart TB
    subgraph Client["Client (gedeelde React + TypeScript + Vite UI)"]
        WEB["Webbrowser"]
        DESK["Electron desktop-shell<br/>preload / minimale IPC / sandbox"]
    end
    subgraph Runtime["Lokale Python Runtime (luistert alleen op 127.0.0.1)"]
        API["FastAPI + uvicorn<br/>REST + SSE (protocol v1)"]
        RUNNER["Agent Runner<br/>freechain create_agent + middleware"]
        POL["Toolpermissiebeleid<br/>action + resource + effect"]
        CTX["Contextbeheer<br/>tool-output bijsnijden + rollende samenvattingen"]
        STORE["SQLite (WAL)<br/>sessies / gebeurtenissen / checkpoint / snapshots"]
    end
    subgraph Upstream["Upstream open-sourcepakketten (versies vergrendeld)"]
        FC["freechain==0.1.4"]
        FG["freegraph==0.0.7"]
    end
    subgraph Model["Modellen en externe mogelijkheden"]
        LLM["OpenAI-compatible Provider<br/>cloud- of lokaal endpoint"]
        MCP["MCP Server<br/>stdio / HTTP-SSE"]
        BROWSER["Electron Chromium /<br/>Chrome-extensiebrug"]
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

### Repositorystructuur

```text
apps/
  web/                  React + TypeScript(strict) + Vite frontend (gedeeld door Web en Electron)
  desktop/              Electron hoofdproces, preload, BrowserHost, Chrome-extensiebrug
packages/
  core/                 Runtime API-client en typecontracten frontend/backend
  shared/               protocolversie en gedeelde constanten
  ui/                   gedeelde UI-componenten
runtime/                lokale Python-runtime (FastAPI / Agent Runner / SQLite)
scripts/                platformonafhankelijke voorbereidingsscripts voor zelfstandige Python-runtime
.freestudio/commands/   aangepaste slashopdrachten voor de werkruimte (inclusief officieel door Spec Kit gegenereerde opdrachten)
.specify/               gedeelde Spec Kit-scaffolding (scripts / sjablonen / constitution / workflows)
tests/e2e/              Playwright kernscenario's en P1-capability-acceptatie
harness/                projectconstitution, voorstellen, onderzoeksrapporten, acceptatieverslagen en weekrapporten (Vereenvoudigd Chinees)
```

**Technologiestack**

- Frontend: React 19 + TypeScript strict + Vite + Zustand, native CSS-variabelen ontwerpsysteem
- Desktop: Electron 45 + electron-builder; `contextIsolation` / `sandbox` aan, `nodeIntegration` uit, alleen minimale preload IPC-whitelist blootgesteld
- Runtime: Python ≥ 3.11 + FastAPI + uvicorn + SQLite (standaardbibliotheek `sqlite3`, WAL)
- Agentkern: `freechain==0.1.4` (Agent Loop / middleware) + `freegraph==0.0.7` (graaf-runtime / checkpoint / herstel na onderbreking)
- Protocol: lokaal HTTP REST + SSE, gebeurtenisprotocol met versie; frontend communiceert alleen via het uniforme API-contract
- Tests: pytest, Vitest, Node test, Playwright; CI dekt Windows / macOS / Linux

## Kernmogelijkheden

### Standaard `code`-sjabloon (afgestemd op OpenCode 2.6.7 P1)

| Categorie | Mogelijkheden |
|---|---|
| Bestanden en patches | `ls`, `read_file` (standaard 2000 regels / 50 KiB, leest afbeeldingen/PDF als het model vision ondersteunt), `write_file`, `edit_file`, `delete_file`, `move_file`, `apply_patch` (toevoegen/bijwerken/verwijderen/hernoemen/atomaire commit) |
| Zoeken | `glob_search` (limit/hidden/timeout), `grep_search` (regex/literaal/hoofdlettergevoeligheid/limit/timeout/verborgen bestanden/drie uitvoermodi) |
| Shell | `run_command`, `run_background_command`, `wait_background_command`; `workdir` binnen de werkruimte, time-outs, achtergrondstatus en output naar schijf; onomkeerbare/dynamische opdrachten vereisen goedkeuring |
| Planning en interactie | `write_todos`, `ask_user_question`, `@`-bestandsverwijzing in de invoer (met ondersteuning voor `#L10-L20`-regelbereiken), `!` Shell-snelopdracht, `/btw` zijvraag zonder geschiedenisopslag, `Ctrl/Cmd+K` opdrachtenpalet; afbeeldingsbijlagen (max. 4, elk ≤ 5 MB, vereist vision in het model) |
| Specificatiegedreven (SDD) | Aangepaste slashopdrachten in werkruimte `.freestudio/commands/*.md` (inclusief officiële Spec Kit `speckit.*`); zichtbaar in `/`-menu, `/help` en opdrachtenpalet; leest frontmatter `description`, breidt `$ARGUMENTS` uit naar een gewoon gebruikersbericht en hergebruikt bestaande wachtrij/invoegen en permissiegoedkeuring |
| Instructies en context | `AGENTS.md` globaal/werkruimte/bovenliggende mappenketen, `CLAUDE.md`-fallback, Agent `instructions` bestand/glob/`~/`/URL, geneste ontdekking op aanvraag en hot-reload; contextbudget, oudere tool-output bijsnijden, rollende samenvattingen en `/compact` |
| Skills en toolextensies | Agent-eigen Skills (progressieve onthulling, bijgevoegde bestandsvoorbeelden, `autoinvoke`/`disable-model-invocation`), Agent-eigen `tools/*.py` aangepaste `@tool`, MCP (stdio / HTTP-SSE) |
| Subagenten en worktrees | Ingebouwde `general` / `explore` subagenten en aangepaste Subagent-configuratiebestanden; achtergrond child sessions, rapportage/vervolgchat, concurrency- en dieptelimieten, goedkeuringsroutering naar hoofdsessie; `worktree_create/list/remove` en sessiemigratie |
| Internet en browser | `web_fetch` (direct HTTP + markdown/text/html), `web_search` (DuckDuckGo/Brave/Tavily/SearXNG, API Key versleuteld, rate limiting, uitschakelbaar); 15 browsertools voor meerdere tabbladen, snapshots, zoeken, wachten, evalueren, console, netwerk, upload/download en prestatie-trace |
| Snapshots en herstel | Bestandssnapshot per modelstap, afzonderlijke `/undo` / `/redo` (inclusief interne blob-backend voor niet-Git-werkruimtes), bewerken en opnieuw verzenden/Git-snapshot-rollback, checkpoint-hervatting |

Zie `COMPAT.md` voor de item-voor-item vergelijking; statussen zijn `SAME` / `PARTIAL` / `STRICTER` / `DIFF` / `DEFERRED`.

### Ingebouwde Agent-sjablonen

| Sjabloon | Versie | Positionering en standaard System Prompt |
|---|---|---|
| `code` | `1.3.0` | Standaard programmeeragent: kernprogrammeerlus, bestanden/zoeken/patches/Shell/browser/internet/subagenten/Worktree; Prompt benadrukt eerst controleren dan wijzigen, minimale wijzigingen, toolkeuzestrategie, rapporteren na verificatie, niet-vertrouwde webpagina's/tool-output, niet-omzeilbare goedkeuring en Spec Kit `.specify/`-workflow |
| `general` | `1.3.0` | Algemene taakagent: dagelijkse vragen, tool-aanroepen en taakopsplitsing; Prompt benadrukt ambiguïteit verduidelijken, Todo-planning, feitenverificatie en output samenvatten |
| `office` | `1.3.0` | Kantooragent: taken met documenten, spreadsheets, presentaties en andere kantoorbestanden; Prompt benadrukt formaat/publiek bevestigen, originele bestanden beschermen en na generatie controleren of het bestand opnieuw kan worden geopend |
| `research` | `1.3.0` | Onderzoeksagent: wetenschappelijk, computationeel en publicatiegerelateerd werk; Prompt benadrukt feiten/hypothesen onderscheiden, bronnen vastleggen, berekeningsstappen tonen en geen citaten verzinnen |

Ingebouwde sjablonen zijn alleen-lezen en hebben een versienummer; ze kunnen worden geforkt als aangepast sjabloon of de standaardconfiguratie kan worden hersteld; elke Agent heeft een onafhankelijke modelconfiguratie, systeemprompt, Skills, aangepaste tools, MCP, Subagents en standaardwerkruimte. De System Prompt van een Agent kan worden bekeken, bewerkt en bewaart versiegeschiedenis (ondersteunt variabelen zoals `{{workspace_path}}` en herstellen met één klik); bestaande Agents worden niet automatisch overschreven door een sjabloonupdate — om de `1.3.0`-prompt te gebruiken moet je "Standaardsjabloonconfiguratie herstellen" kiezen of een nieuwe Agent aanmaken.

### Spec Kit (SDD)-integratie

- Gebruikt de officiële `generic`-integratie van GitHub Spec Kit om een project te initialiseren; officiële opdrachtprompts worden ongewijzigd gegenereerd in `.freestudio/commands/` (`speckit.constitution`, `speckit.specify`, `speckit.clarify`, `speckit.plan`, `speckit.tasks`, `speckit.analyze`, `speckit.checklist`, `speckit.implement`, `speckit.converge`, `speckit.taskstoissues`), **zonder de officiële workflow te herschrijven of in te korten**.
- `.specify/` biedt officiële scripts (Python/Bash), sjablonen, workflows en projectconstitution; `.specify/memory/constitution.md` in de freestudio-repository blijft consistent met `AGENTS.md` in de hoofdmap.
- Inschakelen in andere werkruimtes:

```bash
specify init . --force --non-interactive \
  --integration generic \
  --script py \
  --integration-options="--commands-dir .freestudio/commands/"
```

- Na het typen van `/` kun je in het menu opdrachten zoals `/speckit.specify` kiezen en argumenten invoeren; de runtime laadt opdrachten op basis van de werkruimte van de huidige sessie (inclusief externe werkruimte en Git worktree) en breidt `$ARGUMENTS` uit, waarna deze als gewoon gebruikersbericht de bestaande wachtrij/invoegen, remote-modelbevestiging en toolgoedkeuringsflow binnengaan.
- Huidige grenzen: de UI-overdrachtsknoppen voor `handoffs` in de frontmatter van Spec Kit-opdrachten en automatische uitvoering van mandatory hooks van extensions zijn nog niet aangesloten; de gebruiker moet de volgende opdracht expliciet starten, of de hoofdsessie voert deze uit na permissiegoedkeuring.

### Toolpermissies en goedkeuring

- Uniform model: geordende regels `action + resource + effect` (`allow` / `ask` / `deny`), **laatste match wint**; geen match of niet te parseren is standaard `ask` (fail-closed)
- Drie presets: **standaard** (lezen, omkeerbaar schrijven en aantoonbaar alleen-lezen Shell-opdrachten binnen de werkruimte automatisch toegestaan), **strikt** (alles behalve lezen vereist menselijke goedkeuring) en **vrije modus** (standaard uit; vereist risicowaarschuwing en expliciete bevestiging op de toolmachtigingenpagina; schrapt alle goedkeuringsdialogen maar behoudt de bestands-/werkruimtebeperkingen van de tools zelf, en elke aanroep wordt nog steeds geaudit)
- Ingebouwde harde grenzen kunnen alleen worden verscherpt en mogen niet worden overschreven door presets, gebruikersregels of goedkeuringsrecords: gevoelige bestanden, grensoverschrijding van de werkruimte, onomkeerbare acties, dynamische/niet-te-parseren Shell-opdrachten enz. (behalve de expliciete uitzondering van de vrije modus)
- Onomkeerbare acties bieden geen "altijd toestaan" en kunnen niet automatisch door een groot model worden goedgekeurd; goedkeuringsopties zijn eenmalig toestaan / altijd toestaan (alleen smal resource-patroon) / weigeren (behalve de expliciete uitzondering van de vrije modus)
- Sub Agent heeft geen eigen permissiemodus en erft het preset en de regels van de oudersessie; goedkeuringen/vragen worden uniform naar de root-hoofdsessie gerouteerd
- Elke permissiebeslissing wordt vastgelegd in een persistent gebeurtenislog voor auditing, zonder inloggegevens te lekken
- Standaard geen Plan/Build-modusschakelaar; werk en gesprek zijn verenigd in één Agent, en capability-grenzen worden beheerst via het toolpermissiebeleid

### Modellen en privacy

- Protocol vanaf de eerste release: **OpenAI-compatible**; GUI-configuratie van Base URL, API Key, modellenlijst, contextlengte, maximale output, tool calling/streaming/vision/reasoning-mogelijkheden, reasoning-intensiteit en geavanceerde samplingparameters (standaard ingeklapt)
- Ondersteunt globaal standaardmodel, sjabloonaanbevelingen, modeloverschrijving op Agent/subagent/sessieniveau en fallback-modellenketens
- Elke Provider wordt duidelijk gemarkeerd als lokaal/remote; eerste verzending naar een remote Provider vereist bevestiging, keuze kan per Agent/provider worden onthouden; ondersteunt "alleen lokale modellen" op Agent-niveau
- **Biedt geen Token-kostenschatting en -statistieken**: tokenizers van verschillende leveranciers verschillen en de schattingsfout is groot; bekijk het werkelijke verbruik in de Provider-console
- API Key / Header-inloggegevens worden versleuteld opgeslagen en geanonimiseerd; geëxporteerde Agent-pakketten bevatten geen Provider-inloggegevens

### Opslag, herstel en back-up

- Verwijzingsbestand: `~/.freestudio.toml` (rechten `0600`, legt opslagmap, instantie-UUID, auth-token, runtime host/port en aanmaaktijd vast)
- Standaard opslagmap: `~/.freestudio/`
  - `agents/<agent-id>/`: Agent-eigen configuratie, Skills, aangepaste tools, Subagents, `default_workspace/`
  - `data/freestudio.db`: enkele SQLite-hoofddatabase (WAL, logische isolatie per `agent_id`)
  - `data/snapshots/`: snapshot-manifesten van stappen en content-addressed blobs
  - `config/`, `logs/`, `cache/`, `tmp/`
- Alle persistente structuren hebben `schemaVersion`, automatische back-up vóór upgrade; databases van een hogere versie weigeren stille downgrade
- Ondersteunt wijzigen van opslagmap (rechten/ruimtecontrole, blokkering tijdens uitvoering, atomaire verplaatsing op hetzelfde bestandssysteem of kopiëren met verificatie tussen bestandssystemen, automatische herstart van runtime)
- Ondersteunt opschonen en logrotatie, versleuteling van inloggegevens en auditing, ZIP-import/export van Agent-definitie of volledige migratie
- Ondersteunt remote back-up/herstel via S3-compatible opslag en WebDAV (inloggegevens versleuteld, `logs/`, `cache/`, `tmp/` uitgesloten)
- Uniform beheer op de instellingenpagina: modelbeheer, internet en instructies, opslagbeveiliging (opslagmap wijzigen, opschonen en logbeveiliging, inloggegevensbeveiliging, synchronisatie en remote back-up)

### Geplande taken

- Strikt vijfdelig Linux crontab-formaat `minuut uur dag maand weekdag`, ondersteunt lokale tijdzone of expliciete tijdzone
- Drietal-semantiek: `cron - hoofd-Agent-ID (hoofdsessie) + prompt`
- Ingebouwde scheduler van de runtime blijft actief; gemiste taken worden gemarkeerd als `missed` en bij de volgende start gemeld; ondersteunt skip/queue-overlapbeleid, beperkte herhaling, pauze bij opeenvolgende fouten en systeemmeldingen
- Sub Agent mag geen geplande taken aanmaken of koppelen (beperkt op zowel API- als databaseniveau)

## Snel starten

### Omgevingsvereisten

- Node.js ≥ 24, pnpm 12.30.1 (`corepack enable`)
- Python ≥ 3.11, uv
- Windows 10+ / macOS 12+ / gangbare Linux-distributies, of een moderne browser
- Voor het bouwen van de Electron-desktopapp moeten de Electron-afhankelijkheden voor het platform zijn geïnstalleerd

### Lokaal ontwikkelen

```bash
# 1. Frontend-afhankelijkheden installeren
pnpm install

# 2. Python runtime-afhankelijkheden installeren
cd runtime && uv sync

# 3. Lokale runtime starten (luistert standaard op 127.0.0.1:20001, bij bezette poort automatisch +1)
uv run python -m freestudio_runtime serve --host 127.0.0.1 --port 20001

# 4. Start in een andere terminal de Web-frontend (Vite)
pnpm --filter @freestudio/web dev
```

Open het lokale adres dat in de terminal wordt getoond (standaard `http://127.0.0.1:5173/`). De Web-ontwikkelmodus leest runtime-verbindingsgegevens uit `~/.freestudio.toml`.

Electron-desktopontwikkeling:

```bash
pnpm --filter @freestudio/web build
pnpm --filter @freestudio/desktop dev
```

### Eerste gebruik

1. Open **Instellingen → Modelbeheer**, kies een preset of vul een aangepaste OpenAI-compatible Base URL, API Key en modelinformatie in en klik op "Verbinding testen"
2. Maak in **Agenten** een Agent aan en kies sjabloon, model en werkruimte (standaardwerkruimte of externe werkruimte)
3. Maak een nieuwe sessie aan en voer een taak in; de Agent leest `AGENTS.md` in de werkruimte en roept indien nodig tools aan
4. Hoogrisicoacties tonen een goedkeuringsformulier in de sessie; in **Instellingen → Opslagbeveiliging** kun je permissiebeleid, inloggegevens en opslagstatus bekijken
5. Ondersteunt ingebouwde slashopdrachten zoals `/new`, `/stop`, `/compact`, `/model`, `/undo`, `/redo`, `/btw`, `/help`, evenals `@`-bestandsverwijzingen, `!` Shell-snelopdracht en het `Ctrl/Cmd+K`-opdrachtenpalet
6. Als de werkruimte `.freestudio/commands` bevat (bijvoorbeeld Spec Kit is geïnitialiseerd volgens bovenstaande instructies), toont het slashmenu opdrachten zoals `/speckit.*`; typ `/speckit.specify vereistenbeschrijving` om de SDD-workflow te starten

### Bouwen en verpakken

```bash
# Frontend + Electron desktopapp bouwen
pnpm build

# Linux: zelfstandige Python runtime voorbereiden en vervolgens deb / rpm verpakken
./scripts/prepare-linux-runtime.sh
pnpm --filter @freestudio/desktop package:linux

# Windows (PowerShell)
./scripts/prepare-windows-runtime.ps1
pnpm --filter @freestudio/desktop package:win

# macOS
./scripts/prepare-macos-runtime.sh
pnpm --filter @freestudio/desktop package:mac
```

De build-artefacten staan in `apps/desktop/release/`; de desktopapp bevat een zelfstandige Python runtime en Electron Chromium en is niet afhankelijk van de systeem-Python van de gebruiker. De verpakte Electron-browserhost start via `--freestudio-browser-host` en hergebruikt de eigen Chromium van de applicatie.

### Testen en codecontrole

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

# End-to-end (echte runtime + lokaal namaakmodel + Playwright)
pnpm test:e2e
```

## Duidelijke grenzen en niet-doen-lijst

- **Geen RAG / vectorzoekopdracht / Embedding / Reranker / notitiefuncties**: programmeren zoeken we bij voorkeur met `grep`, regex en trefwoordzoekopdracht; deze methoden zijn goedkoop, snel en draaien op CPU, zonder complexiteit van documentparsing, chunking, embeddings, reranking en indexbeheer
- **Geen Token-kostenstatistieken en -schatting** (clausule 56)
- **Geen real-time samenwerking met meerdere personen, publieke plug-inmarkt of cloud-hostingservice**
- **Niet in de prototypefase**: Code Mode (`execute` JS-sandbox), compatibiliteit met het OpenCode plug-in-ecosysteem, multimodale generatie zoals `generate_image`/videogeneratie, enterprise beheerbeleid/MDM, volledige remote pairing/Console
- **Protocolgrenzen**: eerste release alleen OpenAI-compatible; native Anthropic/Gemini-protocollen worden later beoordeeld
- **Platformgrenzen**: eerste release richt zich op Web en Electron GUI; CLI, mobiele responsieve PWA en VSCode-plug-in worden in latere mijlpalen met een subset van mogelijkheden ontwikkeld
- **Spec Kit-extensiegrenzen**: officiële kernopdrachten en `.freestudio/commands`-aangepaste opdrachten zijn geïntegreerd; de UI-overdrachtsknoppen voor `handoffs` van opdrachten en de automatische uitvoering van mandatory hooks van extensions zijn nog niet aangesloten; de volgende opdracht moet expliciet door de gebruiker worden gestart
- **Upstream-afhankelijkheidsprincipe**: freegraph / freechain zijn onafhankelijke upstream-repositories en worden via vergrendelde versies als afhankelijkheid toegevoegd; wij passen upstream-broncode niet aan in de freestudio-repository; gevonden problemen worden in de eigen upstream-repositories opgelost en de versies worden bijgewerkt

## Roadmap

- **Voltooid**: v0.1 kernlus (Web + Electron GUI, Python runtime, standaard `code`-sjabloon); opslagbeveiliging/synchronisatieback-up/geplande taken/Agent-import en -export; `0.3.0` voltooide P1-capability-afstemming, integratie van de instellingenpagina, GitHub-icoon en reparatie van de Chromium-host na verpakking; integratie van officiële Spec Kit SDD-opdrachten en update van de System Prompts van vier sjablonen naar `1.3.0`
- **Volgende mijlpalen**: officiële CLI-client, mobiele responsieve PWA met portretprioriteit, VSCode WebView-dunne client, volledige 16-talige README, Chinese en Engelse gebruikersdocumentatie, verbetering van thema's en internationalisatie, release-acceptatie op Windows/macOS/Linux
- **Nog niet doen (P2)**: Code Mode, plug-inmarkt/plug-inruntime, afbeeldings-/videogeneratie, enterprise beheerbeleid, volledige remote pairing/Console

## Gerelateerde documentatie

| Document | Inhoud |
|---|---|
| `COMPAT.md` | Item-voor-item vergelijking van freestudio `code`-sjabloon met OpenCode 2.6.7 en statusmatrix (inclusief Spec Kit-integratieverslag) |
| `AGENTS.md` | Projectconstitution en ontwikkelrichtlijnen (Vereenvoudigd Chinees) |
| `harness/reports/spec_kit_integration.md` | Spec Kit SDD-integratieplan, mechanisme voor opdrachtuitbreiding, System Prompt-beperkingen en grensbeschrijving |
| `harness/reports/` | Onderzoeks- en acceptatierapporten over architectuur, browser, permissies, opslag, verpakking, tests enz. (Vereenvoudigd Chinees) |
| `harness/weekly/` | Wekelijks ontwikkel- en acceptatiejournaal (Vereenvoudigd Chinees) |
| [`LICENSE`](LICENSE) | MIT-licentie |

Gerelateerde open-sourceprojecten:

- [freegraph](https://github.com/yangjiacheng1996/freegraph/blob/main/README.en.md) — graaf-runtime zonder externe runtime-afhankelijkheden (Graph Runtime)
- [freechain](https://github.com/yangjiacheng1996/freechain) — lichtgewicht Agent-framework gebouwd op freegraph

## Bijdragen

- Lees eerst de projectconstitution en ontwikkelrichtlijnen `AGENTS.md`
- Volg `feat/fix/docs/chore` conventionele commits en de drielagige branch-workflow (korte hulpbranch → modulebranch → release-integratiebranch → main)
- Voor commit: sla lint, typecheck, relevante unit-tests en E2E; maak CI niet groen door tests over te slaan of te verwijderen
- Bij wijzigingen aan permissies, tools, opslag, protocol of platformoverschrijdend gedrag: werk tegelijk `COMPAT.md`, tests en `harness/`-documentatie bij
- Kopieer geen broncode, handelsmerken of auteursrechtelijk beschermd materiaal van projecten zoals OpenCode / Cherry Studio / LangChain

## License

[MIT](LICENSE) © 2026 杨家成

[GitHub-repository](https://github.com/yangjiacheng1996/freestudio)

![freestudio star history](docs/assets/star-history.svg)

# freestudio

![freestudio · 飞球 logo](docs/assets/logo.svg)

> **freestudio · lättviktig React-programmeringsagent** —— lokala stora modeller, programmeringsverktyg, behörighetsgodkännande och en visuell skrivbordsarbetsyta i en lättviktig, granskningsbar app som kan köras offline.

![freestudio badges](docs/assets/badges.svg)

[简体中文](README.md) · [繁體中文](README.zh-TW.md) · [English](README.en.md) · [日本語](README.ja.md) · [한국어](README.ko.md) · [Deutsch](README.de.md) · [Français](README.fr.md) · [Español](README.es.md) · [Português (Brasil)](README.pt-BR.md) · [Русский](README.ru.md) · [Polski](README.pl.md) · [Nederlands](README.nl.md) · **Svenska** · [Türkçe](README.tr.md) · [العربية](README.ar.md) · [فارسی](README.fa.md)

> **Status**: aktuell förhandsversion är `0.3.0` (inte v1.0); webb- och Electron-skrivbordsversionerna har en fungerande kärnprogrammeringsloop, har uppnått anpassning till P1-funktionerna i OpenCode 2.6.7 `code`-mallen och stöder ett SDD-arbetsflöde baserat på officiella Spec Kit-kommandon och `1.3.0` inbyggda mall-System Prompts.

> **Deklaration om oberoende implementering**: freestudio är ett oberoende öppen källkodsprojekt och har inget underordnings-, licens- eller samarbetsförhållande med OpenCode, Cherry Studio, LangChain / LangGraph m.fl. OpenCode 2.6.7 används endast som referensbas för `code`-mallens funktioner; Cherry Studio används endast som referens för UI-interaktion och informationsarkitektur; freestudios kod, gränssnitt, ikoner och dokumentation är egna implementeringar. Funktionsskillnader finns i `COMPAT.md` i förrådets rotkatalog.

| Offentligt åtagande | Betydelse |
|---|---|
| **Lokalt först** | Kärnruntime lyssnar endast på `127.0.0.1`; sessioner, konfiguration, autentiseringsuppgifter och Agent-data sparas lokalt i `~/.freestudio/`, utan beroende av externa databaser, vektordatabaser eller molnkontrollplan |
| **Lättviktigt och fokuserat** | Endast React-programmeringsagent; **tillhandahåller inte RAG-kunskapsbas, vektorsökning, Embedding/Reranker-integration eller anteckningsfunktioner**; kräver endast CPU |
| **Säkert och kontrollerbart** | Verktygsanrop bedöms enligt `action + resource + effect`; standard fail-closed; oåterkalleliga åtgärder måste godkännas av en människa i huvudsessionen; autentiseringsuppgifter lagras krypterat, loggar maskas |
| **Öppen källkod och självständighet** | MIT-licens; byggd på eget öppen källkods-ekosystem freegraph / freechain (oberoende implementering, inte en LangChain-produkt) |

## Varför freestudio

- **Utför programmeringsuppgifter verkligen lokalt**: standardmallen `code` täcker fil-läsning/skrivning/redigering, katalog- samt regex-/nyckelordssökning, flerfilspatchar, Shell i förgrund och bakgrund, Todo-planering, Subagent-delegering, Skills, Worktree och inläsning av `AGENTS.md`-projektinstruktioner.
- **Inbyggd anpassning till Spec Kit SDD**: använder direkt officiella `speckit.*`-kommandoprompts som genereras av den officiella `specify` CLI:n, initierar `.specify/`-skript, mallar och projektkonstitution; stöder hela flödet `/speckit.constitution`, `/speckit.specify`, `/speckit.plan`, `/speckit.tasks`, `/speckit.implement` m.fl., **utan att skriva om de officiella kommandotexterna**.
- **Komplett arbetsyta för individuella utvecklare**: Web och Electron delar samma React-UI, stöder GUI-konfiguration av modellleverantörer, sessionshantering, verktygsgodkännande, kontextkomprimering, tidslinjens detaljnivåer, fem tidslinjeförval och inbyggd Chromium-webbläsare; alla fyra inbyggda mallarnas System Prompts har uppdaterats till `1.3.0`, med tydligt programmeringsflöde, verktygsstrategi, godkännande-/säkerhetsgränser och utdatakrav.
- **Människan har alltid kontroll över högriskooperationer**: överskridande av arbetsyta, känsliga filer, oåterkallelig radering/flytt, dynamisk Shell, extern MCP, skriv-/utvärderingsåtgärder i webbläsaren m.m. går som standard till mänskligt godkännande; "automatiskt godkännande av stora modeller" stöds inte.
- **Vänlig mot privata modeller**: stöder från första utgåvan OpenAI-compatible-protokollet och kan ansluta till OpenAI, DeepSeek, Qwen, Kimi, vLLM, Ollama, LM Studio och andra ändpunkter; API-nycklar sparas i systemets säkra lagring eller lokalt krypterade; stöder lokal/fjärrmarkering, bekräftelse för fjärrsändning, `local_only` och fallback-modellkedjor.
- **Utbyggbart men inte tungt**: Agent-privata Skills, anpassade Python-verktyg med `@tool` (sandlåda/betrodd tvåstatus), MCP (stdio / HTTP-SSE), anpassade Subagent-konfigurationsfiler, bakgrundssessioner för underagenter och Git Worktree-verktyg kan konfigureras oberoende per Agent.
- **Transparent och verifierbar process**: projektet underhåller projektkonstitutionen `AGENTS.md`, funktionsmatrisen `COMPAT.md`, forsknings-/godkännande-/veckorapporter i `harness/` samt flerlagers tester med Python + TypeScript + Playwright.

## Vad du kan göra med det

| Vad du vill bygga… | Vad freestudio erbjuder |
|---|---|
| Lokal personlig programmeringsassistent | Standard-Agent `code`: fil-/sök-/patch-/Shell-/Todo-/Subagent-/Skills-/webbläsar-/internetverktyg, arbetsyteisolering och mänskligt godkännande |
| Specifikationsdriven utveckling (SDD) | Officiell Spec Kit-integration: `.freestudio/commands/speckit.*.md`, `.specify/` skript/mallar/konstitution, snedstrecksmeny och argumentexpansion, verktygsbehörigheter och mänskligt godkännande förblir oförändrade |
| Anslut privata eller interna stora modeller | GUI-konfiguration av OpenAI-compatible Provider, anslutningstest, deklaration av modellfunktioner, avancerade samplingsparametrar, kontext- och maxutdatakonfiguration, fallback-kedja |
| Automatisering av säkerhetskänsliga uppgifter | Standard/strikta behörighetsförval, ordnade undantagsregler, inbyggda hårda gränser, smalt "tillåt alltid", engångsgodkännande för oåterkalleliga åtgärder, granskningshändelser |
| Samarbete med flera uppgifter/sessioner | Flera sessioner per Agent, olika sessioner parallellt, Run inom en session strikt seriellt, steer/queue under körning, checkpoint-återställning efter avbrytande |
| Schemalagda uppgifter | Femdelad cron + tidszon + huvud-Agent/huvudsession + Prompt; stöder påminnelse om missade uppgifter, skip/queue vid överlappning, begränsade återförsök och paus vid fel |
| Webbläsarautomatisering på skrivbordet | Inbyggd Chromium BrowserHost (använder appens egen Electron efter paketering) eller Chrome MV3-tilläggsbrygga; flikar/snapshots/sökning/väntan/utvärdering/konsol/nätverk/uppladdning-nedladdning/prestandatrace |
| Live-tidslinje och webbläsare | Verktygsanrop visas live under körning; kompaktläget fäller ihop efterföljande anrop till en expanderbar sammanfattningsrad; `browser_open()` utan argument öppnar det inbyggda webbläsarfönstret direkt och accepterar även URL eller arbetsytefil; skrivbordsappen uppdaterar den aktiva browser-bryggan automatiskt utan att sondera portar eller token |
| Kontors- och forskningsuppgifter | Inbyggda `office`-, `research`-mallar och utbyggbara Skills/anpassade verktyg |
| Utveckling mot flera klienter | Samma runtime HTTP REST + SSE-kontrakt för Web, Electron, CLI, mobil responsiv Web/PWA och VSCode WebView-tunn klient |

## Arkitekturöversikt

```mermaid
flowchart TB
    subgraph Client["Klient (delat React + TypeScript + Vite UI)"]
        WEB["Webbläsare"]
        DESK["Electron-skrivbordsskal<br/>preload / minimal IPC / sandbox"]
    end
    subgraph Runtime["Lokal Python Runtime (lyssnar endast på 127.0.0.1)"]
        API["FastAPI + uvicorn<br/>REST + SSE (protocol v1)"]
        RUNNER["Agent Runner<br/>freechain create_agent + mellanprogramvara"]
        POL["Verktygsbehörighetspolicy<br/>action + resource + effect"]
        CTX["Kontexthantering<br/>Beskär verktygsutdata + rullande sammanfattningar"]
        STORE["SQLite (WAL)<br/>sessioner / händelser / checkpoint / snapshots"]
    end
    subgraph Upstream["Öppen källkods-paket upstream (versioner låsta)"]
        FC["freechain==0.1.4"]
        FG["freegraph==0.0.7"]
    end
    subgraph Model["Modeller och externa funktioner"]
        LLM["OpenAI-compatible Provider<br/>moln- eller lokal ändpunkt"]
        MCP["MCP Server<br/>stdio / HTTP-SSE"]
        BROWSER["Electron Chromium /<br/>Chrome-tilläggsbrygga"]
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

### Förrådsstruktur

```text
apps/
  web/                  React + TypeScript(strict) + Vite frontend (delas av Web och Electron)
  desktop/              Electron-huvudprocess, preload, BrowserHost, Chrome-tilläggsbrygga
packages/
  core/                 Runtime API-klient och typkontrakt frontend/backend
  shared/               protokollversion och delade konstanter
  ui/                   delade UI-komponenter
runtime/                lokal Python-runtime (FastAPI / Agent Runner / SQLite)
scripts/                plattformsoberoende förberedelseskript för fristående Python-runtime
.freestudio/commands/   anpassade snedstreckskommandon för arbetsytan (inklusive officiella kommandon genererade av Spec Kit)
.specify/               delad Spec Kit-ställning (skript / mallar / konstitution / arbetsflöden)
tests/e2e/              Playwright-kärnscenarier och P1-funktionsacceptans
harness/                projektkonstitution, förslag, forskningsrapporter, acceptansregister och veckorapporter (förenklad kinesiska)
```

**Teknikstack**

- Frontend: React 19 + TypeScript strict + Vite + Zustand, inbyggt CSS-variabler designsystem
- Skrivbord: Electron 45 + electron-builder; `contextIsolation` / `sandbox` på, `nodeIntegration` av, endast minimal preload IPC-vitlista exponerad
- Runtime: Python ≥ 3.11 + FastAPI + uvicorn + SQLite (standardbibliotek `sqlite3`, WAL)
- Agentkärna: `freechain==0.1.4` (Agent Loop / mellanprogramvara) + `freegraph==0.0.7` (grafruntime / checkpoint / återupptagning efter avbrott)
- Protokoll: lokal HTTP REST + SSE, händelseprotokoll med version; frontend kommunicerar endast via det enhetliga API-kontraktet
- Tester: pytest, Vitest, Node test, Playwright; CI täcker Windows / macOS / Linux

## Kärnfunktioner

### Standardmallen `code` (anpassad till OpenCode 2.6.7 P1)

| Kategori | Funktioner |
|---|---|
| Filer och patchar | `ls`, `read_file` (standard 2000 rader / 50 KiB, läser bilder/PDF när modellen stöder vision), `write_file`, `edit_file`, `delete_file`, `move_file`, `apply_patch` (lägg till/uppdatera/radera/byt namn/atomisk commit) |
| Sökning | `glob_search` (limit/hidden/timeout), `grep_search` (regex/literal/skiftlägeskänslighet/limit/timeout/dolda filer/tre utdatalägen) |
| Shell | `run_command`, `run_background_command`, `wait_background_command`; `workdir` inom arbetsytan, tidsgränser, bakgrundsstatus och utdata till disk; oåterkalleliga/dynamiska kommandon kräver godkännande |
| Planering och interaktion | `write_todos`, `ask_user_question`, `@`-filreferens i inmatningen (stöd för radintervall `#L10-L20`), `!` Shell-snabbkommando, `/btw` sidofråga utan historiklagring, `Ctrl/Cmd+K` kommandopalett; bildbilagor (max 4, var och en ≤ 5 MB, kräver vision i modellen) |
| Specifikationsdriven (SDD) | Anpassade snedstreckskommandon i arbetsytan `.freestudio/commands/*.md` (inklusive officiella Spec Kit `speckit.*`); synliga i `/`-menyn, `/help` och kommandopaletten; läser frontmatter `description`, expanderar `$ARGUMENTS` till ett vanligt användarmeddelande och återanvänder befintlig kö/insättning och behörighetsgodkännande |
| Instruktioner och kontext | `AGENTS.md` globalt/arbetsyta/överordnad katalogkedja, `CLAUDE.md`-fallback, Agent `instructions` fil/glob/`~/`/URL, nästlade upptäckt vid behov och hot reload; kontextbudget, beskärning av äldre verktygsutdata, rullande sammanfattningar och `/compact` |
| Skills och verktygsutbyggnad | Agent-privata Skills (progressiv avslöjande, medföljande filexempel, `autoinvoke`/`disable-model-invocation`), Agent-privata `tools/*.py` anpassade `@tool`, MCP (stdio / HTTP-SSE) |
| Underagenter och worktrees | Inbyggda `general` / `explore` underagenter och anpassade Subagent-konfigurationsfiler; bakgrund child sessions, rapportering/fortsatt chatt, samtidighets- och djupgränser, godkännanderouting till huvudsessionen; `worktree_create/list/remove` och sessionsmigrering |
| Internet och webbläsare | `web_fetch` (direkt HTTP + markdown/text/html), `web_search` (DuckDuckGo/Brave/Tavily/SearXNG, API Key krypterad, hastighetsbegränsning, kan inaktiveras); 15 webbläsarverktyg för flera flikar, snapshots, sökning, väntan, utvärdering, konsol, nätverk, uppladdning/nedladdning och prestandatrace |
| Snapshots och återställning | Filsnapshot per modellsteg, separata `/undo` / `/redo` (inklusive intern blob-backend för arbetsytor som inte är Git), redigera-och-skicka-igen/Git-snapshot-rollback, checkpoint-återupptagning |

Se `COMPAT.md` för post-för-post-jämförelse; statusar är `SAME` / `PARTIAL` / `STRICTER` / `DIFF` / `DEFERRED`.

### Inbyggda Agent-mallar

| Mall | Version | Positionering och standard System Prompt |
|---|---|---|
| `code` | `1.3.0` | Standardprogrammeringsagent: kärnprogrammeringsloop, filer/sökning/patchar/Shell/webbläsare/internet/underagenter/Worktree; Prompt betonar kontrollera först sedan ändra, minimala ändringar, verktygsvalsstrategi, rapportera efter verifiering, ej betrodda webbsidor/verktygsutdata, ej kringgåeligt godkännande och Spec Kit `.specify/`-arbetsflöde |
| `general` | `1.3.0` | Allmän uppgiftsagent: vardagliga frågor, verktygsanrop och uppgiftsnedbrytning; Prompt betonar förtydliga oklarheter, Todo-planering, faktakontroll och sammanfatta utdata |
| `office` | `1.3.0` | Kontorsagent: dokument-, kalkylblad-, presentations- och andra kontorsfiluppgifter; Prompt betonar bekräfta format/målgrupp, skydda originalfiler och verifiera efter generering att filen kan öppnas igen |
| `research` | `1.3.0` | Forskningsagent: vetenskapliga, beräknings- och publikationsrelaterade uppgifter; Prompt betonar skilja fakta/hypoteser, registrera källor, visa beräkningssteg och hitta inte på citat |

Inbyggda mallar är skrivskyddade och versionsnumrerade; de kan forkas till anpassade mallar eller standardkonfigurationen kan återställas; varje Agent har oberoende modellkonfiguration, systemprompt, Skills, anpassade verktyg, MCP, Subagents och standardarbetsyta. En Agents System Prompt kan visas, redigeras och behåller versionshistorik (stöder variabler som `{{workspace_path}}` och återställning med ett klick); befintliga Agents skrivs inte över automatiskt av malluppdateringar — för att använda `1.3.0`-prompten behöver du välja "Återställ mallens standardkonfiguration" eller skapa en ny Agent.

### Spec Kit (SDD)-anpassning

- Använder officiella `generic`-integrationen i GitHub Spec Kit för att initiera projekt; officiella kommandoprompts genereras oförändrade till `.freestudio/commands/` (`speckit.constitution`, `speckit.specify`, `speckit.clarify`, `speckit.plan`, `speckit.tasks`, `speckit.analyze`, `speckit.checklist`, `speckit.implement`, `speckit.converge`, `speckit.taskstoissues`), **utan att skriva om eller beskära det officiella flödet**.
- `.specify/` tillhandahåller officiella skript (Python/Bash), mallar, arbetsflöden och projektkonstitution; `.specify/memory/constitution.md` i freestudio-förrådet är konsistent med `AGENTS.md` i rotkatalogen.
- Aktivera i andra arbetsytor:

```bash
specify init . --force --non-interactive \
  --integration generic \
  --script py \
  --integration-options="--commands-dir .freestudio/commands/"
```

- Efter att ha skrivit `/` kan du i menyn välja kommandon som `/speckit.specify` och ange argument; runtime laddar kommandon baserat på aktuell sessions arbetsyta (inklusive extern arbetsyta och Git worktree) och expanderar `$ARGUMENTS`, varefter de som vanligt användarmeddelande går in i befintlig kö/insättning, fjärrmodellbekräftelse och verktygsgodkännandeflöde.
- Nuvarande gränser: UI-överlämningsknapparna för `handoffs` i Spec Kit-kommandons frontmatter och automatisk körning av mandatory hooks i extensions är ännu inte anslutna; användaren måste uttryckligen starta nästa kommando, eller så kör huvudsessionshanteringen det efter behörighetsgodkännande.

### Verktygsbehörigheter och godkännande

- Enhetlig modell: ordnade regler `action + resource + effect` (`allow` / `ask` / `deny`), **sista matchningen vinner**; ingen matchning eller ej tolkningsbart ger standard `ask` (fail-closed)
- Tre förval: **standard** (läsning inom arbetsytan, reversibel skrivning och bevisligen skrivskyddade Shell-kommandon tillåts automatiskt), **strikt** (allt utom läsning kräver mänskligt godkännande) och **fritt läge** (avstängt som standard; kräver riskvarning och uttrycklig bekräftelse på sidan för verktygsbehörigheter; tar bort alla godkännandedialoger men behåller verktygens egna fil-/arbetsytegränser, och varje anrop loggas fortfarande för granskning)
- Inbyggda hårda gränser kan endast skärpas och får inte åsidosättas av förval, användarregler eller godkännanderegister: känsliga filer, överskridande av arbetsytan, oåterkalleliga åtgärder, dynamiska/ej tolkningsbara Shell-kommandon m.m. (utom det uttryckliga undantaget för fritt läge)
- Oåterkalleliga åtgärder erbjuder inte "tillåt alltid" och kan inte godkännas automatiskt av en stor modell; godkännandealternativ är tillåt en gång / tillåt alltid (endast smalt resource-mönster) / neka (utom det uttryckliga undantaget för fritt läge)
- Sub Agent har inget eget behörighetsläge, ärver föräldrasessionens förval och regler; godkännanden/frågor dirigeras enhetligt till rot-huvudsessionen
- Varje behörighetsbeslut skrivs till en beständig händelselogg för granskning, utan att läcka autentiseringsuppgifter
- Som standard finns ingen Plan/Build-lägesbrytare; arbete och samtal är förenade i en Agent, och funktionsgränser styrs via verktygsbehörighetspolicyn

### Modeller och integritet

- Protokoll från första utgåvan: **OpenAI-compatible**; GUI-konfiguration av Base URL, API Key, modelllista, kontextlängd, maximal utdata, tool calling/streaming/vision/reasoning-funktioner, reasoning-intensitet och avancerade samplingsparametrar (standard ihopfällda)
- Stöder global standardmodell, mallrekommendationer, modellöverskrivning på Agent/underagent/sessionsnivå samt fallback-modellkedjor
- Varje Provider märks tydligt som lokal/fjärr; första sändning till fjärr-Provider kräver bekräftelse, valet kan sparas per Agent/leverantör; stöder "endast lokala modeller" på Agent-nivå
- **Tillhandahåller inte Token-kostnadsuppskattning och statistik**: tokenizers skiljer sig mellan leverantörer och uppskattningsfelet är stort; se faktisk användning i Provider-konsolen
- API Key / Header-autentiseringsuppgifter lagras krypterat och maskas; exporterade Agent-paket innehåller inte Provider-autentiseringsuppgifter

### Lagring, återställning och säkerhetskopiering

- Pekarfil: `~/.freestudio.toml` (rättigheter `0600`, registrerar lagringskatalog, instans-UUID, auth-token, runtime host/port och skapandetid)
- Standardlagringskatalog: `~/.freestudio/`
  - `agents/<agent-id>/`: Agent-privat konfiguration, Skills, anpassade verktyg, Subagents, `default_workspace/`
  - `data/freestudio.db`: en enda SQLite-huvuddatabas (WAL, logisk isolering per `agent_id`)
  - `data/snapshots/`: snapshot-manifest för steg och innehållsadresserade blobs
  - `config/`, `logs/`, `cache/`, `tmp/`
- Alla beständiga strukturer har `schemaVersion`, automatisk säkerhetskopia före uppgradering; databaser från högre version vägrar tyst nedgradering
- Stöder byte av lagringskatalog (rättighets-/utrymmeskontroll, blockering under körning, atomisk flytt på samma filsystem eller kopiering med verifiering mellan filsystem, automatisk omstart av runtime)
- Stöder rensning och loggrotation, kryptering av autentiseringsuppgifter och granskning, ZIP-import/export av Agent-definition eller fullständig migrering
- Stöder fjärrsäkerhetskopiering/återställning via S3-kompatibel lagring och WebDAV (autentiseringsuppgifter krypterade, `logs/`, `cache/`, `tmp/` undantagna)
- Enhetlig hantering på inställningssidan: modellhantering, internet och instruktioner, lagringssäkerhet (byte av lagringskatalog, rensning och loggsäkerhet, säkerhet för autentiseringsuppgifter, synkronisering och fjärrsäkerhetskopiering)

### Schemalagda uppgifter

- Strikt femdelat Linux crontab-format `minut timme dag månad veckodag`, stöder lokal tidszon eller explicit tidszon
- Trippel-semantik: `cron - huvud-Agent-ID (huvudsession) + prompt`
- Runtimes inbyggda scheduler är ständigt aktiv; missade uppgifter markeras `missed` och meddelas vid nästa start; stöder skip/queue-överlappningspolicy, begränsade återförsök, paus vid upprepade fel och systemaviseringar
- Sub Agent får inte skapa eller binda schemalagda uppgifter (begränsas både på API- och databasnivå)

## Snabbstart

### Miljökrav

- Node.js ≥ 24, pnpm 12.30.1 (`corepack enable`)
- Python ≥ 3.11, uv
- Windows 10+ / macOS 12+ / vanliga Linux-distributioner, eller modern webbläsare
- För att bygga Electron-skrivbordsappen krävs Electron-beroenden för respektive plattform

### Lokal utveckling

```bash
# 1. Installera frontend-beroenden
pnpm install

# 2. Installera Python runtime-beroenden
cd runtime && uv sync

# 3. Starta lokal runtime (lyssnar som standard på 127.0.0.1:20001, automatiskt +1 vid upptagen port)
uv run python -m freestudio_runtime serve --host 127.0.0.1 --port 20001

# 4. Starta i en annan terminal Web-frontend (Vite)
pnpm --filter @freestudio/web dev
```

Öppna den lokala adressen som visas i terminalen (standard `http://127.0.0.1:5173/`). Web-utvecklingsläget läser runtime-anslutningsinformation från `~/.freestudio.toml`.

Electron-skrivbordsutveckling:

```bash
pnpm --filter @freestudio/web build
pnpm --filter @freestudio/desktop dev
```

### Första användning

1. Öppna **Inställningar → Modellhantering**, välj ett förval eller fyll i anpassad OpenAI-compatible Base URL, API Key och modellinformation och klicka på "Testa anslutning"
2. Skapa en Agent under **Agenter**, välj mall, modell och arbetsyta (standardarbetsyta eller extern arbetsyta)
3. Skapa en ny session och ange en uppgift; Agenten läser `AGENTS.md` i arbetsytan och anropar verktyg vid behov
4. Högriskooperationer visar ett formulär för godkännande i sessionen; under **Inställningar → Lagringssäkerhet** kan du se behörighetspolicy, autentiseringsuppgifter och lagringsstatus
5. Stöder inbyggda snedstreckskommandon som `/new`, `/stop`, `/compact`, `/model`, `/undo`, `/redo`, `/btw`, `/help` m.fl., samt `@`-filreferenser, `!` Shell-snabbkommando och `Ctrl/Cmd+K` kommandopalett
6. Om arbetsytan innehåller `.freestudio/commands` (t.ex. om Spec Kit har initierats enligt ovan), visar snedstrecksmenyn kommandon som `/speckit.*`; skriv `/speckit.specify kravbeskrivning` för att starta SDD-flödet

### Bygg och paketering

```bash
# Bygg frontend + Electron-skrivbordsapp
pnpm build

# Linux: förbered fristående Python runtime och paketera sedan deb / rpm
./scripts/prepare-linux-runtime.sh
pnpm --filter @freestudio/desktop package:linux

# Windows (PowerShell)
./scripts/prepare-windows-runtime.ps1
pnpm --filter @freestudio/desktop package:win

# macOS
./scripts/prepare-macos-runtime.sh
pnpm --filter @freestudio/desktop package:mac
```

Paketerade artefakter finns i `apps/desktop/release/`; skrivbordsappen innehåller fristående Python runtime och Electron Chromium och är inte beroende av användarens system-Python. Den paketerade Electron-webbläsarvärden startar via `--freestudio-browser-host` och återanvänder applikationens egen Chromium.

### Test och kodkontroll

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

# End-to-end (riktig runtime + lokal låtsasmodell + Playwright)
pnpm test:e2e
```

## Tydliga gränser och lista över vad vi inte gör

- **Gör inte RAG / vektorsökning / Embedding / Reranker / anteckningsfunktioner**: vid programmeringssökning föredras `grep`, reguljära uttryck och nyckelordssökning; dessa metoder är billiga, snabba och kan köras på CPU, utan att introducera komplexiteten med dokumenttolkning, chunkning, inbäddning, omrankning och indexunderhåll
- **Gör inte Token-kostnadsstatistik och uppskattning** (klausul 56)
- **Gör inte realtidssamarbete mellan flera personer, öppen tilläggsmarknad eller molnvärdtjänst**
- **Gör inte i prototypfasen**: Code Mode (`execute` JS-sandlåda), kompatibilitet med OpenCode-tilläggsekosystemet, multimodal generering som `generate_image`/videogenerering, företagsstyrningspolicy/MDM, fullständig fjärrparning/Console
- **Protokollgränser**: första utgåvan endast OpenAI-compatible; inbyggda Anthropic/Gemini-protokoll utvärderas senare
- **Plattformsgränser**: första utgåvan fokuserar på Web och Electron GUI; CLI, mobil responsiv PWA och VSCode-tillägg utvecklas som senare milstolpar med en delmängd av funktionerna
- **Spec Kit-tilläggsgränser**: officiella kärnkommandon och anpassade `.freestudio/commands`-kommandon har anpassats; UI-överlämningsknappar för kommandons `handoffs` och automatisk körning av mandatory hooks i extensions är ännu inte anslutna; nästa kommando måste uttryckligen startas av användaren
- **Upstream-beroendeprincip**: freegraph / freechain är oberoende upstream-förråd och introduceras via låsta versionsberoenden; vi ändrar inte upstream-källkod i freestudio-förrådet; problem åtgärdas i respektive upstream-förråd och versionerna uppgraderas

## Färdplan

- **Slutfört**: v0.1 kärnloop (Web + Electron GUI, Python runtime, standardmallen `code`); lagringssäkerhet/synkroniseringssäkerhetskopiering/schemalagda uppgifter/Agent-import och -export; `0.3.0` slutförde anpassning till P1-funktioner, integration av inställningssidan, GitHub-ikon och reparation av Chromium-värden efter paketering; anpassning av officiella Spec Kit SDD-kommandon och uppdatering av System Prompts för fyra mallar till `1.3.0`
- **Kommande milstolpar**: officiell CLI-klient, mobil responsiv PWA med stående prioritet, VSCode WebView-tunn klient, fullständig README på 16 språk, kinesisk och engelsk användardokumentation, förbättring av teman och internationalisering, utgivningsacceptans på Windows/macOS/Linux
- **Gör inte ännu (P2)**: Code Mode, tilläggsmarknad/tilläggs-runtime, bild-/videogenerering, företagsstyrningspolicy, fullständig fjärrparning/Console

## Relaterad dokumentation

| Dokument | Innehåll |
|---|---|
| `COMPAT.md` | Post-för-post-jämförelse mellan freestudio `code`-mall och OpenCode 2.6.7 samt statusmatris (inklusive Spec Kit-anpassningsregister) |
| `AGENTS.md` | Projektkonstitution och utvecklingsriktlinjer (förenklad kinesiska) |
| `harness/reports/spec_kit_integration.md` | Spec Kit SDD-anpassningsplan, mekanism för kommandsexpansion, System Prompt-begränsningar och gränsbeskrivning |
| `harness/reports/` | Forsknings- och acceptansrapporter om arkitektur, webbläsare, behörigheter, lagring, paketering, tester m.m. (förenklad kinesiska) |
| `harness/weekly/` | Veckovis utvecklings- och acceptansjournal (förenklad kinesiska) |
| [`LICENSE`](LICENSE) | MIT-licens |

Relaterade öppen källkodsprojekt:

- [freegraph](https://github.com/yangjiacheng1996/freegraph/blob/main/README.en.md) — grafruntime utan externa runtime-beroenden (Graph Runtime)
- [freechain](https://github.com/yangjiacheng1996/freechain) — lättviktigt Agent-ramverk byggt på freegraph

## Bidra

- Läs först projektkonstitutionen och utvecklingsriktlinjerna `AGENTS.md`
- Följ `feat/fix/docs/chore` konventionella commits och trelagers branch-arbetsflödet (kort hjälpbranch → modulbranch → release-integreringsbranch → main)
- Före commit: klara lint, typecheck, relevanta enhetstester och E2E; gör inte CI grönt genom att hoppa över eller ta bort tester
- Vid ändringar som berör behörigheter, verktyg, lagring, protokoll eller plattformsoberoende beteende: uppdatera samtidigt `COMPAT.md`, tester och `harness/`-dokumentation
- Kopiera inte källkod, varumärken eller upphovsrättsskyddat material från projekt som OpenCode / Cherry Studio / LangChain

## License

[MIT](LICENSE) © 2026 杨家成

[GitHub-förråd](https://github.com/yangjiacheng1996/freestudio)

![freestudio star history](docs/assets/star-history.svg)

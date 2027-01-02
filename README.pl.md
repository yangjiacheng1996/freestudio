# freestudio

![freestudio · 飞球 logo](docs/assets/logo.svg)

> **freestudio · lekki agent programistyczny w React** —— lokalne duże modele, narzędzia programistyczne, zatwierdzanie uprawnień i wizualny pulpit roboczy w jednej lekkiej, audytowalnej aplikacji działającej offline.

![freestudio badges](docs/assets/badges.svg)

[简体中文](README.md) · [繁體中文](README.zh-TW.md) · [English](README.en.md) · [日本語](README.ja.md) · [한국어](README.ko.md) · [Deutsch](README.de.md) · [Français](README.fr.md) · [Español](README.es.md) · [Português (Brasil)](README.pt-BR.md) · [Русский](README.ru.md) · **Polski** · [Nederlands](README.nl.md) · [Svenska](README.sv.md) · [Türkçe](README.tr.md) · [العربية](README.ar.md) · [فارسی](README.fa.md)

> **Status**: bieżąca wersja zapoznawcza to `0.3.0` (nie v1.0); Web i aplikacja desktopowa Electron realizują pełną pętlę programistyczną, osiągnęły zgodność z możliwościami P1 szablonu `code` OpenCode 2.6.7 oraz obsługują przepływ pracy SDD oparty na oficjalnych poleceniach Spec Kit i systemowe prompty (System Prompt) szablonów w wersji `1.3.0`.

> **Deklaracja niezależnej implementacji**: freestudio to niezależny projekt open source, niezwiązany podległością, licencjonowaniem ani współpracą z OpenCode, Cherry Studio, LangChain / LangGraph itp. OpenCode 2.6.7 służy wyłącznie jako bazowy punkt odniesienia dla możliwości szablonu `code`; Cherry Studio to wyłącznie punkt odniesienia dla interakcji UI i architektury informacji; kod, interfejs, ikony i dokumentacja freestudio są własną implementacją. Różnice w możliwościach określa `COMPAT.md` w katalogu głównym repozytorium.

| Publiczne zobowiązanie | Znaczenie |
|---|---|
| **Najpierw lokalnie** | Główne środowisko uruchomieniowe nasłuchuje wyłącznie na `127.0.0.1`; sesje, konfiguracja, poświadczenia i dane Agentów są przechowywane lokalnie w `~/.freestudio/`, bez zależności od zewnętrznych baz danych, baz wektorowych ani chmurowej płaszczyzny sterowania |
| **Lekkość i skupienie** | Tylko agent programistyczny React; **nie oferuje bazy wiedzy RAG, wyszukiwania wektorowego, integracji Embedding/Reranker ani notatek**; działa wyłącznie na CPU |
| **Bezpieczeństwo i kontrola** | Wywołania narzędzi są oceniane według `action + resource + effect`; domyślnie fail-closed (zamknięcie przy awarii); nieodwracalne operacje muszą być zatwierdzone przez człowieka w głównej sesji; poświadczenia są szyfrowane, a logi anonimizowane |
| **Open source i autonomia** | Licencja MIT; zbudowany na własnym ekosystemie open source freegraph / freechain (niezależna implementacja, nie produkt LangChain) |

## Dlaczego freestudio

- **Naprawdę wykonuje zadania programistyczne lokalnie**: domyślny szablon `code` obejmuje odczyt/zapis/edycję plików, przeszukiwanie katalogów oraz wyrażeń regularnych/słów kluczowych, wieloplikowe patche, Shell na pierwszym planie i w tle, planowanie Todo, delegowanie Subagentów, Skills, Worktree i ładowanie instrukcji projektu `AGENTS.md`.
- **Natywna obsługa Spec Kit SDD**: bezpośrednio wykorzystuje oficjalne prompty poleceń `speckit.*` generowane przez CLI `specify`, inicjalizuje skrypty, szablony i konstytucję projektu w `.specify/`; obsługuje pełny przepływ `/speckit.constitution`, `/speckit.specify`, `/speckit.plan`, `/speckit.tasks`, `/speckit.implement` itp., **bez przepisywania treści oficjalnych poleceń**.
- **Kompletne środowisko pracy dla indywidualnych programistów**: Web i Electron współdzielą ten sam UI React, obsługują konfigurację dostawców modeli przez GUI, zarządzanie sesjami, zatwierdzanie narzędzi, kompresję kontekstu, poziomy szczegółowości osi czasu, pięć presetów osi czasu i wbudowaną przeglądarkę Chromium; prompty systemowe wszystkich czterech wbudowanych szablonów zostały zaktualizowane do `1.3.0`, wyraźnie określając przepływ pracy programistycznej, polityki narzędzi, granice zatwierdzania/bezpieczeństwa i wymagania dotyczące wyników.
- **Człowiek zawsze kontroluje operacje wysokiego ryzyka**: wyjście poza obszar roboczy, pliki wrażliwe, nieodwracalne usunięcie/przeniesienie, dynamiczny Shell, zewnętrzny MCP, zapis/wykonywanie akcji w przeglądarce itp. domyślnie trafiają do zatwierdzenia przez człowieka; nie obsługuje „automatycznego zatwierdzania przez duży model”.
- **Przyjazny dla prywatnych modeli**: od pierwszego wydania obsługuje protokół OpenAI-compatible, można podłączyć OpenAI, DeepSeek, Qwen, Kimi, vLLM, Ollama, LM Studio i inne punkty końcowe; klucze API są przechowywane w bezpiecznym magazynie systemowym lub lokalnie zaszyfrowane; obsługuje oznaczenia lokalny/zdalny, potwierdzenie wysyłki zdalnej, `local_only` i łańcuchy modeli fallback.
- **Rozszerzalny, ale lekki**: prywatne Skills Agenta, własne narzędzia Pythona `@tool` (dwa stany: piaskownica/zaufane), MCP (stdio / HTTP-SSE), własne pliki konfiguracyjne Subagentów, sesje podagentów w tle i narzędzia Git Worktree można niezależnie skonfigurować dla każdego Agenta.
- **Przejrzysty i weryfikowalny proces**: projekt utrzymuje konstytucję projektu `AGENTS.md`, macierz możliwości `COMPAT.md`, zapisy badań/akceptacji/tygodniowe w `harness/` oraz wielopoziomowe testy Python + TypeScript + Playwright.

## Co możesz z nim zrobić

| Co chcesz zbudować… | Co oferuje freestudio |
|---|---|
| Lokalny osobisty asystent programistyczny | Domyślny Agent `code`: narzędzia plików/wyszukiwania/patche/Shell/Todo/Subagent/Skills/przeglądarka/internet, izolacja obszaru roboczego i zatwierdzanie przez człowieka |
| Rozwój sterowany specyfikacją (SDD) | Integracja z oficjalnym Spec Kit: `.freestudio/commands/speckit.*.md`, skrypty/szablony/konstytucja `.specify/`, menu ukośne i rozwinięcie argumentów, uprawnienia narzędzi i zatwierdzanie przez człowieka bez zmian |
| Podłączenie prywatnego lub wewnętrznego dużego modelu | Konfiguracja dostawcy OpenAI-compatible w GUI, test połączenia, deklaracja możliwości modelu, zaawansowane parametry próbkowania, konfiguracja kontekstu i maksymalnego wyjścia, łańcuch fallback |
| Automatyzacja zadań wrażliwych na bezpieczeństwo | Presety uprawnień standardowy/ścisły, uporządkowane reguły wyjątków, wbudowane twarde granice, wąskie „zawsze zezwalaj”, jednorazowe zatwierdzanie operacji nieodwracalnych, zdarzenia audytowe |
| Współpraca przy wielu zadaniach/sesjach | Wiele sesji jednego Agenta, równoległość różnych sesji, ścisła serializacja Run w sesji, steer/queue w trakcie działania, przywracanie checkpoint po anulowaniu |
| Zadania zaplanowane | Pięciopolowy cron + strefa czasowa + główny Agent/główna sesja + Prompt; obsługa przypomnień o pominiętych zadaniach, skip/queue przy nakładaniu, ograniczone ponowienia i wstrzymanie po awarii |
| Automatyzacja przeglądarki na pulpicie | Wbudowany Chromium BrowserHost (po spakowaniu używa Electrona aplikacji) lub mostek rozszerzenia Chrome MV3; karty/migawki/wyszukiwanie/oczekiwanie/wykonywanie/konsola/sieć/przesyłanie/śledzenie wydajności |
| Oś czasu na żywo i przeglądarka | Wywołania narzędzi są wyświetlane na żywo podczas wykonywania; tryb kompaktowy zwija kolejne wywołania w jeden rozwijany wiersz podsumowania; `browser_open()` bez argumentów otwiera bezpośrednio wbudowane okno przeglądarki i przyjmuje także URL lub plik obszaru roboczego; aplikacja desktopowa automatycznie odświeża aktywny bridge bez sondowania portów i tokenów |
| Zadania biurowe i badawcze | Wbudowane szablony `office`, `research` oraz rozszerzalne Skills/własne narzędzia |
| Ewolucja wielu klientów | Ten sam kontrakt runtime HTTP REST + SSE dla Web, Electron, CLI, mobilnego responsywnego Web/PWA i lekkiego klienta VSCode WebView |

## Przegląd architektury

```mermaid
flowchart TB
    subgraph Client["Klient (współdzielony UI React + TypeScript + Vite)"]
        WEB["Przeglądarka Web"]
        DESK["Powłoka desktopowa Electron<br/>preload / minimalne IPC / sandbox"]
    end
    subgraph Runtime["Lokalny Python Runtime (nasłuch tylko 127.0.0.1)"]
        API["FastAPI + uvicorn<br/>REST + SSE (protocol v1)"]
        RUNNER["Agent Runner<br/>freechain create_agent + middleware"]
        POL["Polityka uprawnień narzędzi<br/>action + resource + effect"]
        CTX["Zarządzanie kontekstem<br/>przycinanie wyjść narzędzi + ruchome podsumowania"]
        STORE["SQLite (WAL)<br/>sesje / zdarzenia / checkpoint / migawki"]
    end
    subgraph Upstream["Pakiety open source zależności (zablokowane wersje)"]
        FC["freechain==0.1.4"]
        FG["freegraph==0.0.7"]
    end
    subgraph Model["Modele i zewnętrzne możliwości"]
        LLM["Dostawca OpenAI-compatible<br/>punkt końcowy w chmurze lub lokalny"]
        MCP["Serwer MCP<br/>stdio / HTTP-SSE"]
        BROWSER["Electron Chromium /<br/>mostek rozszerzenia Chrome"]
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

### Struktura repozytorium

```text
apps/
  web/                  frontend React + TypeScript(strict) + Vite (współdzielony przez Web i Electron)
  desktop/              proces główny Electron, preload, BrowserHost, mostek rozszerzenia Chrome
packages/
  core/                 klient API Runtime i kontrakty typów frontend-backend
  shared/               wersja protokołu i wspólne stałe
  ui/                   wspólne komponenty UI
runtime/                lokalny runtime Python (FastAPI / Agent Runner / SQLite)
scripts/                skrypty przygotowujące samowystarczalny runtime Python na wiele platform
.freestudio/commands/   własne polecenia ukośne obszaru roboczego (w tym oficjalne polecenia generowane przez Spec Kit)
.specify/               wspólna infrastruktura Spec Kit (skrypty / szablony / konstytucja / przepływy)
tests/e2e/              scenariusze Playwright i akceptacja możliwości P1
harness/                konstytucja projektu, propozycje, raporty badawcze, zapisy akceptacji i tygodniowe (uproszczony chiński)
```

**Stos technologiczny**

- Frontend: React 19 + TypeScript strict + Vite + Zustand, natywny system projektowy oparty na zmiennych CSS
- Pulpit: Electron 45 + electron-builder; `contextIsolation` / `sandbox` włączone, `nodeIntegration` wyłączone, eksponowana tylko minimalna biała lista preload IPC
- Runtime: Python ≥ 3.11 + FastAPI + uvicorn + SQLite (biblioteka standardowa `sqlite3`, WAL)
- Rdzeń agenta: `freechain==0.1.4` (Agent Loop / middleware) + `freegraph==0.0.7` (runtime grafowy / checkpoint / wznowienie po przerwaniu)
- Protokół: lokalny HTTP REST + SSE, wersjonowany protokół zdarzeń; frontend komunikuje się wyłącznie przez wspólny kontrakt API
- Testy: pytest, Vitest, Node test, Playwright; CI obejmuje Windows / macOS / Linux

## Kluczowe możliwości

### Domyślny szablon `code` (zgodny z OpenCode 2.6.7 P1)

| Kategoria | Możliwości |
|---|---|
| Pliki i patche | `ls`, `read_file` (domyślnie 2000 linii / 50 KiB, odczyt obrazów/PDF gdy model obsługuje vision), `write_file`, `edit_file`, `delete_file`, `move_file`, `apply_patch` (dodawanie/aktualizacja/usuwanie/zmiana nazwy/atomowe zatwierdzenie) |
| Wyszukiwanie | `glob_search` (limit/hidden/timeout), `grep_search` (wyrażenie regularne/literał/wielkość liter/limit/timeout/pliki ukryte/trzy tryby wyjścia) |
| Shell | `run_command`, `run_background_command`, `wait_background_command`; `workdir` wewnątrz obszaru roboczego, limity czasu, stan tła i zapis wyjścia; nieodwracalne/dynamiczne polecenia wymagają zatwierdzenia |
| Planowanie i interakcja | `write_todos`, `ask_user_question`, odwołania do plików przez `@` w polu wiadomości (obsługa zakresów linii `#L10-L20`), skrót polecenia Shell `!`, `/btw` jako pytanie poboczne bez zapisu w historii, paleta poleceń `Ctrl/Cmd+K`; załączniki obrazów (maks. 4, każdy ≤ 5 MB, wymaga vision w modelu) |
| Sterowanie specyfikacją (SDD) | Własne polecenia ukośne `.freestudio/commands/*.md` w obszarze roboczym (w tym oficjalne Spec Kit `speckit.*`); widoczne w menu `/`, `/help` i palecie poleceń; odczyt frontmatter `description`, rozwinięcie `$ARGUMENTS` do zwykłej wiadomości użytkownika i ponowne użycie istniejącej kolejki/wstawiania oraz zatwierdzania uprawnień |
| Instrukcje i kontekst | `AGENTS.md` globalny/obszaru roboczego/łańcucha katalogów nadrzędnych, fallback `CLAUDE.md`, pliki/glob/`~/`/URL `instructions` Agenta, zagnieżdżone wykrywanie na żądanie i gorąca aktualizacja; budżet kontekstu, przycinanie starych wyjść narzędzi, ruchome podsumowania i `/compact` |
| Skills i rozszerzenia narzędzi | Prywatne Skills Agenta (stopniowe ujawnianie, przykłady plików towarzyszących, `autoinvoke`/`disable-model-invocation`), prywatne `tools/*.py` Agenta z własnym `@tool`, MCP (stdio / HTTP-SSE) |
| Podagenci i worktree | Wbudowani podagenci `general` / `explore` i własne pliki konfiguracyjne Subagentów; sesje potomne w tle, raportowanie/kontynuacja, limity równoległości i głębokości, kierowanie zatwierdzeń do głównej sesji; `worktree_create/list/remove` i migracja sesji |
| Internet i przeglądarka | `web_fetch` (bezpośredni HTTP + markdown/text/html), `web_search` (DuckDuckGo/Brave/Tavily/SearXNG, szyfrowanie klucza API, ograniczanie częstotliwości, możliwość wyłączenia); 15 narzędzi przeglądarki obejmujących wiele kart, migawki, wyszukiwanie, oczekiwanie, wykonywanie, konsolę, sieć, przesyłanie/pobieranie i śledzenie wydajności |
| Migawki i odzyskiwanie | Migawki plików po każdym kroku modelu, niezależne `/undo` / `/redo` (w tym wewnętrzny backend blob dla obszarów roboczych niebędących Git), edycja i ponowne wysłanie/cofanie migawek Git, wznowienie od checkpoint |

Zobacz `COMPAT.md` dla zestawienia pozycja po pozycji; statusy oznaczone jako `SAME` / `PARTIAL` / `STRICTER` / `DIFF` / `DEFERRED`.

### Wbudowane szablony Agentów

| Szablon | Wersja | Przeznaczenie i domyślny System Prompt |
|---|---|---|
| `code` | `1.3.0` | Domyślny agent programistyczny: pełna pętla programistyczna, pliki/wyszukiwanie/patche/Shell/przeglądarka/internet/podagenci/Worktree; Prompt podkreśla najpierw sprawdź, potem zmieniaj, minimalne zmiany, strategię doboru narzędzi, raport po weryfikacji, niezaufane strony internetowe/wyjścia narzędzi, nieomijalne zatwierdzanie i przepływ Spec Kit `.specify/` |
| `general` | `1.3.0` | Uniwersalny agent zadań: codzienne pytania, wywołania narzędzi i rozkładanie zadań; Prompt podkreśla wyjaśnianie niejasności, planowanie Todo, weryfikację faktów i podsumowanie wyników |
| `office` | `1.3.0` | Agent biurowy: zadania związane z dokumentami, arkuszami, prezentacjami i innymi plikami biurowymi; Prompt podkreśla potwierdzenie formatu/odbiorcy, ochronę plików źródłowych i weryfikację ponownego otwarcia po wygenerowaniu |
| `research` | `1.3.0` | Agent badawczy: zadania naukowe, obliczeniowe i związane z publikacjami; Prompt podkreśla rozróżnianie faktów/hipotez, zapisywanie źródeł, pokazywanie kroków obliczeń i nietworzenie fikcyjnych cytowań |

Wbudowane szablony są tylko do odczytu i mają wersje; można je sforkować jako własne szablony lub przywrócić domyślną konfigurację; każdy Agent ma niezależną konfigurację modelu, systemowy prompt, Skills, własne narzędzia, MCP, Subagentów i domyślny obszar roboczy. System Prompt Agenta można wyświetlać, edytować i zachowywać historię wersji (obsługa zmiennych takich jak `{{workspace_path}}` i jedno kliknięcie przywracania); istniejące Agent nie zostaną automatycznie nadpisane przez aktualizację szablonu — aby użyć promptu `1.3.0`, trzeba wybrać „Przywróć domyślną konfigurację szablonu” lub utworzyć nowego Agenta.

### Adaptacja Spec Kit (SDD)

- Inicjalizacja projektu za pomocą oficjalnej integracji `generic` GitHub Spec Kit; oficjalne prompty poleceń są generowane bez zmian do `.freestudio/commands/` (`speckit.constitution`, `speckit.specify`, `speckit.clarify`, `speckit.plan`, `speckit.tasks`, `speckit.analyze`, `speckit.checklist`, `speckit.implement`, `speckit.converge`, `speckit.taskstoissues`), **bez przepisywania lub skracania oficjalnego przepływu**.
- `.specify/` udostępnia oficjalne skrypty (Python/Bash), szablony, przepływy i konstytucję projektu; `.specify/memory/constitution.md` w repozytorium freestudio jest spójny z `AGENTS.md` w katalogu głównym.
- Włączanie w innych obszarach roboczych:

```bash
specify init . --force --non-interactive \
  --integration generic \
  --script py \
  --integration-options="--commands-dir .freestudio/commands/"
```

- Po wpisaniu `/` można wybrać z menu polecenia takie jak `/speckit.specify` i podać argumenty; runtime ładuje polecenia według obszaru roboczego bieżącej sesji (w tym zewnętrznego obszaru roboczego i Git worktree) i rozwija `$ARGUMENTS`, a następnie wprowadza je jako zwykłą wiadomość użytkownika do istniejącej kolejki/wstawiania, potwierdzenia zdalnego modelu i procesu zatwierdzania narzędzi.
- Bieżące granice: przyciski przekazania UI dla `handoffs` w frontmatter poleceń Spec Kit oraz automatyczne wykonywanie mandatory hook extensions nie są jeszcze podłączone; użytkownik musi jawnie uruchomić następne polecenie lub główna sesja wykona je po zatwierdzeniu uprawnień.

### Uprawnienia narzędzi i zatwierdzanie

- Ujednolicony model: uporządkowane reguły `action + resource + effect` (`allow` / `ask` / `deny`), **wygrywa ostatnie dopasowanie**; brak dopasowania lub brak możliwości analizy domyślnie daje `ask` (fail-closed)
- Trzy presety: **standardowy** (wewnątrz obszaru roboczego odczyt, odwracalny zapis i udowodnialnie tylko do odczytu polecenia Shell są automatycznie dozwolone), **ścisły** (poza odczytem wymagane zatwierdzenie przez człowieka) i **tryb swobodny** (domyślnie wyłączony; wymaga ostrzeżenia o ryzyku i jawnego potwierdzenia na stronie uprawnień narzędzi; anuluje wszystkie okna zatwierdzeń, zachowując ograniczenia plików/obszaru roboczego samych narzędzi, a każde wywołanie nadal jest audytowane)
- Wbudowane twarde granice można tylko zaostrzać; nie mogą ich nadpisać presety, reguły użytkownika ani zapisy zatwierdzeń: pliki wrażliwe, wyjście poza obszar roboczy, operacje nieodwracalne, dynamiczne/nieanalizowalne polecenia Shell itp. (z wyjątkiem jawnego wyjątku trybu swobodnego)
- Operacje nieodwracalne nie oferują „zawsze zezwalaj” i nie mogą być automatycznie zatwierdzane przez duży model; opcje zatwierdzenia to zezwól raz / zawsze zezwalaj (tylko wąski wzorzec resource) / odmów (z wyjątkiem jawnego wyjątku trybu swobodnego)
- Sub Agent nie ma niezależnego trybu uprawnień, dziedziczy preset i reguły sesji nadrzędnej; zatwierdzenia/pytania są kierowane jednolicie do głównej sesji źródłowej
- Każda decyzja o uprawnieniach jest zapisywana w trwałym dzienniku zdarzeń do celów audytu i bez ujawniania poświadczeń
- Domyślnie brak przełącznika trybu Plan/Build; praca i rozmowa są ujednolicone w jednym Agencie, a granice możliwości kontroluje polityka uprawnień narzędzi

### Modele i prywatność

- Protokół pierwszego wydania: **OpenAI-compatible**; konfiguracja w GUI obejmuje Base URL, API Key, listę modeli, długość kontekstu, maksymalne wyjście, możliwości wywoływania narzędzi/strumieniowania/vision/rozumowania, intensywność rozumowania i zaawansowane parametry próbkowania (domyślnie zwinięte)
- Obsługa globalnego modelu domyślnego, rekomendacji szablonów, nadpisywania modeli na poziomie Agenta/podagenta/sesji oraz łańcuchów modeli fallback
- Każdy dostawca jest wyraźnie oznaczony jako lokalny/zdalny; pierwsze wysłanie do zdalnego dostawcy wymaga potwierdzenia, wybór można zapamiętać według Agenta/dostawcy; obsługa ustawienia „tylko modele lokalne” na poziomie Agenta
- **Nie oferuje estymacji i statystyk kosztów Token**: tokenizery różnych dostawców się różnią, a błędy estymacji są duże; rzeczywiste zużycie sprawdź w konsoli dostawcy
- Klucze API i poświadczenia Header są szyfrowane i anonimizowane; eksportowany pakiet Agenta nie zawiera poświadczeń dostawców

### Pamięć, odzyskiwanie i kopie zapasowe

- Plik wskaźnikowy: `~/.freestudio.toml` (uprawnienia `0600`, zapisuje katalog pamięci, UUID instancji, token uwierzytelniający, host/port runtime i czas utworzenia)
- Domyślny katalog pamięci: `~/.freestudio/`
  - `agents/<agent-id>/`: prywatna konfiguracja Agenta, Skills, własne narzędzia, Subagenci, `default_workspace/`
  - `data/freestudio.db`: pojedyncza główna baza SQLite (WAL, logiczna izolacja według `agent_id`)
  - `data/snapshots/`: manifesty migawek kroków i blob adresowane zawartością
  - `config/`, `logs/`, `cache/`, `tmp/`
- Wszystkie trwałe struktury mają `schemaVersion`, przed aktualizacją tworzona jest automatyczna kopia zapasowa; bazy w wyższej wersji odmawiają cichej degradacji
- Obsługa zmiany katalogu pamięci (sprawdzenie uprawnień/miejsca, blokada podczas działania, atomowe przeniesienie na tym samym systemie plików lub kopiowanie z weryfikacją między systemami plików, automatyczny restart runtime)
- Obsługa czyszczenia i rotacji logów, szyfrowania poświadczeń i audytu, importu/eksportu ZIP definicji Agenta lub pełnej migracji
- Obsługa kopii zapasowych/odzyskiwania zdalnych w pamięci zgodnej z S3 i WebDAV (poświadczenia szyfrowane, wykluczone `logs/`, `cache/`, `tmp/`)
- Ujednolicone zarządzanie na stronie ustawień: zarządzanie modelami, internet i instrukcje, bezpieczeństwo pamięci (zmiana katalogu pamięci, czyszczenie i bezpieczeństwo logów, bezpieczeństwo poświadczeń, synchronizacja i zdalne kopie zapasowe)

### Zaplanowane zadania

- Ściśle stosuje pięciopolowy format Linux crontab `minuta godzina dzień miesiąc dzień_tygodnia`, obsługuje lokalną strefę czasową lub jawnie podaną strefę
- Semantyka trójki: `cron - ID głównego Agenta (główna sesja) + prompt`
- Wbudowany scheduler runtime działa stale; pominięte zadania są oznaczane jako `missed` i zgłaszane przy następnym uruchomieniu; obsługa polityki nakładania skip/queue, ograniczonych ponowień, wstrzymania po kolejnych awariach i powiadomień systemowych
- Sub Agent nie może tworzyć ani wiązać zaplanowanych zadań (ograniczenie zarówno na poziomie API, jak i w bazie danych)

## Szybki start

### Wymagania środowiskowe

- Node.js ≥ 24, pnpm 12.30.1 (`corepack enable`)
- Python ≥ 3.11, uv
- Windows 10+ / macOS 12+ / popularne dystrybucje Linux lub nowoczesna przeglądarka
- Do budowy aplikacji desktopowej Electron wymagane są zależności Electron dla danej platformy

### Lokalny rozwój

```bash
# 1. Zainstaluj zależności frontendu
pnpm install

# 2. Zainstaluj zależności runtime Python
cd runtime && uv sync

# 3. Uruchom lokalny runtime (domyślnie nasłuchuje 127.0.0.1:20001, przy zajętym porcie automatycznie +1)
uv run python -m freestudio_runtime serve --host 127.0.0.1 --port 20001

# 4. W innym terminalu uruchom frontend Web (Vite)
pnpm --filter @freestudio/web dev
```

Otwórz lokalny adres podany w terminalu (domyślnie `http://127.0.0.1:5173/`). Tryb deweloperski Web odczytuje informacje o połączeniu z runtime z `~/.freestudio.toml`.

Rozwój aplikacji desktopowej Electron:

```bash
pnpm --filter @freestudio/web build
pnpm --filter @freestudio/desktop dev
```

### Pierwsze użycie

1. Otwórz **Ustawienia → Zarządzanie modelami**, wybierz preset lub podaj własny Base URL OpenAI-compatible, API Key i informacje o modelu, a następnie kliknij „Test połączenia”
2. W **Agenci** utwórz Agenta, wybierz szablon, model i obszar roboczy (domyślny lub zewnętrzny)
3. Utwórz nową sesję i wpisz zadanie; Agent odczyta `AGENTS.md` obszaru roboczego i w razie potrzeby wywoła narzędzia
4. Operacje wysokiego ryzyka otworzą w sesji formularz zatwierdzenia; w **Ustawienia → Bezpieczeństwo pamięci** można sprawdzić polityki uprawnień, poświadczenia i stan pamięci
5. Obsługiwane są wbudowane polecenia ukośne `/new`, `/stop`, `/compact`, `/model`, `/undo`, `/redo`, `/btw`, `/help` itp., a także odwołania do plików `@`, skrót Shell `!` i paleta poleceń `Ctrl/Cmd+K`
6. Jeśli obszar roboczy zawiera `.freestudio/commands` (np. zainicjowano Spec Kit według powyższych instrukcji), menu ukośne pokaże polecenia `/speckit.*` itp.; wpisz `/speckit.specify opis wymagań`, aby rozpocząć przepływ SDD

### Budowa i pakowanie

```bash
# Budowa frontendu + aplikacji desktopowej Electron
pnpm build

# Linux: przygotuj samowystarczalny runtime Python, następnie spakuj deb / rpm
./scripts/prepare-linux-runtime.sh
pnpm --filter @freestudio/desktop package:linux

# Windows (PowerShell)
./scripts/prepare-windows-runtime.ps1
pnpm --filter @freestudio/desktop package:win

# macOS
./scripts/prepare-macos-runtime.sh
pnpm --filter @freestudio/desktop package:mac
```

Artefakty pakowania znajdują się w `apps/desktop/release/`; aplikacja desktopowa zawiera samowystarczalny runtime Python i Electron Chromium, nie zależy od systemowego Pythona użytkownika. Spakowany host przeglądarki Electron uruchamia się przez `--freestudio-browser-host`, ponownie wykorzystując Chromium aplikacji.

### Testy i kontrole kodu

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

# End-to-end (prawdziwy runtime + lokalna atrapa modelu + Playwright)
pnpm test:e2e
```

## Jasne granice i lista tego, czego nie robimy

- **Nie robimy RAG / wyszukiwania wektorowego / Embedding / Reranker / notatek**: w wyszukiwaniu programistycznym preferujemy `grep`, wyrażenia regularne i wyszukiwanie po słowach kluczowych; te metody są tanie, szybkie i działają na CPU, bez wprowadzania złożoności parsowania dokumentów, dzielenia na fragmenty, osadzania, ponownego rankowania i utrzymywania indeksu
- **Nie robimy statystyk i estymacji kosztów Token** (klauzula 56)
- **Nie robimy współpracy w czasie rzeczywistym wielu osób, publicznego rynku wtyczek ani usług hostowanych w chmurze**
- **W fazie prototypu nie robimy**: Code Mode (piaskownica JS `execute`), zgodności z ekosystemem wtyczek OpenCode, generowania multimodalnego takiego jak `generate_image`/generowanie wideo, korporacyjnych polityk zarządzania/MDM, pełnego zdalnego parowania/Console
- **Granice protokołu**: pierwsze wydanie tylko OpenAI-compatible; protokoły natywne Anthropic/Gemini ocenimy później
- **Granice platform**: pierwsze wydanie skupia się na Web i Electron GUI; CLI, mobilne responsywne PWA i wtyczka VSCode będą rozwijane jako kolejne kamienie milowe z podzbiorem możliwości
- **Granice rozszerzeń Spec Kit**: zaadaptowano oficjalne polecenia rdzeniowe i własne polecenia `.freestudio/commands`; przyciski przekazania UI dla `handoffs` poleceń i automatyczne wykonywanie mandatory hook extensions nie są jeszcze podłączone, następne polecenie musi jawnie zainicjować użytkownik
- **Zasada zależności upstream**: freegraph / freechain to niezależne repozytoria upstream, wprowadzane przez zależność do zablokowanej wersji; nie modyfikujemy kodu upstream w repozytorium freestudio, znalezione problemy naprawiamy w odpowiednich repozytoriach upstream i aktualizujemy wersje

## Plan rozwoju

- **Ukończone**: pętla rdzeniowa v0.1 (Web + Electron GUI, runtime Python, domyślny szablon `code`); bezpieczeństwo pamięci/synchronizacja i kopie zapasowe/zaplanowane zadania/import i eksport Agentów; `0.3.0` ukończyło zgodność z możliwościami P1, integrację strony ustawień, ikonę GitHub i naprawę hosta Chromium po spakowaniu; adaptację oficjalnych poleceń Spec Kit SDD i aktualizację System Prompt czterech szablonów do `1.3.0`
- **Kolejne kamienie milowe**: oficjalny klient CLI, mobilne responsywne PWA z priorytetem dla orientacji pionowej, lekki klient VSCode WebView, pełne README w 16 językach, dokumentacja użytkownika po chińsku i angielsku, ulepszenie motywów i internacjonalizacji, akceptacja wydania na trzech platformach Windows/macOS/Linux
- **Na razie nie robimy (P2)**: Code Mode, rynek wtyczek/runtime wtyczek, generowanie obrazów/wideo, korporacyjne polityki zarządzania, pełne zdalne parowanie/Console

## Powiązana dokumentacja

| Dokument | Treść |
|---|---|
| `COMPAT.md` | Zestawienie pozycja po pozycji możliwości szablonu `code` freestudio z OpenCode 2.6.7 i macierz statusów (w tym zapis adaptacji Spec Kit) |
| `AGENTS.md` | Konstytucja projektu i wytyczne rozwojowe (uproszczony chiński) |
| `harness/reports/spec_kit_integration.md` | Plan adaptacji Spec Kit SDD, mechanizm rozwijania poleceń, ograniczenia System Prompt i opis granic |
| `harness/reports/` | Raporty badawcze i akceptacyjne dotyczące architektury, przeglądarki, uprawnień, pamięci, pakowania, testów itp. (uproszczony chiński) |
| `harness/weekly/` | Tygodniowy dziennik rozwoju i akceptacji (uproszczony chiński) |
| [`LICENSE`](LICENSE) | Licencja MIT |

Powiązane projekty open source:

- [freegraph](https://github.com/yangjiacheng1996/freegraph/blob/main/README.en.md) — runtime grafowy bez zewnętrznych zależności czasowych (Graph Runtime)
- [freechain](https://github.com/yangjiacheng1996/freechain) — lekki framework agentowy zbudowany na freegraph

## Wkład w rozwój

- Najpierw przeczytaj konstytucję projektu i wytyczne rozwojowe `AGENTS.md`
- Przestrzegaj konwencji commitów `feat/fix/docs/chore` i trójwarstwowego przepływu pracy z gałęziami (krótka gałąź pomocnicza → gałąź modułu → gałąź integracyjna release → main)
- Przed commitem przejdź lint, typecheck, odpowiednie testy jednostkowe i E2E; nie wolno uzyskiwać zielonego CI przez pomijanie lub usuwanie testów
- W przypadku zmian dotyczących uprawnień, narzędzi, pamięci, protokołu lub zachowania międzyplatformowego zaktualizuj równocześnie `COMPAT.md`, testy i dokumenty `harness/`
- Nie kopiuj kodu, znaków towarowych ani materiałów chronionych prawem autorskim z projektów OpenCode / Cherry Studio / LangChain itp.

## License

[MIT](LICENSE) © 2026 杨家成

[Repozytorium GitHub](https://github.com/yangjiacheng1996/freestudio)

![freestudio star history](docs/assets/star-history.svg)

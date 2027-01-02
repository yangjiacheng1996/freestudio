# freestudio

![freestudio · 飞球 logo](docs/assets/logo.svg)

> **freestudio · 경량 React 코딩 에이전트** —— 로컬 대형 모델, 코딩 도구, 권한 승인, 시각적 데스크톱 워크벤치를 가볍고 감사 가능하며 오프라인 실행이 가능한 애플리케이션 하나에 담았습니다.

![freestudio badges](docs/assets/badges.svg)

[简体中文](README.md) · [繁體中文](README.zh-TW.md) · [English](README.en.md) · [日本語](README.ja.md) · **한국어** · [Deutsch](README.de.md) · [Français](README.fr.md) · [Español](README.es.md) · [Português (Brasil)](README.pt-BR.md) · [Русский](README.ru.md) · [Polski](README.pl.md) · [Nederlands](README.nl.md) · [Svenska](README.sv.md) · [Türkçe](README.tr.md) · [العربية](README.ar.md) · [فارسی](README.fa.md)

> **상태**: 현재 프리뷰 버전은 `0.2.2`(v1.0 아님)입니다. Web 및 Electron 데스크톱은 핵심 코딩 루프를 완료했으며, OpenCode 2.6.7 `code` 템플릿의 P1 기능 정렬을 마쳤고, 공식 Spec Kit 명령 기반 SDD 워크플로와 `1.3.0` 내장 템플릿 System Prompt를 지원합니다.

> **독립 구현 선언**: freestudio는 독립 오픈소스 프로젝트이며 OpenCode, Cherry Studio, LangChain / LangGraph 등과 소속, 라이선스 또는 협력 관계가 없습니다. OpenCode 2.6.7은 `code` 템플릿의 기능 참조 기준선으로만, Cherry Studio는 UI 상호작용 및 정보 아키텍처 참조 대상으로만 사용됩니다. freestudio의 코드, 인터페이스, 아이콘, 문서는 모두 자체 구현입니다. 기능 차이는 저장소 루트의 `COMPAT.md`를 기준으로 합니다.

| 공개 약속 | 의미 |
|---|---|
| **로컬 우선** | 핵심 런타임은 `127.0.0.1`만 수신 대기합니다. 세션, 설정, 자격 증명, Agent 데이터는 로컬 `~/.freestudio/`에 저장되며 외부 데이터베이스, 벡터 저장소 또는 클라우드 제어 평면에 의존하지 않습니다 |
| **경량 집중** | React 코딩 에이전트만 지향합니다. **RAG 지식베이스, 벡터 검색, Embedding/Reranker 연동 및 노트 기능을 제공하지 않습니다**. CPU만으로 실행할 수 있습니다 |
| **안전하고 통제 가능** | 도구 호출은 `action + resource + effect`로 판정합니다. 기본은 실패 시 차단(fail-closed)이며, 되돌릴 수 없는 작업은 반드시 사람이 메인 세션에서 승인해야 합니다. 자격 증명은 암호화 저장되고 로그는 마스킹됩니다 |
| **오픈소스 자율성** | MIT 라이선스. 자체 오픈소스 생태계 freegraph / freechain(독립 구현, LangChain 제품 아님) 위에 구축 |

## freestudio를 선택하는 이유

- **진짜로 로컬에서 코딩 작업 수행**: 기본 `code` 템플릿은 파일 읽기/쓰기/편집, 디렉터리 및 정규식/키워드 검색, 다중 파일 패치, 포그라운드/백그라운드 Shell, Todo 계획, Subagent 위임, Skills, Worktree, `AGENTS.md` 프로젝트 지침 로드를 지원합니다.
- **Spec Kit SDD 네이티브 지원**: 공식 `specify` CLI가 생성한 `speckit.*` 명령 프롬프트를 그대로 사용하며 `.specify/` 스크립트, 템플릿, 프로젝트 constitution을 초기화합니다. `/speckit.constitution`, `/speckit.specify`, `/speckit.plan`, `/speckit.tasks`, `/speckit.implement` 등의 전체 흐름을 지원하며 **공식 명령 본문을 재작성하지 않습니다**.
- **개인 개발자를 위한 완전한 워크벤치**: Web과 Electron은 동일한 React UI를 공유하며, 모델 제공자 GUI 설정, 세션 관리, 도구 승인, 컨텍스트 압축, 타임라인 상세도 단계, 5단계 타임라인 프리셋, 내장 Chromium 브라우저를 지원합니다. 네 가지 내장 템플릿의 System Prompt는 모두 `1.3.0`으로 업그레이드되어 코딩 워크플로, 도구 정책, 승인/보안 경계, 출력 요구 사항을 명시합니다.
- **고위험 작업은 항상 사람이 통제**: 작업 영역 경계 이탈, 민감한 파일, 되돌릴 수 없는 삭제/이동, 동적 Shell, 외부 MCP, 쓰기/평가류 브라우저 동작 등은 기본적으로 사람의 승인으로 들어갑니다. "대형 모델 자동 승인"은 지원하지 않습니다.
- **프라이빗 모델 친화적**: 최초 지원 프로토콜은 OpenAI-compatible이며 OpenAI, DeepSeek, Qwen, Kimi, vLLM, Ollama, LM Studio 등의 엔드포인트에 연결할 수 있습니다. API Key는 시스템 보안 저장소 또는 로컬 암호화로 보관됩니다. 로컬/원격 표시, 원격 전송 확인, `local_only`, fallback 모델 체인을 지원합니다.
- **확장 가능하지만 무겁지 않음**: Agent 전용 Skills, 사용자 정의 `@tool` Python 도구(샌드박스/신뢰 이중 상태), MCP(stdio / HTTP-SSE), 사용자 정의 Subagent 설정 파일, 하위 에이전트 백그라운드 세션, Git Worktree 도구를 Agent별로 독립 구성할 수 있습니다.
- **투명하고 검증 가능한 과정**: 프로젝트는 `AGENTS.md` 프로젝트 헌법, `COMPAT.md` 기능 매트릭스, `harness/` 조사/검수/주간 보고 기록, 그리고 Python + TypeScript + Playwright 다층 테스트를 유지합니다.

## 무엇을 할 수 있나요

| 만들고 싶은 것… | freestudio가 제공하는 것 |
|---|---|
| 로컬 개인 코딩 어시스턴트 | 기본 `code` Agent: 파일/검색/패치/Shell/Todo/Subagent/Skills/브라우저/네트워크 도구, 작업 영역 격리 및 사람 승인 |
| 사양 기반 개발(SDD) | 공식 Spec Kit 통합: `.freestudio/commands/speckit.*.md`, `.specify/` 스크립트/템플릿/constitution, 슬래시 메뉴와 인수 확장, 도구 권한과 사람 승인은 그대로 유지 |
| 프라이빗 또는 사내 대형 모델 연결 | OpenAI-compatible Provider GUI 설정, 연결 테스트, 모델 기능 선언, 고급 샘플링 파라미터, 컨텍스트 및 최대 출력 설정, fallback 체인 |
| 보안 민감 작업 자동화 | 표준/엄격 권한 프리셋, 순서가 있는 예외 규칙, 내장 하드 레드라인, 좁은 범위의 "항상 허용", 되돌릴 수 없는 작업의 단일 승인, 감사 이벤트 |
| 다중 작업/다중 세션 협업 | 동일 Agent의 다중 세션, 서로 다른 세션의 병렬 실행, 세션 내 Run 엄격 직렬화, 실행 중 steer/queue, 취소 후 checkpoint 복원 |
| 정기 작업 | 5필드 cron + 시간대 + 메인 Agent/메인 세션 + Prompt; 놓친 작업 안내, 겹침 skip/queue, 제한된 재시도, 실패 시 일시 정지 지원 |
| 데스크톱 브라우저 자동화 | 내장 Chromium BrowserHost(패키징 후 앱 자체 Electron 재사용) 또는 Chrome MV3 확장 브리지; 탭/스냅샷/찾기/대기/평가/콘솔/네트워크/업로드·다운로드/성능 trace |
| 실시간 타임라인과 브라우저 | 도구 호출이 실행 중 실시간으로 표시됩니다. 컴팩트 모드는 연속된 도구 호출을 펼칠 수 있는 한 줄 요약으로 접고, `browser_open()`은 인자 없이 내장 브라우저 창을 열거나 URL/작업 영역 파일을 열 수 있습니다. 데스크톱은 브라우저 bridge를 자동 갱신하므로 포트나 token을 탐색할 필요가 없습니다 |
| 사무 및 연구 작업 | 내장 `office`, `research` 템플릿과 확장 가능한 Skills/사용자 정의 도구 |
| 다중 클라이언트 진화 | 동일한 runtime HTTP REST + SSE 계약으로 Web, Electron, CLI, 모바일 반응형 Web/PWA, VSCode WebView 씬 클라이언트 지원 |

## 아키텍처 개요

```mermaid
flowchart TB
    subgraph Client["클라이언트(공유 React + TypeScript + Vite UI)"]
        WEB["Web 브라우저"]
        DESK["Electron 데스크톱 셸<br/>preload / 최소 IPC / sandbox"]
    end
    subgraph Runtime["로컬 Python Runtime(127.0.0.1만 수신 대기)"]
        API["FastAPI + uvicorn<br/>REST + SSE(protocol v1)"]
        RUNNER["Agent Runner<br/>freechain create_agent + 미들웨어"]
        POL["도구 권한 정책<br/>action + resource + effect"]
        CTX["컨텍스트 관리<br/>도구 출력 정리 + 롤링 요약"]
        STORE["SQLite(WAL)<br/>세션 / 이벤트 / checkpoint / 스냅샷"]
    end
    subgraph Upstream["업스트림 오픈소스 패키지(버전 고정)"]
        FC["freechain==0.1.4"]
        FG["freegraph==0.0.7"]
    end
    subgraph Model["모델 및 외부 기능"]
        LLM["OpenAI-compatible Provider<br/>클라우드 또는 로컬 엔드포인트"]
        MCP["MCP Server<br/>stdio / HTTP-SSE"]
        BROWSER["Electron Chromium /<br/>Chrome 확장 브리지"]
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

### 저장소 구조

```text
apps/
  web/                  React + TypeScript(strict) + Vite 프런트엔드(Web과 Electron 공용)
  desktop/              Electron 메인 프로세스, preload, BrowserHost, Chrome 확장 브리지
packages/
  core/                 Runtime API 클라이언트 및 프런트/백엔드 타입 계약
  shared/               프로토콜 버전 및 공유 상수
  ui/                   공유 UI 컴포넌트
runtime/                Python 로컬 런타임(FastAPI / Agent Runner / SQLite)
scripts/                자체 포함 Python 런타임의 크로스 플랫폼 준비 스크립트
.freestudio/commands/   작업 영역 사용자 정의 슬래시 명령(공식 Spec Kit 생성 명령 포함)
.specify/               Spec Kit 공유 스캐폴딩(스크립트 / 템플릿 / constitution / 워크플로)
tests/e2e/              Playwright 핵심 시나리오 및 P1 기능 검수
harness/                프로젝트 헌법, 제안, 조사 보고서, 검수 기록 및 주간 보고(중국어 간체)
```

**기술 스택**

- 프런트엔드: React 19 + TypeScript strict + Vite + Zustand, 네이티브 CSS 변수 디자인 시스템
- 데스크톱: Electron 45 + electron-builder; `contextIsolation` / `sandbox` 활성화, `nodeIntegration` 비활성화, 최소한의 preload IPC 허용 목록만 노출
- 런타임: Python ≥ 3.11 + FastAPI + uvicorn + SQLite(표준 라이브러리 `sqlite3`, WAL)
- 에이전트 코어: `freechain==0.1.4`(Agent Loop / 미들웨어) + `freegraph==0.0.7`(그래프 런타임 / checkpoint / 중단 복원)
- 프로토콜: 로컬 HTTP REST + SSE, 이벤트 프로토콜 버전화; 프런트엔드는 통합 API 계약을 통해서만 통신
- 테스트: pytest, Vitest, Node test, Playwright; CI는 Windows / macOS / Linux 지원

## 핵심 기능

### 기본 `code` 템플릿(OpenCode 2.6.7 P1 정렬)

| 범주 | 기능 |
|---|---|
| 파일 및 패치 | `ls`, `read_file`(기본 2000행 / 50 KiB, 모델이 vision을 지원하면 이미지/PDF 읽기), `write_file`, `edit_file`, `delete_file`, `move_file`, `apply_patch`(추가/수정/삭제/이름 변경/원자적 커밋) |
| 검색 | `glob_search`(limit/hidden/timeout), `grep_search`(정규식/리터럴/대소문자/limit/timeout/숨김 파일/세 가지 출력 모드) |
| Shell | `run_command`, `run_background_command`, `wait_background_command`; 작업 영역 내 `workdir`, 타임아웃, 백그라운드 상태 및 출력 파일 저장; 되돌릴 수 없거나 동적인 명령은 승인 필요 |
| 계획 및 상호작용 | `write_todos`, `ask_user_question`, 대화 입력 `@` 파일 참조(`#L10-L20` 줄 범위 지원), `!` Shell 단축 명령, `/btw` 기록에 남지 않는 부가 질문, `Ctrl/Cmd+K` 명령 팔레트; 이미지 첨부(최대 4장, 장당 ≤ 5 MB, 모델 vision 활성화 필요) |
| 사양 기반(SDD) | 작업 영역 `.freestudio/commands/*.md` 사용자 정의 슬래시 명령(공식 Spec Kit `speckit.*` 포함); `/` 메뉴, `/help`와 명령 팔레트에 표시; frontmatter `description` 읽기, `$ARGUMENTS`를 일반 사용자 메시지로 확장하고 기존 queue/steer 및 권한 승인 재사용 |
| 지침 및 컨텍스트 | 전역/작업 영역/상위 디렉터리 체인 `AGENTS.md`, `CLAUDE.md` fallback, Agent `instructions` 파일/glob/`~/`/URL, 중첩 필요 시 발견 및 핫 리로드; 컨텍스트 예산, 이전 도구 출력 정리, 롤링 요약 및 `/compact` |
| Skills 및 도구 확장 | Agent 전용 Skills(점진적 공개, 첨부 파일 예제, `autoinvoke`/`disable-model-invocation`), Agent 전용 `tools/*.py` 사용자 정의 `@tool`, MCP(stdio / HTTP-SSE) |
| 하위 에이전트 및 작업 트리 | 내장 `general` / `explore` 하위 에이전트와 사용자 정의 Subagent 설정 파일; 백그라운드 child session, 보고/후속 대화, 동시성 및 깊이 제한, 승인 라우팅 메인 세션; `worktree_create/list/remove` 및 세션 마이그레이션 |
| 네트워크 및 브라우저 | `web_fetch`(직접 HTTP + markdown/text/html), `web_search`(DuckDuckGo/Brave/Tavily/SearXNG, API Key 암호화, 속도 제한, 비활성화 가능); 15개 브라우저 도구로 다중 탭, 스냅샷, 찾기, 대기, 평가, 콘솔, 네트워크, 업로드/다운로드 및 성능 trace 지원 |
| 스냅샷 및 복원 | 모델 단계별 파일 스냅샷, 독립 `/undo` / `/redo`(비 Git 작업 영역 내부 blob 백엔드 포함), 편집 재전송/Git 스냅샷 롤백, checkpoint 이어서 실행 |

기능별 대조는 `COMPAT.md`를 참고하세요. 상태 표기는 `SAME` / `PARTIAL` / `STRICTER` / `DIFF` / `DEFERRED`입니다.

### 내장 Agent 템플릿

| 템플릿 | 버전 | 포지셔닝 및 기본 System Prompt |
|---|---|---|
| `code` | `1.3.0` | 기본 코딩 에이전트: 핵심 코딩 루프, 파일/검색/패치/Shell/브라우저/네트워크/하위 에이전트/Worktree; Prompt는 먼저 확인 후 수정, 최소 변경, 도구 선택 전략, 검증 후 보고, 신뢰할 수 없는 웹 페이지/도구 출력, 승인 우회 불가 및 Spec Kit `.specify/` 워크플로를 강조 |
| `general` | `1.3.0` | 범용 작업 에이전트: 일상 Q&A, 도구 호출 및 작업 분해; Prompt는 모호성 명확화, Todo 계획, 사실 검증 및 출력 요약을 강조 |
| `office` | `1.3.0` | 사무 에이전트: 문서, 스프레드시트, 프레젠테이션 등 사무 파일 작업; Prompt는 형식/대상 확인, 원본 파일 보호, 생성 후 재열기 검증을 강조 |
| `research` | `1.3.0` | 연구 에이전트: 연구, 계산 및 논문 관련 작업; Prompt는 사실/가설 구분, 출처 기록, 계산 단계 표시, 인용 조작 금지를 강조 |

내장 템플릿은 읽기 전용이며 버전 번호가 붙습니다. 사용자 정의 템플릿으로 fork하거나 기본 설정을 복원할 수 있습니다. 각 Agent는 독립적인 모델 설정, 시스템 프롬프트, Skills, 사용자 정의 도구, MCP, Subagents 및 기본 작업 영역을 가집니다. Agent의 System Prompt는 조회, 편집 및 버전 기록 보존이 가능하며(`{{workspace_path}}` 등의 변수와 원클릭 복원 지원), 기존 Agent는 템플릿 업그레이드로 자동 덮어쓰이지 않습니다. "템플릿 기본 설정 복원"을 하거나 새 Agent를 만들어야 `1.3.0` 프롬프트가 적용됩니다.

### Spec Kit(SDD) 통합

- GitHub Spec Kit 공식 `generic` 통합으로 프로젝트를 초기화하며, 공식 명령 프롬프트를 그대로 `.freestudio/commands/`에 생성합니다(`speckit.constitution`, `speckit.specify`, `speckit.clarify`, `speckit.plan`, `speckit.tasks`, `speckit.analyze`, `speckit.checklist`, `speckit.implement`, `speckit.converge`, `speckit.taskstoissues`). **공식 절차를 재작성하거나 축약하지 않습니다**.
- `.specify/`는 공식 스크립트(Python/Bash), 템플릿, 워크플로 및 프로젝트 constitution을 제공합니다. freestudio 저장소의 `.specify/memory/constitution.md`는 루트 `AGENTS.md`와 일관성을 유지합니다.
- 다른 작업 영역에서 활성화:

```bash
specify init . --force --non-interactive \
  --integration generic \
  --script py \
  --integration-options="--commands-dir .freestudio/commands/"
```

- `/`를 입력하면 메뉴에서 `/speckit.specify` 등의 명령을 선택하고 인수를 입력할 수 있습니다. runtime은 현재 세션 작업 영역(외부 작업 영역 및 Git worktree 포함)에 따라 명령을 로드하고 `$ARGUMENTS`를 확장한 뒤, 일반 사용자 메시지로 기존 queue/steer, 원격 모델 확인 및 도구 승인 흐름에 진입시킵니다.
- 현재 경계: Spec Kit 명령 frontmatter의 `handoffs` UI 인계 버튼과 extensions의 mandatory hook 자동 실행은 아직 연결되지 않았습니다. 사용자가 다음 명령을 명시적으로 시작하거나 메인 세션이 권한 승인에 따라 실행해야 합니다.

### 도구 권한과 승인

- 통합 모델: `action + resource + effect`(`allow` / `ask` / `deny`) 순서 규칙, **마지막 일치가 적용**됩니다. 일치하지 않거나 해석할 수 없으면 기본 `ask`(실패 시 차단)
- 세 가지 프리셋: **표준**(작업 영역 내 읽기 전용, 되돌릴 수 있는 쓰기, 읽기 전용으로 증명 가능한 Shell 자동 허용), **엄격**(읽기 전용 외에는 사람 승인 필요), **자유 모드**(기본 비활성화; 도구 권한 페이지에서 위험 경고와 명시적 확인 필요; 모든 승인 팝업을 취소하지만 도구 자체의 파일/작업 영역 제한은 유지되며 모든 호출은 계속 감사됨)
- 내장 하드 레드라인은 더 엄격하게만 조정할 수 있으며 프리셋, 사용자 규칙 또는 승인 기록으로 덮어쓸 수 없습니다: 민감한 파일, 작업 영역 경계 이탈, 되돌릴 수 없는 작업, 동적/해석 불가능한 Shell 명령 등 (명시적 자유 모드 예외 제외)
- 되돌릴 수 없는 작업에는 "항상 허용"을 제공하지 않으며 대형 모델이 자동 승인할 수도 없습니다. 승인 옵션은 한 번 허용 / 항상 허용(좁은 resource pattern만) / 거부 (명시적 자유 모드 예외 제외)
- Sub Agent는 독립 권한 모드를 두지 않으며 부모 세션의 프리셋과 규칙을 상속합니다. 승인/질문은 모두 루트 메인 세션으로 라우팅됩니다
- 매 권한 결정은 영구 이벤트 로그에 기록되어 감사에 사용되며 자격 증명을 노출하지 않습니다
- 기본적으로 Plan/Build 모드 스위치가 없습니다. 작업과 대화는 하나의 Agent에서 통합되며 도구 권한 정책으로 기능 경계를 제어합니다

### 모델 및 프라이버시

- 최초 지원 프로토콜: **OpenAI-compatible**; GUI에서 Base URL, API Key, 모델 목록, 컨텍스트 길이, 최대 출력, 도구 호출/스트리밍/비전/추론 기능, 사고 강도 및 고급 샘플링 파라미터(기본 접힘) 설정
- 전역 기본값, 템플릿 추천, Agent/하위 에이전트/세션 수준 모델 덮어쓰기 및 fallback 모델 체인 지원
- 각 Provider는 로컬/원격으로 명확히 표시됩니다. 처음 원격 Provider로 전송할 때 확인이 필요하며 Agent/제공자별로 선택을 기억할 수 있습니다. Agent 수준 "로컬 모델만 허용" 지원
- **Token 비용 추정 및 통계를 제공하지 않습니다**: 제공자마다 tokenizer가 달라 추정 오차가 큽니다. 실제 사용량은 Provider 콘솔에서 확인하세요
- API Key / Header 자격 증명은 암호화 저장되고 마스킹됩니다. 내보낸 Agent 패키지에는 Provider 자격 증명이 포함되지 않습니다

### 저장, 복원 및 백업

- 포인터 파일: `~/.freestudio.toml`(권한 `0600`, 저장 디렉터리, 인스턴스 UUID, 인증 token, runtime host/port 및 생성 시간 기록)
- 기본 저장 디렉터리: `~/.freestudio/`
  - `agents/<agent-id>/`: Agent 전용 설정, Skills, 사용자 정의 도구, Subagents, `default_workspace/`
  - `data/freestudio.db`: 단일 SQLite 메인 데이터베이스(WAL, `agent_id`별 논리 격리)
  - `data/snapshots/`: 단계 스냅샷 manifest 및 콘텐츠 주소 지정 blob
  - `config/`, `logs/`, `cache/`, `tmp/`
- 모든 영구 구조에 `schemaVersion`이 있으며 업그레이드 전 자동 백업합니다. 높은 버전의 데이터베이스는 자동 다운그레이드를 거부합니다
- 저장 디렉터리 전환 지원(권한/공간 확인, 실행 중 차단, 동일 파일 시스템 원자적 이동 또는 파일 시스템 간 복사 검증, runtime 자동 재시작)
- 정리 및 로그 로테이션, 자격 증명 암호화 및 감사, Agent 정의/전체 마이그레이션 ZIP 가져오기·내보내기 지원
- S3 호환 저장소 및 WebDAV 원격 백업/복원 지원(자격 증명 암호화, `logs/`, `cache/`, `tmp/` 제외)
- 설정 페이지에서 통합 관리: 모델 관리, 네트워크 및 지침, 저장 보안(저장 디렉터리 변경, 정리 및 로그 보안, 자격 증명 보안, 동기화 및 원격 백업)

### 정기 작업

- 엄격히 Linux crontab 5필드 `분 시 일 월 요일`을 사용하며 로컬 시간대 또는 명시적 시간대 지원
- 삼원소 의미: `cron - 메인 Agent ID(메인 세션) + 프롬프트`
- runtime 내장 스케줄러 상주; 놓친 작업은 `missed`로 표시하고 다음 시작 시 안내; skip/queue 겹침 정책, 제한된 재시도, 연속 실패 일시 정지 및 시스템 알림 지원
- Sub Agent는 정기 작업을 생성하거나 바인딩할 수 없습니다(API 계층과 데이터베이스 제약이 동시에 제한)

## 빠른 시작

### 환경 요구 사항

- Node.js ≥ 24, pnpm 12.30.1(`corepack enable`)
- Python ≥ 3.11, uv
- Windows 10+ / macOS 12+ / Linux 주요 배포판, 또는 최신 브라우저
- Electron 데스크톱을 빌드하려면 해당 플랫폼의 Electron 의존성 설치 필요

### 로컬 개발

```bash
# 1. 프런트엔드 의존성 설치
pnpm install

# 2. Python runtime 의존성 설치
cd runtime && uv sync

# 3. 로컬 runtime 시작(기본 127.0.0.1:20001 수신 대기, 포트 사용 중이면 자동 +1)
uv run python -m freestudio_runtime serve --host 127.0.0.1 --port 20001

# 4. 다른 터미널에서 Web 프런트엔드(Vite) 시작
pnpm --filter @freestudio/web dev
```

터미널에 표시된 로컬 주소(기본 `http://127.0.0.1:5173/`)를 여세요. Web 개발 모드는 `~/.freestudio.toml`에서 runtime 연결 정보를 읽습니다.

Electron 데스크톱 개발:

```bash
pnpm --filter @freestudio/web build
pnpm --filter @freestudio/desktop dev
```

### 첫 사용

1. **설정 → 모델 관리**를 열어 프리셋을 선택하거나 사용자 정의 OpenAI-compatible Base URL, API Key 및 모델 정보를 입력하고 "연결 테스트"를 클릭합니다
2. **에이전트**에서 Agent를 만들고 템플릿, 모델 및 작업 영역(기본 작업 영역 또는 외부 작업 영역)을 선택합니다
3. 새 세션을 만들고 작업을 입력합니다. Agent가 작업 영역 `AGENTS.md`를 읽고 필요 시 도구를 호출합니다
4. 고위험 작업은 세션에서 승인 양식이 팝업됩니다. **설정 → 저장 보안**에서 권한 정책, 자격 증명 및 저장 상태를 확인할 수 있습니다
5. `/new`, `/stop`, `/compact`, `/model`, `/undo`, `/redo`, `/btw`, `/help` 등 내장 슬래시 명령, `@` 파일 참조, `!` Shell 단축 명령 및 `Ctrl/Cmd+K` 명령 팔레트를 지원합니다
6. 작업 영역에 `.freestudio/commands`가 포함되어 있으면(예: 위에 따라 Spec Kit 초기화) 슬래시 메뉴에 `/speckit.*` 등 명령이 표시됩니다. `/speckit.specify 요구 사항 설명`을 입력하면 SDD 흐름을 시작합니다

### 빌드 및 패키징

```bash
# 프런트엔드 + Electron 데스크톱 빌드
pnpm build

# Linux: 자체 포함 Python runtime 준비 후 deb / rpm 패키징
./scripts/prepare-linux-runtime.sh
pnpm --filter @freestudio/desktop package:linux

# Windows(PowerShell)
./scripts/prepare-windows-runtime.ps1
pnpm --filter @freestudio/desktop package:win

# macOS
./scripts/prepare-macos-runtime.sh
pnpm --filter @freestudio/desktop package:mac
```

패키징 결과물은 `apps/desktop/release/`에 위치합니다. 데스크톱은 자체 포함 Python runtime과 Electron Chromium을 내장하며 사용자 시스템 Python에 의존하지 않습니다. 패키징된 Electron 브라우저 호스트는 `--freestudio-browser-host`를 통해 앱 자체 Chromium을 재사용하여 시작합니다.

### 테스트 및 코드 검사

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

# 엔드투엔드(실제 runtime + 로컬 가짜 모델 + Playwright)
pnpm test:e2e
```

## 명확한 경계와 하지 않는 것

- **RAG / 벡터 검색 / Embedding / Reranker / 노트 기능을 하지 않습니다**: 코딩 검색에는 `grep`, 정규식, 키워드 검색을 우선 사용합니다. 저비용, 고속, CPU 실행이 가능하며 문서 파싱, 청크 분할, 임베딩, 재정렬, 인덱스 유지 관리의 복잡성을 도입하지 않습니다
- **Token 비용 통계 및 추정을 하지 않습니다**(조항 56)
- **실시간 다중 사용자 협업, 공개 플러그인 마켓, 클라우드 호스팅 서비스를 하지 않습니다**
- **프로토타입 단계에서 하지 않는 것**: Code Mode(`execute` JS 샌드박스), OpenCode 플러그인 생태계 호환, `generate_image`/비디오 생성 등 멀티모달 생성, 기업 관리 정책/MDM, 전체 원격 페어링/Console
- **프로토콜 경계**: 최초 지원은 OpenAI-compatible만; Anthropic/Gemini 네이티브 프로토콜은 이후 평가
- **플랫폼 경계**: 최초 버전은 Web과 Electron GUI에 집중; CLI, 모바일 반응형 PWA, VSCode 플러그인은 이후 마일스톤에서 하위 집합 기능으로 진행
- **Spec Kit 확장 경계**: 공식 핵심 명령과 `.freestudio/commands` 사용자 정의 명령은 통합되었습니다. 명령 `handoffs`의 UI 인계 버튼과 extensions의 mandatory hook 자동 실행은 아직 연결되지 않았으며, 다음 명령은 사용자가 명시적으로 시작해야 합니다
- **업스트림 의존성 원칙**: freegraph / freechain은 독립 업스트림 저장소이며 고정 버전 의존성으로 도입합니다. freestudio 저장소에서 업스트림 소스를 수정하지 않으며, 문제 발견 시 각 업스트림에서 수정하고 버전을 업그레이드합니다

## 로드맵

- **완료**: v0.1 핵심 루프(Web + Electron GUI, Python runtime, 기본 `code` 템플릿); 저장 보안/동기화 백업/정기 작업/Agent 가져오기·내보내기; `0.2.2`에서 P1 기능 정렬, 설정 페이지 통합, GitHub 아이콘 및 패키징 후 Chromium 호스트 수정 완료; Spec Kit SDD 공식 명령 통합 및 네 가지 템플릿 System Prompt `1.3.0` 업데이트
- **이후 마일스톤**: CLI 공식 클라이언트, 세로 화면 우선 모바일 반응형 PWA, VSCode WebView 씬 클라이언트, 전체 16개 언어 README, 중국어/영어 사용자 문서, 테마 및 국제화 완성, Windows/macOS/Linux 3개 플랫폼 배포 검수
- **보류(P2)**: Code Mode, 플러그인 마켓/플러그인 런타임, 이미지/비디오 생성, 기업 관리 정책, 전체 원격 페어링/Console

## 관련 문서

| 문서 | 내용 |
|---|---|
| `COMPAT.md` | freestudio `code` 템플릿과 OpenCode 2.6.7 기능별 대조 및 상태 매트릭스(Spec Kit 통합 기록 포함) |
| `AGENTS.md` | 프로젝트 헌법 및 개발 원칙(중국어 간체) |
| `harness/reports/spec_kit_integration.md` | Spec Kit SDD 통합 방안, 명령 확장 메커니즘, System Prompt 제약 및 경계 설명 |
| `harness/reports/` | 아키텍처, 브라우저, 권한, 저장, 패키징, 테스트 등 조사 및 검수 보고서(중국어 간체) |
| `harness/weekly/` | 주간 개발 및 검수 기록(중국어 간체) |
| [`LICENSE`](LICENSE) | MIT 라이선스 |

관련 오픈소스 프로젝트:

- [freegraph](https://github.com/yangjiacheng1996/freegraph/blob/main/README.en.md) — 제3자 런타임 의존성이 없는 그래프 런타임(Graph Runtime)
- [freechain](https://github.com/yangjiacheng1996/freechain) — freegraph 위에 구축된 경량 Agent 프레임워크

## 기여

- 먼저 `AGENTS.md` 프로젝트 헌법과 개발 원칙을 읽어 주세요
- `feat/fix/docs/chore` 컨벤셔널 커밋과 3계층 브랜치 워크플로(보조 단기 브랜치 → 모듈 브랜치 → release 통합 브랜치 → main)를 따릅니다
- 제출 전 lint, typecheck, 관련 단위 테스트 및 E2E를 통과해야 하며 테스트를 건너뛰거나 삭제해 CI를 통과시키면 안 됩니다
- 권한, 도구, 저장, 프로토콜 또는 크로스 플랫폼 동작 변경 시 `COMPAT.md`, 테스트 및 `harness/` 문서를 함께 업데이트합니다
- OpenCode / Cherry Studio / LangChain 등의 소스 코드, 상표 또는 저작권 보호 자료를 복제하지 않습니다

## License

[MIT](LICENSE) © 2026 杨家成

[GitHub 저장소](https://github.com/yangjiacheng1996/freestudio)

![freestudio star history](docs/assets/star-history.svg)

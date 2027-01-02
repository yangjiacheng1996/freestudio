# freestudio

![freestudio · 飞球 logo](docs/assets/logo.svg)

> **freestudio · Agente de programação React leve** — coloca modelos locais, ferramentas de codificação, aprovação de permissões e uma área de trabalho visual em um aplicativo leve, auditável e executável offline.

![freestudio badges](docs/assets/badges.svg)

[简体中文](README.md) · [繁體中文](README.zh-TW.md) · [English](README.en.md) · [日本語](README.ja.md) · [한국어](README.ko.md) · [Deutsch](README.de.md) · [Français](README.fr.md) · [Español](README.es.md) · **Português (Brasil)** · [Русский](README.ru.md) · [Polski](README.pl.md) · [Nederlands](README.nl.md) · [Svenska](README.sv.md) · [Türkçe](README.tr.md) · [العربية](README.ar.md) · [فارسی](README.fa.md)

> **Status**: a versão de visualização atual é `0.3.0` (não é v1.0); o cliente Web e o aplicativo de desktop Electron já completam o ciclo central de codificação, alinham as capacidades P1 do template `code` do OpenCode 2.6.7 e oferecem suporte ao fluxo de trabalho SDD baseado nos comandos oficiais do Spec Kit e ao System Prompt dos templates integrados `1.3.0`.

> **Declaração de implementação independente**: o freestudio é um projeto de código aberto independente, sem subordinação, autorização ou parceria com OpenCode, Cherry Studio, LangChain / LangGraph, etc. O OpenCode 2.6.7 é usado apenas como referência de linha de base de capacidades do template `code`; o Cherry Studio serve apenas como referência de interação de UI e arquitetura de informação; o código, a interface, os ícones e a documentação do freestudio são de implementação própria. As diferenças de capacidade são regidas pelo `COMPAT.md` na raiz do repositório.

| Compromisso público | Significado |
|---|---|
| **Local em primeiro lugar** | O runtime central escuta apenas em `127.0.0.1`; sessões, configurações, credenciais e dados do Agent ficam salvos em `~/.freestudio/` local, sem depender de bancos externos, armazenamentos vetoriais ou planos de controle na nuvem |
| **Leve e focado** | Faz apenas um agente de programação React; **não oferece base de conhecimento RAG, busca vetorial, integração de Embedding/Reranker nem notas**; precisa apenas de CPU para rodar |
| **Seguro e controlável** | Chamadas de ferramentas são julgadas por `action + resource + effect`; por padrão falha fechado (fail-closed); operações irreversíveis devem ser aprovadas por um humano na sessão principal; credenciais são armazenadas criptografadas e os logs são mascarados |
| **Código aberto e autônomo** | Licença MIT; construído sobre o ecossistema próprio de código aberto freegraph / freechain (implementação independente, não um produto LangChain) |

## Por que escolher o freestudio

- **Executa de verdade tarefas de programação localmente**: o template `code` padrão cobre leitura/escrita/edição de arquivos, busca em diretórios e por regex/palavras-chave, patches multiarquivo, Shell em primeiro e segundo plano, planejamento com Todo, delegação a Subagent, Skills, Worktree e carregamento das diretrizes do projeto `AGENTS.md`.
- **Adaptação nativa ao Spec Kit SDD**: usa diretamente os prompts de comando `speckit.*` gerados pela CLI oficial `specify`, inicializa scripts, templates e constitution do projeto em `.specify/`; suporta o fluxo completo `/speckit.constitution`, `/speckit.specify`, `/speckit.plan`, `/speckit.tasks`, `/speckit.implement`, etc., **sem reescrever o texto oficial dos comandos**.
- **Uma área de trabalho completa para desenvolvedores individuais**: Web e Electron compartilham a mesma UI React, com configuração GUI de provedores de modelos, gerenciamento de sessões, aprovação de ferramentas, compressão de contexto, níveis de detalhe da linha do tempo, cinco predefinições de linha do tempo e navegador Chromium integrado; o System Prompt dos quatro templates integrados foi atualizado para `1.3.0`, definindo claramente fluxos de codificação, políticas de ferramentas, limites de aprovação/segurança e requisitos de saída.
- **O humano sempre mantém o controle das operações de alto risco**: acesso fora do workspace, arquivos sensíveis, exclusões/movimentações irreversíveis, Shell dinâmico, MCP externo, ações de navegador de escrita/avaliação etc. entram por padrão em aprovação humana; não há suporte a "aprovação automática pelo modelo".
- **Amigável a modelos privados**: suporta de origem o protocolo OpenAI-compatible e pode conectar a OpenAI, DeepSeek, Qwen, Kimi, vLLM, Ollama, LM Studio e outros endpoints; a API Key é salva via armazenamento seguro do sistema ou criptografia local; suporta marcação local/remoto, confirmação de envio remoto, `local_only` e cadeias de modelos fallback.
- **Extensível, mas sem peso**: Skills privadas por Agent, ferramentas Python `@tool` personalizadas (estado duplo sandbox/confiável), MCP (stdio / HTTP-SSE), arquivos de configuração de Subagent personalizados, sessões em segundo plano de subagentes e ferramentas Git Worktree podem ser configurados de forma independente por Agent.
- **Processo transparente e verificável**: o projeto mantém a constituição do projeto `AGENTS.md`, a matriz de capacidades `COMPAT.md`, registros de pesquisa/aceitação/relatórios semanais em `harness/` e testes em várias camadas Python + TypeScript + Playwright.

## O que você pode fazer com ele

| O que você quer construir… | O freestudio oferece |
|---|---|
| Assistente pessoal de programação local | Agent `code` padrão: ferramentas de arquivos/busca/patches/Shell/Todo/Subagent/Skills/navegador/rede, isolamento de workspace e aprovação humana |
| Desenvolvimento orientado por especificações (SDD) | Integração oficial do Spec Kit: `.freestudio/commands/speckit.*.md`, scripts/templates/constitution em `.specify/`, menu de barra e expansão de argumentos, mantendo permissões de ferramentas e aprovação humana |
| Conectar modelos privados ou internos | Configuração GUI de provedor OpenAI-compatible, teste de conexão, declaração de capacidades do modelo, parâmetros avançados de amostragem, contexto e saída máxima, cadeia fallback |
| Automação de tarefas sensíveis à segurança | Predefinições de permissão padrão/estrita, regras de exceção ordenadas, linhas vermelhas integradas, "permitir sempre" de escopo restrito, aprovação única para operações irreversíveis, eventos de auditoria |
| Colaboração multitarefa/multissessão | Várias sessões por Agent, sessões diferentes em paralelo, Run estritamente serial dentro da sessão, steer/queue durante a execução, recuperação por checkpoint após cancelamento |
| Tarefas agendadas | Cron de cinco campos + fuso horário + Agent principal/sessão principal + Prompt; avisos de tarefas perdidas, estratégia skip/queue para sobreposição, tentativas limitadas e pausa por falhas |
| Automação de navegador de desktop | Chromium BrowserHost integrado (reutiliza o Electron do próprio app após empacotar) ou ponte de extensão Chrome MV3; abas/fotos de estado/busca/espera/avaliação/console/rede/upload e download/trace de desempenho |
| Linha do tempo ao vivo e navegador | Chamadas de ferramentas aparecem ao vivo durante a execução; o modo compacto dobra chamadas consecutivas em uma linha de resumo expansível; `browser_open()` sem argumentos abre diretamente a janela do navegador integrado e também aceita URL ou arquivo do workspace; o app desktop atualiza automaticamente a bridge ativa sem sondar portas ou tokens |
| Tarefas de escritório e pesquisa | Templates integrados `office` e `research` e Skills/ferramentas personalizadas extensíveis |
| Evolução multiplataforma | O mesmo contrato runtime HTTP REST + SSE para Web, Electron, CLI, Web/PWA responsivo móvel e cliente leve VSCode WebView |

## Visão geral da arquitetura

```mermaid
flowchart TB
    subgraph Client["Cliente (UI compartilhada React + TypeScript + Vite)"]
        WEB["Navegador Web"]
        DESK["Shell desktop Electron<br/>preload / IPC mínimo / sandbox"]
    end
    subgraph Runtime["Runtime Python local (escuta apenas 127.0.0.1)"]
        API["FastAPI + uvicorn<br/>REST + SSE (protocol v1)"]
        RUNNER["Agent Runner<br/>freechain create_agent + middleware"]
        POL["Política de permissões de ferramentas<br/>action + resource + effect"]
        CTX["Gerenciamento de contexto<br/>recorte de saída de ferramentas + resumo contínuo"]
        STORE["SQLite (WAL)<br/>sessões / eventos / checkpoint / instantâneos"]
    end
    subgraph Upstream["Pacotes upstream de código aberto (versões bloqueadas)"]
        FC["freechain==0.1.4"]
        FG["freegraph==0.0.7"]
    end
    subgraph Model["Modelos e capacidades externas"]
        LLM["Provedor compatível com OpenAI<br/>endpoint na nuvem ou local"]
        MCP["Servidor MCP<br/>stdio / HTTP-SSE"]
        BROWSER["Chromium do Electron /<br/>ponte de extensão Chrome"]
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

### Estrutura do repositório

```text
apps/
  web/                  Frontend React + TypeScript(strict) + Vite (compartilhado entre Web e Electron)
  desktop/              Processo principal do Electron, preload, BrowserHost, ponte de extensão Chrome
packages/
  core/                 Cliente da API do Runtime e contratos de tipos frontend/backend
  shared/               Versão do protocolo e constantes compartilhadas
  ui/                   Componentes de UI compartilhados
runtime/                Runtime Python local (FastAPI / Agent Runner / SQLite)
scripts/                Scripts multiplataforma para preparar o runtime Python autocontido
.freestudio/commands/   Comandos de barra personalizados do workspace (inclui os gerados oficialmente pelo Spec Kit)
.specify/               Andaime compartilhado do Spec Kit (scripts / templates / constitution / fluxos de trabalho)
tests/e2e/              Cenários centrais e aceitação de capacidades P1 com Playwright
harness/                Constituição do projeto, propostas, relatórios de pesquisa, registros de aceitação e relatórios semanais (chinês simplificado)
```

**Stack tecnológica**

- Frontend: React 19 + TypeScript strict + Vite + Zustand, sistema de design nativo com variáveis CSS
- Desktop: Electron 45 + electron-builder; `contextIsolation` / `sandbox` ativados, `nodeIntegration` desativado, expondo apenas uma lista branca mínima de IPC no preload
- Runtime: Python ≥ 3.11 + FastAPI + uvicorn + SQLite (biblioteca padrão `sqlite3`, WAL)
- Núcleo do agente: `freechain==0.1.4` (Agent Loop / middleware) + `freegraph==0.0.7` (runtime de grafos / checkpoint / recuperação de interrupções)
- Protocolo: HTTP REST local + SSE, protocolo de eventos versionado; o frontend se comunica apenas pelo contrato de API unificado
- Testes: pytest, Vitest, Node test, Playwright; CI cobre Windows / macOS / Linux

## Capacidades centrais

### Template `code` padrão (alinhado ao OpenCode 2.6.7 P1)

| Categoria | Capacidades |
|---|---|
| Arquivos e patches | `ls`, `read_file` (padrão 2000 linhas / 50 KiB; se o modelo suportar vision, lê imagens/PDF), `write_file`, `edit_file`, `delete_file`, `move_file`, `apply_patch` (adicionar/atualizar/excluir/renomear/commit atômico) |
| Busca | `glob_search` (limit/hidden/timeout), `grep_search` (regex/literal/maiúsculas e minúsculas/limit/timeout/arquivos ocultos/três modos de saída) |
| Shell | `run_command`, `run_background_command`, `wait_background_command`; `workdir` dentro do workspace, timeout, status em segundo plano e saída gravada em disco; comandos irreversíveis/dinâmicos exigem aprovação |
| Planejamento e interação | `write_todos`, `ask_user_question`, referência de arquivo com `@` no chat (suporta intervalos de linha `#L10-L20`), comando rápido de Shell `!`, pergunta lateral `/btw` fora do histórico, paleta de comandos `Ctrl/Cmd+K`; anexos de imagem (máximo 4, ≤ 5 MB cada, requer vision habilitada no modelo) |
| Orientado por especificações (SDD) | Comandos de barra personalizados `.freestudio/commands/*.md` do workspace (inclui os oficiais do Spec Kit `speckit.*`); visíveis no menu `/`, em `/help` e na paleta de comandos; lê `description` do frontmatter, expande `$ARGUMENTS` como mensagem comum do usuário e reutiliza fila/fura-fila e aprovação de permissões existentes |
| Diretrizes e contexto | `AGENTS.md` global/do workspace/cadeia de diretórios superiores, fallback `CLAUDE.md`, arquivos/glob/`~/`/URL `instructions` do Agent, descoberta aninhada sob demanda e atualização a quente; orçamento de contexto, recorte de saída antiga de ferramentas, resumo contínuo e `/compact` |
| Skills e extensão de ferramentas | Skills privadas do Agent (divulgação progressiva, arquivos de exemplo anexos, `autoinvoke`/`disable-model-invocation`), `@tool` personalizado em `tools/*.py` privado do Agent, MCP (stdio / HTTP-SSE) |
| Subagentes e worktrees | Subagentes integrados `general` / `explore` e arquivos de configuração de Subagent personalizados; child session em segundo plano, retorno/continuação, limites de concorrência e profundidade, roteamento de aprovações para a sessão principal; `worktree_create/list/remove` e migração de sessão |
| Rede e navegador | `web_fetch` (HTTP direto + markdown/text/html), `web_search` (DuckDuckGo/Brave/Tavily/SearXNG, API Key criptografada, limitação de taxa, pode ser desativado); 15 ferramentas de navegador cobrindo várias abas, fotos de estado, busca, espera, avaliação, console, rede, upload/download e trace de desempenho |
| Snapshots e recuperação | Snapshot de arquivos por etapa do modelo, `/undo` / `/redo` independentes (inclui backend de blobs interno para workspaces sem Git), edição e reenvio/rollback de snapshots Git, retomada por checkpoint |

A comparação detalhada capacidade por capacidade está em `COMPAT.md`; os estados são marcados como `SAME` / `PARTIAL` / `STRICTER` / `DIFF` / `DEFERRED`.

### Templates de Agent integrados

| Template | Versão | Posicionamento e System Prompt padrão |
|---|---|---|
| `code` | `1.3.0` | Agente de programação padrão: ciclo central de codificação, arquivos/busca/patches/Shell/navegador/rede/subagentes/Worktree; o Prompt enfatiza inspecionar antes de modificar, mudanças mínimas, estratégia de escolha de ferramentas, informar após verificar, desconfiar de páginas web/saídas de ferramentas, não contornar aprovações e o fluxo de trabalho Spec Kit `.specify/` |
| `general` | `1.3.0` | Agente de tarefas gerais: perguntas e respostas do dia a dia, chamadas de ferramentas e decomposição de tarefas; o Prompt enfatiza esclarecer ambiguidades, planejar com Todo, verificar fatos e resumir a saída |
| `office` | `1.3.0` | Agente de escritório: tarefas com documentos, planilhas, apresentações e outros arquivos de escritório; o Prompt enfatiza confirmar formato/público, proteger os arquivos originais e verificar se o resultado gerado pode ser reaberto |
| `research` | `1.3.0` | Agente de pesquisa: trabalhos de pesquisa científica, cálculo e artigos; o Prompt enfatiza distinguir fatos/hipóteses, registrar fontes, mostrar etapas de cálculo e não inventar citações |

Os templates integrados são somente leitura e versionados; podem ser bifurcados como templates personalizados ou ter a configuração padrão restaurada; cada Agent possui configuração de modelo, system prompt, Skills, ferramentas personalizadas, MCP, Subagents e workspace padrão independentes. O System Prompt do Agent pode ser visualizado, editado e mantém histórico de versões (suporta variáveis como `{{workspace_path}}` e restauração com um clique); Agents existentes não são sobrescritos automaticamente por atualizações de template; apenas ao "restaurar a configuração padrão do template" ou criar um novo Agent será usado o prompt `1.3.0`.

### Adaptação do Spec Kit (SDD)

- Usa a integração `generic` oficial do GitHub Spec Kit para inicializar o projeto e gera os prompts de comando oficiais como estão em `.freestudio/commands/` (`speckit.constitution`, `speckit.specify`, `speckit.clarify`, `speckit.plan`, `speckit.tasks`, `speckit.analyze`, `speckit.checklist`, `speckit.implement`, `speckit.converge`, `speckit.taskstoissues`), **sem reescrever ou cortar o fluxo oficial**.
- `.specify/` fornece scripts oficiais (Python/Bash), templates, fluxos de trabalho e constitution do projeto; o `.specify/memory/constitution.md` dentro do repositório freestudio mantém-se consistente com o `AGENTS.md` da raiz.
- Ativação em outros workspaces:

```bash
specify init . --force --non-interactive \
  --integration generic \
  --script py \
  --integration-options="--commands-dir .freestudio/commands/"
```

- Ao digitar `/` é possível selecionar no menu comandos como `/speckit.specify` e inserir argumentos; o runtime carrega os comandos de acordo com o workspace da sessão atual (incluindo workspaces externos e Git worktree) e expande `$ARGUMENTS`, que então entra como mensagem comum do usuário na fila/fura-fila existente, na confirmação de modelo remoto e no fluxo de aprovação de ferramentas.
- Limites atuais: os botões de passagem de UI de `handoffs` no frontmatter dos comandos do Spec Kit e a execução automática de mandatory hooks das extensions ainda não estão integrados; o usuário precisa iniciar explicitamente o próximo comando, ou a sessão principal o executa conforme a aprovação de permissões.

### Permissões de ferramentas e aprovação

- Modelo unificado: regras ordenadas `action + resource + effect` (`allow` / `ask` / `deny`), **vale a última correspondência**; sem correspondência ou impossível de analisar, padrão `ask` (fail-closed)
- Três predefinições: **padrão** (somente leitura dentro do workspace, escrita reversível e Shell comprovadamente somente leitura permitidos automaticamente), **estrita** (exceto leitura, exige aprovação humana) e **modo livre** (desativado por padrão; exige aviso de risco e confirmação explícita na página de permissões de ferramentas; cancela todos os diálogos de aprovação, mas mantém as restrições de arquivos/workspace das próprias ferramentas, e cada chamada continua auditada)
- As linhas vermelhas integradas só podem ser endurecidas e não podem ser sobrescritas por predefinições, regras do usuário ou registros de aprovação: arquivos sensíveis, saída do workspace, operações irreversíveis, comandos Shell dinâmicos/não analisáveis etc. (exceto pela exceção explícita do modo livre)
- Operações irreversíveis não oferecem "permitir sempre" e não podem ser aprovadas automaticamente pelo modelo; as opções de aprovação são permitir uma vez / permitir sempre (apenas padrão de recurso restrito) / recusar (exceto pela exceção explícita do modo livre)
- Sub Agents não têm modo de permissão independente e herdam a predefinição e as regras da sessão pai; aprovações/perguntas são roteadas para a sessão principal raiz
- Cada decisão de permissão é gravada no log de eventos persistente para auditoria, sem vazar credenciais
- Por padrão não há chave de modo Plan/Build; trabalho e conversa são unificados em um Agent, controlando os limites de capacidade pela política de permissões de ferramentas

### Modelos e privacidade

- Protocolo de origem: **OpenAI-compatible**; configuração GUI de Base URL, API Key, lista de modelos, comprimento de contexto, saída máxima, capacidades de chamada de ferramentas/streaming/visão/raciocínio, intensidade de pensamento e parâmetros avançados de amostragem (recolhidos por padrão)
- Suporta modelo global padrão, recomendação de template, substituição de modelo em nível de Agent/subagente/sessão e cadeia de modelos fallback
- Cada Provider é marcado claramente como local/remoto; o primeiro envio a um Provider remoto requer confirmação, podendo lembrar a escolha por Agent/provedor; suporta "somente modelos locais" em nível de Agent
- **Não oferece estimativa nem estatísticas de custo de Token**: tokenizers de fabricantes diferentes não são consistentes e o erro de estimativa é grande; consulte o uso real no console do Provider
- Credenciais de API Key / Header são criptografadas em repouso e mascaradas; pacotes de Agent exportados não incluem credenciais do Provider

### Armazenamento, recuperação e backup

- Arquivo ponteiro: `~/.freestudio.toml` (permissões `0600`, registra diretório de armazenamento, UUID da instância, token de autenticação, host/port do runtime e data de criação)
- Diretório de armazenamento padrão: `~/.freestudio/`
  - `agents/<agent-id>/`: configuração privada do Agent, Skills, ferramentas personalizadas, Subagents, `default_workspace/`
  - `data/freestudio.db`: único banco principal SQLite (WAL, isolamento lógico por `agent_id`)
  - `data/snapshots/`: manifestos de snapshots por etapa e blobs endereçados por conteúdo
  - `config/`, `logs/`, `cache/`, `tmp/`
- Todas as estruturas persistidas possuem `schemaVersion`, backup automático antes de atualizar; banco de versão superior recusa downgrade silencioso
- Suporta troca do diretório de armazenamento (validação de permissões/espaço, bloqueio durante execução, movimentação atômica no mesmo sistema de arquivos ou cópia com verificação entre sistemas de arquivos, reinício automático do runtime)
- Suporta limpeza e rotação de logs, criptografia e auditoria de credenciais, importação/exportação ZIP de definição do Agent/migração completa
- Suporta backup/restauração remota com armazenamento compatível com S3 e WebDAV (credenciais criptografadas, exclui `logs/`, `cache/`, `tmp/`)
- Gerenciamento unificado na página de configurações: gerenciamento de modelos, rede e diretrizes, segurança do armazenamento (alteração do diretório de armazenamento, limpeza e segurança de logs, segurança de credenciais, sincronização e backup remoto)

### Tarefas agendadas

- Adota estritamente cron Linux de cinco campos `minuto hora dia mês dia-da-semana`, com suporte a fuso horário local ou explícito
- Semântica de tripla: `cron - ID do Agent principal (sessão principal) + prompt`
- O agendador integrado do runtime é residente; tarefas perdidas são marcadas como `missed` e avisadas na próxima inicialização; suporta estratégia de sobreposição skip/queue, tentativas limitadas, pausa por falhas consecutivas e notificações do sistema
- Sub Agents são proibidos de criar ou vincular tarefas agendadas (restrição simultânea na camada de API e nas restrições do banco de dados)

## Início rápido

### Requisitos de ambiente

- Node.js ≥ 24, pnpm 12.30.1 (`corepack enable`)
- Python ≥ 3.11, uv
- Windows 10+ / macOS 12+ / distribuições principais do Linux, ou navegador moderno
- Para compilar o aplicativo desktop Electron, é necessário instalar as dependências do Electron da plataforma correspondente

### Desenvolvimento local

```bash
# 1. Instalar dependências do frontend
pnpm install

# 2. Instalar dependências do runtime Python
cd runtime && uv sync

# 3. Iniciar o runtime local (escuta por padrão em 127.0.0.1:20001; se a porta estiver ocupada, soma +1)
uv run python -m freestudio_runtime serve --host 127.0.0.1 --port 20001

# 4. Abrir outro terminal e iniciar o frontend Web (Vite)
pnpm --filter @freestudio/web dev
```

Abra o endereço local informado pelo terminal (padrão `http://127.0.0.1:5173/`). O modo de desenvolvimento Web lê as informações de conexão do runtime de `~/.freestudio.toml`.

Desenvolvimento do aplicativo desktop Electron:

```bash
pnpm --filter @freestudio/web build
pnpm --filter @freestudio/desktop dev
```

### Primeiro uso

1. Abra **Configurações → Gerenciamento de modelos**, escolha uma predefinição ou preencha um Base URL, API Key e informações de modelo OpenAI-compatible personalizados, e clique em "Testar conexão"
2. Em **Agentes**, crie um Agent e escolha template, modelo e workspace (workspace padrão ou externo)
3. Crie uma nova sessão e digite a tarefa; o Agent lerá o `AGENTS.md` do workspace e chamará ferramentas conforme necessário
4. Operações de alto risco exibirão um formulário de aprovação na sessão; é possível ver política de permissões, credenciais e estado do armazenamento em **Configurações → Segurança do armazenamento**
5. Suporta comandos de barra integrados como `/new`, `/stop`, `/compact`, `/model`, `/undo`, `/redo`, `/btw`, `/help`, além de referência de arquivo `@`, comando rápido de Shell `!` e paleta de comandos `Ctrl/Cmd+K`
6. Se o workspace contiver `.freestudio/commands` (por exemplo, se o Spec Kit já foi inicializado conforme acima), o menu de barra mostrará comandos como `/speckit.*`; digite `/speckit.specify descrição dos requisitos` para iniciar o fluxo SDD

### Compilação e empacotamento

```bash
# Compilação do frontend + aplicativo desktop Electron
pnpm build

# Linux: preparar o runtime Python autocontido e depois empacotar deb / rpm
./scripts/prepare-linux-runtime.sh
pnpm --filter @freestudio/desktop package:linux

# Windows (PowerShell)
./scripts/prepare-windows-runtime.ps1
pnpm --filter @freestudio/desktop package:win

# macOS
./scripts/prepare-macos-runtime.sh
pnpm --filter @freestudio/desktop package:mac
```

Os artefatos empacotados ficam em `apps/desktop/release/`; o aplicativo desktop inclui runtime Python autocontido e Chromium do Electron, sem depender do Python do sistema do usuário. O host de navegador do Electron empacotado é iniciado com `--freestudio-browser-host`, reutilizando o Chromium do próprio aplicativo.

### Testes e verificação de código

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

# Ponta a ponta (runtime real + modelo falso local + Playwright)
pnpm test:e2e
```

## Limites claros e lista de exclusões

- **Sem RAG / busca vetorial / Embedding / Reranker / notas**: a busca de programação prioriza `grep`, expressões regulares e busca por palavras-chave; esses métodos são de baixo custo, rápidos e executáveis em CPU, sem introduzir a complexidade de análise de documentos, fragmentação, embedding, reranking e manutenção de índices
- **Sem estatísticas e estimativa de custo de Token** (cláusula 56)
- **Sem colaboração multiusuário em tempo real, marketplace público de plugins nem serviços de hospedagem na nuvem**
- **Não será feito na fase de protótipo**: Code Mode (sandbox JS `execute`), compatibilidade com o ecossistema de plugins do OpenCode, geração multimodal como `generate_image`/geração de vídeo, políticas gerenciadas empresariais/MDM, pareamento remoto/Console completo
- **Limites de protocolo**: de origem apenas OpenAI-compatible; protocolos nativos Anthropic/Gemini serão avaliados mais adiante
- **Limites de plataforma**: de origem foca em Web e Electron GUI; CLI, PWA responsivo móvel e plug-in VSCode avançam como marcos posteriores com um subconjunto de capacidades
- **Limites de extensão do Spec Kit**: os comandos centrais oficiais e os comandos personalizados de `.freestudio/commands` já estão adaptados; os botões de passagem de UI de `handoffs` dos comandos e a execução automática de mandatory hooks das extensions ainda não estão integrados; o próximo comando precisa ser iniciado explicitamente pelo usuário
- **Princípio de dependências upstream**: freegraph / freechain são repositórios upstream independentes, introduzidos via dependências com versões bloqueadas; não se modifica o código-fonte upstream dentro do repositório freestudio; se houver problemas, corrija no upstream correspondente e atualize a versão

## Roteiro

- **Concluído**: ciclo central v0.1 (Web + Electron GUI, runtime Python, template `code` padrão); segurança do armazenamento/sincronização e backup/tarefas agendadas/importação e exportação de Agent; `0.3.0` conclui o alinhamento de capacidades P1, a integração da página de configurações, o ícone do GitHub e a correção do host Chromium empacotado; adaptação dos comandos oficiais do Spec Kit SDD e atualização do System Prompt dos quatro templates para `1.3.0`
- **Marcos posteriores**: cliente oficial CLI, PWA responsivo móvel com prioridade vertical, cliente leve VSCode WebView, README completo em 16 idiomas, documentação do usuário em chinês e inglês, aprimoramento de temas e internacionalização, aceitação de lançamento nas três plataformas Windows/macOS/Linux
- **Ainda não será feito (P2)**: Code Mode, marketplace/runtime de plugins, geração de imagens/vídeo, políticas gerenciadas empresariais, pareamento remoto/Console completo

## Documentação relacionada

| Documento | Conteúdo |
|---|---|
| `COMPAT.md` | Comparação detalhada de capacidades entre o template `code` do freestudio e o OpenCode 2.6.7 e matriz de estados (inclui registro de adaptação do Spec Kit) |
| `AGENTS.md` | Constituição do projeto e diretrizes de desenvolvimento (chinês simplificado) |
| `harness/reports/spec_kit_integration.md` | Esquema de adaptação do Spec Kit SDD, mecanismo de expansão de comandos, restrições do System Prompt e explicação de limites |
| `harness/reports/` | Relatórios de pesquisa e aceitação sobre arquitetura, navegador, permissões, armazenamento, empacotamento, testes etc. (chinês simplificado) |
| `harness/weekly/` | Registro semanal de desenvolvimento e aceitação (chinês simplificado) |
| [`LICENSE`](LICENSE) | Licença MIT |

Projetos de código aberto relacionados:

- [freegraph](https://github.com/yangjiacheng1996/freegraph/blob/main/README.en.md) — runtime de grafos (Graph Runtime) sem dependências de terceiros em tempo de execução
- [freechain](https://github.com/yangjiacheng1996/freechain) — framework de agentes leve construído sobre o freegraph

## Contribuindo

- Leia primeiro a constituição do projeto e as diretrizes de desenvolvimento em `AGENTS.md`
- Siga os commits convencionais `feat/fix/docs/chore` e o fluxo de trabalho de três níveis de branches (branch curta auxiliar → branch de módulo → branch de integração release → main)
- Passe por lint, typecheck, testes unitários relacionados e E2E antes de fazer commit; não é permitido deixar o CI verde pulando ou removendo testes
- Ao envolver mudanças em permissões, ferramentas, armazenamento, protocolo ou comportamento multiplataforma, atualize sincronizadamente `COMPAT.md`, os testes e a documentação em `harness/`
- Não copie código-fonte, marcas registradas ou materiais protegidos por direitos autorais de projetos como OpenCode / Cherry Studio / LangChain

## License

[MIT](LICENSE) © 2026 杨家成

[Repositório no GitHub](https://github.com/yangjiacheng1996/freestudio)

![freestudio star history](docs/assets/star-history.svg)

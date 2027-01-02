# freestudio

![freestudio · 飞球 logo](docs/assets/logo.svg)

> **freestudio · Agente de programación React ligero** — lleva los modelos locales, las herramientas de codificación, la aprobación de permisos y un entorno de escritorio visual a una aplicación ligera, auditable y ejecutable sin conexión.

![freestudio badges](docs/assets/badges.svg)

[简体中文](README.md) · [繁體中文](README.zh-TW.md) · [English](README.en.md) · [日本語](README.ja.md) · [한국어](README.ko.md) · [Deutsch](README.de.md) · [Français](README.fr.md) · **Español** · [Português (Brasil)](README.pt-BR.md) · [Русский](README.ru.md) · [Polski](README.pl.md) · [Nederlands](README.nl.md) · [Svenska](README.sv.md) · [Türkçe](README.tr.md) · [العربية](README.ar.md) · [فارسی](README.fa.md)

> **Estado**: la versión de vista previa actual es `0.3.0` (no es v1.0); el cliente Web y la app de escritorio Electron ya completan el bucle central de codificación, alinean las capacidades P1 de la plantilla `code` de OpenCode 2.6.7 y admiten el flujo de trabajo SDD basado en los comandos oficiales de Spec Kit y el System Prompt de las plantillas integradas `1.3.0`.

> **Declaración de implementación independiente**: freestudio es un proyecto de código abierto independiente, sin afiliación, autorización ni colaboración con OpenCode, Cherry Studio, LangChain / LangGraph, etc. OpenCode 2.6.7 se utiliza únicamente como referencia de línea base de capacidades de la plantilla `code`; Cherry Studio solo sirve como referencia de interacción UI e información de arquitectura; el código, la interfaz, los iconos y la documentación de freestudio son de implementación propia. Las diferencias de capacidades se rigen por `COMPAT.md` en la raíz del repositorio.

| Compromiso público | Significado |
|---|---|
| **Local primero** | El runtime central solo escucha en `127.0.0.1`; las sesiones, la configuración, las credenciales y los datos del Agent se guardan en `~/.freestudio/` local, sin depender de bases de datos externas, almacenes vectoriales ni planos de control en la nube |
| **Ligero y enfocado** | Solo hace un agente de programación React; **no ofrece base de conocimiento RAG, búsqueda vectorial, integración de Embedding/Reranker ni notas**; solo necesita CPU para ejecutarse |
| **Seguro y controlable** | Las llamadas a herramientas se juzgan según `action + resource + effect`; por defecto falla cerrado (fail-closed); las operaciones irreversibles deben ser aprobadas por un humano en la sesión principal; las credenciales se cifran en reposo y los registros se desensibilizan |
| **Código abierto y autónomo** | Licencia MIT; construido sobre el ecosistema propio de código abierto freegraph / freechain (implementación independiente, no un producto de LangChain) |

## Por qué elegir freestudio

- **Ejecuta de verdad las tareas de programación en local**: la plantilla `code` predeterminada cubre lectura/escritura/edición de archivos, búsqueda de directorios y por regex/palabras clave, parches multilínea, Shell en primer y segundo plano, planificación con Todo, delegación a Subagent, Skills, Worktree y carga de instrucciones del proyecto `AGENTS.md`.
- **Adaptación nativa a Spec Kit SDD**: usa directamente los prompts de comando `speckit.*` generados por la CLI oficial `specify`, inicializa scripts, plantillas y constitution del proyecto en `.specify/`; admite el flujo completo `/speckit.constitution`, `/speckit.specify`, `/speckit.plan`, `/speckit.tasks`, `/speckit.implement`, etc., **sin reescribir el texto oficial de los comandos**.
- **Un entorno completo para desarrolladores individuales**: Web y Electron comparten la misma interfaz React, con configuración GUI de proveedores de modelos, gestión de sesiones, aprobación de herramientas, compresión de contexto, niveles de detalle de la línea de tiempo, cinco presets de línea de tiempo y navegador Chromium integrado; el System Prompt de las cuatro plantillas integradas se ha actualizado a `1.3.0`, definiendo con claridad flujos de trabajo de codificación, políticas de herramientas, límites de aprobación/seguridad y requisitos de salida.
- **El humano siempre conserva el control de las operaciones de alto riesgo**: el acceso fuera del espacio de trabajo, archivos sensibles, eliminaciones/movimientos irreversibles, Shell dinámico, MCP externo, acciones del navegador de escritura/evaluación, etc. entran por defecto en aprobación humana; no se admite la "aprobación automática por el modelo".
- **Amigable con modelos privados**: admite de serie el protocolo OpenAI-compatible y puede conectarse a OpenAI, DeepSeek, Qwen, Kimi, vLLM, Ollama, LM Studio y otros endpoints; la API Key se guarda mediante el almacén seguro del sistema o cifrado local; admite marcado local/remoto, confirmación de envío remoto, `local_only` y cadenas de modelos fallback.
- **Extensible pero sin peso**: Skills privadas por Agent, herramientas Python `@tool` personalizadas (estado dual sandbox/confiable), MCP (stdio / HTTP-SSE), archivos de configuración de Subagent personalizados, sesiones en segundo plano de subagentes y herramientas Git Worktree se pueden configurar de forma independiente por Agent.
- **Proceso transparente y verificable**: el proyecto mantiene la constitución del proyecto `AGENTS.md`, la matriz de capacidades `COMPAT.md`, registros de investigación/aceptación/informes semanales en `harness/`, y pruebas en múltiples capas Python + TypeScript + Playwright.

## Qué puedes hacer con él

| Lo que quieres construir… | freestudio ofrece |
|---|---|
| Asistente personal de programación local | Agent `code` predeterminado: herramientas de archivos/búsqueda/parches/Shell/Todo/Subagent/Skills/navegador/red, aislamiento de espacio de trabajo y aprobación humana |
| Desarrollo guiado por especificaciones (SDD) | Integración oficial de Spec Kit: `.freestudio/commands/speckit.*.md`, scripts/plantillas/constitution en `.specify/`, menú de barra diagonal y expansión de argumentos, con permisos de herramientas y aprobación humana sin cambios |
| Conectar modelos privados o internos | Configuración GUI de proveedores OpenAI-compatible, prueba de conexión, declaración de capacidades del modelo, parámetros de muestreo avanzados, contexto y salida máxima, cadena fallback |
| Automatización de tareas sensibles a la seguridad | Presets de permisos estándar/estricto, reglas de excepción ordenadas, líneas rojas integradas, "permitir siempre" de alcance estrecho, aprobación única para operaciones irreversibles, eventos de auditoría |
| Colaboración multitarea/multisesión | Varias sesiones por Agent, sesiones distintas en paralelo, Run estrictamente serial dentro de una sesión, steer/queue en ejecución, recuperación desde checkpoint tras cancelar |
| Tareas programadas | Cron de cinco campos + zona horaria + Agent principal/sesión principal + Prompt; avisos de tareas perdidas, estrategia skip/queue para solapamientos, reintentos limitados y pausa por fallos |
| Automatización de navegador de escritorio | Chromium BrowserHost integrado (reutiliza el Electron de la propia app tras empaquetar) o puente de extensión Chrome MV3; pestañas/instantáneas/búsqueda/espera/evaluación/consola/red/subida y descarga/trace de rendimiento |
| Línea de tiempo en vivo y navegador | Las llamadas a herramientas se muestran en directo durante la ejecución; el modo compacto pliega llamadas consecutivas en una línea de resumen expandible; `browser_open()` sin argumentos abre directamente la ventana del navegador integrado y también acepta una URL o archivo del espacio de trabajo; la app de escritorio actualiza automáticamente el bridge activo sin sondear puertos ni tokens |
| Tareas de oficina e investigación | Plantillas integradas `office` y `research`, Skills y herramientas personalizadas extensibles |
| Evolución multiplataforma | Un mismo contrato runtime HTTP REST + SSE para Web, Electron, CLI, Web/PWA responsivo móvil y cliente ligero VSCode WebView |

## Visión general de la arquitectura

```mermaid
flowchart TB
    subgraph Client["Cliente (UI compartida React + TypeScript + Vite)"]
        WEB["Navegador Web"]
        DESK["Shell de escritorio Electron<br/>preload / IPC mínimo / sandbox"]
    end
    subgraph Runtime["Runtime Python local (solo escucha 127.0.0.1)"]
        API["FastAPI + uvicorn<br/>REST + SSE (protocol v1)"]
        RUNNER["Agent Runner<br/>freechain create_agent + middleware"]
        POL["Política de permisos de herramientas<br/>action + resource + effect"]
        CTX["Gestión de contexto<br/>recorte de salida de herramientas + resumen continuo"]
        STORE["SQLite (WAL)<br/>sesiones / eventos / checkpoint / instantáneas"]
    end
    subgraph Upstream["Paquetes upstream de código abierto (versiones bloqueadas)"]
        FC["freechain==0.1.4"]
        FG["freegraph==0.0.7"]
    end
    subgraph Model["Modelos y capacidades externas"]
        LLM["Proveedor compatible con OpenAI<br/>endpoint en la nube o local"]
        MCP["Servidor MCP<br/>stdio / HTTP-SSE"]
        BROWSER["Chromium de Electron /<br/>puente de extensión Chrome"]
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

### Estructura del repositorio

```text
apps/
  web/                  Frontend React + TypeScript(strict) + Vite (compartido por Web y Electron)
  desktop/              Proceso principal de Electron, preload, BrowserHost, puente de extensión Chrome
packages/
  core/                 Cliente de la API de Runtime y contratos de tipos frontend/backend
  shared/               Versión de protocolo y constantes compartidas
  ui/                   Componentes UI compartidos
runtime/                Runtime local en Python (FastAPI / Agent Runner / SQLite)
scripts/                Scripts multiplataforma para preparar el runtime Python autocontenido
.freestudio/commands/   Comandos de barra diagonal personalizados del espacio de trabajo (incluye los generados oficialmente por Spec Kit)
.specify/               Andamiaje compartido de Spec Kit (scripts / plantillas / constitution / flujos de trabajo)
tests/e2e/              Escenarios centrales y aceptación de capacidades P1 con Playwright
harness/                Constitución del proyecto, propuestas, informes de investigación, registros de aceptación e informes semanales (chino simplificado)
```

**Pila tecnológica**

- Frontend: React 19 + TypeScript strict + Vite + Zustand, sistema de diseño nativo con variables CSS
- Escritorio: Electron 45 + electron-builder; `contextIsolation` / `sandbox` activados, `nodeIntegration` desactivado, solo se expone una lista blanca mínima de IPC en preload
- Runtime: Python ≥ 3.11 + FastAPI + uvicorn + SQLite (biblioteca estándar `sqlite3`, WAL)
- Núcleo del agente: `freechain==0.1.4` (Agent Loop / middleware) + `freegraph==0.0.7` (runtime de grafos / checkpoint / recuperación de interrupciones)
- Protocolo: HTTP REST local + SSE, protocolo de eventos versionado; el frontend solo se comunica a través del contrato de API unificado
- Pruebas: pytest, Vitest, Node test, Playwright; CI cubre Windows / macOS / Linux

## Capacidades centrales

### Plantilla `code` predeterminada (alineada con OpenCode 2.6.7 P1)

| Categoría | Capacidades |
|---|---|
| Archivos y parches | `ls`, `read_file` (por defecto 2000 líneas / 50 KiB; si el modelo admite vision lee imágenes/PDF), `write_file`, `edit_file`, `delete_file`, `move_file`, `apply_patch` (añadir/actualizar/eliminar/renombrar/commit atómico) |
| Búsqueda | `glob_search` (limit/hidden/timeout), `grep_search` (regex/literal/mayúsculas y minúsculas/limit/timeout/archivos ocultos/tres modos de salida) |
| Shell | `run_command`, `run_background_command`, `wait_background_command`; `workdir` dentro del espacio de trabajo, tiempo de espera, estado en segundo plano y salida escrita en disco; los comandos irreversibles/dinámicos requieren aprobación |
| Planificación e interacción | `write_todos`, `ask_user_question`, referencia de archivos con `@` en el chat (admite rangos de línea `#L10-L20`), comando rápido de Shell `!`, pregunta lateral `/btw` que no entra en el historial, paleta de comandos `Ctrl/Cmd+K`; archivos adjuntos de imagen (máximo 4, ≤ 5 MB cada uno, requiere vision activada en el modelo) |
| Guiado por especificaciones (SDD) | Comandos de barra diagonal personalizados `.freestudio/commands/*.md` del espacio de trabajo (incluye los oficiales de Spec Kit `speckit.*`); visibles en el menú `/`, `/help` y la paleta de comandos; lee el `description` del frontmatter, expande `$ARGUMENTS` como mensaje normal de usuario y reutiliza la cola/adelantamiento y la aprobación de permisos existentes |
| Instrucciones y contexto | `AGENTS.md` global/del espacio de trabajo/cadena de directorios superiores, fallback a `CLAUDE.md`, archivos/glob/`~/`/URL `instructions` del Agent, descubrimiento anidado bajo demanda y actualización en caliente; presupuesto de contexto, recorte de salida antigua de herramientas, resumen continuo y `/compact` |
| Skills y extensión de herramientas | Skills privadas del Agent (divulgación progresiva, archivos de ejemplo adjuntos, `autoinvoke`/`disable-model-invocation`), `@tool` personalizado en `tools/*.py` privado del Agent, MCP (stdio / HTTP-SSE) |
| Subagentes y worktrees | Subagentes integrados `general` / `explore` y archivos de configuración de Subagent personalizados; child session en segundo plano, reporte/continuación, límites de concurrencia y profundidad, enrutamiento de aprobaciones a la sesión principal; `worktree_create/list/remove` y migración de sesión |
| Red y navegador | `web_fetch` (HTTP directo + markdown/text/html), `web_search` (DuckDuckGo/Brave/Tavily/SearXNG, API Key cifrada, limitación de tasa, se puede desactivar); 15 herramientas de navegador que cubren múltiples pestañas, instantáneas, búsqueda, espera, evaluación, consola, red, subida/descarga y trace de rendimiento |
| Instantáneas y recuperación | Instantánea de archivos por paso del modelo, `/undo` / `/redo` independientes (incluye backend de blobs interno para espacios de trabajo sin Git), edición y reenvío/rollback de instantáneas Git, reanudación desde checkpoint |

La comparación detallada capacidad por capacidad está en `COMPAT.md`; los estados se marcan como `SAME` / `PARTIAL` / `STRICTER` / `DIFF` / `DEFERRED`.

### Plantillas de Agent integradas

| Plantilla | Versión | Enfoque y System Prompt predeterminado |
|---|---|---|
| `code` | `1.3.0` | Agente de programación predeterminado: bucle central de codificación, archivos/búsqueda/parches/Shell/navegador/red/subagentes/Worktree; el Prompt insiste en inspeccionar antes de modificar, cambios mínimos, estrategia de selección de herramientas, informar tras verificar, desconfiar de páginas web/salidas de herramientas, no eludir aprobaciones y el flujo de trabajo Spec Kit `.specify/` |
| `general` | `1.3.0` | Agente de tareas generales: preguntas y respuestas diarias, llamadas a herramientas y descomposición de tareas; el Prompt insiste en aclarar ambigüedades, planificar con Todo, verificar hechos y resumir la salida |
| `office` | `1.3.0` | Agente de oficina: tareas con documentos, hojas de cálculo, presentaciones y otros archivos de oficina; el Prompt insiste en confirmar formato/audiencia, proteger los archivos originales y verificar que el resultado generado pueda volver a abrirse |
| `research` | `1.3.0` | Agente de investigación: trabajos de investigación científica, cálculo y artículos; el Prompt insiste en distinguir hechos/hipótesis, registrar fuentes, mostrar los pasos de cálculo y no inventar citas |

Las plantillas integradas son de solo lectura y tienen versión; se pueden hacer fork como plantillas personalizadas o restaurar la configuración predeterminada; cada Agent tiene configuración de modelo, system prompt, Skills, herramientas personalizadas, MCP, Subagents y espacio de trabajo predeterminado independientes. El System Prompt del Agent se puede ver, editar y conserva historial de versiones (admite variables como `{{workspace_path}}` y restauración con un clic); los Agents existentes no se sobrescriben automáticamente con las actualizaciones de plantilla; solo al "restaurar la configuración predeterminada de la plantilla" o crear un Agent nuevo se usará el prompt `1.3.0`.

### Adaptación de Spec Kit (SDD)

- Usa la integración `generic` oficial de GitHub Spec Kit para inicializar el proyecto y genera los prompts de comando oficiales tal cual en `.freestudio/commands/` (`speckit.constitution`, `speckit.specify`, `speckit.clarify`, `speckit.plan`, `speckit.tasks`, `speckit.analyze`, `speckit.checklist`, `speckit.implement`, `speckit.converge`, `speckit.taskstoissues`), **sin reescribir ni recortar el flujo oficial**.
- `.specify/` proporciona scripts oficiales (Python/Bash), plantillas, flujos de trabajo y constitution del proyecto; el `.specify/memory/constitution.md` dentro del repositorio freestudio se mantiene coherente con el `AGENTS.md` de la raíz.
- Activación en otros espacios de trabajo:

```bash
specify init . --force --non-interactive \
  --integration generic \
  --script py \
  --integration-options="--commands-dir .freestudio/commands/"
```

- Al escribir `/` se puede seleccionar desde el menú comandos como `/speckit.specify` e introducir argumentos; el runtime carga los comandos según el espacio de trabajo de la sesión actual (incluidos espacios de trabajo externos y Git worktree) y expande `$ARGUMENTS`, que luego entra como mensaje normal de usuario en la cola/adelantamiento existente, la confirmación de modelo remoto y el flujo de aprobación de herramientas.
- Límites actuales: los botones de traspaso UI de `handoffs` en el frontmatter de los comandos de Spec Kit y la ejecución automática de mandatory hooks de las extensions aún no están integrados; el usuario debe iniciar explícitamente el siguiente comando, o la sesión principal lo ejecuta según la aprobación de permisos.

### Permisos de herramientas y aprobación

- Modelo unificado: reglas ordenadas `action + resource + effect` (`allow` / `ask` / `deny`), **prevalece la última coincidencia**; si no coincide o no se puede analizar, por defecto `ask` (fail-closed)
- Tres presets: **estándar** (solo lectura dentro del espacio de trabajo, escritura reversible y Shell demostrablemente solo lectura se permiten automáticamente), **estricto** (salvo lectura, requiere aprobación humana) y **modo libre** (desactivado por defecto; requiere aviso de riesgo y confirmación explícita en la página de permisos de herramientas; cancela todos los diálogos de aprobación pero mantiene las restricciones de archivos/espacio de trabajo propias de las herramientas, y cada llamada sigue auditándose)
- Las líneas rojas integradas solo pueden endurecerse y no pueden ser sobrescritas por presets, reglas del usuario ni registros de aprobación: archivos sensibles, escape del espacio de trabajo, operaciones irreversibles, comandos Shell dinámicos/no analizables, etc. (salvo la excepción explícita del modo libre)
- Las operaciones irreversibles no ofrecen "permitir siempre" y no pueden ser aprobadas automáticamente por el modelo; las opciones de aprobación son permitir una vez / permitir siempre (solo patrón de recurso estrecho) / rechazar (salvo la excepción explícita del modo libre)
- Los Sub Agent no tienen modo de permisos independiente y heredan el preset y las reglas de la sesión padre; las aprobaciones/preguntas se enrutan todas a la sesión principal raíz
- Cada decisión de permisos se escribe en el registro de eventos persistente para auditoría y sin filtrar credenciales
- Por defecto no hay interruptor de modo Plan/Build; trabajo y conversación se unifican en un Agent y los límites de capacidad se controlan mediante la política de permisos de herramientas

### Modelos y privacidad

- Protocolo de serie: **OpenAI-compatible**; configuración GUI de Base URL, API Key, lista de modelos, longitud de contexto, salida máxima, capacidades de llamada a herramientas/streaming/visión/razonamiento, intensidad de pensamiento y parámetros de muestreo avanzados (plegados por defecto)
- Admite modelo global predeterminado, recomendación de plantilla, sobrescritura de modelo a nivel de Agent/subagente/sesión y cadena de modelos fallback
- Cada Provider se marca claramente como local/remoto; el primer envío a un Provider remoto requiere confirmación y la elección se puede recordar por Agent/proveedor; admite "solo modelos locales" a nivel de Agent
- **No ofrece estimación ni estadísticas de coste de Token**: los tokenizers de distintos fabricantes no son coherentes y el error de estimación es grande; consulta el uso real en la consola del Provider
- Las credenciales de API Key / Header se cifran en reposo y se desensibilizan; los paquetes de Agent exportados no incluyen credenciales del Provider

### Almacenamiento, recuperación y copias de seguridad

- Archivo puntero: `~/.freestudio.toml` (permisos `0600`, registra el directorio de almacenamiento, UUID de instancia, token de autenticación, host/port del runtime y fecha de creación)
- Directorio de almacenamiento predeterminado: `~/.freestudio/`
  - `agents/<agent-id>/`: configuración privada del Agent, Skills, herramientas personalizadas, Subagents, `default_workspace/`
  - `data/freestudio.db`: única base de datos principal SQLite (WAL, aislamiento lógico por `agent_id`)
  - `data/snapshots/`: manifiestos de instantáneas por paso y blobs direccionables por contenido
  - `config/`, `logs/`, `cache/`, `tmp/`
- Todas las estructuras persistidas llevan `schemaVersion`, copia de seguridad automática antes de actualizar; una base de datos de versión superior rechaza la degradación silenciosa
- Admite cambio de directorio de almacenamiento (validación de permisos/espacio, bloqueo si hay tareas en ejecución, movimiento atómico en el mismo sistema de archivos o copia con verificación entre sistemas de archivos, reinicio automático del runtime)
- Admite limpieza y rotación de registros, cifrado y auditoría de credenciales, importación/exportación ZIP de definición del Agent/migración completa
- Admite copia de seguridad/restauración remota con almacenamiento compatible con S3 y WebDAV (credenciales cifradas, excluye `logs/`, `cache/`, `tmp/`)
- Gestión unificada en la página de configuración: gestión de modelos, red e instrucciones, seguridad de almacenamiento (cambio del directorio de almacenamiento, limpieza y seguridad de registros, seguridad de credenciales, sincronización y copia de seguridad remota)

### Tareas programadas

- Estrictamente cron de Linux de cinco campos `minuto hora día mes día-semana`, admite zona horaria local o explícita
- Semántica de tupla triple: `cron - ID del Agent principal (sesión principal) + prompt`
- El planificador integrado del runtime es residente; las tareas perdidas se marcan `missed` y se avisan en el siguiente arranque; admite estrategia de solapamiento skip/queue, reintentos limitados, pausa por fallos consecutivos y notificaciones del sistema
- Los Sub Agent tienen prohibido crear o vincular tareas programadas (restricción simultánea en la capa API y en las restricciones de la base de datos)

## Inicio rápido

### Requisitos del entorno

- Node.js ≥ 24, pnpm 12.30.1 (`corepack enable`)
- Python ≥ 3.11, uv
- Windows 10+ / macOS 12+ / distribuciones principales de Linux, o navegador moderno
- Si necesitas compilar la app de escritorio Electron, debes instalar las dependencias de Electron de la plataforma correspondiente

### Desarrollo local

```bash
# 1. Instalar dependencias del frontend
pnpm install

# 2. Instalar dependencias del runtime Python
cd runtime && uv sync

# 3. Iniciar el runtime local (por defecto escucha en 127.0.0.1:20001; si el puerto está ocupado, suma +1)
uv run python -m freestudio_runtime serve --host 127.0.0.1 --port 20001

# 4. Abrir otra terminal e iniciar el frontend Web (Vite)
pnpm --filter @freestudio/web dev
```

Abre la dirección local que indica la terminal (por defecto `http://127.0.0.1:5173/`). El modo de desarrollo Web lee la información de conexión del runtime desde `~/.freestudio.toml`.

Desarrollo de la app de escritorio Electron:

```bash
pnpm --filter @freestudio/web build
pnpm --filter @freestudio/desktop dev
```

### Primer uso

1. Abre **Configuración → Gestión de modelos**, selecciona un preset o introduce un Base URL, API Key e información de modelo OpenAI-compatible personalizados, y haz clic en "Probar conexión"
2. En **Agentes**, crea un Agent y elige plantilla, modelo y espacio de trabajo (espacio de trabajo predeterminado o externo)
3. Crea una sesión nueva e introduce la tarea; el Agent leerá el `AGENTS.md` del espacio de trabajo y llamará a las herramientas según sea necesario
4. Las operaciones de alto riesgo mostrarán un formulario de aprobación en la sesión; puedes ver la política de permisos, las credenciales y el estado del almacenamiento en **Configuración → Seguridad de almacenamiento**
5. Admite comandos de barra diagonal integrados como `/new`, `/stop`, `/compact`, `/model`, `/undo`, `/redo`, `/btw`, `/help`, además de referencia de archivos `@`, comando rápido de Shell `!` y paleta de comandos `Ctrl/Cmd+K`
6. Si el espacio de trabajo contiene `.freestudio/commands` (por ejemplo, si ya inicializaste Spec Kit según lo anterior), el menú de barra diagonal mostrará comandos como `/speckit.*`; escribe `/speckit.specify descripción de requisitos` para iniciar el flujo SDD

### Compilación y empaquetado

```bash
# Compilación de frontend + app de escritorio Electron
pnpm build

# Linux: preparar el runtime Python autocontenido y luego empaquetar deb / rpm
./scripts/prepare-linux-runtime.sh
pnpm --filter @freestudio/desktop package:linux

# Windows (PowerShell)
./scripts/prepare-windows-runtime.ps1
pnpm --filter @freestudio/desktop package:win

# macOS
./scripts/prepare-macos-runtime.sh
pnpm --filter @freestudio/desktop package:mac
```

Los artefactos empaquetados se encuentran en `apps/desktop/release/`; la app de escritorio incluye un runtime Python autocontenido y Chromium de Electron, sin depender del Python del sistema del usuario. El host de navegador de Electron empaquetado se inicia con `--freestudio-browser-host` reutilizando el Chromium de la propia aplicación.

### Pruebas y comprobación de código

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

# Extremo a extremo (runtime real + modelo falso local + Playwright)
pnpm test:e2e
```

## Límites claros y lista de exclusiones

- **Sin RAG / búsqueda vectorial / Embedding / Reranker / notas**: la búsqueda de programación prioriza `grep`, expresiones regulares y búsqueda por palabras clave; estos métodos son de bajo coste, rápidos y ejecutables en CPU, sin introducir la complejidad de análisis de documentos, fragmentación, embedding, reranking y mantenimiento de índices
- **Sin estadísticas ni estimación de coste de Token** (cláusula 56)
- **Sin colaboración multiusuario en tiempo real, mercado público de plugins ni servicios de alojamiento en la nube**
- **No se hará en fase de prototipo**: Code Mode (sandbox JS `execute`), compatibilidad con el ecosistema de plugins de OpenCode, generación multimodal como `generate_image`/generación de vídeo, políticas gestionadas empresariales/MDM, emparejamiento remoto/Console completo
- **Límites de protocolo**: de serie solo OpenAI-compatible; los protocolos nativos Anthropic/Gemini se evaluarán más adelante
- **Límites de plataforma**: de serie se centra en Web y Electron GUI; CLI, PWA responsivo móvil y plugin VSCode avanzan como hitos posteriores con un subconjunto de capacidades
- **Límites de extensión de Spec Kit**: ya se adaptan los comandos centrales oficiales y los comandos personalizados de `.freestudio/commands`; los botones de traspaso UI de `handoffs` de los comandos y la ejecución automática de mandatory hooks de las extensions aún no están integrados; el siguiente comando debe iniciarlo explícitamente el usuario
- **Principio de dependencias upstream**: freegraph / freechain son repositorios upstream independientes, introducidos mediante dependencias con versiones bloqueadas; no se modifica el código fuente upstream dentro del repositorio freestudio; si se detecta un problema se corrige en el upstream correspondiente y se actualiza la versión

## Hoja de ruta

- **Completado**: bucle central de v0.1 (Web + Electron GUI, runtime Python, plantilla `code` predeterminada); seguridad de almacenamiento/sincronización y copia de seguridad/tareas programadas/importación y exportación de Agent; `0.3.0` completa la alineación de capacidades P1, la integración de la página de configuración, el icono de GitHub y la corrección del host Chromium empaquetado; adaptación de los comandos oficiales de Spec Kit SDD y actualización del System Prompt de las cuatro plantillas a `1.3.0`
- **Hitos posteriores**: cliente oficial CLI, PWA responsivo móvil con prioridad vertical, cliente ligero VSCode WebView, README completo en 16 idiomas, documentación de usuario en chino e inglés, mejora de temas e internacionalización, aceptación de publicación en las tres plataformas Windows/macOS/Linux
- **Aún no se hace (P2)**: Code Mode, mercado de plugins/runtime de plugins, generación de imágenes/vídeo, políticas gestionadas empresariales, emparejamiento remoto/Console completo

## Documentación relacionada

| Documento | Contenido |
|---|---|
| `COMPAT.md` | Comparación detallada de capacidades entre la plantilla `code` de freestudio y OpenCode 2.6.7 y matriz de estados (incluye registro de adaptación de Spec Kit) |
| `AGENTS.md` | Constitución del proyecto y pautas de desarrollo (chino simplificado) |
| `harness/reports/spec_kit_integration.md` | Esquema de adaptación de Spec Kit SDD, mecanismo de expansión de comandos, restricciones del System Prompt y explicación de límites |
| `harness/reports/` | Informes de investigación y aceptación sobre arquitectura, navegador, permisos, almacenamiento, empaquetado, pruebas, etc. (chino simplificado) |
| `harness/weekly/` | Registro semanal de desarrollo y aceptación (chino simplificado) |
| [`LICENSE`](LICENSE) | Licencia MIT |

Proyectos de código abierto relacionados:

- [freegraph](https://github.com/yangjiacheng1996/freegraph/blob/main/README.en.md) — runtime de grafos (Graph Runtime) sin dependencias de terceros en tiempo de ejecución
- [freechain](https://github.com/yangjiacheng1996/freechain) — framework de agentes ligero construido sobre freegraph

## Contribuir

- Lee primero la constitución del proyecto y las pautas de desarrollo en `AGENTS.md`
- Sigue los commits convencionales `feat/fix/docs/chore` y el flujo de trabajo de tres niveles de ramas (rama corta auxiliar → rama de módulo → rama de integración release → main)
- Supera lint, typecheck, pruebas unitarias relacionadas y E2E antes de hacer commit; no está permitido poner CI en verde saltando o eliminando pruebas
- Cuando se modifiquen permisos, herramientas, almacenamiento, protocolo o comportamiento multiplataforma, actualiza sincronizadamente `COMPAT.md`, las pruebas y la documentación de `harness/`
- No copies código fuente, marcas registradas ni materiales protegidos por derechos de autor de proyectos como OpenCode / Cherry Studio / LangChain

## License

[MIT](LICENSE) © 2026 杨家成

[Repositorio de GitHub](https://github.com/yangjiacheng1996/freestudio)

![freestudio star history](docs/assets/star-history.svg)

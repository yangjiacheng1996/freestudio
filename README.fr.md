# freestudio

![freestudio · 飞球 logo](docs/assets/logo.svg)

> **freestudio · agent de codage React léger** — des modèles locaux, des outils de codage, des approbations de permissions et un poste de travail visuel de bureau, réunis dans une application légère, auditable et capable de fonctionner hors ligne.

![freestudio badges](docs/assets/badges.svg)

[简体中文](README.md) · [繁體中文](README.zh-TW.md) · [English](README.en.md) · [日本語](README.ja.md) · [한국어](README.ko.md) · [Deutsch](README.de.md) · **Français** · [Español](README.es.md) · [Português (Brasil)](README.pt-BR.md) · [Русский](README.ru.md) · [Polski](README.pl.md) · [Nederlands](README.nl.md) · [Svenska](README.sv.md) · [Türkçe](README.tr.md) · [العربية](README.ar.md) · [فارسی](README.fa.md)

> **État** : la version d'aperçu actuelle est `0.3.0` (et non v1.0) ; les versions Web et Electron de bureau couvrent de bout en bout la boucle de codage essentielle, achèvent l'alignement sur les capacités P1 du template `code` d'OpenCode 2.6.7, et prennent en charge le workflow SDD basé sur les commandes officielles Spec Kit ainsi que le System Prompt des templates intégrés `1.3.0`.

> **Déclaration d'implémentation indépendante** : freestudio est un projet open source indépendant, sans lien d'affiliation, de licence ou de coopération avec OpenCode, Cherry Studio, LangChain / LangGraph ou d'autres projets similaires. OpenCode 2.6.7 sert uniquement de base de référence pour les capacités du template `code` ; Cherry Studio sert uniquement de référence pour l'interaction UI et l'architecture de l'information. Le code, l'interface, les icônes et la documentation de freestudio sont tous des implémentations originales. Les différences de capacités font foi dans `COMPAT.md` à la racine du dépôt.

| Engagement public | Signification |
|---|---|
| **Local d'abord** | Le runtime principal n'écoute que sur `127.0.0.1` ; sessions, configurations, identifiants et données des agents sont stockés localement dans `~/.freestudio/`, sans dépendre de bases de données externes, de bases vectorielles ni d'un plan de contrôle cloud |
| **Léger et ciblé** | Exclusivement un agent de codage React ; **aucune base de connaissances RAG, recherche vectorielle, intégration Embedding/Reranker ni fonction de notes** ; fonctionne avec un simple CPU |
| **Sûr et maîtrisable** | Les appels d'outils sont évalués selon `action + resource + effect` ; par défaut, échec fermé (fail-closed) ; les actions irréversibles exigent l'approbation humaine dans la session principale ; les identifiants sont chiffrés et les journaux masqués |
| **Ouvert et autonome** | Licence MIT ; construit sur l'écosystème open source propre freegraph / freechain (implémentation indépendante, pas un produit LangChain) |

## Pourquoi choisir freestudio

- **Effectuer réellement les tâches de codage en local** : le template `code` par défaut couvre lecture/écriture/édition de fichiers, recherche par répertoire, regex et mots-clés, patchs multi-fichiers, Shell avant-plan/arrière-plan, planification Todo, délégation Subagent, Skills, Worktree et chargement des instructions de projet `AGENTS.md`.
- **Prise en charge native de Spec Kit SDD** : utilise directement les prompts de commandes `speckit.*` générés par le CLI officiel `specify`, initialise les scripts, modèles et constitution de projet dans `.specify/` ; prend en charge le parcours complet `/speckit.constitution`, `/speckit.specify`, `/speckit.plan`, `/speckit.tasks`, `/speckit.implement`, etc., **sans réécrire le texte des commandes officielles**.
- **Un poste de travail complet pour les développeurs individuels** : Web et Electron partagent la même UI React et prennent en charge la configuration GUI des fournisseurs de modèles, la gestion des sessions, les approbations d'outils, la compression du contexte, les niveaux de détail de la timeline, cinq préréglages de timeline et un navigateur Chromium intégré ; les System Prompts des quatre templates intégrés sont passés en `1.3.0`, précisant le workflow de codage, la politique d'outils, les frontières d'approbation/sécurité et les exigences de sortie.
- **L'humain garde toujours la main sur les actions à haut risque** : dépassement de l'espace de travail, fichiers sensibles, suppression/déplacement irréversibles, Shell dynamique, MCP externes, actions de navigateur d'écriture/évaluation, etc. passent par défaut par une approbation humaine ; « l'approbation automatique par le modèle » n'est pas prise en charge.
- **Adapté aux modèles privés** : le premier protocole pris en charge est OpenAI-compatible, avec connexion à OpenAI, DeepSeek, Qwen, Kimi, vLLM, Ollama, LM Studio, etc. ; les clés API sont stockées dans le stockage sécurisé du système ou chiffrées localement ; prise en charge du marquage local/distant, de la confirmation d'envoi distant, de `local_only` et des chaînes de modèles fallback.
- **Extensible sans lourdeur** : Skills privés par agent, outils Python `@tool` personnalisés (double état bac à sable/fiable), MCP (stdio / HTTP-SSE), fichiers de configuration Subagent personnalisés, sessions d'arrière-plan des sous-agents et outils Git Worktree configurables indépendamment par agent.
- **Un processus transparent et vérifiable** : le projet maintient la constitution `AGENTS.md`, la matrice de capacités `COMPAT.md`, les dossiers de recherche/acceptation/rapports hebdomadaires sous `harness/`, ainsi que des tests multi-niveaux Python + TypeScript + Playwright.

## Ce que vous pouvez faire

| Ce que vous voulez construire… | Ce que freestudio propose |
|---|---|
| Assistant de codage personnel local | Agent `code` par défaut : outils fichiers/recherche/patch/Shell/Todo/Subagent/Skills/navigateur/réseau, isolation de l'espace de travail et approbation humaine |
| Développement piloté par les spécifications (SDD) | Intégration officielle Spec Kit : `.freestudio/commands/speckit.*.md`, scripts/modèles/constitution `.specify/`, menu slash et expansion des arguments ; permissions d'outils et approbations humaines inchangées |
| Connecter un modèle privé ou interne | Configuration GUI d'un fournisseur OpenAI-compatible, test de connexion, déclaration des capacités du modèle, paramètres d'échantillonnage avancés, configuration du contexte et de la sortie maximale, chaîne fallback |
| Automatiser des tâches sensibles à la sécurité | Préréglages de permissions Standard/Strict, règles d'exception ordonnées, lignes rouges intégrées, « toujours autoriser » à portée étroite, approbation unique des actions irréversibles, événements d'audit |
| Collaboration multitâche/multisession | Plusieurs sessions par agent, sessions parallèles, Runs strictement séquentiels dans une session, steer/queue en cours d'exécution, reprise par checkpoint après annulation |
| Tâches planifiées | Cron à cinq champs + fuseau horaire + agent principal/session principale + Prompt ; rappel des tâches manquées, skip/queue en cas de chevauchement, nouvelles tentatives limitées et mise en pause après échec |
| Automatisation du navigateur de bureau | Chromium BrowserHost intégré (réutilise l'Electron embarqué après empaquetage) ou pont d'extension Chrome MV3 ; onglets/snapshots/recherche/attente/évaluation/console/réseau/téléversement/téléchargement/trace de performance |
| Timeline en direct et navigateur | Les appels d’outils s’affichent en direct pendant l’exécution ; le mode compact replie les appels consécutifs en une ligne de résumé dépliable ; `browser_open()` sans argument ouvre directement la fenêtre de navigateur intégrée et accepte aussi une URL ou un fichier de l’espace de travail ; l’application de bureau actualise automatiquement le bridge actif sans sonder les ports ni les tokens |
| Tâches bureautiques et de recherche | Templates intégrés `office` et `research`, Skills/outils personnalisés extensibles |
| Évolution multi-clients | Un contrat runtime HTTP REST + SSE unique pour Web, Electron, CLI, Web/PWA responsive mobile et clients légers VSCode WebView |

## Aperçu de l'architecture

```mermaid
flowchart TB
    subgraph Client["Client (UI React + TypeScript + Vite partagée)"]
        WEB["Navigateur Web"]
        DESK["Coque de bureau Electron<br/>preload / IPC minimal / sandbox"]
    end
    subgraph Runtime["Runtime Python local (écoute uniquement 127.0.0.1)"]
        API["FastAPI + uvicorn<br/>REST + SSE (protocol v1)"]
        RUNNER["Agent Runner<br/>freechain create_agent + middleware"]
        POL["Politique de permissions des outils<br/>action + resource + effect"]
        CTX["Gestion du contexte<br/>troncature des sorties d'outils + résumé glissant"]
        STORE["SQLite (WAL)<br/>sessions / événements / checkpoints / snapshots"]
    end
    subgraph Upstream["Paquets open source en amont (versions verrouillées)"]
        FC["freechain==0.1.4"]
        FG["freegraph==0.0.7"]
    end
    subgraph Model["Modèles et capacités externes"]
        LLM["OpenAI-compatible Provider<br/>cloud ou point de terminaison local"]
        MCP["Serveur MCP<br/>stdio / HTTP-SSE"]
        BROWSER["Electron Chromium /<br/>pont d'extension Chrome"]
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

### Structure du dépôt

```text
apps/
  web/                  Frontend React + TypeScript(strict) + Vite (partagé entre Web et Electron)
  desktop/              Processus principal Electron, preload, BrowserHost, pont d'extension Chrome
packages/
  core/                 Client d'API Runtime et contrats de types frontend/backend
  shared/               Version du protocole et constantes partagées
  ui/                   Composants UI partagés
runtime/                Runtime Python local (FastAPI / Agent Runner / SQLite)
scripts/                Scripts multiplateformes de préparation du runtime Python autonome
.freestudio/commands/   Commandes slash personnalisées de l'espace de travail (dont commandes officielles Spec Kit)
.specify/               Échafaudage Spec Kit partagé (scripts / modèles / constitution / workflows)
tests/e2e/              Scénarios essentiels Playwright et acceptation des capacités P1
harness/                Constitution du projet, propositions, rapports de recherche, procès-verbaux d'acceptation et rapports hebdomadaires (chinois simplifié)
```

**Pile technologique**

- Frontend : React 19 + TypeScript strict + Vite + Zustand, système de design à variables CSS natif
- Bureau : Electron 45 + electron-builder ; `contextIsolation` / `sandbox` activés, `nodeIntegration` désactivé, seule une liste blanche IPC preload minimale est exposée
- Runtime : Python ≥ 3.11 + FastAPI + uvicorn + SQLite (bibliothèque standard `sqlite3`, WAL)
- Cœur d'agent : `freechain==0.1.4` (Agent Loop / middleware) + `freegraph==0.0.7` (runtime de graphe / checkpoints / reprise après interruption)
- Protocole : HTTP REST local + SSE, protocole d'événements versionné ; le frontend communique uniquement via le contrat d'API unifié
- Tests : pytest, Vitest, Node test, Playwright ; CI couvre Windows / macOS / Linux

## Capacités principales

### Template `code` par défaut (aligné sur OpenCode 2.6.7 P1)

| Catégorie | Capacités |
|---|---|
| Fichiers et patchs | `ls`, `read_file` (2000 lignes / 50 KiB par défaut, lit images/PDF si le modèle prend en charge vision), `write_file`, `edit_file`, `delete_file`, `move_file`, `apply_patch` (ajout/mise à jour/suppression/renommage/commit atomique) |
| Recherche | `glob_search` (limit/hidden/timeout), `grep_search` (regex/littéral/casse/limit/timeout/fichiers cachés/trois modes de sortie) |
| Shell | `run_command`, `run_background_command`, `wait_background_command` ; `workdir` dans l'espace de travail, délais d'expiration, état d'arrière-plan et sortie écrite sur disque ; commandes irréversibles/dynamiques soumises à approbation |
| Planification et interaction | `write_todos`, `ask_user_question`, références de fichiers `@` dans la saisie (plages de lignes `#L10-L20` prises en charge), commandes raccourcies Shell `!`, question annexe `/btw` hors historique, palette de commandes `Ctrl/Cmd+K` ; pièces jointes image (4 max., ≤ 5 Mo chacune, vision du modèle requise) |
| Piloté par les spécifications (SDD) | Commandes slash personnalisées `.freestudio/commands/*.md` dans l'espace de travail (dont `speckit.*` officiels Spec Kit) ; visibles dans le menu `/`, `/help` et la palette de commandes ; lecture de `description` dans le frontmatter, expansion de `$ARGUMENTS` en message utilisateur ordinaire et réutilisation des files/steer et des approbations de permissions existants |
| Instructions et contexte | Chaîne de répertoires globale/espace de travail/parents pour `AGENTS.md`, fallback `CLAUDE.md`, fichiers/glob/`~/`/URL `instructions` des agents, découverte imbriquée à la demande et rechargement à chaud ; budget de contexte, troncature des anciennes sorties d'outils, résumé glissant et `/compact` |
| Skills et extension d'outils | Skills privés par agent (divulgation progressive, exemples de fichiers joints, `autoinvoke`/`disable-model-invocation`), `tools/*.py` `@tool` personnalisés privés par agent, MCP (stdio / HTTP-SSE) |
| Sous-agents et worktrees | Sous-agents intégrés `general` / `explore` et fichiers de configuration Subagent personnalisés ; child sessions en arrière-plan, retour/relance de conversation, limites de concurrence et de profondeur, routage des approbations vers la session principale ; `worktree_create/list/remove` et migration de session |
| Réseau et navigateur | `web_fetch` (HTTP direct + markdown/text/html), `web_search` (DuckDuckGo/Brave/Tavily/SearXNG, clé API chiffrée, limitation de débit, désactivable) ; 15 outils de navigateur couvrant multi-onglets, snapshots, recherche, attente, évaluation, console, réseau, téléversement/téléchargement et trace de performance |
| Snapshots et restauration | Snapshot de fichiers à chaque étape du modèle, `/undo` / `/redo` indépendants (y compris backend blob interne pour espaces de travail non Git), rollback en cas de renvoi après édition et de snapshots Git, reprise à partir d'un checkpoint |

La comparaison détaillée capacité par capacité se trouve dans `COMPAT.md` ; les statuts sont `SAME` / `PARTIAL` / `STRICTER` / `DIFF` / `DEFERRED`.

### Templates d'agent intégrés

| Template | Version | Positionnement et System Prompt par défaut |
|---|---|---|
| `code` | `1.3.0` | Agent de codage par défaut : boucle de codage essentielle, fichiers/recherche/patch/Shell/navigateur/réseau/sous-agents/Worktree ; le Prompt insiste sur vérifier avant de modifier, les changements minimaux, la stratégie de choix des outils, le compte rendu après vérification, les sorties web/outils non fiables, l'impossibilité de contourner les approbations et le workflow Spec Kit `.specify/` |
| `general` | `1.3.0` | Agent polyvalent : questions-réponses quotidiennes, appels d'outils et décomposition de tâches ; le Prompt insiste sur la clarification des ambiguïtés, la planification Todo, la vérification des faits et le résumé de sortie |
| `office` | `1.3.0` | Agent bureautique : documents, feuilles de calcul, présentations et autres fichiers bureautiques ; le Prompt insiste sur la confirmation du format et du public, la protection des fichiers originaux et la vérification de réouverture après génération |
| `research` | `1.3.0` | Agent de recherche : recherche, calcul et travaux liés aux articles ; le Prompt insiste sur la distinction faits/hypothèses, la citation des sources, l'affichage des étapes de calcul et l'interdiction d'inventer des références |

Les templates intégrés sont en lecture seule et versionnés ; ils peuvent être forkés en templates personnalisés ou restaurés à leur configuration par défaut. Chaque agent possède sa propre configuration de modèle, son System Prompt, ses Skills, ses outils personnalisés, ses MCP, ses Subagents et son espace de travail par défaut. Le System Prompt d'un agent est consultable, modifiable et conservé avec un historique de versions (variables comme `{{workspace_path}}` et restauration en un clic prises en charge) ; les agents existants ne sont pas écrasés automatiquement lors d'une mise à jour des templates : il faut « Restaurer la configuration par défaut du template » ou créer un nouvel agent pour utiliser le Prompt `1.3.0`.

### Adaptation Spec Kit (SDD)

- Initialisation du projet avec l'intégration `generic` officielle de GitHub Spec Kit ; les prompts de commandes officiels sont générés tels quels dans `.freestudio/commands/` (`speckit.constitution`, `speckit.specify`, `speckit.clarify`, `speckit.plan`, `speckit.tasks`, `speckit.analyze`, `speckit.checklist`, `speckit.implement`, `speckit.converge`, `speckit.taskstoissues`), **sans réécrire ni tronquer le parcours officiel**.
- `.specify/` fournit les scripts officiels (Python/Bash), les modèles, les workflows et la constitution du projet ; `.specify/memory/constitution.md` dans le dépôt freestudio reste cohérent avec `AGENTS.md` à la racine.
- Activer dans un autre espace de travail :

```bash
specify init . --force --non-interactive \
  --integration generic \
  --script py \
  --integration-options="--commands-dir .freestudio/commands/"
```

- La saisie de `/` permet de choisir dans le menu des commandes comme `/speckit.specify` et de saisir des arguments ; le runtime charge les commandes selon l'espace de travail de la session en cours (y compris les espaces de travail externes et les Git worktrees), développe `$ARGUMENTS`, puis les introduit comme message utilisateur ordinaire dans les flux existants de file/steer, de confirmation des modèles distants et d'approbation des outils.
- Limites actuelles : les boutons de transfert UI `handoffs` du frontmatter des commandes Spec Kit et l'exécution automatique des mandatory hooks des extensions ne sont pas encore connectés ; la commande suivante doit être lancée explicitement par l'utilisateur ou exécutée par la session principale selon l'approbation des permissions.

### Permissions et approbations des outils

- Modèle unifié : règles ordonnées `action + resource + effect` (`allow` / `ask` / `deny`), **la dernière correspondance s'applique** ; sans correspondance ou si l'analyse échoue, valeur par défaut `ask` (échec fermé)
- Trois préréglages : **Standard** (lecture seule dans l'espace de travail, écritures réversibles et Shell démontrablement en lecture seule autorisés automatiquement), **Strict** (tout sauf la lecture seule nécessite une approbation humaine) et **mode libre** (désactivé par défaut ; nécessite un avertissement de risque et une confirmation explicite sur la page des permissions d'outils ; annule toutes les demandes d'approbation tout en conservant les restrictions de fichiers/espace de travail propres aux outils, et chaque appel reste audité)
- Les lignes rouges intégrées ne peuvent être que renforcées et ne peuvent être contournées par un préréglage, une règle utilisateur ou un historique d'approbation : fichiers sensibles, sortie des limites de l'espace de travail, actions irréversibles, commandes Shell dynamiques/inexploitables, etc. (sauf l'exception explicite du mode libre)
- Pas de « toujours autoriser » pour les actions irréversibles, ni d'approbation automatique par le modèle ; options d'approbation : autoriser une fois / toujours autoriser (motif resource étroit uniquement) / refuser (sauf l'exception explicite du mode libre)
- Les Sub Agents n'ont pas de mode de permission indépendant et héritent du préréglage et des règles de la session parente ; les approbations/questions sont toutes routées vers la session principale racine
- Chaque décision de permission est écrite dans un journal d'événements persistant à des fins d'audit, sans divulguer d'identifiants
- Aucun commutateur de mode Plan/Build par défaut ; travail et dialogue réunis dans un seul agent, les limites de capacités étant contrôlées par la politique de permissions des outils

### Modèles et confidentialité

- Premier protocole : **OpenAI-compatible** ; configuration GUI de Base URL, clé API, liste de modèles, longueur du contexte, sortie maximale, capacités tool calling/streaming/vision/raisonnement, intensité de réflexion et paramètres d'échantillonnage avancés (repliés par défaut)
- Prise en charge des valeurs par défaut globales, des recommandations des modèles, des substitutions de modèle au niveau agent/sous-agent/session et des chaînes de modèles fallback
- Chaque fournisseur est explicitement marqué local/distant ; le premier envoi vers un fournisseur distant nécessite une confirmation, mémorisable par agent/fournisseur ; option « autoriser uniquement les modèles locaux » au niveau agent
- **Aucune estimation ni statistique de coût en tokens** : les tokenizers diffèrent selon les fournisseurs et l'erreur d'estimation est importante ; consultez la console du fournisseur pour l'utilisation réelle
- Les identifiants de clé API / Header sont stockés chiffrés et masqués ; les paquets d'agent exportés n'incluent pas les identifiants des fournisseurs

### Stockage, restauration et sauvegarde

- Fichier pointeur : `~/.freestudio.toml` (permissions `0600`, enregistre le répertoire de stockage, l'UUID d'instance, le token d'authentification, host/port du runtime et la date de création)
- Répertoire de stockage par défaut : `~/.freestudio/`
  - `agents/<agent-id>/` : configuration privée de l'agent, Skills, outils personnalisés, Subagents, `default_workspace/`
  - `data/freestudio.db` : base principale SQLite unique (WAL, isolation logique par `agent_id`)
  - `data/snapshots/` : manifestes des snapshots d'étape et blobs adressés par contenu
  - `config/`, `logs/`, `cache/`, `tmp/`
- Toutes les structures persistantes portent `schemaVersion` ; sauvegarde automatique avant mise à jour ; les bases de version supérieure refusent la rétrogradation silencieuse
- Changement de répertoire de stockage pris en charge (vérification des permissions/espace, blocage si des tâches sont en cours, déplacement atomique sur le même système de fichiers ou copie avec vérification entre systèmes de fichiers, redémarrage automatique du runtime)
- Nettoyage et rotation des journaux, chiffrement et audit des identifiants, import/export ZIP des définitions d'agent/migrations complètes
- Stockage compatible S3 et WebDAV pour la sauvegarde/restauration distante (identifiants chiffrés, `logs/`, `cache/`, `tmp/` exclus)
- Gestion centralisée dans la page Paramètres : gestion des modèles, réseau et instructions, sécurité du stockage (changement du répertoire de stockage, nettoyage et sécurité des journaux, sécurité des identifiants, synchronisation et sauvegarde distante)

### Tâches planifiées

- Strictement crontab Linux à cinq champs `minute heure jour mois jour-semaine`, fuseau local ou explicite
- Sémantique du triplet : `cron - ID de l'agent principal (session principale) + Prompt`
- Planificateur intégré permanent dans le runtime ; les tâches manquées sont marquées `missed` et signalées au prochain démarrage ; stratégies de chevauchement skip/queue, nouvelles tentatives limitées, mise en pause après échecs consécutifs et notifications système
- Les Sub Agents ne peuvent pas créer ni lier de tâches planifiées (restriction simultanée au niveau API et par contrainte de base de données)

## Prise en main rapide

### Prérequis

- Node.js ≥ 24, pnpm 12.30.1 (`corepack enable`)
- Python ≥ 3.11, uv
- Windows 10+ / macOS 12+ / distributions Linux courantes, ou navigateur moderne
- Pour construire l'application de bureau Electron, les dépendances Electron de la plateforme correspondante sont nécessaires

### Développement local

```bash
# 1. Installer les dépendances frontend
pnpm install

# 2. Installer les dépendances du runtime Python
cd runtime && uv sync

# 3. Démarrer le runtime local (écoute par défaut sur 127.0.0.1:20001, +1 si le port est occupé)
uv run python -m freestudio_runtime serve --host 127.0.0.1 --port 20001

# 4. Dans un autre terminal, démarrer le frontend Web (Vite)
pnpm --filter @freestudio/web dev
```

Ouvrez l'adresse locale indiquée par le terminal (par défaut `http://127.0.0.1:5173/`). Le mode développement Web lit les informations de connexion du runtime depuis `~/.freestudio.toml`.

Développement de l'application de bureau Electron :

```bash
pnpm --filter @freestudio/web build
pnpm --filter @freestudio/desktop dev
```

### Première utilisation

1. Ouvrez **Paramètres → Gestion des modèles**, sélectionnez un préréglage ou saisissez une Base URL, une clé API et des informations de modèle OpenAI-compatible personnalisées, puis cliquez sur « Tester la connexion »
2. Dans **Agents**, créez un agent et choisissez le template, le modèle LLM et l'espace de travail (espace par défaut ou espace externe)
3. Créez une nouvelle session et saisissez une tâche ; l'agent lit `AGENTS.md` de l'espace de travail et appelle les outils selon les besoins
4. Les actions à haut risque affichent un formulaire d'approbation dans la session ; consultez les politiques de permissions, les identifiants et l'état du stockage dans **Paramètres → Sécurité du stockage**
5. Commandes slash intégrées `/new`, `/stop`, `/compact`, `/model`, `/undo`, `/redo`, `/btw`, `/help`, etc., ainsi que les références de fichiers `@`, les commandes raccourcies Shell `!` et la palette de commandes `Ctrl/Cmd+K`
6. Si l'espace de travail contient `.freestudio/commands` (par exemple après l'initialisation Spec Kit ci-dessus), le menu slash affiche les commandes `/speckit.*` ; saisissez `/speckit.specify description des besoins` pour lancer le parcours SDD

### Construction et empaquetage

```bash
# Construction du frontend + de l'application de bureau Electron
pnpm build

# Linux : préparer le runtime Python autonome, puis empaqueter deb / rpm
./scripts/prepare-linux-runtime.sh
pnpm --filter @freestudio/desktop package:linux

# Windows (PowerShell)
./scripts/prepare-windows-runtime.ps1
pnpm --filter @freestudio/desktop package:win

# macOS
./scripts/prepare-macos-runtime.sh
pnpm --filter @freestudio/desktop package:mac
```

Les artefacts d'empaquetage se trouvent dans `apps/desktop/release/` ; l'application de bureau intègre un runtime Python autonome et Electron Chromium, sans dépendre du Python du système de l'utilisateur. L'hôte de navigateur Electron empaqueté démarre via `--freestudio-browser-host` en réutilisant le Chromium de l'application.

### Tests et vérification du code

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

# Bout en bout (runtime réel + faux modèle local + Playwright)
pnpm test:e2e
```

## Limites explicites et non-objectifs

- **Pas de RAG / recherche vectorielle / Embedding / Reranker / notes** : la recherche de code privilégie `grep`, les expressions régulières et la recherche par mots-clés ; ces méthodes sont peu coûteuses, rapides et compatibles CPU, sans introduire la complexité du parsing de documents, du découpage, des embeddings, du reranking et de la maintenance d'index
- **Pas de statistiques ni d'estimation de coût en tokens** (clause 56)
- **Pas de collaboration multi-utilisateurs en temps réel, de marché public d'extensions ni de service d'hébergement cloud**
- **Non prévu en phase de prototype** : Code Mode (bac à sable JS `execute`), compatibilité avec l'écosystème d'extensions OpenCode, génération multimodale `generate_image`/vidéo, politiques de gestion d'entreprise/MDM, appairage distant complet/Console
- **Limites de protocole** : d'abord uniquement OpenAI-compatible ; les protocoles natifs Anthropic/Gemini seront évalués ultérieurement
- **Limites de plateforme** : la première version se concentre sur Web et Electron GUI ; CLI, PWA mobile responsive et extension VSCode progresseront par jalons ultérieurs avec un sous-ensemble de capacités
- **Limites des extensions Spec Kit** : les commandes principales officielles et les commandes personnalisées `.freestudio/commands` sont adaptées ; les boutons de transfert UI des `handoffs` de commandes et l'exécution automatique des mandatory hooks des extensions ne sont pas encore connectés, la commande suivante doit être lancée explicitement par l'utilisateur
- **Principe des dépendances en amont** : freegraph / freechain sont des dépôts amont indépendants, introduits via des versions verrouillées ; le code source amont n'est pas modifié dans le dépôt freestudio, tout problème est corrigé dans le dépôt amont correspondant puis les versions sont mises à jour

## Feuille de route

- **Terminé** : boucle essentielle v0.1 (Web + Electron GUI, runtime Python, template `code` par défaut) ; sécurité du stockage/sauvegarde synchronisée/tâches planifiées/import-export d'agents ; `0.3.0` achève l'alignement des capacités P1, l'intégration de la page de paramètres, les icônes GitHub et la correction de l'hôte Chromium après empaquetage ; adaptation des commandes officielles Spec Kit SDD et mise à jour des System Prompts des quatre templates en `1.3.0`
- **Jalons suivants** : client CLI officiel, PWA mobile responsive priorisant le portrait, client léger VSCode WebView, README complets en 16 langues, documentation utilisateur chinois/anglais, thèmes et internationalisation, acceptation des versions Windows/macOS/Linux
- **Reporté (P2)** : Code Mode, marché d'extensions/runtime d'extensions, génération d'images/vidéos, politiques de gestion d'entreprise, appairage distant complet/Console

## Documentation associée

| Document | Contenu |
|---|---|
| `COMPAT.md` | Comparaison détaillée du template `code` de freestudio avec OpenCode 2.6.7 et matrice de statuts (avec le journal d'adaptation Spec Kit) |
| `AGENTS.md` | Constitution du projet et principes de développement (chinois simplifié) |
| `harness/reports/spec_kit_integration.md` | Stratégie d'adaptation Spec Kit SDD, mécanisme d'expansion des commandes, contraintes du System Prompt et limites |
| `harness/reports/` | Rapports de recherche et d'acceptation sur l'architecture, le navigateur, les permissions, le stockage, l'empaquetage, les tests, etc. (chinois simplifié) |
| `harness/weekly/` | Chronique hebdomadaire de développement et d'acceptation (chinois simplifié) |
| [`LICENSE`](LICENSE) | Licence MIT |

Projets open source associés :

- [freegraph](https://github.com/yangjiacheng1996/freegraph/blob/main/README.en.md) — runtime de graphe sans dépendance d'exécution tierce (Graph Runtime)
- [freechain](https://github.com/yangjiacheng1996/freechain) — framework d'agents léger construit sur freegraph

## Contribuer

- Lisez d'abord `AGENTS.md` (constitution du projet et principes de développement)
- Respectez les commits conventionnels `feat/fix/docs/chore` et le workflow à trois niveaux de branches (branches courtes auxiliaires → branches de module → branche d'intégration release → main)
- Avant de committer, passez lint, typecheck, les tests unitaires concernés et les tests E2E ; il est interdit de rendre la CI verte en ignorant ou supprimant des tests
- Pour toute modification des permissions, des outils, du stockage, du protocole ou du comportement multiplateforme, mettez à jour `COMPAT.md`, les tests et la documentation sous `harness/`
- Ne copiez pas le code source, les marques ni les éléments protégés par le droit d'auteur d'OpenCode / Cherry Studio / LangChain ou d'autres projets

## License

[MIT](LICENSE) © 2026 杨家成

[Dépôt GitHub](https://github.com/yangjiacheng1996/freestudio)

![freestudio star history](docs/assets/star-history.svg)

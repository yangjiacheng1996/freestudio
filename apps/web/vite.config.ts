import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";

import react from "@vitejs/plugin-react";
import { defineConfig, type Plugin, type ViteDevServer } from "vite";

const WEB_DIR = path.dirname(fileURLToPath(import.meta.url));
const REPO_ROOT = path.resolve(WEB_DIR, "../..");

export const WORKSPACE_SOURCES = [
  {
    name: "@freestudio/core",
    dir: path.resolve(REPO_ROOT, "packages/core/src"),
    entry: path.resolve(REPO_ROOT, "packages/core/src/index.ts"),
  },
  {
    name: "@freestudio/shared",
    dir: path.resolve(REPO_ROOT, "packages/shared/src"),
    entry: path.resolve(REPO_ROOT, "packages/shared/src/index.ts"),
  },
  {
    name: "@freestudio/ui",
    dir: path.resolve(REPO_ROOT, "packages/ui/src"),
    entry: path.resolve(REPO_ROOT, "packages/ui/src/index.tsx"),
  },
] as const;

interface RuntimeConnection {
  baseUrl: string;
  instanceId: string;
  token: string;
}

function parseFlatToml(text: string): Record<string, string> {
  const result: Record<string, string> = {};
  for (const line of text.split(/\r?\n/)) {
    const match = /^\s*([A-Za-z0-9_]+)\s*=\s*"((?:\\.|[^"])*)"\s*$/.exec(line);
    if (!match) {
      continue;
    }
    const key = match[1];
    const raw = match[2];
    if (key === undefined || raw === undefined) {
      continue;
    }
    try {
      result[key] = JSON.parse(`"${raw}"`) as string;
    } catch {
      result[key] = raw.replace(/\\"/g, '"').replace(/\\\\/g, "\\");
    }
  }
  return result;
}

function readDevConnection(): RuntimeConnection | null {
  const configPath = path.join(os.homedir(), ".freestudio.toml");
  if (!fs.existsSync(configPath)) {
    return null;
  }
  const parsed = parseFlatToml(fs.readFileSync(configPath, "utf8"));
  const instanceId = parsed["instance_id"];
  const token = parsed["token"];
  const host = parsed["runtime_host"] ?? "127.0.0.1";
  const port = Number(parsed["runtime_port"] ?? "");
  if (!instanceId || !token || !Number.isInteger(port) || port <= 0) {
    return null;
  }
  return { baseUrl: `http://${host}:${port}`, instanceId, token };
}

function devConnectionPlugin(): Plugin {
  return {
    name: "freestudio-dev-connection",
    apply: "serve",
    configureServer(server) {
      server.middlewares.use((request, response, next) => {
        const pathname = (request.url ?? "").split("?")[0];
        if (pathname !== "/__freestudio/dev-connection") {
          next();
          return;
        }
        if (request.method !== "GET") {
          response.statusCode = 405;
          response.end();
          return;
        }
        const connection = readDevConnection();
        response.setHeader("Content-Type", "application/json; charset=utf-8");
        response.setHeader("Cache-Control", "no-store");
        if (!connection) {
          response.statusCode = 404;
          response.end(JSON.stringify({ error: "runtime connection config not found" }));
          return;
        }
        response.statusCode = 200;
        response.end(JSON.stringify(connection));
      });
    },
  };
}

function isInsideDirectory(file: string, directory: string): boolean {
  return file === directory || file.startsWith(`${directory}${path.sep}`);
}

function workspaceSourceWatchPlugin(): Plugin {
  const trackedDirectories = [
    ...WORKSPACE_SOURCES.map((source) => source.dir),
    path.resolve(WEB_DIR, "src"),
  ];
  const workspaceDirectories = new Set(WORKSPACE_SOURCES.map((source) => source.dir));
  const seenSignatures = new Map<string, string>();

  function isTrackedSource(file: string): boolean {
    return trackedDirectories.some((directory) => isInsideDirectory(file, directory));
  }

  function isWorkspaceSource(file: string): boolean {
    return [...workspaceDirectories].some((directory) => isInsideDirectory(file, directory));
  }

  function invalidateFile(server: ViteDevServer, file: string): void {
    const modules = server.moduleGraph.getModulesByFile(file);
    if (!modules) {
      return;
    }
    for (const module of modules) {
      server.moduleGraph.invalidateModule(module);
    }
  }

  function requestedFile(rawPath: string): string | null {
    if (rawPath.startsWith("/@fs/")) {
      try {
        return path.resolve(decodeURIComponent(rawPath.slice("/@fs".length)));
      } catch {
        return null;
      }
    }
    if (rawPath.startsWith("/src/")) {
      return path.resolve(WEB_DIR, `.${rawPath}`);
    }
    return null;
  }

  return {
    name: "freestudio-workspace-source-watch",
    apply: "serve",
    configureServer(server) {
      for (const directory of trackedDirectories) {
        if (fs.existsSync(directory)) {
          server.watcher.add(directory);
        }
      }

      let reloadTimer: ReturnType<typeof setTimeout> | null = null;
      const scheduleFullReload = (): void => {
        if (reloadTimer !== null) {
          return;
        }
        reloadTimer = setTimeout(() => {
          reloadTimer = null;
          server.ws.send({ type: "full-reload" });
        }, 120);
      };

      const handleWatcherEvent = (file: string): void => {
        const resolved = path.resolve(file);
        if (!isWorkspaceSource(resolved)) {
          return;
        }
        invalidateFile(server, resolved);
        scheduleFullReload();
      };
      server.watcher.on("change", handleWatcherEvent);
      server.watcher.on("add", handleWatcherEvent);
      server.watcher.on("unlink", handleWatcherEvent);

      // Git branch switches/merges can rewrite several files within one
      // watcher debounce window and leave a stale module graph. Compare file
      // signatures on each module request as a second line of defense.
      server.middlewares.use((request, _response, next) => {
        const rawPath = (request.url ?? "").split("?")[0] ?? "";
        const file = requestedFile(rawPath);
        if (file && isTrackedSource(file) && fs.existsSync(file)) {
          try {
            const stat = fs.statSync(file);
            const signature = `${stat.mtimeMs}:${stat.ctimeMs}:${stat.size}`;
            const previous = seenSignatures.get(file);
            if (previous !== undefined && previous !== signature) {
              invalidateFile(server, file);
              if (isWorkspaceSource(file)) {
                scheduleFullReload();
              }
            }
            seenSignatures.set(file, signature);
          } catch {
            // Ignore files removed during a branch switch; Vite reports the
            // missing import itself on the next transform request.
          }
        }
        next();
      });
    },
  };
}

export default defineConfig({
  base: "./",
  plugins: [react(), devConnectionPlugin(), workspaceSourceWatchPlugin()],
  resolve: {
    alias: WORKSPACE_SOURCES.map((source) => ({
      find: new RegExp(`^${source.name.replace("/", "\\/")}$`),
      replacement: source.entry,
    })),
  },
  optimizeDeps: {
    exclude: WORKSPACE_SOURCES.map((source) => source.name),
  },
  server: {
    port: 5173,
    strictPort: true,
  },
});

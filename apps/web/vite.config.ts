import fs from "node:fs";
import os from "node:os";
import path from "node:path";

import react from "@vitejs/plugin-react";
import { defineConfig, type Plugin } from "vite";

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

export default defineConfig({
  base: "./",
  plugins: [react(), devConnectionPlugin()],
  server: {
    port: 5173,
    strictPort: true,
  },
});

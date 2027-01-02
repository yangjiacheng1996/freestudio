import fs from "node:fs";
import path from "node:path";
import type { Page } from "@playwright/test";

import { E2E_HOME, FAKE_MODEL_PORT, RUNTIME_PORT } from "./paths";

interface ConnectionInfo {
  baseUrl: string;
  instanceId: string;
  token: string;
}

export function readConnection(): ConnectionInfo {
  const text = fs.readFileSync(path.join(E2E_HOME, ".freestudio.toml"), "utf8");
  const values: Record<string, string> = {};
  for (const line of text.split(/\r?\n/)) {
    const match = /^([A-Za-z0-9_]+) = (".*")$/.exec(line);
    if (match?.[1] && match[2]) {
      values[match[1]] = JSON.parse(match[2]);
    }
  }
  if (!values.instance_id || !values.token) {
    throw new Error("E2E runtime connection config is incomplete");
  }
  return {
    baseUrl: `http://127.0.0.1:${values.runtime_port ?? RUNTIME_PORT}`,
    instanceId: values.instance_id,
    token: values.token,
  };
}

export async function api<T = any>(path: string, init: RequestInit = {}): Promise<T> {
  const connection = readConnection();
  const response = await fetch(`${connection.baseUrl}/api/v1${path}`, {
    ...init,
    headers: {
      Authorization: `Bearer ${connection.token}`,
      "X-Freestudio-Instance": connection.instanceId,
      ...(init.body ? { "Content-Type": "application/json" } : {}),
      ...init.headers,
    },
  });
  if (!response.ok) {
    throw new Error(`E2E API ${init.method ?? "GET"} ${path} failed: ${response.status} ${await response.text()}`);
  }
  return (await response.json()) as T;
}

export async function resetFakeModel(): Promise<void> {
  const response = await fetch(`http://127.0.0.1:${FAKE_MODEL_PORT}/reset`, { method: "POST" });
  if (!response.ok) {
    throw new Error(`Failed to reset fake model: ${response.status}`);
  }
}

export async function createAgentViaApi(name: string): Promise<{
  agentId: string;
  sessionId: string;
  agentName: string;
  sessionTitle: string;
}> {
  const provider = await api<{ id: string }>("/providers", {
    method: "POST",
    body: JSON.stringify({
      name: `E2E Local ${name}`,
      base_url: `http://127.0.0.1:${FAKE_MODEL_PORT}/v1`,
      is_local: true,
      enabled: true,
    }),
  });
  const model = await api<{ id: string }>(`/providers/${provider.id}/models`, {
    method: "POST",
    body: JSON.stringify({
      provider_id: provider.id,
      model_id: "e2e-model",
      display_name: "E2E Model",
      context_length: 32768,
      max_output: 1024,
      capabilities: { streaming: false, tool_calling: true, vision: false, reasoning: false },
      enabled: true,
    }),
  });
  const agent = await api<{ id: string }>("/agents", {
    method: "POST",
    body: JSON.stringify({ name, template_id: "code", model_pk: model.id, local_only: true }),
  });
  const sessionTitle = `${name} Session`;
  const session = await api<{ id: string }>(`/agents/${agent.id}/sessions`, {
    method: "POST",
    body: JSON.stringify({ title: sessionTitle }),
  });
  return { agentId: agent.id, sessionId: session.id, agentName: name, sessionTitle };
}

export async function connectPage(page: Page): Promise<void> {
  await page.goto("/");
  await page.getByText("已连接", { exact: false }).first().waitFor({ timeout: 30000 });
}

export async function selectAgentAndSession(page: Page, agentName: string, sessionTitle: string): Promise<void> {
  await page.getByRole("button", { name: agentName, exact: false }).first().click();
  await page.getByRole("button", { name: sessionTitle, exact: false }).first().click();
  await page.locator("textarea").last().waitFor();
}

export async function sendPrompt(page: Page, content: string): Promise<void> {
  await page.locator("textarea").last().fill(content);
  await page.getByRole("button", { name: "发送", exact: true }).click();
}

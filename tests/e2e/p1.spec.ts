import fs from "node:fs";
import path from "node:path";
import { expect, test } from "@playwright/test";

import { api, connectPage, createAgentViaApi, resetFakeModel, selectAgentAndSession } from "./helpers";

interface AgentDetail {
  default_workspace_path: string;
}

test.describe.configure({ mode: "serial" });

test("web settings and global AGENTS.md can be configured in the browser", async ({ page }) => {
  await resetFakeModel();
  await connectPage(page);
  await page.getByRole("button", { name: "设置", exact: true }).click();
  await page.getByRole("tab", { name: "联网与指令", exact: true }).click();
  await page.getByRole("heading", { name: "Web 抓取与搜索", exact: true }).waitFor();
  await page.getByRole("combobox", { name: "搜索 Provider", exact: true }).selectOption("brave");
  await page.getByRole("textbox", { name: /API Key/ }).fill("e2e-brave-key");
  await page.getByRole("spinbutton", { name: "默认结果数", exact: true }).fill("7");
  await page.getByRole("button", { name: "保存联网设置", exact: true }).click();
  await page.getByText("联网设置已保存", { exact: false }).first().waitFor();
  await page.getByRole("button", { name: "知道了", exact: true }).click();
  await page
    .locator("textarea")
    .last()
    .fill("E2E 全局指令：保持简洁。");
  await page.getByRole("button", { name: "保存全局 AGENTS.md", exact: true }).click();
  await page.getByText("全局 AGENTS.md 已保存", { exact: false }).first().waitFor();
  const web = await api<{ search_provider: string; search_max_results: number; has_search_api_key: boolean }>(
    "/web",
  );
  expect(web.search_provider).toBe("brave");
  expect(web.search_max_results).toBe(7);
  expect(web.has_search_api_key).toBe(true);
  const instructions = await api<{ content: string }>("/instructions/global");
  expect(instructions.content).toBe("E2E 全局指令：保持简洁。");
});

test("workspace slash commands such as Spec Kit commands load and expand", async ({ page }) => {
  await resetFakeModel();
  const setup = await createAgentViaApi("E2E Workspace Commands");
  const detail = await api<AgentDetail>(`/agents/${setup.agentId}/config`);
  const commandsDir = path.join(detail.default_workspace_path, ".freestudio", "commands");
  fs.mkdirSync(commandsDir, { recursive: true });
  fs.writeFileSync(
    path.join(commandsDir, "speckit.specify.md"),
    "---\n" +
      "description: Create or update the feature specification.\n" +
      "handoffs:\n" +
      "  - label: Plan\n" +
      "    agent: speckit.plan\n" +
      "---\n\n" +
      "## User Input\n\n```text\n$ARGUMENTS\n```\n\n" +
      "Read `.specify/memory/constitution.md` before writing the specification.\n",
    "utf8",
  );
  await connectPage(page);
  await selectAgentAndSession(page, setup.agentName, setup.sessionTitle);

  const composer = page.locator("textarea").last();
  await composer.fill("/speckit");
  const menu = page.getByRole("listbox", { name: "斜杠命令" });
  await menu.waitFor();
  await menu.getByRole("option", { name: /speckit\.specify/ }).click();
  await expect(composer).toHaveValue("/speckit.specify ");
  await composer.fill("/speckit.specify add offline smoke tests");
  await page.getByRole("button", { name: "发送", exact: true }).click();
  await page.getByText("coding completed", { exact: false }).first().waitFor({ timeout: 30000 });

  await expect
    .poll(async () => {
      const messages = await api<Array<{ role: string; content: { text?: string } }>>(
        `/sessions/${setup.sessionId}/messages`,
      );
      return messages.find((message) => message.role === "user")?.content.text ?? "";
    })
    .toContain("add offline smoke tests");
  const messages = await api<Array<{ role: string; content: { text?: string } }>>(
    `/sessions/${setup.sessionId}/messages`,
  );
  const expanded = messages.find((message) => message.role === "user")?.content.text ?? "";
  expect(expanded).toContain(".specify/memory/constitution.md");
  expect(expanded).not.toContain("$ARGUMENTS");
  expect(expanded).not.toContain("handoffs:");
});

test("composer supports shell shortcut, @ file menu and command palette", async ({ page }) => {
  await resetFakeModel();
  const setup = await createAgentViaApi("E2E P1 Composer");
  const detail = await api<AgentDetail>(`/agents/${setup.agentId}/config`);
  const refFile = path.join(detail.default_workspace_path, "ref.txt");
  fs.writeFileSync(refFile, "e2e file reference\n", "utf8");
  await connectPage(page);
  await selectAgentAndSession(page, setup.agentName, setup.sessionTitle);

  const composer = page.locator("textarea").last();
  await composer.fill("!echo e2e-shell-ok");
  await page.getByRole("button", { name: "发送", exact: true }).click();
  await page.getByText("e2e-shell-ok", { exact: false }).first().waitFor({ timeout: 10000 });

  await composer.fill("@ref");
  await page.getByRole("listbox", { name: "工作区文件引用" }).waitFor();
  await page.getByRole("option", { name: /ref\.txt/ }).first().click();
  await expect(composer).toHaveValue(/@\/ref\.txt /);

  await page.getByRole("button", { name: "更多操作", exact: true }).click();
  await page.getByRole("menuitem", { name: /命令面板/ }).click();
  await page.getByRole("dialog", { name: "命令面板" }).waitFor();
  await page.getByLabel("搜索命令", { exact: true }).fill("工作树");
  await page.getByRole("option", { name: /Git 工作树与会话迁移/ }).click();
  await page.getByRole("dialog", { name: "Git 工作树与会话迁移" }).waitFor();
  await page.getByRole("button", { name: "关闭", exact: true }).first().click();
});

import fs from "node:fs";
import path from "node:path";
import { expect, test } from "@playwright/test";

import {
  api,
  connectPage,
  createAgentViaApi,
  resetFakeModel,
  selectAgentAndSession,
  sendPrompt,
} from "./helpers";

test.describe.configure({ mode: "serial" });

interface AgentSummary {
  id: string;
  name: string;
}

interface AgentDetail extends AgentSummary {
  default_workspace_path: string;
}

interface ToolCallResult {
  tool_name: string;
  status: string;
}

test("GUI private model configuration and coding loop", async ({ page }) => {
  await resetFakeModel();
  await connectPage(page);

  await page.getByRole("button", { name: "模型管理", exact: true }).click();
  await page.getByRole("button", { name: "自定义", exact: true }).click();
  await page.getByLabel("名称", { exact: true }).fill("E2E Local");
  await page.getByLabel("Base URL", { exact: true }).fill("http://127.0.0.1:19092/v1");
  await page.getByLabel("本地模型服务").check();
  await page.locator("main").getByRole("button", { name: "添加供应商", exact: true }).click();
  await page.getByText("供应商已保存", { exact: false }).waitFor();

  await page.getByText("手动添加模型", { exact: true }).click();
  await page.getByLabel("模型 ID", { exact: true }).fill("e2e-model");
  await page.getByLabel("显示名称", { exact: true }).fill("E2E Model");
  await page.getByLabel("流式", { exact: true }).uncheck();
  await page.getByLabel("推理", { exact: true }).uncheck();
  await page.locator("main").getByRole("button", { name: "添加模型", exact: true }).click();
  await page.getByText("模型已添加", { exact: false }).waitFor();

  await page.getByRole("button", { name: "智能体", exact: true }).click();
  await page.getByRole("button", { name: "创建 Agent", exact: true }).click();
  await page.getByLabel("Agent 名称", { exact: true }).fill("E2E Coder");
  await page.locator(".model-multiselect-trigger").click();
  await page
    .locator(".model-option")
    .filter({ hasText: "E2E Model" })
    .locator("input[type=checkbox]")
    .check();
  await page.locator(".model-multiselect-trigger").click();
  await page.getByLabel("仅允许本地模型（禁止把对话与工具结果发送到远程 Provider）").check();
  await page.getByRole("button", { name: "创建", exact: true }).click();
  await page.getByRole("button", { name: "新建会话", exact: true }).last().click();
  await page.locator("textarea").last().waitFor();

  await sendPrompt(page, "normal coding");
  const agents = await api<AgentSummary[]>("/agents");
  const agent = agents.find((item) => item.name === "E2E Coder");
  if (!agent) {
    throw new Error("E2E Coder was not created");
  }
  const detail = await api<AgentDetail>(`/agents/${agent.id}/config`);
  const outputFile = path.join(detail.default_workspace_path, "hello.txt");
  await expect.poll(() => fs.existsSync(outputFile), { timeout: 30000 }).toBe(true);
  await expect(fs.readFileSync(outputFile, "utf8")).toBe("hello from e2e");
  await page.getByText("coding completed", { exact: false }).waitFor();
});

test("tool approval requires human confirmation", async ({ page }) => {
  await resetFakeModel();
  const setup = await createAgentViaApi("E2E Approval");
  await connectPage(page);
  await selectAgentAndSession(page, setup.agentName, setup.sessionTitle);
  await sendPrompt(page, "approval");
  await page.getByText("工具调用审批", { exact: false }).first().waitFor();
  await page.getByRole("button", { name: "允许一次", exact: false }).click();
  await page.getByRole("button", { name: "提交审批", exact: true }).click();
  await page.getByText("approval completed", { exact: false }).waitFor();
});

test("reopen session restores tool result", async ({ page }) => {
  await resetFakeModel();
  const setup = await createAgentViaApi("E2E Recovery");
  await connectPage(page);
  await selectAgentAndSession(page, setup.agentName, setup.sessionTitle);
  await sendPrompt(page, "recover");

  await expect
    .poll(async () => {
      const calls = await api<ToolCallResult[]>(`/sessions/${setup.sessionId}/tool-calls`);
      return calls.some((call) => call.tool_name === "run_command" && call.status === "completed");
    }, { timeout: 30000 })
    .toBe(true);
  await api(`/sessions/${setup.sessionId}/interrupt`, { method: "POST" });

  await page.reload();
  await connectPage(page);
  await selectAgentAndSession(page, setup.agentName, setup.sessionTitle);
  const runCommandCard = page
    .locator("details.tool-call-card")
    .filter({ hasText: "run_command" })
    .first();
  await runCommandCard.locator(":scope > summary").click();
  await runCommandCard.getByText("hello from e2e", { exact: false }).waitFor({ state: "visible" });
});

test("subagent delegation creates a child session", async ({ page }) => {
  await resetFakeModel();
  const setup = await createAgentViaApi("E2E Subagent");
  await connectPage(page);
  await selectAgentAndSession(page, setup.agentName, setup.sessionTitle);
  await sendPrompt(page, "subagent");
  await page.getByText("subagent completed", { exact: false }).first().waitFor();
  await expect
    .poll(async () => {
      const children = await api<unknown[]>(`/sessions/${setup.sessionId}/children`);
      return children.length;
    }, { timeout: 30000 })
    .toBe(1);
  await page.getByText("E2E child", { exact: false }).first().waitFor();
});

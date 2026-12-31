import { readFileSync } from "node:fs";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import type { ModelApiModel } from "@freestudio/core";

import { FallbackModelOrder } from "../src/FallbackModelOrder";

function model(id: string, displayName: string): ModelApiModel {
  return {
    id,
    provider_id: "provider-1",
    model_id: id,
    display_name: displayName,
    context_length: 32768,
    max_output: null,
    capabilities: {},
    reasoning_efforts: [],
    default_reasoning_effort: null,
    settings: {},
    enabled: true,
    created_at: "2026-01-01T00:00:00Z",
    updated_at: "2026-01-01T00:00:00Z",
  };
}

describe("fallback model order", () => {
  it("labels primary and backup models instead of ambiguous numeric badges", () => {
    const html = renderToStaticMarkup(
      FallbackModelOrder({
        models: [model("primary", "DeepSeek-Flash"), model("backup-a", "MiniMax-M4"), model("backup-b", "Qwen")],
        selectedModelPks: ["primary", "backup-a", "backup-b"],
        defaultModelPk: "primary",
        fallbackModelPks: ["primary", "backup-b", "backup-a"],
        onChange: () => undefined,
      }),
    );

    expect(html).toContain("主模型");
    expect(html).toContain("备用模型 1");
    expect(html).toContain("备用模型 2");
    expect(html).not.toContain("#1");
    expect(html).not.toContain("#2");
    expect(html.indexOf("Qwen")).toBeLessThan(html.indexOf("MiniMax-M4"));
    expect(html).toContain("fallback-model-actions");
    expect(html).toContain("主模型不参与备用顺序");
  });

  it("uses larger aligned controls and explicit role styles", () => {
    const css = readFileSync(new URL("../src/styles.css", import.meta.url), "utf8");
    expect(css).toContain("grid-template-columns: minmax(0, 1fr) auto auto");
    expect(css).toContain(".fallback-model-role.primary");
    expect(css).toContain(".fallback-model-role.backup");
    expect(css).toContain("width: 2.5rem");
    expect(css).toContain("height: 2.5rem");
  });
});

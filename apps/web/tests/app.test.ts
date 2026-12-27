import { describe, expect, it } from "vitest";

import { API_PROTOCOL_VERSION } from "@freestudio/shared";

import viteConfig, { WORKSPACE_SOURCES } from "../vite.config";

describe("web scaffold", () => {
  it("shares the protocol version with the runtime contract", () => {
    expect(API_PROTOCOL_VERSION).toBe(1);
  });

  it("uses relative asset paths so Electron can load the UI over file://", () => {
    expect(viteConfig.base).toBe("./");
  });

  it("loads workspace packages from source instead of stale Vite prebundle caches", () => {
    const workspaceNames = WORKSPACE_SOURCES.map((source) => source.name);
    expect(workspaceNames).toEqual([
      "@freestudio/core",
      "@freestudio/shared",
      "@freestudio/ui",
    ]);
    expect(viteConfig.optimizeDeps?.exclude).toEqual(
      expect.arrayContaining(workspaceNames),
    );
    const aliases = (viteConfig.resolve?.alias ?? []) as Array<{
      find: RegExp | string;
      replacement: string;
    }>;
    for (const source of WORKSPACE_SOURCES) {
      expect(
        aliases.some(
          (alias) => alias.find instanceof RegExp && alias.find.test(source.name),
        ),
      ).toBe(true);
    }
    const pluginNames = (viteConfig.plugins ?? []).flat().map((plugin) => {
      if (plugin && typeof plugin === "object" && "name" in plugin) {
        return String(plugin.name);
      }
      return "";
    });
    expect(pluginNames).toContain("freestudio-workspace-source-watch");
  });
});

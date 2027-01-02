import { readFileSync } from "node:fs";

import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import { ProviderLogo } from "../src/ProviderLogo";

describe("provider logo", () => {
  it("renders a custom provider fallback at the requested size", () => {
    const html = renderToStaticMarkup(ProviderLogo({ name: "Strata", size: 24 }));
    expect(html).toContain("provider-logo-fallback");
    expect(html).toContain(">S</span>");
    expect(html).toContain("width:24px");
    expect(html).toContain("height:24px");
  });

  it("keeps fallback logos out of the flexible provider-name layout", () => {
    const css = readFileSync(new URL("../src/styles.css", import.meta.url), "utf8");
    expect(css).toContain(".provider-sidebar-list .list-item .provider-logo");
    expect(css).toContain(".provider-sidebar-list .list-item .provider-name");
    expect(css).not.toContain(".provider-sidebar-list .list-item span {");
  });
});

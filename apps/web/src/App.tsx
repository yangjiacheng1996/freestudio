import { runtimeProtocolVersion } from "@freestudio/core";
import { StudioShell } from "@freestudio/ui";
import type { ReactElement } from "react";

export function App(): ReactElement {
  return (
    <div className="app">
      <header>
        <h1>freestudio</h1>
        <span>protocol v{runtimeProtocolVersion()}</span>
      </header>
      <StudioShell />
    </div>
  );
}

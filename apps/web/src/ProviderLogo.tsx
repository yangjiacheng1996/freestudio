import type { ReactElement } from "react";

import { findPresetByBaseUrl, type ProviderPreset } from "./providerPresets";

interface ProviderLogoProps {
  preset?: ProviderPreset;
  name?: string;
  baseUrl?: string;
  size?: number;
}

export function ProviderLogo({
  preset,
  name = "",
  baseUrl = "",
  size = 24,
}: ProviderLogoProps): ReactElement {
  const resolved = preset ?? findPresetByBaseUrl(baseUrl);
  if (resolved) {
    return (
      <img
        className="provider-logo"
        src={resolved.logo}
        alt={`${resolved.name} Logo`}
        width={size}
        height={size}
      />
    );
  }
  const label = (name.trim()[0] ?? "?").toUpperCase();
  return (
    <span
      className="provider-logo provider-logo-fallback"
      style={{ width: size, height: size, fontSize: Math.max(10, size * 0.48) }}
      aria-hidden="true"
    >
      {label}
    </span>
  );
}

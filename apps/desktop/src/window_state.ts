import fs from "node:fs";
import path from "node:path";

export interface WindowState {
  width: number;
  height: number;
  x?: number | undefined;
  y?: number | undefined;
  maximized: boolean;
}

export const DEFAULT_WINDOW_STATE: WindowState = {
  width: 1280,
  height: 800,
  maximized: false,
};

function integerInRange(value: unknown, fallback: number, minimum: number, maximum: number): number {
  return typeof value === "number" && Number.isFinite(value)
    ? Math.min(maximum, Math.max(minimum, Math.trunc(value)))
    : fallback;
}

function optionalCoordinate(value: unknown): number | undefined {
  return typeof value === "number" && Number.isFinite(value) ? Math.trunc(value) : undefined;
}

export function normalizeWindowState(value: unknown): WindowState {
  if (!value || typeof value !== "object") {
    return { ...DEFAULT_WINDOW_STATE };
  }
  const candidate = value as Record<string, unknown>;
  return {
    width: integerInRange(candidate.width, DEFAULT_WINDOW_STATE.width, 400, 3840),
    height: integerInRange(candidate.height, DEFAULT_WINDOW_STATE.height, 300, 2160),
    x: optionalCoordinate(candidate.x),
    y: optionalCoordinate(candidate.y),
    maximized: candidate.maximized === true,
  };
}

export function loadWindowState(filePath: string): WindowState {
  try {
    return normalizeWindowState(JSON.parse(fs.readFileSync(filePath, "utf8")));
  } catch {
    return { ...DEFAULT_WINDOW_STATE };
  }
}

export function saveWindowState(filePath: string, state: WindowState): void {
  const normalized = normalizeWindowState(state);
  fs.mkdirSync(path.dirname(filePath), { recursive: true });
  const temporary = path.join(
    path.dirname(filePath),
    `.${path.basename(filePath)}.${process.pid}.tmp`,
  );
  fs.writeFileSync(temporary, `${JSON.stringify(normalized, null, 2)}\n`, {
    encoding: "utf8",
    mode: 0o600,
  });
  fs.renameSync(temporary, filePath);
}

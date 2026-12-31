import { spawn, type ChildProcess } from "node:child_process";

export function startProcess(
  command: string,
  args: string[],
  cwd: string,
  env: NodeJS.ProcessEnv,
  stdio: "ignore" | "inherit" = "ignore",
): ChildProcess {
  return spawn(command, args, {
    cwd,
    env,
    detached: process.platform !== "win32",
    stdio,
  });
}

export function stopProcess(pid: number): void {
  if (process.platform === "win32") {
    spawn("taskkill", ["/pid", String(pid), "/T", "/F"], { stdio: "ignore" });
    return;
  }
  try {
    process.kill(-pid, "SIGTERM");
  } catch {
    try {
      process.kill(pid, "SIGTERM");
    } catch {
      // The process may already have exited.
    }
  }
}

export function delay(milliseconds: number): Promise<void> {
  return new Promise((resolve) => setTimeout(resolve, milliseconds));
}

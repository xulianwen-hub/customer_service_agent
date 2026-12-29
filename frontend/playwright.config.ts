import fs from "node:fs";
import path from "node:path";

import { defineConfig } from "@playwright/test";

const repoRoot = process.env.E2E_PROJECT_ROOT
  ? path.resolve(process.env.E2E_PROJECT_ROOT)
  : path.resolve(process.cwd(), "..");
const port = Number(process.env.E2E_PORT ?? "8011");

function resolvePython(): string {
  if (process.env.E2E_PYTHON) {
    return process.env.E2E_PYTHON;
  }
  const candidates = [
    path.join(repoRoot, ".venv", "Scripts", "python.exe"),
    path.join(repoRoot, ".venv", "bin", "python"),
  ];
  return candidates.find((candidate) => fs.existsSync(candidate)) ?? "python";
}

export default defineConfig({
  testDir: "./e2e",
  fullyParallel: false,
  workers: 1,
  timeout: 60_000,
  expect: { timeout: 10_000 },
  reporter: [["list"]],
  use: {
    baseURL: `http://127.0.0.1:${port}`,
    channel: process.env.PLAYWRIGHT_CHANNEL ?? "chrome",
    headless: true,
    trace: "retain-on-failure",
    screenshot: "only-on-failure",
  },
  webServer: {
    command: `"${resolvePython()}" "${path.join(repoRoot, "scripts", "e2e_server.py")}"`,
    url: `http://127.0.0.1:${port}/health`,
    timeout: 120_000,
    reuseExistingServer: false,
    env: {
      E2E_PORT: String(port),
    },
  },
});

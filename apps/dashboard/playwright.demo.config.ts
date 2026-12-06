import { defineConfig, devices } from "@playwright/test";
import { fileURLToPath } from "node:url";

const requestedPort = Number(process.env.RISKGRAPH_DASHBOARD_PORT ?? "5173");
if (
  !Number.isInteger(requestedPort) ||
  requestedPort < 1 ||
  requestedPort > 65535
)
  throw new Error("RISKGRAPH_DASHBOARD_PORT must be a valid TCP port");
const dashboardPort = String(requestedPort);
const dashboardUrl = `http://127.0.0.1:${dashboardPort}`;

export default defineConfig({
  testDir: "./e2e",
  testMatch: "demo-recording.demo.ts",
  fullyParallel: false,
  workers: 1,
  retries: 0,
  reporter: "list",
  outputDir: fileURLToPath(
    new URL("../../dist/demo-recording", import.meta.url),
  ),
  use: {
    baseURL: dashboardUrl,
    viewport: { width: 1280, height: 720 },
    trace: "off",
    video: { mode: "on", size: { width: 1280, height: 720 } },
  },
  projects: [{ name: "chromium", use: { ...devices["Desktop Chrome"] } }],
  webServer: {
    command: `npm run dev -- --host 127.0.0.1 --port ${dashboardPort}`,
    url: dashboardUrl,
    reuseExistingServer: false,
  },
});

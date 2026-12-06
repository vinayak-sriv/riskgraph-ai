import { defineConfig, devices } from "@playwright/test";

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
  // The suite shares one Vite development server. Serial browser execution keeps
  // route transitions deterministic on resource-constrained demo/CI hosts.
  fullyParallel: false,
  workers: 1,
  retries: process.env.CI ? 1 : 0,
  reporter: process.env.CI ? "github" : "list",
  use: {
    baseURL: dashboardUrl,
    trace: "retain-on-failure",
  },
  projects: [{ name: "chromium", use: { ...devices["Desktop Chrome"] } }],
  webServer: {
    command: `npm run dev -- --host 127.0.0.1 --port ${dashboardPort}`,
    url: dashboardUrl,
    reuseExistingServer: !process.env.CI,
  },
});

import { defineConfig, devices } from "@playwright/test";

const PORT = 3106;

/** Runs against a REAL live FastAPI + SQLite backend on http://127.0.0.1:8000. */
export default defineConfig({
  testDir: "./tests/live",
  forbidOnly: Boolean(process.env.CI),
  retries: process.env.CI ? 1 : 0,
  reporter: process.env.CI ? [["github"], ["list"]] : "list",
  use: { baseURL: `http://127.0.0.1:${PORT}`, trace: "retain-on-failure" },
  projects: [{ name: "live-desktop", use: { ...devices["Desktop Chrome"] } }],
  webServer: {
    command: `npm run build && npx next start --port ${PORT}`,
    url: `http://127.0.0.1:${PORT}`,
    env: {
      NEXT_PUBLIC_DEMO_SNAPSHOT: "false",
      NEXT_PUBLIC_API_BASE_URL: "http://127.0.0.1:8000",
      NEXT_TELEMETRY_DISABLED: "1",
    },
    timeout: 180_000,
    reuseExistingServer: false,
  },
});

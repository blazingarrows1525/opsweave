import { defineConfig, devices } from "@playwright/test";

const PORT = 3105;

/** Runs against a production build in static-snapshot mode, so no backend is needed. */
export default defineConfig({
  testDir: "./tests/e2e",
  forbidOnly: Boolean(process.env.CI),
  retries: process.env.CI ? 1 : 0,
  reporter: process.env.CI ? [["github"], ["list"]] : "list",
  use: { baseURL: `http://127.0.0.1:${PORT}`, trace: "retain-on-failure" },
  projects: [
    { name: "desktop", use: { ...devices["Desktop Chrome"] } },
    { name: "mobile", use: { ...devices["Pixel 7"] } },
  ],
  webServer: {
    command: `npm run build && npx next start --port ${PORT}`,
    url: `http://127.0.0.1:${PORT}`,
    env: { NEXT_PUBLIC_DEMO_SNAPSHOT: "true", NEXT_TELEMETRY_DISABLED: "1" },
    timeout: 180_000,
    reuseExistingServer: false,
  },
});

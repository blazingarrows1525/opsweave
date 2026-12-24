import { defineConfig, devices } from "@playwright/test";

const PORT = 3105;

/**
 * Runs the public demo as its visitors get it: built without settings and opened under an address
 * that is not this computer's, which is how the app knows that it has no backend. Browsers send
 * every name that ends in .localhost to this computer.
 */
export default defineConfig({
  testDir: "./tests/e2e",
  forbidOnly: Boolean(process.env.CI),
  retries: process.env.CI ? 1 : 0,
  reporter: process.env.CI ? [["github"], ["list"]] : "list",
  use: { baseURL: `http://opsweave.localhost:${PORT}`, trace: "retain-on-failure" },
  projects: [
    { name: "desktop", use: { ...devices["Desktop Chrome"] } },
    { name: "mobile", use: { ...devices["Pixel 7"] } },
  ],
  webServer: {
    command: `npm run build && npx next start --port ${PORT}`,
    url: `http://127.0.0.1:${PORT}`,
    env: { NEXT_PUBLIC_DEMO_SNAPSHOT: "", NEXT_PUBLIC_API_BASE_URL: "", NEXT_TELEMETRY_DISABLED: "1" },
    timeout: 180_000,
    reuseExistingServer: false,
  },
});

import { defineConfig, devices } from "@playwright/test";

// Starts the real FastAPI app on CPU test stubs (no GPU, no models) and the production Next build, then drives them in a browser.
// Locally: `npm run build && npm run e2e`. Set PW_CHROME=/path/to/chrome to use an installed browser instead of Playwright's.
const exe = process.env.PW_CHROME;
export default defineConfig({
  testDir: "./e2e",
  timeout: 60_000,
  expect: { timeout: 10_000 },
  fullyParallel: false,
  workers: 1,
  reporter: process.env.CI ? [["list"], ["html", { open: "never" }]] : "list",
  use: { baseURL: "http://127.0.0.1:3000", trace: "retain-on-failure", launchOptions: exe ? { executablePath: exe } : {} },
  projects: [
    { name: "desktop", testIgnore: /mobile\.spec\.ts/, use: { ...devices["Desktop Chrome"], viewport: { width: 1280, height: 900 } } },
    { name: "mobile", testMatch: /mobile\.spec\.ts/, use: { ...devices["Pixel 5"], viewport: { width: 375, height: 800 } } },
  ],
  webServer: [
    { command: "python ../tests/dev_stub_server.py 8000", url: "http://127.0.0.1:8000/api/health", reuseExistingServer: false, timeout: 60_000, env: { STUB_JUDGE: "1" } },
    { command: "npm run start", url: "http://127.0.0.1:3000", reuseExistingServer: !process.env.CI, timeout: 60_000 },
  ],
});

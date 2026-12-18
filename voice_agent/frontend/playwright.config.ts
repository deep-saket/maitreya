import { defineConfig } from "@playwright/test";
export default defineConfig({
  testDir: "./e2e",
  use: {
    launchOptions: {
      args: [
        "--use-fake-device-for-media-stream",
        "--use-fake-ui-for-media-stream",
      ],
    },
    baseURL: "http://127.0.0.1:8011",
    viewport: { width: 1440, height: 1000 },
  },
  workers: 1,
  webServer: {
    command:
      "PYTHONPATH=../src:../tests $(cd ../.. && pwd)/.venv/bin/python -m uvicorn fixture_server:app --host 127.0.0.1 --port 8011",
    url: "http://127.0.0.1:8011/api/v1/health",
    reuseExistingServer: false,
  },
  reporter: "list",
});

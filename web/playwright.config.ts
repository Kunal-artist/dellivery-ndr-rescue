import { defineConfig } from '@playwright/test';

export default defineConfig({
  testDir: 'tests',
  workers: 1,
  timeout: 60000,
  retries: 0,
  reporter: 'list',
  use: {
    baseURL: 'http://127.0.0.1:8096',
    channel: process.env.CHROME_CHANNEL || undefined,
    viewport: { width: 1536, height: 1024 },
  },
  webServer: {
    command:
      'python -m uvicorn app.main:create_app --factory --host 127.0.0.1 --port 8096 --no-access-log',
    cwd: '..',
    env: {
      RESCUE_HOME: '.local/e2e-' + Date.now(),
      TMS_API_KEY: '',
      GEMINI_API_KEY: '',
      ENABLE_EVAL: 'false',
      OPS_TOKEN: '',
    },
    url: 'http://127.0.0.1:8096/healthz',
    timeout: 30000,
  },
});

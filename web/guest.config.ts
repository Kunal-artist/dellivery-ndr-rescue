import { defineConfig } from '@playwright/test';

const hosted = process.env.DEMO_ORIGIN;
const baseURL = hosted || 'http://127.0.0.1:8097';
export default defineConfig({
  testDir: 'guest',
  outputDir: 'test-results/demo',
  workers: 1,
  timeout: 120000,
  expect: { timeout: 12000 },
  reporter: 'list',
  use: {
    baseURL,
    channel: process.env.CHROME_CHANNEL || undefined,
    viewport: { width: 1440, height: 920 },
  },
  webServer: hosted
    ? undefined
    : {
        command:
          'python -m uvicorn app.main:create_app --factory --host 127.0.0.1 --port 8097 --no-access-log',
        cwd: '..',
        env: {
          RESCUE_HOME: '.local/guest-' + Date.now(),
          OPS_TOKEN: 'test-only-isolated-operator',
          ENABLE_EVAL: 'true',
          TMS_API_KEY: '',
          GEMINI_API_KEY: '',
          ENABLE_VOICE: 'true',
          PUBLIC_DEMO: 'true',
          TELEGRAM_BOT_USERNAME: 'NdrExampleBot',
          TELEGRAM_BOT_TOKEN: '12345:' + 'X'.repeat(35),
        },
        url: baseURL + '/healthz',
        timeout: 90000,
      },
});

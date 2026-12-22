import { defineConfig } from '@playwright/test';

const scale = process.env.DESK_SCALE === '1';

export default defineConfig({
  testDir: scale ? 'scale' : 'tests',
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
    command: scale
      ? 'python -m scripts.scale_desk'
      : 'python -m uvicorn app.main:create_app --factory --host 127.0.0.1 --port 8096 --no-access-log --timeout-keep-alive 1 --timeout-graceful-shutdown 5',
    cwd: '..',
    env: {
      RESCUE_HOME: '.local/e2e-' + Date.now(),
      TMS_API_KEY: '',
      GEMINI_API_KEY: '',
      ENABLE_EVAL: 'false',
      ENABLE_VOICE: 'true',
      VOICE_TRIAL_AWB: '',
      OPS_TOKEN: '',
    },
    url: 'http://127.0.0.1:8096/healthz',
    timeout: scale ? 420000 : 90000,
  },
});

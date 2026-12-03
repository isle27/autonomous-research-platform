import { defineConfig } from '@playwright/test'

export default defineConfig({
  testDir: './e2e',
  fullyParallel: false,
  workers: 1,
  use: {
    baseURL: 'http://localhost:5186',
    viewport: { width: 1440, height: 950 },
    launchOptions: process.env.AXIOM_BROWSER_PATH ? { executablePath: process.env.AXIOM_BROWSER_PATH } : {},
    screenshot: 'only-on-failure',
  },
  webServer: {
    command: process.env.AXIOM_TEST_DIST ? 'npm exec vite -- preview --host localhost --port 5186 --strictPort'
      : 'npm run dev -- --host localhost --port 5186 --strictPort',
    url: 'http://localhost:5186',
    env: { VITE_API_URL: 'http://localhost:8000', VITE_DESIGN_PREVIEW: '0' },
    reuseExistingServer: false,
  },
})


import { defineConfig } from '@playwright/test'

export default defineConfig({
  timeout: 170_000,
  expect: { timeout: 15_000 }, // Pages behind the tunnel can take seconds on a slow connection.
  use: {
    channel: 'msedge',
    actionTimeout: 8_000,
    // Headless Edge kills its own fake camera when the GPU is on.
    launchOptions: { args: ['--use-fake-device-for-media-stream', '--use-fake-ui-for-media-stream', '--disable-gpu'] },
  },
})

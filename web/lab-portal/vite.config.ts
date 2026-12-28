import { defineConfig } from 'vitest/config'
import react from '@vitejs/plugin-react'
import sharedInputs from './shared-inputs.json'
import { DEMO_LINK_POLICY } from './src/lib/linkPolicy'

// Served by the site gateway under /lab/; all public API calls go to the
// same-origin route /api/v2/lab/platform. The base path is intentionally a
// constant so the built asset URLs and the router basename agree.
export default defineConfig({
  base: '/lab/',
  plugins: [react()],
  build: {
    outDir: 'dist',
    sourcemap: true,
    // Admin, request and environment routes load on demand. A single small
    // stylesheet preserves the cascade across direct links and navigation.
    cssCodeSplit: false,
    rollupOptions: {
      output: {
        manualChunks: {
          react: ['react', 'react-dom', 'react-router-dom'],
        },
      },
    },
  },
  server: {
    host: '127.0.0.1',
    port: 5173,
    fs: { allow: ['.', ...sharedInputs.map(file => '../../' + file)] },
  },
  preview: {
    host: '127.0.0.1',
    port: 4173,
  },
  test: {
    environment: 'jsdom',
    // Always use the synthetic workspace hosts in unit tests, even when
    // this shell also builds the portal. HTTP suites pass LAB_PORTAL_LIVE_*
    // explicitly. This test option never affects the bundle.
    env: {
      VITE_CODER_ACCESS_URL: DEMO_LINK_POLICY.accessUrl,
      VITE_CODER_APP_HOSTNAME: DEMO_LINK_POLICY.appHostname,
    },
    globals: true,
    setupFiles: ['src/tests/setup.ts'],
    include: ['src/**/*.test.{ts,tsx}'],
    restoreMocks: true,
  },
})

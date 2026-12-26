import { defineConfig } from 'vitest/config'
import react from '@vitejs/plugin-react'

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
    fs: { allow: ['.', '../../services/lab-runtime/internal/training/examples',
      '../../services/lab-policy/internal/model/student_access.json'] },
  },
  preview: {
    host: '127.0.0.1',
    port: 4173,
  },
  test: {
    environment: 'jsdom',
    globals: true,
    setupFiles: ['src/tests/setup.ts'],
    include: ['src/**/*.test.{ts,tsx}'],
    restoreMocks: true,
  },
})

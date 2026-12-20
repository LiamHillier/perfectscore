import { fileURLToPath, URL } from 'node:url'

import tailwindcss from '@tailwindcss/vite'
import { tanstackRouter } from '@tanstack/router-plugin/vite'
import react from '@vitejs/plugin-react'
import { defineConfig } from 'vitest/config'

export default defineConfig({
  plugins: [
    // Must run before the React plugin, so route files are transformed first. It writes
    // src/routeTree.gen.ts, which is committed and never edited by hand.
    tanstackRouter({ target: 'react' }),
    react(),
    tailwindcss(),
  ],
  resolve: { alias: { '@': fileURLToPath(new URL('./src', import.meta.url)) } },
  server: {
    port: 5173,
    // The browser talks to one origin: /api goes to `outreach serve`.
    proxy: { '/api': { target: 'http://127.0.0.1:8000' } },
  },
  // The built files are committed, and `outreach serve` serves them.
  build: { sourcemap: false },
  test: {
    environment: 'jsdom',
    setupFiles: ['./src/test/setup.ts'],
    include: ['src/**/*.test.{ts,tsx}'],
    css: false,
    // Node's fetch needs an absolute URL; tests stub `fetch` and answer by path.
    env: { VITE_API_URL: 'http://api.test' },
  },
})

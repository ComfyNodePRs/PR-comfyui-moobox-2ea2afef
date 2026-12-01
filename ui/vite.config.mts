import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'
import tailwindcss from '@tailwindcss/vite'
import { execSync } from 'node:child_process'
import { resolve } from 'path'

// Backend that `bun run dev` proxies API and media requests to.
const BACKEND = process.env.LM_BACKEND ?? 'http://127.0.0.1:8188'

// Stamp compiled into the bundle (Settings > About): when it was built and from which commit, so a stale ui/dist
// shows next to the backend version.
function buildStamp(): string {
  const day = new Date().toISOString().slice(0, 16).replace('T', ' ')
  try {
    return `${day} UTC, ${execSync('git rev-parse --short HEAD', { cwd: __dirname, stdio: ['ignore', 'pipe', 'ignore'] }).toString().trim()}`
  } catch {
    return `${day} UTC`
  }
}

export default defineConfig(({ command }) => ({
  define: { __LM_UI_BUILD__: JSON.stringify(buildStamp()) },
  // Tailwind v4 compiles src/styles/main.css at build time (no runtime, no CDN).
  plugins: [vue(), tailwindcss()],
  // Production build uses a relative base: the backend injects a relative
  // <base href> into index.html (manager/core/ui_files.py), so the same
  // committed dist works at /lm-ui/ behind any reverse-proxy prefix.
  // The dev server mirrors the production mount path.
  base: command === 'build' ? './' : '/lm-ui/',
  resolve: {
    alias: {
      '@': resolve(__dirname, './src'),
    },
  },
  server: {
    port: 5174,
    proxy: {
      '/api': { target: BACKEND, changeOrigin: true },
      '/example_images_static': { target: BACKEND, changeOrigin: true },
      '/lm-ui/user-themes': { target: BACKEND, changeOrigin: true },
    },
  },
  build: {
    outDir: 'dist',
    emptyOutDir: true,
    sourcemap: false,
    target: 'es2020',
    chunkSizeWarningLimit: 300,
  },
}))

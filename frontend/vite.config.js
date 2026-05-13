import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// https://vite.dev/config/
export default defineConfig({
  plugins: [react()],
  server: {
    // Proxy API and WebSocket requests to the backend during development.
    // This lets the frontend use relative URLs like /api/agents and /ws/dashboard
    // instead of hardcoding http://127.0.0.1:8000 everywhere.
    proxy: {
      '/api': {
        target: 'http://127.0.0.1:8000',
        changeOrigin: true,
      },
      '/ws': {
        target: 'http://127.0.0.1:8000',
        ws: true,
        changeOrigin: true,
        timeout: 86400000,     // 24 hours — keep the WebSocket alive
        proxyTimeout: 86400000,
      },
    },
  },
  build: {
    // Output the production build into dist/ for nginx to serve
    outDir: 'dist',
    sourcemap: false,
  },
})

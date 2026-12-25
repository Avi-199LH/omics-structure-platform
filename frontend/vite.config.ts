import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    // Dev-only proxy: the browser talks to /api on its own origin, and Vite
    // forwards to FastAPI. This keeps the API base URL identical in
    // development and production, so there is no environment-specific code.
    proxy: {
      '/api': { target: 'http://localhost:8000', changeOrigin: true },
    },
  },
})

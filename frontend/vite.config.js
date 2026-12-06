import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    // Forward API calls to FastAPI (port 8000, PORT in backend/.env) during development; same origin, so the session cookie just works (avoids CORS hassle).
    proxy: {
      '/api': 'http://localhost:8000',
    },
  },
})

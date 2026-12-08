import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    // Listen on the Wi-Fi network too, so phones can open table QR codes (npm run dev prints the Network URL).
    host: true,
    // Forward API calls to FastAPI (port 8000, PORT in backend/.env) during development; same origin, so the session cookie just works (avoids CORS hassle).
    proxy: {
      '/api': {
        target: process.env.VITE_API_PROXY || 'http://localhost:8000',
        // Keep the browser's Host (e.g. 192.168.1.5:5173) and send X-Forwarded-*: the backend builds table QR
        // links from it, so QR codes work on phones. (The short form '/api': url would rewrite Host.)
        changeOrigin: false,
        xfwd: true,
      },
    },
  },
})

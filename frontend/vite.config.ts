import react from '@vitejs/plugin-react'
import { defineConfig } from 'vitest/config'

// https://vite.dev/config/
export default defineConfig({
  plugins: [react()],
  server: {
    host: '127.0.0.1',
    // Si el puerto 5173 está ocupado, falla en vez de moverse (CORS y el proxy esperan 5173).
    strictPort: true,
    // Permite el enlace temporal de Cloudflare Tunnel (cloudflared tunnel --url ...).
    allowedHosts: ['.trycloudflare.com'],
    proxy: {
      '/api': 'http://127.0.0.1:8000',
    },
  },
  test: {
    environment: 'jsdom',
    css: false,
    clearMocks: true,
  },
})

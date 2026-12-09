import { defineConfig } from 'vitest/config'
import process from 'node:process'
import react from '@vitejs/plugin-react'
import tailwind from '@tailwindcss/vite'

const backend = process.env.LEDGERPAY_DEV_API || 'http://127.0.0.1:8000'

export default defineConfig({
  plugins: [react(), tailwind()],
  server: { port: 5173, proxy: { '/api': { target: backend, changeOrigin: false }, '/static': backend } },
  test: { environment: 'jsdom', include: ['src/**/*.test.{ts,tsx}'] },
})

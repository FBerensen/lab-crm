import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'

const target = process.env.DJANGO_URL || 'http://127.0.0.1:8000'
const admin = (process.env.DJANGO_ADMIN_URL || 'admin').replace(/^\/+|\/+$/g, '')
const proxy = {
  '/api/microplants/': { target, changeOrigin: false },
  '/api/': target,
  [`/${admin}/`]: target,
  '/static/': target,
  '/healthz/': target
}

export default defineConfig({
  plugins: [vue()],
  server: { port: 5173, strictPort: true, proxy },
  preview: { proxy }
})

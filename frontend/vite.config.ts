import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

export default defineConfig(({ mode }) => {
  const browserTest = mode === 'polygen-e2e'
  return {
    plugins: [react()],
    // Keep local Studio and the isolated Playwright backend on different ports.
    envDir: browserTest ? false : '..',
    server: {
      port: browserTest ? 5174 : 5173,
      strictPort: true,
      proxy: { '/api': browserTest ? 'http://127.0.0.1:8002' : 'http://127.0.0.1:8000' },
    },
  }
})

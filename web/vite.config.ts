import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// which build this is: GIT_SHA and BUILD_DATE come from the Docker build (GitHub Actions); "dev" otherwise
const sha = (process.env.GIT_SHA || 'dev').slice(0, 7)
export default defineConfig({
  plugins: [react()],
  define: { __LPL_SHA__: JSON.stringify(sha), __LPL_BUILD__: JSON.stringify(process.env.BUILD_DATE || '') },
  server: { proxy: { '/api': 'http://localhost:8091' } },
  build: { outDir: 'dist', sourcemap: false },
})

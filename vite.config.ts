import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'

export default defineConfig(({ mode }) => {
  const isPages = mode === 'pages'

  return {
    base: isPages ? '/rtcwake-panel/' : './',
    plugins: [vue()],
    build: {
      outDir: isPages ? 'dist-pages' : 'web',
      emptyOutDir: true,
      assetsDir: 'assets',
    },
    server: {
      port: 5173,
      proxy: {
        '/api': {
          target: 'http://127.0.0.1:8787',
          changeOrigin: true,
        },
      },
    },
  }
})

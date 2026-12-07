import { defineConfig } from 'vitest/config'
import vue from '@vitejs/plugin-vue'
import { resolve } from 'path'
import { visualizer } from 'rollup-plugin-visualizer'

export default defineConfig({
  // #10 反代子路径部署：构建期由 VITE_BASE_PATH 注入应用基址（默认 `/`，与改造前一致）。
  // 例：VITE_BASE_PATH=/pilotstd/ pnpm build ⇒ index.html 资源、路由、API 前缀全部带 /pilotstd。
  base: process.env.VITE_BASE_PATH || '/',
  plugins: [
    vue(),
    // visualizer 仅在本地开发时启用，CI 环境跳过（open: true 在 CI 无意义）
    ...(process.env.CI ? [] : [visualizer({
      open: true,
      gzipSize: true,
      brotliSize: true,
    })]),
  ],
  resolve: {
    alias: { '@': resolve(__dirname, 'src') },
  },
  server: {
    port: 5173,
    proxy: {
      '/api': {
        target: process.env.VITE_API_TARGET || 'http://192.168.1.18:9028',
        changeOrigin: false,
      },
    },
  },
  build: {
    outDir: 'dist',
    assetsDir: 'assets',
    rollupOptions: {
      output: {
        manualChunks(id) {
          // 强制将这三个组件合并到入口 chunk，避免异步分割导致运行时 undefined
          if (
            id.includes('FileMonitor') ||
            id.includes('CacheManager') ||
            id.includes('TaskManager')
          ) {
            return 'main'
          }
        },
        entryFileNames: 'assets/[name]-[hash].js',
        chunkFileNames: 'assets/[name]-[hash].js',
      },
    },
    chunkSizeWarningLimit: 2000,
  },
  test: {
    environment: 'jsdom',
    globals: true,
    include: ['src/**/*.test.ts', 'eslint-plugin-custom/**/*.test.js'],
    setupFiles: [resolve(__dirname, 'src/test-setup.ts')],
    coverage: {
      provider: 'v8',
      // json-summary 供 G-054 单文件覆盖率棘轮读取（scripts/check_gui_coverage_ratchet.py）
      reporter: ['text', 'html', 'json-summary'],
      thresholds: {
        lines: 85.5,
        branches: 75.3,
        functions: 73.2,
        statements: 83.2,
      },
    },
  },
})

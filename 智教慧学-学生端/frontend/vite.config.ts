import { fileURLToPath, URL } from 'node:url'
import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'

export default defineConfig({
  plugins: [vue()],
  resolve: {
    alias: {
      '@': fileURLToPath(new URL('./src', import.meta.url)),
    },
  },
  server: {
    port: 8008,
    strictPort: true,
    proxy: {
      '/api': {
        target: 'http://localhost:8006',
        changeOrigin: true,
      },
    },
  },
  build: {
    rollupOptions: {
      output: {
        // 依赖型大包单独缓存；首屏是否加载由路由和组件按需决定。
        manualChunks(id) {
          if (!id.includes('node_modules')) return undefined
          if (id.includes('element-plus')) return 'element-plus'
          if (id.includes('@antv/g6')) return 'g6'
          if (id.includes('echarts')) return 'echarts'
          if (id.includes('three') || id.includes('3d-force-graph')) return 'three'
          if (id.includes('monaco-editor')) return 'monaco'
          if (id.includes('katex')) return 'katex'
          return undefined
        },
      },
    },
  },
  // vitest 纯函数单测跑 node 环境（不引 jsdom，组件级验证仍走浏览器 E2E）
  test: {
    environment: 'node',
    include: ['src/**/__tests__/**/*.spec.ts'],
  },
})

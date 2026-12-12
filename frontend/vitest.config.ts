import react from '@vitejs/plugin-react'
import { defineConfig } from 'vitest/config'

export default defineConfig({
  plugins: [react()],
  test: {
    environment: 'jsdom',
    setupFiles: './src/test/setup.ts',
    globals: true,
    // Let tests import the real stylesheet source (index.css?raw) for layout regression checks.
    css: { include: [/index\.css/] },
  },
})

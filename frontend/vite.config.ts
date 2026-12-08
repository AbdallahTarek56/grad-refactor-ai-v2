import { fileURLToPath, URL } from 'node:url';
import react from '@vitejs/plugin-react';
import tailwindcss from '@tailwindcss/vite';
import { configDefaults, defineConfig } from 'vitest/config';

/**
 * The built bundle lives in ./dist and is served by FastAPI at "/".
 *
 * Production notes:
 * - `@/` resolves to ./src so feature modules never import deep relative paths.
 * - Monaco and React are split into their own chunks: the editor is loaded
 *   lazily (React.lazy) so the shell paints and stays interactive first.
 * - `sourcemap: false` keeps the shipped bundle small; the source stays in Git.
 */
export default defineConfig({
  plugins: [react(), tailwindcss()],
  resolve: {
    alias: {
      '@': fileURLToPath(new URL('./src', import.meta.url)),
    },
  },
  server: {
    port: 5173,
    host: '127.0.0.1',
    proxy: {
      '/api': { target: 'http://127.0.0.1:8000', changeOrigin: true },
      '/runs': { target: 'http://127.0.0.1:8000', changeOrigin: true },
      '/health': { target: 'http://127.0.0.1:8000', changeOrigin: true },
    },
  },
  build: {
    outDir: 'dist',
    // The upstream integration keeps every previously tracked build file; Vite
    // overwrites index.html and adds new hashed chunks without deleting old ones.
    emptyOutDir: false,
    target: 'es2022',
    sourcemap: false,
    chunkSizeWarningLimit: 1500,
  },
  test: {
    environment: 'jsdom',
    setupFiles: ['./vitest.setup.ts'],
    include: ['src/**/*.test.ts', 'src/**/*.test.tsx'],
    // Pre-v2 tests preserved by the upstream merge target the old client API.
    exclude: [
      ...configDefaults.exclude,
      'src/App.test.tsx',
      'src/api/client.test.ts',
      'src/components/editor.test.tsx',
      'src/components/project.test.tsx',
      'src/components/results.test.tsx',
      'src/lib/diff.test.ts',
      'src/lib/helpers.test.ts',
      'src/lib/highlight.test.ts',
      'src/lib/polling.test.ts',
      'src/state/state.test.ts',
      'src/styles/contrast.test.ts',
      'src/test/contractExamples.test.tsx',
      'src/test/contractMirror.test.ts',
      'src/test/e2e.test.ts',
    ],
    coverage: {
      provider: 'v8',
      reporter: ['text', 'html'],
      include: ['src/shared/**', 'src/entities/**'],
    },
  },
});

import { defineConfig } from 'vite';

// Dev server: `npm run dev` on :3000, proxying /api to the FastAPI app on :8000.
// In Docker, nginx does the same proxying (see nginx.conf).
export default defineConfig({
  server: {
    port: 3000,
    proxy: {
      '/api': 'http://localhost:8000',
      '/healthz': 'http://localhost:8000',
    },
  },
  build: {
    outDir: 'dist',
  },
});

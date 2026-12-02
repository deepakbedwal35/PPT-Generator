import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';
import tailwindcss from '@tailwindcss/vite';

// The Python server (python app.py, port 3000) rejects POSTs whose Origin does not match its
// own host, so the dev proxy rewrites Origin to the backend address.
const backend = 'http://127.0.0.1:3000';

export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: {
    proxy: {
      '/api': {
        target: backend,
        changeOrigin: true,
        configure: proxy => {
          proxy.on('proxyReq', proxyReq => {
            if (proxyReq.getHeader('origin')) proxyReq.setHeader('origin', backend);
          });
        },
      },
    },
  },
  build: { outDir: 'dist', emptyOutDir: true },
  test: { environment: 'node' },
});

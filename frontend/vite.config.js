import {defineConfig} from 'vite';

export default defineConfig({
  server: {
    proxy: {
      '/api/notifications': {target: 'http://127.0.0.1:8002', changeOrigin: true, rewrite: path => path.replace(/^\/api/, '')},
      '^/api/(auth/|health$)': {target: 'http://127.0.0.1:8000', changeOrigin: true, rewrite: path => path.replace(/^\/api/, '')},
      '/api': {target: 'http://127.0.0.1:8001', changeOrigin: true, rewrite: path => path.replace(/^\/api(?:\/recruitment(?=\/health$))?/, '')},
    },
  },
});

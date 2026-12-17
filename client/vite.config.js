import tailwindcss from '@tailwindcss/vite';
import react from '@vitejs/plugin-react';
import { defineConfig } from 'vite';

export default defineConfig({
  plugins: [react(), tailwindcss()],
  // Same-origin in dev: the browser sends the session cookie to /api without CORS.
  server: { proxy: { '/api': 'http://localhost:4000' } },
});

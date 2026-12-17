import { defineConfig } from 'vitest/config';

export default defineConfig({
  test: {
    environment: 'node',
    setupFiles: ['./tests/setup.js'],
    env: {
      NODE_ENV: 'test',
      MONGODB_URI: 'set-by-setup',
      JWT_SECRET: 'test-secret-that-is-at-least-32-characters-long',
    },
    hookTimeout: 60000,
    fileParallelism: false,
  },
});

import { defineConfig } from 'vitest/config';

export default defineConfig({
  test: {
    environment: 'node',
    setupFiles: ['./tests/setup.js'],
    env: {
      NODE_ENV: 'test',
      MONGODB_URI: 'set-by-setup',
      JWT_SECRET: 'test-secret-that-is-at-least-32-characters-long',
      // Both halves of the webhook contract, so `enqueueWebhook` actually writes outbox
      // rows and the tests can assert that a decision and its webhook commit together.
      // WEBHOOK_POLL_MS stays 0: the rows are the contract under test, and a worker firing
      // real HTTP at a URL nothing is listening on is not.
      FIREBREAK_WEBHOOK_URL: 'http://firebreak.test/webhooks/sevline',
      WEBHOOK_SECRET: 'test-webhook-secret-at-least-32-characters-long',
      WEBHOOK_POLL_MS: '0',
    },
    hookTimeout: 60000,
    fileParallelism: false,
  },
});

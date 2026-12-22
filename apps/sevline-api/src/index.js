import mongoose from 'mongoose';
import { createApp } from './app.js';
import { env } from './config/env.js';
import { connectDb } from './lib/db.js';
import { logger } from './lib/logger.js';
import { startWebhookWorker } from './services/webhookWorker.js';

await connectDb(env.MONGODB_URI);

const stopWebhookWorker = startWebhookWorker();

const server = createApp().listen(env.PORT, () => {
  logger.info(`API listening on http://localhost:${env.PORT}`);
});

async function shutdown(signal) {
  logger.info(`${signal} received, shutting down`);
  stopWebhookWorker();
  server.close(async () => {
    await mongoose.disconnect();
    process.exit(0);
  });
}
process.on('SIGINT', shutdown);
process.on('SIGTERM', shutdown);

import mongoose from 'mongoose';
import { logger } from './logger.js';

export async function connectDb(uri) {
  mongoose.connection.on('disconnected', () => logger.warn('MongoDB disconnected'));
  await mongoose.connect(uri, { serverSelectionTimeoutMS: 5000 });
  logger.info('MongoDB connected');
}

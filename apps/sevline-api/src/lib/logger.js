import { createRequire } from 'node:module';
import pino from 'pino';
import { env } from '../config/env.js';

function prettyAvailable() {
  if (env.NODE_ENV !== 'development') return false;
  try {
    createRequire(import.meta.url).resolve('pino-pretty');
    return true;
  } catch {
    return false;
  }
}

export const logger = pino({
  level: env.NODE_ENV === 'test' ? 'silent' : 'info',
  // Request logs include headers. Without this, every line would carry the
  // session cookie, and anyone who can read the logs could sign in as that user.
  redact: {
    paths: ['req.headers.cookie', 'req.headers.authorization', 'res.headers["set-cookie"]'],
    remove: true,
  },
  // Pretty logs when a person is watching, but only if the formatter is actually installed.
  // `pino-pretty` is a devDependency, so it is absent from the production image -- and the
  // dev compose overlay sets NODE_ENV=development against exactly that image, which made the
  // API crash on boot with "unable to determine transport target".
  transport: prettyAvailable() ? { target: 'pino-pretty' } : undefined,
});

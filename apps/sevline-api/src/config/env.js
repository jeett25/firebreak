import { z } from 'zod';

const schema = z.object({
  NODE_ENV: z.enum(['development', 'test', 'production']).default('development'),
  PORT: z.coerce.number().int().default(4000),
  MONGODB_URI: z.string().min(1, 'MONGODB_URI is required'),
  JWT_SECRET: z.string().min(32, 'JWT_SECRET must be at least 32 characters'),
  CLIENT_ORIGIN: z.string().default('http://localhost:5173'),
  // Number of reverse proxies in front of the app (1 on most hosts). Rate limits
  // are keyed on client IP, which is only correct when this matches reality.
  TRUST_PROXY: z.coerce.number().int().min(0).default(0),
  // Shared with Firebreak: webhooks are signed with it, and Firebreak verifies the
  // signature. Empty means webhook delivery is off (Sevline alone still works).
  WEBHOOK_SECRET: z.string().default(''),
  FIREBREAK_WEBHOOK_URL: z.string().default(''),
  // How often the delivery worker looks for due webhooks. 0 disables the worker,
  // which is what the tests and the seed script want.
  WEBHOOK_POLL_MS: z.coerce.number().int().min(0).default(2000),
});

const parsed = schema.safeParse(process.env);

if (!parsed.success) {
  // Fail at startup with a readable message instead of a confusing error later.
  console.error('Invalid environment configuration:');
  for (const issue of parsed.error.issues)
    console.error(`  ${issue.path.join('.')}: ${issue.message}`);
  process.exit(1);
}

export const env = parsed.data;
export const isProd = env.NODE_ENV === 'production';
export const isTest = env.NODE_ENV === 'test';

// Both halves of the contract have to be present, or a signed delivery is impossible.
export const webhooksEnabled = Boolean(
  env.FIREBREAK_WEBHOOK_URL && env.WEBHOOK_SECRET && env.WEBHOOK_POLL_MS > 0,
);

if (env.FIREBREAK_WEBHOOK_URL && !env.WEBHOOK_SECRET) {
  console.warn('FIREBREAK_WEBHOOK_URL is set but WEBHOOK_SECRET is not: webhooks are disabled.');
}

if (isTest && process.env.VITEST !== 'true') {
  console.warn('NODE_ENV=test: rate limits are off and password hashing is weakened.');
}

import { z } from 'zod';
import { SEVERITIES, STATUSES } from './incident.js';

const text = (min, max) => z.string().trim().min(min).max(max);

export const registerSchema = z.object({
  name: text(2, 60),
  email: z.string().trim().toLowerCase().pipe(z.email()),
  password: z.string().min(8, 'Password must be at least 8 characters').max(72),
});

export const loginSchema = z.object({
  email: z.string().trim().toLowerCase().pipe(z.email()),
  password: z.string().min(1, 'Password is required'),
});

const services = z.array(text(1, 40)).min(1, 'List at least one affected service').max(8);

export const createIncidentSchema = z.object({
  title: text(5, 120),
  description: text(0, 4000).default(''),
  severity: z.enum(SEVERITIES),
  services,
});

// `version` is the incident version the client last saw. The server rejects the
// write with 409 if someone else changed the incident in the meantime.
const version = z.number().int().nonnegative();

export const updateIncidentSchema = z
  .object({
    title: text(5, 120).optional(),
    description: text(0, 4000).optional(),
    severity: z.enum(SEVERITIES).optional(),
    services: services.optional(),
    version,
  })
  .refine((d) => Object.keys(d).length > 1, { message: 'Nothing to update' });

export const transitionSchema = z.object({
  to: z.enum(STATUSES),
  note: text(0, 2000).optional(),
  version,
});

export const commanderSchema = z.object({ version });

export const noteSchema = z.object({ body: text(1, 2000) });

export const postmortemSchema = z.object({
  summary: text(0, 4000),
  rootCause: text(0, 4000),
  impact: text(0, 4000).default(''),
  actionItems: z
    .array(
      z.object({
        title: text(1, 200),
        owner: text(0, 60).default(''),
        done: z.boolean().default(false),
      }),
    )
    .max(30)
    .default([]),
  version,
});

export const listQuerySchema = z.object({
  status: z.enum([...STATUSES, 'open']).optional(),
  severity: z.enum(SEVERITIES).optional(),
  q: z.string().trim().max(100).optional(),
  page: z.coerce.number().int().min(1).max(10000).default(1),
  limit: z.coerce.number().int().min(1).max(50).default(20),
});

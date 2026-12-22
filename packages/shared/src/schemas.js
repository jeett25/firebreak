import { z } from 'zod';
import { ACTION_TIERS, FINDING_KINDS, INCIDENT_SOURCES, RESULT_STATUSES } from './action.js';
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
  // Firebreak sets these. A fingerprint makes the create idempotent: the same
  // alert arriving twice attaches to the open incident instead of opening a second one.
  source: z.enum(INCIDENT_SOURCES).default('human'),
  alertFingerprint: text(1, 200).optional(),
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

// The draft has the same shape as the postmortem, minus `version`: a draft never
// competes with a human edit, so there is nothing to compare-and-set against.
export const postmortemDraftSchema = postmortemSchema.omit({ version: true }).extend({
  generatedBy: text(1, 60).default('firebreak'),
});

export const acceptDraftSchema = z.object({ version });

export const findingSchema = z.object({
  // A findingId is the agent's own id for this finding. Hypotheses cite it as evidence,
  // and re-posting the same id is ignored, so a retried tool call can't duplicate it.
  findingId: text(1, 120),
  kind: z.enum(FINDING_KINDS),
  title: text(3, 200),
  body: text(0, 8000).default(''),
  data: z.record(z.string(), z.unknown()).default({}),
  confidence: z.number().min(0).max(1).optional(),
  agent: text(1, 60),
});

export const createActionSchema = z.object({
  idempotencyKey: text(1, 200),
  actionType: text(1, 80),
  params: z.record(z.string(), z.unknown()).default({}),
  tier: z.union(ACTION_TIERS.map((t) => z.literal(t))),
  rationale: text(10, 4000),
  evidenceRefs: z.array(text(1, 120)).max(50).default([]),
  blastRadius: text(0, 2000).default(''),
  undoPlan: text(0, 2000).default(''),
  dryRun: z.record(z.string(), z.unknown()).default({}),
});

export const actionDecisionSchema = z
  .object({
    decision: z.enum(['approve', 'reject']),
    reason: text(0, 2000).default(''),
    version,
  })
  // A rejection without a reason teaches the agent nothing and leaves no audit trail.
  .refine((d) => d.decision !== 'reject' || d.reason.trim().length >= 3, {
    path: ['reason'],
    message: 'Say why you are rejecting this action',
  });

export const actionResultSchema = z.object({
  status: z.enum(RESULT_STATUSES),
  details: z.record(z.string(), z.unknown()).default({}),
});

export const serviceTokenSchema = z.object({
  name: text(2, 60),
  scopes: z.array(text(1, 40)).max(20).default([]),
});

export const listQuerySchema = z.object({
  status: z.enum([...STATUSES, 'open']).optional(),
  severity: z.enum(SEVERITIES).optional(),
  q: z.string().trim().max(100).optional(),
  page: z.coerce.number().int().min(1).max(10000).default(1),
  limit: z.coerce.number().int().min(1).max(50).default(20),
});

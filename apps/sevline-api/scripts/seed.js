// Resets the database to a realistic demo state built around the OpenTelemetry Demo's
// services, so the incident list and the agent views have content that matches the lab.
// Inserts go through the raw collections, so historical timestamps are kept exactly as
// written here rather than being overwritten by Mongoose timestamps.
import mongoose from 'mongoose';
import { env } from '../src/config/env.js';
import { ActionRequest } from '../src/models/ActionRequest.js';
import { Incident } from '../src/models/Incident.js';
import { TimelineEvent } from '../src/models/TimelineEvent.js';
import { User } from '../src/models/User.js';
import { hashPassword } from '../src/services/authService.js';

const DEMO_PASSWORD = 'sevline-demo';
const min = 60 * 1000;
const hour = 60 * min;
const day = 24 * hour;
const ago = (ms) => new Date(Date.now() - ms);
const after = (date, ms) => new Date(date.getTime() + ms);
const oid = () => new mongoose.Types.ObjectId();

// This wipes the database. Refuse anywhere that could hold real data.
const isLocal = /^mongodb:\/\/(localhost|127\.0\.0\.1|mongo)(:\d+)?\//.test(env.MONGODB_URI);
if (env.NODE_ENV === 'production' || (!isLocal && process.env.SEED_ALLOW_REMOTE !== 'yes')) {
  console.error('Refusing to seed: this deletes all data. Only local databases are allowed');
  console.error('(set SEED_ALLOW_REMOTE=yes for a throwaway demo database).');
  process.exit(1);
}

await mongoose.connect(env.MONGODB_URI);
await mongoose.connection.dropDatabase();
await Promise.all([User.init(), Incident.init(), TimelineEvent.init(), ActionRequest.init()]);

const passwordHash = await hashPassword(DEMO_PASSWORD);
const people = {
  priya: { name: 'Priya Raman', email: 'priya@sevline.dev', role: 'responder' },
  daniel: { name: 'Daniel Okafor', email: 'daniel@sevline.dev', role: 'responder' },
  sam: { name: 'Sam Lee', email: 'sam@sevline.dev', role: 'reporter' },
  // The bot acts as a user so its work lands in the same timeline as a person's. Its
  // password is random and discarded: there is no way to sign in as it.
  firebreak: { name: 'Firebreak', email: 'firebreak@sevline.dev', role: 'agent' },
};
for (const p of Object.values(people)) {
  p._id = oid();
  p.passwordHash = p.role === 'agent' ? await hashPassword(crypto.randomUUID()) : passwordHash;
  p.createdAt = p.updatedAt = ago(30 * day);
}
await User.collection.insertMany(Object.values(people));

const incidents = [];
const events = [];
const actions = [];
let number = 0;

/**
 * Builds one incident and its timeline from a list of steps. A step is
 * `[offsetMs, actor, kind, payload]`, where kind is a status name, or one of
 * `command`, `note`, `finding`, `propose`, `decide`, `result`, `draft`, `postmortem`.
 * The incident's own fields are derived from the steps, so the seeded state and its
 * audit trail cannot disagree with each other.
 */
function incident({
  title,
  description,
  severity,
  services,
  reporter,
  createdAt,
  source = 'human',
  alertFingerprint,
  aiStatus,
  steps = [],
  postmortem,
  draft,
}) {
  const doc = {
    _id: oid(),
    number: ++number,
    title,
    description,
    severity,
    peakSeverity: severity,
    services,
    status: 'investigating',
    reportedBy: reporter._id,
    commander: null,
    acknowledgedAt: null,
    resolvedAt: null,
    closedAt: null,
    postmortem: null,
    postmortemDraft: null,
    source,
    alertFingerprint: alertFingerprint ?? null,
    aiStatus: source === 'firebreak' ? 'investigating' : 'idle',
    version: 0,
    createdAt,
  };

  const log = (at, actor, type, fields = {}) =>
    events.push({
      _id: oid(),
      incident: doc._id,
      actor: actor._id,
      type,
      createdAt: at,
      ...fields,
    });

  log(createdAt, reporter, 'created', { to: severity });

  let lastAction = null;
  for (const [offset, actor, kind, value] of steps) {
    const at = after(createdAt, offset);
    switch (kind) {
      case 'command':
        doc.commander = actor._id;
        doc.acknowledgedAt ??= at;
        log(at, actor, 'commander_assigned', { to: actor.name });
        break;
      case 'note':
        log(at, actor, 'note', { body: value });
        break;
      case 'finding':
        log(at, actor, 'agent_finding', { body: value.title, data: value });
        break;
      case 'propose': {
        lastAction = {
          _id: oid(),
          incident: doc._id,
          ...value,
          idempotencyKey: `seed-${doc.number}-${value.actionType}`,
          status: value.tier === 2 ? 'proposed' : 'auto_approved',
          version: 0,
          requestedBy: actor._id,
          decidedBy: null,
          decidedAt: null,
          decisionReason: '',
          result: null,
          createdAt: at,
          updatedAt: at,
        };
        actions.push(lastAction);
        doc.aiStatus = value.tier === 2 ? 'awaiting_approval' : 'executing';
        log(at, actor, 'action_proposed', {
          body: `Proposed ${value.actionType}`,
          data: {
            actionId: String(lastAction._id),
            actionType: value.actionType,
            tier: value.tier,
          },
        });
        break;
      }
      case 'decide':
        Object.assign(lastAction, {
          status: value.decision,
          decidedBy: actor._id,
          decidedAt: at,
          decisionReason: value.reason ?? '',
          version: lastAction.version + 1,
          updatedAt: at,
        });
        log(at, actor, value.decision === 'approved' ? 'action_approved' : 'action_rejected', {
          body: value.reason || `${value.decision} ${lastAction.actionType}`,
          data: { actionId: String(lastAction._id), actionType: lastAction.actionType },
        });
        break;
      case 'result':
        Object.assign(lastAction, {
          status: value.status,
          result: value.details ?? {},
          version: lastAction.version + 1,
          updatedAt: at,
        });
        doc.aiStatus =
          { verified: 'done', failed: 'escalated', undone: 'escalated' }[value.status] ??
          'executing';
        log(at, actor, { executed: 'action_executed', verified: 'action_verified' }[value.status], {
          body: `${lastAction.actionType}: ${value.status}`,
          data: { actionId: String(lastAction._id), details: value.details ?? {} },
        });
        break;
      case 'draft':
        doc.postmortemDraft = { ...draft, generatedBy: 'firebreak', generatedAt: at };
        doc.aiStatus = 'done';
        log(at, actor, 'postmortem_drafted', { body: draft.summary.slice(0, 200) });
        break;
      case 'postmortem':
        doc.postmortem = { ...postmortem, updatedBy: actor._id, updatedAt: at };
        log(at, actor, 'postmortem_updated', { body: value });
        break;
      default:
        log(at, actor, 'status_changed', { from: doc.status, to: kind, body: value });
        doc.status = kind;
        if (kind === 'resolved') doc.resolvedAt = at;
        if (kind === 'closed') doc.closedAt = at;
    }
    if (kind !== 'note' && kind !== 'finding') doc.version += 1;
    doc.updatedAt = at;
  }
  doc.updatedAt ??= createdAt;
  // An explicit override for the states no step implies, such as an agent that gave up.
  if (aiStatus) doc.aiStatus = aiStatus;
  incidents.push(doc);
}

const { priya, daniel, sam, firebreak } = people;
const finding = (agent, kind, title, body, data = {}, confidence) => ({
  findingId: `f-${agent}-${Math.random().toString(36).slice(2, 8)}`,
  kind,
  title,
  body,
  data,
  confidence,
  agent,
});

// ─── Closed, with a full agent run and an accepted postmortem ───────────────────────
incident({
  title: 'payment: error rate above 5%',
  description:
    'ServiceHighErrorRate firing for payment. Checkout conversions dropped to near zero.',
  severity: 'SEV1',
  services: ['payment', 'checkout', 'frontend'],
  reporter: firebreak,
  source: 'firebreak',
  alertFingerprint: 'e3f1a7c92b4d8061',
  createdAt: ago(11 * day),
  steps: [
    [2 * min, priya, 'command'],
    [
      3 * min,
      firebreak,
      'finding',
      finding(
        'metrics',
        'evidence',
        'payment error ratio went 0 → 1.0 at 15:56Z',
        'Errors began exactly one scrape after the flag change and stayed saturated.',
        {
          promql:
            'sum(rate(traces_span_metrics_calls_total{service_name="payment",status_code="STATUS_CODE_ERROR"}[2m]))',
        },
        0.94,
      ),
    ],
    [
      4 * min,
      firebreak,
      'finding',
      finding(
        'tracelog',
        'evidence',
        'Failing spans originate in payment, not checkout',
        'PaymentService/Charge returns "Payment request failed. Invalid token." Checkout failures are all downstream of it.',
        { trace: '4b1f0c2a9d8e7f60', span: 'PaymentService/Charge' },
        0.91,
      ),
    ],
    [
      5 * min,
      firebreak,
      'finding',
      finding(
        'change',
        'evidence',
        'paymentFailure flag set to 100% three minutes before the alert',
        'flagd defaultVariant moved from "off" to "on" at 15:53Z. No deploys in the window.',
        { flag: 'paymentFailure', from: 'off', to: 'on', at: '15:53:11Z' },
        0.97,
      ),
    ],
    [
      6 * min,
      firebreak,
      'finding',
      finding(
        'commander',
        'hypothesis',
        'The paymentFailure feature flag is causing every charge to fail',
        'Error onset tracks the flag change to within one scrape interval, failures start in payment itself, and the runbook names this flag as a known kill switch.',
        { ranked: 1 },
        0.93,
      ),
    ],
    [
      7 * min,
      firebreak,
      'propose',
      {
        actionType: 'disable_flag',
        params: { flag: 'paymentFailure', service: 'payment' },
        tier: 2,
        rationale:
          'The paymentFailure flag was enabled three minutes before the alert and payment errors track it exactly. Disabling it restores charges without a deploy.',
        evidenceRefs: ['f-change', 'f-metrics'],
        blastRadius: 'payment only. checkout and frontend recover downstream once charges succeed.',
        undoPlan: 'Re-enable paymentFailure at its previous value (on).',
        dryRun: { preconditions: 'ok', currentValue: 'on', wouldSet: 'off', reversible: true },
      },
    ],
    [11 * min, priya, 'decide', { decision: 'approved', reason: 'Evidence is clear. Go.' }],
    [
      12 * min,
      firebreak,
      'result',
      { status: 'executed', details: { flag: 'paymentFailure', set: 'off' } },
    ],
    [
      18 * min,
      firebreak,
      'result',
      { status: 'verified', details: { errorRate: 0.0, window: '5m' } },
    ],
    [
      19 * min,
      priya,
      'identified',
      'Firebreak disabled the paymentFailure flag. Charges recovered.',
    ],
    [25 * min, priya, 'monitoring'],
    [55 * min, priya, 'resolved', 'Error rate at baseline for 30 minutes.'],
    [70 * min, firebreak, 'draft'],
    [4 * hour, priya, 'postmortem', 'Accepted the Firebreak draft and added the impact numbers.'],
    [2 * day, priya, 'closed'],
  ],
  draft: {
    summary:
      'Every payment charge failed for 12 minutes after the paymentFailure feature flag was enabled.',
    rootCause:
      'The paymentFailure flag was set to its "on" variant at 15:53Z, which makes PaymentService/Charge reject every request with an invalid-token error. Checkout surfaced the failures but was not their source.',
    impact: 'Checkout unavailable for about 12 minutes.',
    actionItems: [
      {
        _id: oid(),
        title: 'Require a second approver for kill-switch flag changes',
        owner: '',
        done: false,
      },
      { _id: oid(), title: 'Alert on flag changes alongside error rate', owner: '', done: false },
    ],
  },
  postmortem: {
    summary:
      'Every payment charge failed for 12 minutes after the paymentFailure feature flag was enabled, taking checkout down with it.',
    rootCause:
      'The paymentFailure flag was set to its "on" variant at 15:53Z, which makes PaymentService/Charge reject every request with an invalid-token error. Checkout surfaced the failures but was not their source.',
    impact: 'Checkout unavailable for 12 minutes; roughly 340 abandoned carts.',
    actionItems: [
      {
        _id: oid(),
        title: 'Require a second approver for kill-switch flag changes',
        owner: 'Priya Raman',
        done: true,
      },
      {
        _id: oid(),
        title: 'Alert on flag changes alongside error rate',
        owner: 'Daniel Okafor',
        done: false,
      },
    ],
  },
});

// ─── Resolved, draft written but not yet accepted ──────────────────────────────────
incident({
  title: 'product-catalog: error rate above 5%',
  description: 'ServiceHighErrorRate firing for product-catalog. Product pages return errors.',
  severity: 'SEV2',
  services: ['product-catalog', 'frontend', 'recommendation'],
  reporter: firebreak,
  source: 'firebreak',
  alertFingerprint: '7a2c45d10e9b3f82',
  createdAt: ago(3 * day),
  steps: [
    [4 * min, daniel, 'command'],
    [
      3 * min,
      firebreak,
      'finding',
      finding(
        'metrics',
        'evidence',
        'product-catalog errors at 62%, recommendation at 18%',
        'recommendation calls product-catalog, so its errors are secondary.',
        {
          promql:
            'sum by (service_name) (rate(traces_span_metrics_calls_total{status_code="STATUS_CODE_ERROR"}[2m]))',
        },
        0.88,
      ),
    ],
    [
      5 * min,
      firebreak,
      'finding',
      finding(
        'change',
        'evidence',
        'productCatalogFailure flag enabled at 09:41Z',
        'Enabled by a config push. The flag makes GetProduct fail for one specific product id.',
        { flag: 'productCatalogFailure', to: 'on', at: '09:41:02Z' },
        0.95,
      ),
    ],
    [
      7 * min,
      firebreak,
      'propose',
      {
        actionType: 'disable_flag',
        params: { flag: 'productCatalogFailure', service: 'product-catalog' },
        tier: 2,
        rationale:
          'productCatalogFailure was enabled 4 minutes before the alert and the failing span is GetProduct, which is exactly what the flag targets.',
        evidenceRefs: ['f-change', 'f-metrics'],
        blastRadius: 'product-catalog only; recommendation recovers downstream.',
        undoPlan: 'Re-enable productCatalogFailure.',
        dryRun: { preconditions: 'ok', currentValue: 'on', wouldSet: 'off', reversible: true },
      },
    ],
    [14 * min, daniel, 'decide', { decision: 'approved', reason: 'Matches the runbook.' }],
    [
      15 * min,
      firebreak,
      'result',
      { status: 'executed', details: { flag: 'productCatalogFailure', set: 'off' } },
    ],
    [
      21 * min,
      firebreak,
      'result',
      { status: 'verified', details: { errorRate: 0.002, window: '5m' } },
    ],
    [24 * min, daniel, 'identified'],
    [40 * min, daniel, 'monitoring'],
    [95 * min, daniel, 'resolved'],
    [110 * min, firebreak, 'draft'],
  ],
  draft: {
    summary:
      'Product pages failed for about 20 minutes after the productCatalogFailure flag was enabled.',
    rootCause:
      'productCatalogFailure was set to "on" at 09:41Z, making GetProduct return an error for the targeted product id. Recommendation errors were a downstream effect.',
    impact: 'Product detail pages and recommendations degraded for roughly 20 minutes.',
    actionItems: [
      {
        _id: oid(),
        title: 'Add product-catalog to the flag change alert routing',
        owner: '',
        done: false,
      },
    ],
  },
});

// ─── Awaiting approval right now: the screen a responder opens at 2am ───────────────
incident({
  title: 'cart: error rate above 5%',
  description: 'ServiceHighErrorRate firing for cart. Add-to-cart and cart reads are failing.',
  severity: 'SEV2',
  services: ['cart', 'frontend', 'checkout'],
  reporter: firebreak,
  source: 'firebreak',
  alertFingerprint: 'bb9014e3f7a2c6d5',
  createdAt: ago(9 * min),
  steps: [
    [
      3 * min,
      firebreak,
      'finding',
      finding(
        'metrics',
        'evidence',
        'cart error ratio at 0.73 and climbing',
        'Onset at 02:14Z. valkey-cart latency is flat, so this is not the cache.',
        {
          promql:
            'sum(rate(traces_span_metrics_calls_total{service_name="cart",status_code="STATUS_CODE_ERROR"}[2m]))',
        },
        0.9,
      ),
    ],
    [
      4 * min,
      firebreak,
      'finding',
      finding(
        'tracelog',
        'evidence',
        'CartService/AddItem throwing "Can\'t access cart storage"',
        '41 of the last 50 sampled spans failed inside CartService, none inside valkey-cart.',
        { trace: '9f3c1b7e2a0d4855', span: 'oteldemo.CartService/AddItem' },
        0.86,
      ),
    ],
    [
      5 * min,
      firebreak,
      'finding',
      finding(
        'change',
        'evidence',
        'cartFailure flag enabled at 02:12Z',
        'Two minutes before onset. No deploy, no scaling event, no config change besides the flag.',
        { flag: 'cartFailure', from: 'off', to: 'on', at: '02:12:40Z' },
        0.96,
      ),
    ],
    [
      6 * min,
      firebreak,
      'finding',
      finding(
        'knowledge',
        'evidence',
        'Runbook: cart storage errors are usually the cartFailure kill switch',
        'runbooks/cart.md names cartFailure first, and INC-2 three days ago was the same shape in product-catalog.',
        { citations: ['runbooks/cart.md#storage-errors', 'INC-2'] },
        0.8,
      ),
    ],
    [
      7 * min,
      firebreak,
      'finding',
      finding(
        'commander',
        'hypothesis',
        'The cartFailure feature flag is causing cart storage errors',
        'Flag change precedes onset by two minutes, failures start inside CartService rather than its cache, and the runbook names this flag for exactly this symptom.',
        { ranked: 1 },
        0.89,
      ),
    ],
    [
      8 * min,
      firebreak,
      'propose',
      {
        actionType: 'disable_flag',
        params: { flag: 'cartFailure', service: 'cart' },
        tier: 2,
        rationale:
          'cartFailure was enabled two minutes before the error onset, the failing spans are inside CartService rather than its cache, and the cart runbook names this flag for this exact symptom.',
        evidenceRefs: ['f-change', 'f-tracelog', 'f-knowledge'],
        blastRadius:
          'cart only. frontend and checkout recover once cart reads succeed. No data is written or deleted.',
        undoPlan:
          'Re-enable cartFailure at its previous value (on). Takes effect in under 5 seconds.',
        dryRun: {
          preconditions: 'ok',
          currentValue: 'on',
          wouldSet: 'off',
          reversible: true,
          verifySignal: 'cart error ratio below 0.01 for 5m',
        },
      },
    ],
  ],
});

// ─── Human-reported, no agent involvement ──────────────────────────────────────────
incident({
  title: 'Checkout slow for international customers',
  description:
    'Customers shipping outside the US report the checkout step taking 20-30 seconds. Domestic orders are normal.',
  severity: 'SEV3',
  services: ['shipping', 'checkout'],
  reporter: sam,
  createdAt: ago(6 * day),
  steps: [
    [22 * min, daniel, 'command'],
    [
      50 * min,
      daniel,
      'note',
      'Shipping quote calls are taking 18s at p95. Only for non-US addresses.',
    ],
    [
      95 * min,
      daniel,
      'identified',
      "intlShippingSlowdown was left on after last week's load test.",
    ],
    [2 * hour, daniel, 'monitoring', 'Flag turned off. Quote latency back to 240ms.'],
    [3 * hour, daniel, 'resolved'],
  ],
});

// ─── Escalated: the agent could not find it, and said so ───────────────────────────
incident({
  title: 'recommendation: error rate above 5%',
  description: 'ServiceHighErrorRate firing for recommendation. Homepage recommendations empty.',
  severity: 'SEV3',
  services: ['recommendation'],
  reporter: firebreak,
  source: 'firebreak',
  alertFingerprint: '2d8e60b4a1c7f935',
  aiStatus: 'escalated',
  createdAt: ago(5 * hour),
  steps: [
    [
      3 * min,
      firebreak,
      'finding',
      finding(
        'metrics',
        'evidence',
        'recommendation errors at 7%, just over the threshold',
        'Error count is 4 requests over two minutes. Traffic is very low.',
        { promql: 'sum(rate(traces_span_metrics_calls_total{service_name="recommendation"}[2m]))' },
        0.62,
      ),
    ],
    [
      5 * min,
      firebreak,
      'finding',
      finding(
        'change',
        'status',
        'No flag changes and no deploys in the last 2 hours',
        'recommendationCacheFailure is off. Nothing in the change log for this service.',
        {},
        0.9,
      ),
    ],
    [
      7 * min,
      firebreak,
      'finding',
      finding(
        'commander',
        'hypothesis',
        'Likely a cold-start artefact rather than a real fault',
        'Only 4 failures, no change in the window, and the ratio crosses 5% because total traffic is tiny. Not confident enough to propose an action.',
        { ranked: 1 },
        0.41,
      ),
    ],
    [8 * min, firebreak, 'note', 'Escalating: confidence below the threshold for proposing a fix.'],
  ],
});

// ─── Low severity, long tail ───────────────────────────────────────────────────────
incident({
  title: 'Product images loading slowly on the homepage',
  description: 'Hero images take 3-4 seconds. Reported by two customers and confirmed internally.',
  severity: 'SEV4',
  services: ['image-provider', 'frontend'],
  reporter: sam,
  createdAt: ago(80 * min),
  steps: [[18 * min, priya, 'command']],
});

for (const doc of incidents) {
  // aiStatus only means anything for an incident Firebreak is working on.
  if (doc.source === 'human') doc.aiStatus = 'unavailable';
  if (doc.status === 'closed') doc.aiStatus = 'done';
}

await Incident.collection.insertMany(incidents);
await TimelineEvent.collection.insertMany(events);
if (actions.length) await ActionRequest.collection.insertMany(actions);
await mongoose.connection.collection('counters').insertOne({ _id: 'incident', seq: number });

console.log(
  `Seeded ${incidents.length} incidents, ${events.length} timeline events and ${actions.length} action requests.`,
);
console.log(`\nDemo accounts (password: ${DEMO_PASSWORD}):`);
for (const p of Object.values(people)) {
  if (p.role !== 'agent') console.log(`  ${p.role.padEnd(9)} ${p.email}`);
}
// The drop took the service tokens with it, and only their hashes were ever stored.
console.log('\nService tokens were wiped with the database. Run `make token` to issue a new one.');
await mongoose.disconnect();

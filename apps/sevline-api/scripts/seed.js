// Resets the database to a realistic demo state. Inserts go through the raw
// collections so historical timestamps are kept exactly as written here.
import mongoose from 'mongoose';
import { env } from '../src/config/env.js';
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

// This wipes the database. Refuse anywhere that could hold real data.
const isLocal = /^mongodb:\/\/(localhost|127\.0\.0\.1|mongo)(:\d+)?\//.test(env.MONGODB_URI);
if (env.NODE_ENV === 'production' || (!isLocal && process.env.SEED_ALLOW_REMOTE !== 'yes')) {
  console.error('Refusing to seed: this deletes all data. Only local databases are allowed');
  console.error('(set SEED_ALLOW_REMOTE=yes for a throwaway demo database).');
  process.exit(1);
}

await mongoose.connect(env.MONGODB_URI);
await mongoose.connection.dropDatabase();
await Promise.all([User.init(), Incident.init(), TimelineEvent.init()]);

const passwordHash = await hashPassword(DEMO_PASSWORD);
const people = {
  priya: { name: 'Priya Raman', email: 'priya@sevline.dev', role: 'responder' },
  daniel: { name: 'Daniel Okafor', email: 'daniel@sevline.dev', role: 'responder' },
  sam: { name: 'Sam Lee', email: 'sam@sevline.dev', role: 'reporter' },
};
for (const p of Object.values(people)) {
  p._id = new mongoose.Types.ObjectId();
  p.passwordHash = passwordHash;
  p.createdAt = p.updatedAt = ago(30 * day);
}
await User.collection.insertMany(Object.values(people));

const incidents = [];
const events = [];
let number = 0;

function incident({
  title,
  description,
  severity,
  services,
  reporter,
  createdAt,
  steps = [],
  postmortem,
}) {
  const doc = {
    _id: new mongoose.Types.ObjectId(),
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
    version: 0,
    createdAt,
  };
  const log = (at, actor, type, fields = {}) =>
    events.push({
      _id: new mongoose.Types.ObjectId(),
      incident: doc._id,
      actor: actor._id,
      type,
      createdAt: at,
      ...fields,
    });

  log(createdAt, reporter, 'created', { to: severity });
  for (const [offset, actor, action, value] of steps) {
    const at = after(createdAt, offset);
    if (action === 'command') {
      doc.commander = actor._id;
      doc.acknowledgedAt ??= at;
      log(at, actor, 'commander_assigned', { to: actor.name });
    } else if (action === 'note') {
      log(at, actor, 'note', { body: value });
    } else if (action === 'postmortem') {
      doc.postmortem = { ...postmortem, updatedBy: actor._id, updatedAt: at };
      log(at, actor, 'postmortem_updated');
    } else {
      log(at, actor, 'status_changed', { from: doc.status, to: action, body: value });
      doc.status = action;
      if (action === 'resolved') doc.resolvedAt = at;
      if (action === 'closed') doc.closedAt = at;
    }
    doc.version += action === 'note' ? 0 : 1;
    doc.updatedAt = at;
  }
  doc.updatedAt ??= createdAt;
  incidents.push(doc);
}

const { priya, daniel, sam } = people;

incident({
  title: 'Checkout API returning 502s for EU customers',
  description:
    'Roughly 30% of checkout requests from eu-west fail with 502 since 14:05 UTC. US traffic unaffected.',
  severity: 'SEV2',
  services: ['checkout-api', 'eu-west-lb'],
  reporter: sam,
  createdAt: ago(9 * day),
  steps: [
    [6 * min, priya, 'command'],
    [18 * min, priya, 'note', 'LB health checks flapping on 2 of 6 targets. Both on the new AMI.'],
    [
      41 * min,
      priya,
      'identified',
      'New AMI ships with a lower keep-alive timeout than the LB idle timeout.',
    ],
    [72 * min, priya, 'monitoring', 'Rolled the two targets back to the previous AMI.'],
    [108 * min, priya, 'resolved', 'Error rate back to baseline for 30 minutes.'],
    [1 * day, priya, 'postmortem'],
    [2 * day, priya, 'closed'],
  ],
  postmortem: {
    summary:
      'EU checkout failed for 1h48m after two load balancer targets were moved to a new machine image.',
    rootCause:
      'The new image set the app server keep-alive timeout to 30s, below the load balancer idle timeout of 60s, so the LB reused connections the server had already closed.',
    impact: 'About 4,100 failed checkout attempts; most customers retried successfully.',
    actionItems: [
      {
        _id: new mongoose.Types.ObjectId(),
        title: 'Pin keep-alive timeout in the base image',
        owner: 'Priya Raman',
        done: true,
      },
      {
        _id: new mongoose.Types.ObjectId(),
        title: 'Alert on 502 rate per target, not only per region',
        owner: 'Daniel Okafor',
        done: false,
      },
    ],
  },
});

incident({
  title: 'Search results lag behind new listings by up to 10 minutes',
  description:
    'New listings take 8-10 minutes to show up in search. Normal lag is under 30 seconds.',
  severity: 'SEV3',
  services: ['search-indexer'],
  reporter: sam,
  createdAt: ago(5 * day),
  steps: [
    [22 * min, daniel, 'command'],
    [55 * min, daniel, 'identified', 'Indexer consumer group stuck rebalancing after a deploy.'],
    [2 * hour, daniel, 'monitoring', 'Restarted consumers with static membership enabled.'],
    [190 * min, daniel, 'resolved'],
  ],
});

incident({
  title: 'SSO sign-in failing for enterprise accounts',
  description: 'Users signing in through SAML get "invalid assertion". Password logins work.',
  severity: 'SEV1',
  services: ['auth-service', 'saml-bridge'],
  reporter: daniel,
  createdAt: ago(2 * day),
  steps: [
    [3 * min, daniel, 'command'],
    [
      14 * min,
      daniel,
      'identified',
      'IdP signing certificate rotated last night; we still trust only the old one.',
    ],
    [
      31 * min,
      daniel,
      'monitoring',
      'Added the new certificate to the trust store and redeployed.',
    ],
    [52 * min, daniel, 'resolved'],
  ],
});

incident({
  title: 'Status emails show UTC instead of the recipient time zone',
  description: 'Reported by two customers. Times in incident notification emails are in UTC.',
  severity: 'SEV4',
  services: ['notifications'],
  reporter: sam,
  createdAt: ago(3 * hour),
});

incident({
  title: 'Elevated p99 latency on orders-db primary',
  description: 'p99 query latency rose from 40ms to 900ms. Order placement is slow but succeeding.',
  severity: 'SEV2',
  services: ['orders-db', 'orders-api'],
  reporter: priya,
  createdAt: ago(70 * min),
  steps: [
    [4 * min, daniel, 'command'],
    [
      20 * min,
      daniel,
      'identified',
      'Missing index on orders.customer_id after last migration; full scans on order history.',
    ],
    [45 * min, daniel, 'monitoring', 'Index built online. Latency dropping.'],
    [50 * min, sam, 'note', 'Support confirms complaints have stopped.'],
  ],
});

incident({
  title: 'Image uploads failing intermittently',
  description: 'About 1 in 20 uploads fail with a timeout. Retrying usually works.',
  severity: 'SEV3',
  services: ['media-service', 's3-gateway'],
  reporter: sam,
  createdAt: ago(40 * min),
  steps: [
    [9 * min, priya, 'command'],
    [
      25 * min,
      priya,
      'note',
      'Failures line up with the gateway pod that has the old DNS config. Checking.',
    ],
  ],
});

await Incident.collection.insertMany(incidents);
await TimelineEvent.collection.insertMany(events);
await mongoose.connection.collection('counters').insertOne({ _id: 'incident', seq: number });

console.log(`Seeded ${incidents.length} incidents and ${events.length} timeline events.`);
console.log(`Demo accounts (password: ${DEMO_PASSWORD}):`);
for (const p of Object.values(people)) console.log(`  ${p.role.padEnd(9)} ${p.email}`);
await mongoose.disconnect();

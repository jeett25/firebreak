// The test database has to be the same *shape* as the real one, not just the same version.
//
// `infra/docker-compose.yml` runs Mongo as a single-node replica set on purpose, because
// Sevline writes an incident and its timeline rows in one transaction (`lib/transaction.js`).
// A standalone `MongoMemoryServer` supports neither transactions nor retryable writes, so every
// write through the service layer failed with "This MongoDB deployment does not support
// retryable writes" -- surfacing as a blanket 500 and 17 red tests that said nothing about why.
// A one-node replica set is the smallest thing that behaves like production.
import { MongoMemoryReplSet } from 'mongodb-memory-server';
import mongoose from 'mongoose';
import { afterAll, afterEach, beforeAll } from 'vitest';

let mongo;

beforeAll(async () => {
  mongo = await MongoMemoryReplSet.create({ replSet: { count: 1, storageEngine: 'wiredTiger' } });
  await mongoose.connect(mongo.getUri());
}, 120_000); // starting a replica set and electing a primary is slower than a standalone

// Native deleteMany bypasses Mongoose middleware (the timeline blocks deletes).
afterEach(async () => {
  const collections = await mongoose.connection.db.collections();
  await Promise.all(collections.map((c) => c.deleteMany({})));
});

afterAll(async () => {
  await mongoose.disconnect();
  await mongo.stop();
});

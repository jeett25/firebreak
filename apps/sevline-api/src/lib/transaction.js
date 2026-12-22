import mongoose from 'mongoose';
import { logger } from './logger.js';

// Mongo only allows transactions on a replica set. Compose runs one (`--replSet rs0`),
// but a plain `mongod` for a quick local run does not, so the first failure switches
// this process to non-transactional writes instead of breaking every request.
let transactionsSupported = true;

const unsupported = (err) =>
  err?.code === 20 ||
  err?.codeName === 'IllegalOperation' ||
  /replica set|Transaction numbers|transactions are not supported/i.test(err?.message ?? '');

/**
 * Runs `fn` inside one transaction. `fn` receives:
 *   - `session`: pass it to every write, or Mongo writes it outside the transaction
 *   - `afterCommit(cb)`: queue work that must only happen once the data is durable,
 *     such as publishing to SSE subscribers. Running those inside the transaction
 *     would announce changes that a later abort rolls back.
 */
export async function withTransaction(fn) {
  const afterCommitQueue = [];
  const afterCommit = (cb) => afterCommitQueue.push(cb);

  let result;
  if (transactionsSupported) {
    const session = await mongoose.startSession();
    try {
      result = await session.withTransaction(() => {
        // withTransaction can retry the whole body, so the queue is reset each attempt.
        afterCommitQueue.length = 0;
        return fn({ session, afterCommit });
      });
    } catch (err) {
      if (!unsupported(err)) throw err;
      transactionsSupported = false;
      logger.warn('MongoDB has no replica set: writes will not be transactional');
      afterCommitQueue.length = 0;
      result = await fn({ session: null, afterCommit });
    } finally {
      await session.endSession();
    }
  } else {
    result = await fn({ session: null, afterCommit });
  }

  for (const cb of afterCommitQueue) {
    // A failed notification must not undo a committed change or fail the request.
    try {
      await cb();
    } catch (err) {
      logger.error({ err }, 'after-commit hook failed');
    }
  }
  return result;
}

export const transactionsAreSupported = () => transactionsSupported;

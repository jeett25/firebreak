// Creates (or reuses) the Firebreak bot user and issues a service token for it.
// The token is printed once and only its SHA-256 hash is stored, so it cannot be
// shown again: copy it into apps/firebreak's SEVLINE_SERVICE_TOKEN.
//
//   npm run token --workspace @sevline/server -- --name firebreak-dev
//   node --env-file-if-exists=.env scripts/create-service-token.js --revoke <id>
import crypto from 'node:crypto';
import { parseArgs } from 'node:util';
import mongoose from 'mongoose';
import { env } from '../src/config/env.js';
import { ServiceToken, generateToken, hashToken } from '../src/models/ServiceToken.js';
import { User } from '../src/models/User.js';
import { hashPassword } from '../src/services/authService.js';

const { values } = parseArgs({
  options: {
    name: { type: 'string', default: 'firebreak' },
    email: { type: 'string', default: 'firebreak@sevline.dev' },
    scopes: { type: 'string', default: 'incidents:write,findings:write,actions:write' },
    list: { type: 'boolean', default: false },
    revoke: { type: 'string' },
  },
});

await mongoose.connect(env.MONGODB_URI);

try {
  if (values.list) {
    const tokens = await ServiceToken.find()
      .populate('user', 'name email role')
      .sort({ createdAt: 1 });
    if (!tokens.length) console.log('No service tokens.');
    for (const t of tokens) {
      const state = t.revokedAt ? `revoked ${t.revokedAt.toISOString()}` : 'active';
      const used = t.lastUsedAt ? t.lastUsedAt.toISOString() : 'never used';
      console.log(`${t._id}  ${t.name.padEnd(20)} ${state.padEnd(34)} ${used}`);
    }
  } else if (values.revoke) {
    const token = await ServiceToken.findByIdAndUpdate(
      values.revoke,
      { $set: { revokedAt: new Date() } },
      { returnDocument: 'after' },
    );
    console.log(token ? `Revoked ${token.name} (${token._id})` : 'No token with that id');
  } else {
    // The bot acts as a user with the `agent` role, so the timeline shows its work
    // the same way it shows a person's. The password is random and discarded: there
    // is no way to sign in as the bot through the login form.
    const user =
      (await User.findOne({ email: values.email })) ??
      (await User.create({
        name: 'Firebreak',
        email: values.email,
        passwordHash: await hashPassword(crypto.randomBytes(32).toString('base64url')),
        role: 'agent',
      }));

    if (user.role !== 'agent') {
      console.error(
        `${user.email} already exists with role "${user.role}". Use a different --email.`,
      );
      process.exitCode = 1;
    } else {
      const token = generateToken();
      const record = await ServiceToken.create({
        name: values.name,
        tokenHash: hashToken(token),
        user: user._id,
        scopes: values.scopes
          .split(',')
          .map((s) => s.trim())
          .filter(Boolean),
      });
      console.log(`\nService token "${record.name}" created for ${user.email} (role: agent).`);
      console.log('Copy it now; it is not stored and cannot be shown again:\n');
      console.log(`  SEVLINE_SERVICE_TOKEN=${token}\n`);
      console.log(`Token id (for --revoke): ${record._id}`);
    }
  }
} finally {
  await mongoose.disconnect();
}

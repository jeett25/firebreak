import mongoose from 'mongoose';

const counterSchema = new mongoose.Schema({ _id: String, seq: { type: Number, default: 0 } });

const Counter = mongoose.model('Counter', counterSchema);

// Atomic $inc, so two incidents created at the same moment never share a number.
export async function nextSequence(name, session = null) {
  const counter = await Counter.findOneAndUpdate(
    { _id: name },
    { $inc: { seq: 1 } },
    { upsert: true, returnDocument: 'after', session },
  );
  return counter.seq;
}

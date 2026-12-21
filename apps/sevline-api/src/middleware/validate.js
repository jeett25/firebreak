import { AppError } from '../lib/AppError.js';

// Parses req[source] with a Zod schema. Parsed (trimmed, coerced, defaulted)
// data goes to req.valid[source]; handlers never read raw input.
export const validate =
  (schema, source = 'body') =>
  (req, _res, next) => {
    const result = schema.safeParse(req[source]);
    if (!result.success) {
      const details = result.error.issues.map((i) => ({
        field: i.path.join('.'),
        message: i.message,
      }));
      throw new AppError(400, 'VALIDATION_ERROR', 'Some fields are invalid', details);
    }
    req.valid = { ...req.valid, [source]: result.data };
    next();
  };

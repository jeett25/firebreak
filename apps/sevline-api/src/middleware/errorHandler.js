import { AppError } from '../lib/AppError.js';

export function notFoundRoute(req, _res) {
  throw new AppError(404, 'ROUTE_NOT_FOUND', `No route for ${req.method} ${req.path}`);
}

// Every error leaves the API in the same shape: { error: { code, message, details? } }.
// The client switches on `code`; `message` is safe to show to users.
export function errorHandler(err, req, res, _next) {
  let status = 500;
  let body = { code: 'INTERNAL_ERROR', message: 'Something went wrong on our side' };

  if (err instanceof AppError) {
    status = err.status;
    body = { code: err.code, message: err.message, details: err.details };
  } else if (err.type === 'entity.parse.failed') {
    status = 400;
    body = { code: 'INVALID_JSON', message: 'Request body is not valid JSON' };
  } else if (err.type === 'entity.too.large') {
    status = 413;
    body = { code: 'PAYLOAD_TOO_LARGE', message: 'Request body is too large' };
  } else if (err.name === 'CastError') {
    status = 400;
    body = { code: 'INVALID_ID', message: `Invalid ${err.path}` };
  } else if (err.code === 11000) {
    status = 409;
    body = { code: 'DUPLICATE', message: 'A record with these details already exists' };
  }

  if (status >= 500) req.log?.error({ err }, 'Unhandled error');
  res.status(status).json({ error: body });
}

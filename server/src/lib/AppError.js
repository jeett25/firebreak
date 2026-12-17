export class AppError extends Error {
  constructor(status, code, message, details) {
    super(message);
    this.status = status;
    this.code = code;
    this.details = details;
  }
}

export const notFound = (what) => new AppError(404, 'NOT_FOUND', `${what} not found`);

export const versionConflict = () =>
  new AppError(
    409,
    'VERSION_CONFLICT',
    'This incident was changed by someone else. Reload to see the latest version.',
  );

// 422: the request is well-formed but breaks a workflow rule.
export const ruleViolation = (code, message) => new AppError(422, code, message);

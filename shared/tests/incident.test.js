import { describe, expect, it } from 'vitest';
import {
  OPEN_STATUSES,
  POSTMORTEM_REQUIRED,
  SEVERITIES,
  SEVERITY_INFO,
  STATUSES,
  TRANSITIONS,
  checkTransition,
  isPostmortemComplete,
  moreSevere,
  peakSeverityOf,
} from '../src/incident.js';

const COMPLETE_POSTMORTEM = {
  summary: 'Payments timed out for 20 minutes',
  rootCause: 'Connection pool exhausted after a config change',
};

// Satisfies the commander and postmortem rules (commander set, severity not in
// POSTMORTEM_REQUIRED, postmortem complete) so that any failure can only come
// from the transition table itself.
function incident(overrides = {}) {
  return {
    status: 'investigating',
    severity: 'SEV3',
    commander: { name: 'Priya Raman' },
    postmortem: COMPLETE_POSTMORTEM,
    ...overrides,
  };
}

const allowedPairs = Object.entries(TRANSITIONS).flatMap(([from, tos]) =>
  tos.map((to) => [from, to]),
);
const allowedKeys = new Set(allowedPairs.map(([from, to]) => `${from}->${to}`));
const disallowedPairs = STATUSES.flatMap((from) =>
  STATUSES.filter((to) => !allowedKeys.has(`${from}->${to}`)).map((to) => [from, to]),
);

describe('the tables themselves', () => {
  it('describes every severity and requires postmortems only for known ones', () => {
    expect(Object.keys(SEVERITY_INFO).sort()).toEqual([...SEVERITIES].sort());
    expect(POSTMORTEM_REQUIRED.every((s) => SEVERITIES.includes(s))).toBe(true);
  });

  it('lists open statuses and transitions for known statuses only', () => {
    expect(OPEN_STATUSES.every((s) => STATUSES.includes(s))).toBe(true);
    expect(Object.keys(TRANSITIONS).sort()).toEqual([...STATUSES].sort());
    expect(allowedPairs.every(([, to]) => STATUSES.includes(to))).toBe(true);
  });

  it('allows no status to transition to itself', () => {
    for (const status of STATUSES) {
      expect(TRANSITIONS[status]).not.toContain(status);
      expect(allowedKeys.has(`${status}->${status}`)).toBe(false);
    }
  });

  it('splits the full cross-product into allowed and disallowed pairs', () => {
    expect(allowedPairs.length + disallowedPairs.length).toBe(STATUSES.length ** 2);
    expect(allowedPairs.length).toBeGreaterThan(0);
    expect(disallowedPairs.length).toBeGreaterThan(0);
  });
});

describe('checkTransition: allowed moves', () => {
  it.each(allowedPairs)('allows %s -> %s', (from, to) => {
    expect(checkTransition(incident({ status: from }), to)).toEqual({ ok: true });
  });
});

describe('checkTransition: disallowed moves', () => {
  it.each(disallowedPairs)('refuses %s -> %s as INVALID_TRANSITION', (from, to) => {
    const result = checkTransition(incident({ status: from }), to);
    expect(result.ok).toBe(false);
    expect(result.code).toBe('INVALID_TRANSITION');
    expect(result.message).toContain(from);
    expect(result.message).toContain(to);
  });

  it('refuses a target that is not a known status', () => {
    const result = checkTransition(incident({ status: 'investigating' }), 'archived');
    expect(result).toMatchObject({ ok: false, code: 'INVALID_TRANSITION' });
  });

  it('refuses a source that is not a known status', () => {
    for (const status of ['archived', undefined]) {
      const result = checkTransition(incident({ status }), 'identified');
      expect(result).toMatchObject({ ok: false, code: 'INVALID_TRANSITION' });
    }
  });
});

describe('checkTransition: the commander rule', () => {
  it('refuses to leave investigating without a commander', () => {
    for (const to of TRANSITIONS.investigating) {
      const result = checkTransition(
        incident({ status: 'investigating', commander: undefined }),
        to,
      );
      expect(result.ok).toBe(false);
      expect(result.code).toBe('COMMANDER_REQUIRED');
      expect(result.message).toMatch(/command/i);
    }
  });

  it.each([[null], [undefined], ['']])('treats %p as no commander', (commander) => {
    const result = checkTransition(incident({ status: 'investigating', commander }), 'identified');
    expect(result).toMatchObject({ ok: false, code: 'COMMANDER_REQUIRED' });
  });

  it('allows leaving investigating once a commander is set', () => {
    expect(checkTransition(incident({ status: 'investigating' }), 'identified')).toEqual({
      ok: true,
    });
  });

  it('applies the rule only to investigating', () => {
    const pairs = allowedPairs.filter(([from]) => from !== 'investigating');
    for (const [from, to] of pairs) {
      const result = checkTransition(
        incident({ status: from, commander: undefined, severity: 'SEV3' }),
        to,
      );
      expect(result).toEqual({ ok: true });
    }
  });

  it('reports identified -> monitoring with no commander as ok', () => {
    const result = checkTransition(
      incident({ status: 'identified', commander: undefined }),
      'monitoring',
    );
    expect(result).toEqual({ ok: true });
  });

  it('reports an invalid target from investigating as INVALID_TRANSITION, not COMMANDER_REQUIRED', () => {
    for (const to of STATUSES.filter((s) => !TRANSITIONS.investigating.includes(s))) {
      const result = checkTransition(
        incident({ status: 'investigating', commander: undefined }),
        to,
      );
      expect(result).toMatchObject({ ok: false, code: 'INVALID_TRANSITION' });
    }
  });
});

describe('checkTransition: the postmortem rule on close', () => {
  const incompletePostmortems = [
    ['missing', undefined],
    ['null', null],
    ['empty object', {}],
    ['empty strings', { summary: '', rootCause: '' }],
    ['summary only', { summary: 'Payments timed out', rootCause: '' }],
    ['root cause only', { summary: '', rootCause: 'Pool exhausted' }],
    ['whitespace only', { summary: '   ', rootCause: '\n\t ' }],
    ['whitespace summary', { summary: '  ', rootCause: 'Pool exhausted' }],
    ['whitespace root cause', { summary: 'Payments timed out', rootCause: '  ' }],
  ];

  describe.each(POSTMORTEM_REQUIRED.map((s) => [s]))('%s', (severity) => {
    it.each(incompletePostmortems)(
      'refuses resolved -> closed with a %s postmortem',
      (_label, postmortem) => {
        const result = checkTransition(
          incident({ status: 'resolved', severity, postmortem }),
          'closed',
        );
        expect(result.ok).toBe(false);
        expect(result.code).toBe('POSTMORTEM_REQUIRED');
        expect(result.message).toContain(severity);
      },
    );

    it('allows resolved -> closed once summary and root cause are both filled in', () => {
      const result = checkTransition(
        incident({ status: 'resolved', severity, postmortem: COMPLETE_POSTMORTEM }),
        'closed',
      );
      expect(result).toEqual({ ok: true });
    });

    it('does not ask for a postmortem on a move that is not a close', () => {
      const result = checkTransition(
        incident({ status: 'monitoring', severity, postmortem: undefined }),
        'resolved',
      );
      expect(result).toEqual({ ok: true });
    });
  });

  const notRequired = SEVERITIES.filter((s) => !POSTMORTEM_REQUIRED.includes(s));

  it.each(notRequired.map((s) => [s]))(
    'allows %s resolved -> closed with no postmortem at all',
    (severity) => {
      const result = checkTransition(
        incident({ status: 'resolved', severity, postmortem: undefined }),
        'closed',
      );
      expect(result).toEqual({ ok: true });
    },
  );
});

describe('peak severity', () => {
  it('keeps the postmortem rule after a downgrade', () => {
    const result = checkTransition(
      incident({ status: 'resolved', severity: 'SEV4', peakSeverity: 'SEV1', postmortem: null }),
      'closed',
    );
    expect(result).toMatchObject({ ok: false, code: 'POSTMORTEM_REQUIRED' });
    expect(result.message).toContain('reached SEV1');
  });

  it('falls back to the current severity when no peak is recorded', () => {
    expect(peakSeverityOf({ severity: 'SEV2' })).toBe('SEV2');
  });

  it('picks the more severe of two severities in either order', () => {
    expect(moreSevere('SEV3', 'SEV1')).toBe('SEV1');
    expect(moreSevere('SEV1', 'SEV3')).toBe('SEV1');
    expect(moreSevere('SEV2', 'SEV2')).toBe('SEV2');
  });
});

describe('checkTransition: closed is terminal', () => {
  it('lists no onward transitions from closed', () => {
    expect(TRANSITIONS.closed).toEqual([]);
  });

  it.each(STATUSES.map((s) => [s]))('refuses closed -> %s', (to) => {
    const result = checkTransition(incident({ status: 'closed' }), to);
    expect(result.ok).toBe(false);
    expect(result.code).toBe('INVALID_TRANSITION');
  });
});

describe('isPostmortemComplete', () => {
  it.each([
    ['null', null],
    ['undefined', undefined],
    ['an empty object', {}],
    ['empty strings', { summary: '', rootCause: '' }],
    ['whitespace-only strings', { summary: '   ', rootCause: '\n\t ' }],
    ['a summary only', { summary: 'Payments timed out', rootCause: '' }],
    ['a root cause only', { summary: '', rootCause: 'Pool exhausted' }],
    ['a summary with a whitespace root cause', { summary: 'Timed out', rootCause: ' \n' }],
    ['a root cause with a whitespace summary', { summary: ' \t', rootCause: 'Pool exhausted' }],
    ['a missing summary key', { rootCause: 'Pool exhausted' }],
    ['a missing root cause key', { summary: 'Payments timed out' }],
    ['null fields', { summary: null, rootCause: null }],
    ['non-string fields', { summary: 5, rootCause: true }],
  ])('is false for %s', (_label, postmortem) => {
    expect(isPostmortemComplete(postmortem)).toBe(false);
  });

  it('is true when both fields have content', () => {
    expect(isPostmortemComplete(COMPLETE_POSTMORTEM)).toBe(true);
  });

  it('is true when real content is surrounded by whitespace', () => {
    expect(
      isPostmortemComplete({
        summary: '  Payments timed out  ',
        rootCause: '\n Pool exhausted \t',
      }),
    ).toBe(true);
  });

  it('ignores other keys on the postmortem', () => {
    expect(isPostmortemComplete({ ...COMPLETE_POSTMORTEM, actionItems: [], owner: 'Priya' })).toBe(
      true,
    );
  });
});

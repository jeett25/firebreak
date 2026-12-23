/**
 * A recorded Firebreak run. **No longer wired to anything.**
 *
 * It stood in for the agents while the AI investigation panel was built (Session 4), and
 * Session 6 replaced `useAgentRun`'s body with a real `EventSource` against Firebreak's
 * stream. The swap touched only that one file, which was the point of recording a fixture
 * on the real event contract rather than designing the panel against a static array.
 *
 * It is kept because it is still the cheapest way to exercise `runReducer` and the six
 * result shapes without a database, a model or a lab: Session 11's component tests use it
 * as their fixture. `at` is milliseconds from the start of the run — the real stream sends
 * absolute timestamps and a `seq`.
 */
export const RUN_ID = 'run_2f9c41a8';

export const AGENT_RUN = [
  {
    at: 0,
    type: 'run',
    data: {
      runId: RUN_ID,
      status: 'investigating',
      model: { commander: 'strong', specialist: 'cheap' },
      startedAt: null,
    },
  },
  {
    at: 900,
    type: 'plan',
    data: {
      summary:
        'Confirm where the cart errors start, then look for anything that changed just before they did.',
      steps: [
        'Measure the cart error ratio and check whether its cache is implicated.',
        'Find a failing trace and read the error on the innermost failing span.',
        'List flag changes and deploys in the 15 minutes before onset.',
        'Check the cart runbook and past incidents with the same symptom.',
      ],
      dispatched: ['metrics', 'tracelog', 'change', 'knowledge'],
    },
  },

  // The four specialists run in parallel, so their events interleave.
  {
    at: 1400,
    type: 'step',
    data: { id: 's1', agent: 'metrics', label: 'Querying Prometheus', status: 'running' },
  },
  {
    at: 1500,
    type: 'step',
    data: { id: 's2', agent: 'tracelog', label: 'Searching traces', status: 'running' },
  },
  {
    at: 1600,
    type: 'step',
    data: { id: 's3', agent: 'change', label: 'Reading the change log', status: 'running' },
  },
  {
    at: 1700,
    type: 'step',
    data: { id: 's4', agent: 'knowledge', label: 'Retrieving runbooks', status: 'running' },
  },

  {
    at: 2600,
    type: 'tool_call',
    data: {
      id: 't1',
      stepId: 's1',
      agent: 'metrics',
      server: 'mcp-prometheus',
      tool: 'query_range',
      durationMs: 410,
      query:
        'sum(rate(traces_span_metrics_calls_total{service_name="cart",status_code="STATUS_CODE_ERROR"}[2m]))\n  /\nsum(rate(traces_span_metrics_calls_total{service_name="cart"}[2m]))',
      result: {
        kind: 'series',
        unit: 'ratio',
        points: [0, 0, 0.01, 0.02, 0.31, 0.58, 0.69, 0.73, 0.73],
        note: '9 points at 2m resolution. Onset between 02:12 and 02:14Z.',
      },
    },
  },
  {
    at: 3100,
    type: 'tool_call',
    data: {
      id: 't2',
      stepId: 's1',
      agent: 'metrics',
      server: 'mcp-prometheus',
      tool: 'query',
      durationMs: 180,
      query:
        'histogram_quantile(0.95, sum by (le) (rate(valkey_command_duration_seconds_bucket[5m])))',
      result: {
        kind: 'scalar',
        unit: 's',
        value: 0.0019,
        note: 'valkey-cart p95 is flat. The cache is healthy.',
      },
    },
  },
  {
    at: 3400,
    type: 'finding',
    data: {
      id: 'f-metrics-1',
      agent: 'metrics',
      kind: 'evidence',
      title: 'cart error ratio at 0.73 and climbing',
      body: 'Onset between 02:12 and 02:14Z. valkey-cart p95 latency is flat at 1.9ms, so this is not the cache.',
      confidence: 0.9,
      toolCallIds: ['t1', 't2'],
    },
  },
  {
    at: 3500,
    type: 'step',
    data: { id: 's1', agent: 'metrics', status: 'done', durationMs: 2100 },
  },

  {
    at: 3900,
    type: 'tool_call',
    data: {
      id: 't3',
      stepId: 's2',
      agent: 'tracelog',
      server: 'mcp-jaeger',
      tool: 'search_traces',
      durationMs: 640,
      query: 'service=cart tags={"error":"true"} lookback=10m limit=50',
      result: {
        kind: 'table',
        columns: ['traceId', 'rootSpan', 'errorSpan', 'durationMs'],
        rowCount: 50,
        note: '41 of 50 failed inside oteldemo.CartService/AddItem.',
      },
    },
  },
  {
    at: 4500,
    type: 'tool_call',
    data: {
      id: 't4',
      stepId: 's2',
      agent: 'tracelog',
      server: 'mcp-opensearch',
      tool: 'search_logs',
      durationMs: 520,
      query: 'service:cart AND level:error AND @timestamp:[now-10m TO now]',
      result: {
        kind: 'logs',
        lines: [
          "02:14:07Z cart ERROR Can't access cart storage. System.Exception: Wasn't able to connect to redis",
          '02:14:07Z cart ERROR   at cart.cartstore.ValkeyCartStore.AddItemAsync(String userId, String productId, Int32 quantity)',
          "02:14:11Z cart ERROR Can't access cart storage. System.Exception: Wasn't able to connect to redis",
        ],
        note: '38 matching lines, 3 shown.',
      },
    },
  },
  {
    at: 4800,
    type: 'finding',
    data: {
      id: 'f-tracelog-1',
      agent: 'tracelog',
      kind: 'evidence',
      title: 'CartService/AddItem throwing "Can\'t access cart storage"',
      body: '41 of the last 50 sampled traces failed inside CartService itself. None failed inside valkey-cart, so the cart service is reporting a connection it is not actually attempting.',
      confidence: 0.86,
      toolCallIds: ['t3', 't4'],
    },
  },
  {
    at: 4900,
    type: 'step',
    data: { id: 's2', agent: 'tracelog', status: 'done', durationMs: 3400 },
  },

  {
    at: 5200,
    type: 'tool_call',
    data: {
      id: 't5',
      stepId: 's3',
      agent: 'change',
      server: 'mcp-changes',
      tool: 'recent_changes',
      durationMs: 150,
      query: 'service=cart window=30m',
      result: {
        kind: 'table',
        columns: ['at', 'kind', 'detail'],
        rowCount: 1,
        note: 'One change: flag cartFailure off → on at 02:12:40Z. No deploys, no scaling events.',
      },
    },
  },
  {
    at: 5600,
    type: 'tool_call',
    data: {
      id: 't6',
      stepId: 's3',
      agent: 'change',
      server: 'mcp-changes',
      tool: 'flag_state',
      durationMs: 90,
      query: 'cartFailure',
      result: {
        kind: 'json',
        value: {
          flag: 'cartFailure',
          defaultVariant: 'on',
          variants: { on: true, off: false },
          changedAt: '02:12:40Z',
        },
      },
    },
  },
  {
    at: 5900,
    type: 'finding',
    data: {
      id: 'f-change-1',
      agent: 'change',
      kind: 'evidence',
      title: 'cartFailure flag enabled at 02:12:40Z',
      body: 'Two minutes before the error onset. It is the only change to cart in the last 30 minutes.',
      confidence: 0.96,
      toolCallIds: ['t5', 't6'],
    },
  },
  { at: 6000, type: 'step', data: { id: 's3', agent: 'change', status: 'done', durationMs: 4400 } },

  {
    at: 6300,
    type: 'tool_call',
    data: {
      id: 't7',
      stepId: 's4',
      agent: 'knowledge',
      server: 'rag',
      tool: 'retrieve',
      durationMs: 780,
      query: 'cart storage errors "Can\'t access cart storage" redis connection',
      result: {
        kind: 'citations',
        items: [
          {
            source: 'runbooks/cart.md#storage-errors',
            score: 0.91,
            excerpt:
              'If cart returns storage errors while valkey-cart is healthy, check the cartFailure flag first. It fails AddItem without touching the cache.',
          },
          {
            source: 'postmortems/INC-2.md',
            score: 0.74,
            excerpt:
              'productCatalogFailure was enabled by a config push and produced the same shape: service-level errors with a healthy dependency.',
          },
        ],
      },
    },
  },
  {
    at: 6600,
    type: 'finding',
    data: {
      id: 'f-knowledge-1',
      agent: 'knowledge',
      kind: 'evidence',
      title: 'Runbook names cartFailure first for this exact symptom',
      body: 'runbooks/cart.md: storage errors with a healthy valkey-cart point at the cartFailure flag. INC-2 three days ago was the same shape in product-catalog.',
      confidence: 0.8,
      toolCallIds: ['t7'],
    },
  },
  {
    at: 6700,
    type: 'step',
    data: { id: 's4', agent: 'knowledge', status: 'done', durationMs: 5000 },
  },

  {
    at: 7000,
    type: 'step',
    data: { id: 's5', agent: 'commander', label: 'Ranking hypotheses', status: 'running' },
  },
  {
    at: 8100,
    type: 'hypotheses',
    data: [
      {
        id: 'h1',
        cause: 'The cartFailure feature flag is causing cart storage errors',
        service: 'cart',
        category: 'feature flag',
        confidence: 0.89,
        evidenceIds: ['f-change-1', 'f-tracelog-1', 'f-knowledge-1'],
        reasoning:
          'The flag change precedes onset by two minutes, failures start inside CartService rather than its cache, and the runbook names this flag for this symptom.',
      },
      {
        id: 'h2',
        cause: 'valkey-cart is refusing connections from cart',
        service: 'valkey-cart',
        category: 'dependency',
        confidence: 0.08,
        evidenceIds: ['f-metrics-1'],
        reasoning:
          'The log line says redis, but valkey-cart p95 is flat and no span fails inside it. The message is what the flag makes cart report, not what happened.',
      },
      {
        id: 'h3',
        cause: 'A cart deploy introduced a regression',
        service: 'cart',
        category: 'deploy',
        confidence: 0.03,
        evidenceIds: ['f-change-1'],
        reasoning: 'Ruled out: there is no deploy to cart in the window.',
      },
    ],
  },
  {
    at: 8300,
    type: 'step',
    data: { id: 's5', agent: 'commander', status: 'done', durationMs: 1300 },
  },

  {
    at: 8600,
    type: 'step',
    data: {
      id: 's6',
      agent: 'commander',
      label: 'Dry-running the proposed action',
      status: 'running',
    },
  },
  {
    at: 9600,
    type: 'proposal',
    data: {
      actionType: 'disable_flag',
      params: { flag: 'cartFailure', service: 'cart' },
      tier: 2,
      rationale:
        'cartFailure was enabled two minutes before the error onset, the failing spans are inside CartService rather than its cache, and the cart runbook names this flag for this exact symptom.',
      evidenceRefs: ['f-change-1', 'f-tracelog-1', 'f-knowledge-1'],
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
  },
  {
    at: 9800,
    type: 'step',
    data: { id: 's6', agent: 'commander', status: 'done', durationMs: 1200 },
  },
  {
    at: 10000,
    type: 'run',
    data: { runId: RUN_ID, status: 'awaiting_approval' },
  },
];

/** Running totals, emitted alongside the events so the cost meter has something to show. */
export const AGENT_RUN_COST = {
  tokensIn: 48210,
  tokensOut: 6140,
  usd: 0.21,
  toolCalls: 7,
  wallMs: 10000,
  capUsd: 2.0,
};

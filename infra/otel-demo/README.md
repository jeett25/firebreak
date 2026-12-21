# OpenTelemetry Demo (pinned)

The target system Firebreak investigates. `upstream/` holds unmodified files from
[opentelemetry-demo 3.2.0](https://github.com/open-telemetry/opentelemetry-demo/tree/3.2.0)
(Apache-2.0): only the config the prebuilt images need. Its `.env` is renamed to `demo.env`, because
`.env` files are ignored by git.

- `overrides.yml`, `overrides.env`: what we change, and why
- `otelcol-firebreak.yml`: collector changes
- `set_flag.py`: turns faults on and off (`make flag KEY=paymentFailure VALUE=100%`)
- `run/`: live flag state, created by `make lab`, not in git

To upgrade: copy the same files from the new tag, update `DEMO_VERSION` in `overrides.env`, and
compare `../prometheus/prometheus.yml` with the new upstream file.

# Recorded replays

The public demo's content, as portable documents. A replay is a finished investigation frozen
into a self-contained bundle: the run, its findings and its whole event timeline. The demo serves
these with `DEMO_MODE=replay`, which calls no model, accepts no alerts and needs neither the lab
nor an API key.

They live here, in git, and not only in Postgres, because the database is disposable and these
are not. `import` drops the original `run_id` on purpose -- the run it names does not exist on the
demo host, and a replay is meant to stand on its own.

| file | what it shows |
|---|---|
| `specialists-hidden-evidence.json` | The commander and four specialists solve `payment-flag-hidden`: the flag is the cause, the change feed never recorded it, and they find it anyway. 67 events, 7 findings, resolved. |
| `baseline-hidden-evidence.json` | The single-agent baseline on **the same fault**: it names the right service and then proposes nothing. 27 events, 2 findings, escalated. Shown next to the one above, this pair is the measured result in section 1 of `docs/RESULTS.md`. |
| `payment-flag-approved.json` | The complete loop on an easier fault: diagnosis, proposal, a real human approval, execution, verification. 73 events, 8 findings. |
| `baseline-no-telemetry.json` | What a run looks like with the telemetry stack down. Kept unpublished: it is useful for showing degradation, not for the front page. |

```sh
make replay R=<run_id> ID=<slug> TITLE="..."      # freeze a finished run
docker compose exec firebreak python -m firebreak.replays export <slug> > evals/replays/<slug>.json
docker compose exec -T firebreak python -m firebreak.replays import /tmp/<slug>.json
```

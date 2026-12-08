# evals/

Real memory-quality harness for agnova's git-backed memory (not a chassis placeholder —
see [`kaiverse-io/qortia`](https://github.com/kaiverse-io/qortia)'s `evals/` for the
equivalent server-side harness that already existed for `QortiaMemoryBackend`).

## Why this exists

`GitMemoryBackend` (`src/agnova/memory/git_backend.py`) is the default memory backend —
every agent that hasn't been pointed at a Qortia instance uses it. Until this harness,
nothing had ever measured its recall quality: one narrow two-file test was the entire
coverage. `QortiaMemoryBackend` needs no equivalent harness — it does no local ranking at
all (`qortia_backend.py` is a thin HTTP client; all scoring happens server-side, already
covered by Qortia's own REH).

`GitMemoryBackend` has no semantic model by design (that's Qortia's job) — its ranking is
pure `(match_count, mtime)`. So this harness measures whether that ranking is *robust*,
not whether it "understands" paraphrase. A case failing because two texts share no
vocabulary at all is not a bug, it's the backend's documented ceiling. A case failing
because of a real matching/ranking defect is.

## Harness

| Script | Role |
|--------|------|
| `run_recall_eval.py` | Recall@5/@10, MRR, and explicit expectation checks against a real `GitMemoryBackend` on a real temp directory — no server, no mocks |

```bash
uv run python evals/run_recall_eval.py evals/datasets/git_recall_v1.json
```

Report: `evals/results/git_recall_latest.json`.

## What building this found (and fixed)

Two real bugs in `git_backend.py`, both caught by the first real run of this harness, both
fixed in the same change:

1. **`recall()` matched the entire query as one literal phrase.** A query like
   `"rate limiting AuthService"` only matched a file containing that exact substring
   verbatim — every ordinary multi-word query returned zero results unless it happened to
   quote the source exactly. Fixed: the query is now split into words and ANDed
   (word-boundary, case-insensitive) — matching Qortia's own `plainto_tsquery` precedent
   (`qortia:docs/03-eval-strategy.md` in the qortia repo: exact-token, no stemming, no fuzzy
   fallback — the fix keeps that same determinism principle, just per-word instead of
   whole-phrase).
2. **Raw substring matching had no word boundary.** A query for `"cat"` matched inside
   `"category"`, letting an unrelated file inflate its match count — and outrank the real
   answer — purely by containing the query as a substring of a longer word. Fixed with
   `\bterm\b` regex matching.

A third, smaller bug: `_RECALL_MAX_TOTAL_CHARS` is documented as a hard cap but the loop
checked it *after* appending a snippet, so the combined total could exceed it by one
snippet's length (measured: 4022 chars against a 4000 cap). Fixed to check prospectively.

## What's a real limitation, not a bug

`geh-002` (in `datasets/git_recall_v1.json`) seeds a ground truth mentioning "Redis" once
against a hard negative repeating "Redis" five times. Match-count-primary ranking lets the
hard negative outrank the true answer — the harness deliberately does *not* assert
top-5 ranking on that case (see `ground_truth_in_top_5` in the dataset / `run_recall_eval.py`'s
`_check_ground_truth_ranking`), because "fix" here would mean adding frequency-weighted or
semantic scoring — i.e. becoming Qortia. That tradeoff belongs to whoever picks a backend,
not something this harness should paper over.

## Current results (first real run, 2026-08-09)

10/10 cases pass. `case_pass_rate=1.000`, `recall_at_5=0.889`, `recall_at_10=0.889`,
`mrr=0.481` — floors set at 5% below this baseline (`RECALL_AT_5_FLOOR=0.80`,
`MRR_FLOOR=0.40` in `run_recall_eval.py`), matching Qortia REH's own convention for setting
floors from a measured number rather than a guessed target.

---

> **Bucket D.** Two different things get evaluated; they live apart because they answer different
> questions and fail differently.

| | `evals/dev/` — dev-agent evals | runtime / product evals |
| --- | --- | --- |
| Question | Does this skill, rule or tool make the *coding agent* better at working on this repo? | Does the *agent this product ships* do its job for users? |
| Subject | `.agents/skills/`, AGENTS.md rules, MCP tools | the product's own prompts, tools and policies |
| Runs | on agent-affecting PRs (`adlc-gate.yaml`), `just eval-gate` | the project's own pipeline; stamped under `evals/runtime/` only when `has_runtime_agent` is on |
| Gate | lift >= 0, zero regressed cases, within token/cost budget | the project's thresholds, usually pass^k |

`metrics.py` is shared: `pass@k`, `pass^k`, and cost per passing trial.

## Dev-agent evals (`evals/dev/`)

`just eval-gate` runs `evals/dev/ablate_skill.py --gate` over `evals/dev/golden/*.json` (files named
`*.example.json` are ignored, so a fresh stamp is a no-op with a notice, not a silent pass).

One fixture per skill: cases with `k` recorded trials for a `baseline` arm (without the skill) and
a `with_skill` arm, optionally with per-trial `tokens` and `cost_usd` and a `budget`. The gate fails
on **negative lift**, on **any case whose with-skill pass rate drops below baseline**, or when the
with-skill arm exceeds its budget. See `golden/skill-ablation.example.json`.

- **Golden cases are recorded, not authored.** Replay real tasks with and without the skill, store
  the outcomes. A hand-written pass/fail value proves nothing. Chassis ships no real fixtures
  because they are project-specific.
- **`lift == 0` passes but is flagged `prune_candidate`:** a skill with no measured benefit costs
  context on every session. `/dev-coach` reports it with the other pruning signals (see
  [chassis's skill-lifecycle-principles.md](https://github.com/kaiverse-io/chassis/blob/main/docs/explanation/skill-lifecycle-principles.md)
  for each trigger and its instrument).
- **Use `k >= 3` where a trial is non-deterministic.** `pass@k` says the agent *can* do it;
  `pass^k` says it *reliably* does. Gate on `pass^k` for anything a user depends on.
- **Cost per passing trial** counts every trial's tokens, failures included, so a skill that wins by
  burning 5x the tokens shows up.
- **Provenance & freshness (Inspect AI rule):** Record a top-level `provenance` block
  (`service.version`, `vcs.revision`, `vcs.dirty`, `skill_sha256` / `definition_sha256`,
  `gen_ai.request.model`). Both `ablate_skill.py --gate` and `passk_gate.py` reject `vcs.dirty: true`
  and fail when the recorded hash no longer matches the file on disk (pass `--allow-stale` to
  override hash drift during local checks).

## Do not over-build the runner

This directory reduces *recorded* results. For running trials, prefer an OSS runner:

- **[Inspect AI](https://inspect.aisi.org.uk/)** (UK AISI): Python tasks, solvers and scorers;
  `Epochs(n, reducers)` repeats each sample and reduces the scores (it ships a `pass_at_k` reducer;
  verify whether a `pass^k` reducer exists in your version before relying on one, or export the
  per-epoch scores into a fixture here). Best when you want sandboxed agent runs and logs.
- **[Promptfoo](https://www.promptfoo.dev/)**: YAML config, `--repeat` / `evaluateOptions.repeat`
  to run each test several times, assertions, and a red-teaming mode. Best for prompt and
  tool-routing checks that need no custom code.

Chassis adopts neither by default: both are heavy dependencies and the right pick depends on the
project. Add one when a fixture needs more than recorded booleans, and keep `ablate_skill.py` as
the gate that reads its exported results.

## Why eval-driven, not eval-at-the-end

The harness should exist at the **start** of the phase that exercises real model calls. An
unaudited LLM judge self-certifies: audit it (bias-test its error rate) before trusting it as a
gate. Adding a skill or MCP tool with no ablation is how context rot and tool misrouting start.

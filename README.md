# ORVIL Studios · SQL evaluation pilot

[Open the interactive demo](https://codewithjainendra.github.io/orvil-sql-eval/) · [See the model exercise](https://codewithjainendra.github.io/orvil-sql-eval/#models) · [View the container check](https://github.com/CodeWithJainendra/orvil-sql-eval/actions/workflows/verify.yml)

A plausible reverse split passed 164 out of 179 checks. It failed on overlapping separators. Two different valid changes passed all checks.

The pilot uses [Stoolap](https://github.com/stoolap/stoolap/tree/02009fa1aabb7b520f1bbedcd7e2869c748b4bb9) at an Apache-2.0 revision. The workflow fetches the exact upstream commit, builds one public compatibility probe in a Rust container and repeats it six times. To rerun it, select **Actions → ORVIL public SQL check → Run workflow**. No model key is needed.

## Two separate measurements

- The private control replay compared five builds, each with 35 authored and 144 independent assertions. All six rounds agreed.
- In a separate exercise, four Claude Opus 5.6 responses and four fresh Codex agents each produced a Rust function. All eight passed the main suites and 1,024 additional SQL cases per answer. This is a small function exercise. It does not measure autonomous repository repair or rank the two models. The task remains outside the hard set.

The public workflow reproduces the upstream baseline only. The private test inputs, solutions, candidate source and operator dashboard stay separate. ORVIL is independent of the upstream project and model providers.

## Briefs

The demo exports a brief on your device. Share it privately with your ORVIL contact. Never file private briefs, contact details, customer code or credentials in public issues.


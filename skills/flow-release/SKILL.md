---
name: flow-release
description: >
  Execute the P8 GitHub Actions release pipeline (plan, annotated tag & push,
  gh run watch CI tracking, structured PR creation after green CI) and OKF
  knowledge distillation (/flow-release).
argument-hint: "[plan | tag | watch | pr | distill]"
license: MIT
metadata:
  version: "0.2.0"
  author: "okf-ecosystem"
---

# /flow-release — P8 Multi-Platform Release Pipeline & OKF Distillation

Supports `github` (`gh`), `gitlab` (`glab`), `jenkins`, `local` (personal offline), and `custom` providers configured in `profile.toml` (`gh-release` works as an alias).

## Workflow

1. Resolve `<flow-script>` (`../okf-flow/scripts/okf_flow.py`).
2. Verify AC requirement completeness and preview the release plan (dry-run):
   ```bash
   python3 "<flow-script>" verify-spec --stage P8 --json
   python3 "<flow-script>" release plan --json
   ```
3. Verify the working tree is clean and commits against `base_branch` look right. Present the plan (provider, target tag, base branch, PR/MR title) to the user for confirmation.
4. After user confirmation, execute the controlled release sequence:
   ```bash
   python3 "<flow-script>" release tag --execute
   python3 "<flow-script>" release watch --execute
   python3 "<flow-script>" release pr --execute
   ```
   - `pr --execute` blocks automatically if CI is not green (when `require_green_ci = true` and `provider != "local"`).
   - Generated PR/MR descriptions automatically embed the **AC Requirement Completeness Matrix**.
5. Record the tag, CI status/URL, and PR/MR URL in `p8-release.md`.
6. Run OKF knowledge distillation:
   ```bash
   python3 "<flow-script>" distill --json
   ```
   - Promote durable gotchas/decisions to the project OKF brain via `/okf-update` (never silently overwrite `protected: true` / `trust: verified` concepts).
7. Pass `okf_flow.py check` and advance with user approval (`advance --approved` for `DONE`, or `advance --to P11 --approved` for production observation).

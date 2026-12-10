---
name: flow-start
description: >
  Initialize an okf-flow project profile (Python/Java/Go/TypeScript; backend/frontend/fullstack)
  or start a new structured dev run at stage G1 with OKF knowledge recall. Use when starting
  a new feature/fix task or onboarding a repo to okf-flow (/flow-start).
argument-hint: "<task-slug> [--title '...'] [--stack backend|frontend|fullstack] [--lang python]"
license: MIT
metadata:
  version: "0.1.0"
  author: "okf-ecosystem"
---

# /flow-start — Start Structured Dev Run (G1)

## Workflow

1. Resolve `<flow-script>` (`../okf-flow/scripts/okf_flow.py` relative to this skill).
2. Check if `.okf-flow/profile.toml` (or `$OKF_FLOW_ROOT/profile.toml`) exists:
   - If missing, initialize it according to the repo's stack and languages (supports repeatable `--lang python --lang java --lang go --lang typescript`):
     ```bash
     python3 "<flow-script>" init-profile --stack backend --lang python --base-branch release
     ```
   - Remind the user to ensure `.okf-flow/` is in `.gitignore` (or use `OKF_FLOW_ROOT` outside the repo).
3. Start the new run at `G1`:
   ```bash
   python3 "<flow-script>" start <slug> --title "<Task Title>" --json
   ```
4. Load the G1 briefing:
   ```bash
   python3 "<flow-script>" next
   ```
5. **OKF Knowledge Recall**: Locate relevant source files, and if the project has an OKF brain (`okf_brain` in `profile.toml` or `docs/brain/`), run `okf-memory recall --for-path <file>` or `okf_check.py search <brain> --for-path <file>` to pull historical gotchas and rules into `g1-scope.md`.
6. Complete `g1-scope.md` (no code edits allowed!), present scope and open questions to the user, and wait for user approval before advancing to `G2`.

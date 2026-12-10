# Built-in GitHub Actions Release Pipeline (P8)

`okf_flow.py gh-release` implements a safe, 4-step P8 release workflow using `git` and GitHub CLI (`gh`).

## Safety Guarantees

- **Dry-run by default**: Running `plan`, `tag`, `watch`, or `pr` without `--execute` never mutates git remotes or GitHub state.
- **Stage guard**: `--execute` is rejected with exit code `1` unless the active run is in stage `P8`.
- **Clean tree check**: `tag --execute` refuses dirty working trees unless `--allow-dirty` is explicitly passed.
- **Green CI check**: `pr --execute` requires `ci_status: success` in `run.md` when `require_green_ci = true` (override only via `--skip-ci-check`).

## Sequence

```bash
FLOW="python3 <abs-path-to-okf-flow>/scripts/okf_flow.py"

# 1. Inspect diff vs base_branch, dirty files, and candidate tag
$FLOW gh-release plan --json

# 2. After user confirms, create & push annotated tag
$FLOW gh-release tag --execute

# 3. Wait for triggered GitHub Actions workflow run and record ci_run_id/ci_status
$FLOW gh-release watch --execute

# 4. Generate structured PR body from G1/G2/P5/P7 artifacts and open PR
$FLOW gh-release pr --execute

# 5. Export OKF knowledge distillation summary for /okf-update
$FLOW distill --json
```

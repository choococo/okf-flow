# Contributing to okf-flow

## Core Principles

1. **Zero Runtime Dependencies**: `skills/okf-flow/scripts/okf_flow.py` must run on Python 3 standard library only so it works anywhere without `pip`/`uv` install friction.
2. **OKF v0.3 Compatibility**: Every stage playbook under `skills/okf-flow/assets/stages/` and every generated ledger artifact must remain valid OKF v0.3 Markdown.

## Commit & Branch Conventions

- **Conventional Commits** (enforced via `okf_flow.py guard commit` and `.pre-commit-config.yaml`):
  - Format: `<type>(<optional scope>): <concise imperative summary>`
  - Allowed types: `feat`, `fix`, `docs`, `refactor`, `test`, `chore`, `perf`, `ci`, `build`, `style`, `revert`
  - Subject length: `<= 72` characters (aim for `<= 50`)
  - Example: `feat(guard): add conventional commit validator`
- **Branches**: Use descriptive branches such as `feat/<slug>`, `fix/<slug>`, `docs/<slug>`, `refactor/<slug>`. Never commit directly to `main` or `release` in team repos.

## Local Quality Checks

```bash
# Lint & format check (ruff)
uvx ruff check .
uvx ruff format --check .

# Zero-dependency unit tests
python3 -m unittest discover -s tests -v

# Optional: install git commit-msg & pre-commit hooks
python3 skills/okf-flow/scripts/okf_flow.py init-hooks --install-git-hooks
pre-commit install --hook-type pre-commit --hook-type commit-msg
```

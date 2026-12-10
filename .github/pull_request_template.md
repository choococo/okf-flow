## Summary

<!-- Concise summary of the single core intent of this PR -->

## Requirement Completeness Matrix (AC)

| AC | P5 Independent Review | Verification Evidence |
| :--- | :---: | :--- |
| `AC-01` | `PASS` | |

## Verification Checklist

- [ ] `uvx ruff check .` and `uvx ruff format --check .` pass with zero warnings
- [ ] `python3 -m unittest discover -s tests -v` passes
- [ ] Zero third-party runtime dependencies introduced into `skills/okf-flow/scripts/okf_flow.py`
- [ ] Commit messages follow Conventional Commits (`<type>(<scope>): <summary>`, <= 72 chars)
- [ ] No secrets, tokens, or company-internal hostnames/credentials committed

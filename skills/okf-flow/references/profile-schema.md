# L2 Profile & Hook Schema Reference (`profile.toml`)

`profile.toml` captures repository-specific settings while keeping the global stage machine identical across projects.

## Schema

```toml
[project]
name = "order-service"
stack = "backend"                  # backend | frontend | fullstack
languages = ["python"]             # Built-in: python, java, go, typescript
base_branch = "release"            # Base branch for P5 diff and P8 PR
okf_brain = "docs/brain"           # Optional project OKF root for recall & distill

# Optional for fullstack / multi-language monorepos:
[[modules]]
name = "api"
path = "backend"
language = "python"

[[modules]]
name = "web"
path = "frontend"
language = "typescript"

[workflow]
mode = "enterprise"                # personal | enterprise | custom
required_stages = ["G1", "G2", "G3", "G4", "P5", "P6", "P7", "P8"]
optional_stages = ["P11"]
approval_stages = ["G1", "G2", "P8"]
require_ac_traceability = true     # Verify AC-xx mapping across P5/P7/P8

[release]
provider = "gitlab"                # github | gitlab | jenkins | local | custom
tag_pattern = "test/{date}-{slug}" # Placeholders: {date}, {slug}, {run_id}
require_green_ci = true            # Blocks `release pr --execute` until CI passes (ignored in local mode)
draft_pr = false
tag_command = ""                   # Optional custom command override
watch_command = ""                 # Required for jenkins/custom CI watch
pr_command = ""                    # Required for jenkins/custom PR/MR creation

[hooks.review]
command = ""                       # External code reviewer CLI (runs against base_branch..HEAD)
reviewer_ignore = ["uv.lock", "dist/*"]

[hooks.test_data]
mode = "readonly_db"               # readonly_db | frontend_scenarios | readonly_db_and_scenarios
command = ""                       # Optional read-only DB query wrapper or scenario generator

[hooks.verify]
mode = "api_and_logs"              # api_and_logs | browser_e2e | api_and_browser_e2e
command = ""                       # Optional API/E2E verification runner
log_command = ""                   # Optional test-env log fetcher

[flow_routing]
default_flow = "development"       # Standard flow for L2/L3 or escalated runs
lite_flow = "development-lite"     # Lean flow for L0/L1 low-risk changes
lite_levels = ["L0", "L1"]         # Risk levels routed to lite_flow
escalate_on_sql = true             # Auto-escalate L0/L1 to default_flow if diff touches SQL/migrations

[capabilities.dbx_test]
description = "Read-only test database CLI"
check_cmd = "psql --version"       # Checked via PATH binary lookup (side-effect free)
required_env = ["TEST_DB_DSN"]     # Verified by `doctor` as SET/MISSING without printing values
hint = "Export TEST_DB_DSN for read-only test database access."
```

## Custom Flows (`.okf-flow/flows/*.toml`)

Built-in flows (`development`, `development-lite`, `debug`, `sql-delivery`) can be extended or overridden by adding TOML files under `<flow_root>/flows/*.toml`:

```toml
[flow]
id = "sql-delivery"
name = "统计口径与 SQL 交付"
kind = "sop"                       # dev | debug | sop
requires = ["dbx_test"]

[[steps]]
id = "S1"
name = "口径与需求确认"
artifact = "s1-metrics-scope.md"
gate = "manual"                    # manual | conditional | on_demand | auto | deploy_verify
when = "always"                    # always | diff_touches_sql | never
allow_edit_code = false
allow_db_readonly = true
```

## Storage Hygiene

Keep `.okf-flow/` out of business repo Git history (add `.okf-flow/` to `.gitignore`, or point `OKF_FLOW_ROOT=~/.okf-flow/workspaces/<repo>`).

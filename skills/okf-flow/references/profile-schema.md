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
```

## Storage Hygiene

Keep `.okf-flow/` out of business repo Git history (add `.okf-flow/` to `.gitignore`, or point `OKF_FLOW_ROOT=~/.okf-flow/workspaces/<repo>`).

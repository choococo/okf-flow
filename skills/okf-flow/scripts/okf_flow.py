#!/usr/bin/env python3
"""okf_flow.py — Zero-dependency OKF-Native Agent Coding Workflow CLI engine (v0.2.0).

Pure Python 3 standard library implementation combining OKF v0.3 theory with
proven industry SDD & agent-verification patterns:
- Workflow Modes: `personal` (lean, optional skips) | `enterprise` (full gates) | `custom`
- Required vs Optional stage policy (`--skip` allowed ONLY on optional stages)
- Automated Requirement Completeness (`AC-01`, `AC-02`...) traceability verification (`verify-spec`)
- Multi-platform Release / CI providers: `github` | `gitlab` | `jenkins` | `local` | `custom`
  (with `gh-release` preserved as a backward-compatible alias for `release`)
- Dual-track deterministic stage machine (`G1..P11` dev track + `O1..O2` debug track)
- Host lifecycle hook engine (`hook-eval` for Claude Code `PreToolUse`/`Stop` + `init-hooks`)
- Code-level guardrails: read-only stage lock, read-only SQL check, `--no-verify` & force-push blocker, secret scan
- OKF knowledge distillation output for `/okf-update` feedback loop

Exit codes:
  0 = ok
  1 = gate blocked / check failed / guard denied
  2 = usage error or resource not found (and Claude Code hook block signal in `hook-eval`)
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

try:
    import tomllib  # Python 3.11+
except ModuleNotFoundError:  # pragma: no cover
    tomllib = None  # type: ignore[assignment]

VERSION = "0.2.0"
SCRIPT_DIR = Path(__file__).resolve().parent
SKILL_DIR = SCRIPT_DIR.parent
ASSETS_DIR = SKILL_DIR / "assets"
STAGES_DIR = ASSETS_DIR / "stages"
LANGUAGES_DIR = ASSETS_DIR / "languages"

DEV_STAGES = ("G1", "G2", "G3", "G4", "P5", "P6", "P7", "P8", "P11")
DEBUG_STAGES = ("O1", "O2")

WORKFLOW_MODES: dict[str, dict[str, Any]] = {
    "personal": {
        "description": "个人开发轻量模式：保留需求AC、编码、单测、独立评审与发版；G2/P6/P7/P11 可按需跳过",
        "required_stages": ["G1", "G3", "G4", "P5", "P8"],
        "optional_stages": ["G2", "P6", "P7", "P11"],
        "approval_stages": ["G1", "P8"],
        "default_provider": "github",
        "default_base_branch": "main",
        "require_ac_traceability": True,
    },
    "enterprise": {
        "description": "公司内部严控模式：G1-P8 全阶段必选（含方案批准、测库取数、测服验证、CI门禁），仅 P11 可选",
        "required_stages": ["G1", "G2", "G3", "G4", "P5", "P6", "P7", "P8"],
        "optional_stages": ["P11"],
        "approval_stages": ["G1", "G2", "P8"],
        "default_provider": "gitlab",
        "default_base_branch": "release",
        "require_ac_traceability": True,
    },
    "custom": {
        "description": "自定义模式：在 profile.toml [workflow] 中自由配置必选/可选/审批阶段",
        "required_stages": ["G1", "G2", "G3", "G4", "P5", "P8"],
        "optional_stages": ["P6", "P7", "P11"],
        "approval_stages": ["G1", "G2", "P8"],
        "default_provider": "github",
        "default_base_branch": "release",
        "require_ac_traceability": True,
    },
}

RELEASE_PROVIDERS = ("github", "gitlab", "jenkins", "local", "custom")

STAGE_META: dict[str, dict[str, Any]] = {
    "G1": {
        "name": "需求理解",
        "track": "dev",
        "artifact": "g1-scope.md",
        "needs": [],
        "next_default": "G2",
        "allowed_next": ["G2", "G3"],
        "requires_approval": True,
        "allow_edit_code": False,
        "allow_release": False,
        "allow_db_readonly": True,
        "template_title": "G1 需求理解、范围与验收标准（AC）",
        "template_sections": [
            "## 需求目标与验收标准（AC）",
            "## 相关代码与 OKF 历史知识（`code_refs`）",
            "## 影响范围与边界",
            "## 待确认疑问",
        ],
        "template_hints": {
            "## 需求目标与验收标准（AC）": (
                "<!-- TODO: 按编号列出可验证的验收标准，供 P5/P7/P8 自动核对完整度，例如：\n"
                "- [ ] AC-01: 当订单超时未支付时自动关闭并释放库存\n"
                "- [ ] AC-02: 重复回调保持幂等且不报错 -->"
            )
        },
    },
    "G2": {
        "name": "方案设计",
        "track": "dev",
        "artifact": "g2-spec.md",
        "needs": ["g1-scope.md"],
        "next_default": "G3",
        "allowed_next": ["G3", "G1"],
        "requires_approval": True,
        "allow_edit_code": False,
        "allow_release": False,
        "allow_db_readonly": True,
        "template_title": "G2 方案设计、契约与风险清单",
        "template_sections": [
            "## 改动计划与变更点",
            "## 接口 / 数据 / 前后端契约",
            "## 风险清单与回滚策略",
            "## 关联历史文档",
        ],
    },
    "G3": {
        "name": "编码实现",
        "track": "dev",
        "artifact": "g3-walkthrough.md",
        "needs": ["g1-scope.md"],
        "next_default": "G4",
        "allowed_next": ["G4", "G2"],
        "requires_approval": False,
        "allow_edit_code": True,
        "allow_release": False,
        "allow_db_readonly": True,
        "template_title": "G3 改动清单与代码走读",
        "template_sections": [
            "## 改动文件清单",
            "## 关键实现走读",
            "## 与 Spec 偏差说明",
            "## 自检记录",
        ],
    },
    "G4": {
        "name": "单测验收",
        "track": "dev",
        "artifact": "g4-test.md",
        "needs": ["g3-walkthrough.md"],
        "next_default": "P5",
        "allowed_next": ["P5", "G3"],
        "requires_approval": False,
        "allow_edit_code": True,
        "allow_release": False,
        "allow_db_readonly": False,
        "template_title": "G4 编译、Lint 与单元测试记录",
        "template_sections": [
            "## 执行命令与环境",
            "## 编译与静态检查结果",
            "## 单元测试结果与覆盖范围",
            "## 未覆盖项说明（留待 P6/P7）",
        ],
    },
    "P5": {
        "name": "独立评审",
        "track": "dev",
        "artifact": "p5-review.md",
        "needs": ["g4-test.md"],
        "next_default": "P6",
        "allowed_next": ["P6", "P7", "P8", "G3"],
        "requires_approval": False,
        "allow_edit_code": False,
        "allow_release": False,
        "allow_db_readonly": False,
        "template_title": "P5 独立上下文代码评审与需求完整度核对",
        "template_sections": [
            "## 评审范围（Base Branch Diff vs Spec）",
            "## 需求完整度核对矩阵（AC Traceability）",
            "## 质量门禁与自动化审查工具输出",
            "## 发现问题分级（Blocker / Major / Minor）",
            "## 评审结论（PASS / REWORK）",
        ],
        "template_hints": {
            "## 需求完整度核对矩阵（AC Traceability）": (
                "<!-- TODO: 逐条核对 G1/G2 中每条 AC-xx，例如：\n"
                "- AC-01: PASS — `src/order.py` 已实现超时释放逻辑且单测覆盖\n"
                "- AC-02: GAP — 缺少并发重复回调边界测试 -->"
            )
        },
    },
    "P6": {
        "name": "测试方案",
        "track": "dev",
        "artifact": "p6-test-plan.md",
        "needs": ["p5-review.md"],
        "next_default": "P7",
        "allowed_next": ["P7", "P8", "G3"],
        "requires_approval": False,
        "allow_edit_code": False,
        "allow_release": False,
        "allow_db_readonly": True,
        "template_title": "P6 可执行测试方案与脱敏样本",
        "template_sections": [
            "## 测试目标与环境前提",
            "## 测试数据样本（只读查询 / 脱敏 ID / 前端场景矩阵）",
            "## 可执行用例清单（映射 AC-xx：正向 / 边界 / 异常）",
            "## 预期结果与日志/状态核对点",
        ],
    },
    "P7": {
        "name": "执行验证",
        "track": "dev",
        "artifact": "p7-verify.md",
        "needs": ["p5-review.md"],
        "next_default": "P8",
        "allowed_next": ["P8", "G3"],
        "requires_approval": False,
        "allow_edit_code": False,
        "allow_release": False,
        "allow_db_readonly": True,
        "template_title": "P7 执行验证与证据记录",
        "template_sections": [
            "## 验证方式（本地 / 测服 / 浏览器）",
            "## 需求验收结果明细（逐条映射 AC-xx）",
            "## 接口响应、日志与数据核对证据",
            "## 验证结论（PASS / REWORK）",
        ],
    },
    "P8": {
        "name": "提测发布",
        "track": "dev",
        "artifact": "p8-release.md",
        "needs": ["p5-review.md"],
        "next_default": "DONE",
        "allowed_next": ["DONE", "P11"],
        "requires_approval": True,
        "allow_edit_code": False,
        "allow_release": True,
        "allow_db_readonly": False,
        "template_title": "P8 提测发布、CI 追踪与 PR/MR 记录",
        "template_sections": [
            "## 基线同步与冲突检查",
            "## Tag 与 CI 状态（GitHub / GitLab / Jenkins / Local）",
            "## PR / MR 链接与变更摘要",
            "## OKF 知识蒸馏候选（踩坑 / 规范 / 决策）",
        ],
    },
    "P11": {
        "name": "上线观察",
        "track": "dev",
        "artifact": "p11-observe.md",
        "needs": ["p8-release.md"],
        "next_default": "DONE",
        "allowed_next": ["DONE"],
        "requires_approval": False,
        "allow_edit_code": False,
        "allow_release": False,
        "allow_db_readonly": True,
        "template_title": "P11 上线观察与生产只读核对",
        "template_sections": [
            "## 上线窗口与指标基线",
            "## 日志与错误率观察",
            "## 生产只读核对 SQL 与结果",
            "## 最终结论",
        ],
    },
    "O1": {
        "name": "只读取证",
        "track": "debug",
        "artifact": "o1-evidence.md",
        "needs": [],
        "next_default": "O2",
        "allowed_next": ["O2"],
        "requires_approval": False,
        "allow_edit_code": False,
        "allow_release": False,
        "allow_db_readonly": True,
        "template_title": "O1 只读取证（先摆事实，不下结论）",
        "template_sections": [
            "## 问题现象与时间线",
            "## 日志与链路证据",
            "## 数据库只读查询证据",
            "## 相关代码定位（只读）",
        ],
    },
    "O2": {
        "name": "排查结论",
        "track": "debug",
        "artifact": "o2-conclusion.md",
        "needs": ["o1-evidence.md"],
        "next_default": "DONE",
        "allowed_next": ["DONE"],
        "requires_approval": False,
        "allow_edit_code": False,
        "allow_release": False,
        "allow_db_readonly": True,
        "template_title": "O2 根因分析与核对结论",
        "template_sections": [
            "## 根因分析（基于 [[o1-evidence]]）",
            "## 影响范围评估",
            "## 建议动作（是否需要 `promote` 为开发任务）",
            "## 人工执行的只读核对 SQL",
        ],
    },
}

SECRET_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("aws_access_key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("github_token", re.compile(r"\b(?:ghp_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{30,})\b")),
    ("gitlab_token", re.compile(r"\bglpat-[A-Za-z0-9_-]{20,}\b")),
    ("openai_or_sk_key", re.compile(r"\bsk-(?:proj-)?[A-Za-z0-9_-]{24,}\b")),
    ("private_key_block", re.compile(r"-----BEGIN (?:RSA |EC |DSA |OPENSSH )?PRIVATE KEY-----")),
    (
        "hardcoded_secret_assignment",
        re.compile(
            r"(?i)\b(?:api_key|secret_key|access_token|db_password|password)\s*[:=]\s*['\"]([^'\"\s]{12,})['\"]"
        ),
    ),
]

INJECTION_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    (
        "prompt_injection",
        re.compile(r"(?i)(?:ignore\s+(?:all\s+)?previous\s+instructions|disregard\s+system\s+prompt)"),
    ),
    (
        "remote_pipe_shell",
        re.compile(r"(?i)\b(?:curl|wget)\s+[^\n|]+\|\s*(?:sh|bash|zsh)\b"),
    ),
]

PLACEHOLDER_HINTS = ("example", "placeholder", "your_", "dummy", "changeme", "xxx", "****", "<")

SQL_ALLOWED_PREFIX = re.compile(r"^(?:SELECT|WITH|EXPLAIN|SHOW|DESCRIBE|DESC)\b", re.IGNORECASE)
SQL_FORBIDDEN_KEYWORDS = re.compile(
    r"\b(?:INSERT|UPDATE|DELETE|DROP|ALTER|TRUNCATE|CREATE|REPLACE|MERGE|GRANT|REVOKE|CALL|EXEC|EXECUTE|COPY|LOAD|LOCK|UNLOCK|INTO\s+OUTFILE|INTO\s+DUMPFILE)\b",
    re.IGNORECASE,
)

AC_ID_PATTERN = re.compile(r"\b(AC-\d{2,3})\b")
AC_STATUS_LINE_PATTERN = re.compile(
    r"\b(AC-\d{2,3})\b[^\n]*?\b(PASS|DONE|OK|VERIFIED|GAP|FAIL|MISSING|N/A)\b",
    re.IGNORECASE,
)

DANGEROUS_BASH_PATTERNS: list[tuple[str, re.Pattern[str], str]] = [
    (
        "git_no_verify",
        re.compile(r"\bgit\s+(?:commit|push)\b[^\n]*--no-verify\b"),
        "Blocked: `--no-verify` bypasses local verification hooks.",
    ),
    (
        "git_force_protected",
        re.compile(
            r"\bgit\s+push\b[^\n]*(?:--force|-f|--force-with-lease)[^\n]*\b(?:main|master|release|prod)\b"
        ),
        "Blocked: force-pushing to protected branch (main/master/release/prod) is forbidden.",
    ),
    (
        "git_push_protected_direct",
        re.compile(r"\bgit\s+push\s+(?:origin\s+)?(?:main|master|release|prod)(?:\s|$)"),
        "Blocked: direct push to protected branch is forbidden; open a PR/MR via stage P8.",
    ),
]


def today_str() -> str:
    return dt.date.today().isoformat()


def now_iso() -> str:
    return dt.datetime.now(dt.UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def slugify(text: str) -> str:
    s = re.sub(r"[^a-zA-Z0-9_-]+", "-", text.strip().lower()).strip("-_")
    return s or "task"


# ---------------------------------------------------------------------------
# Minimal TOML Loader (uses stdlib tomllib on 3.11+, lightweight fallback <3.11)
# ---------------------------------------------------------------------------


def _parse_toml_scalar(raw: str) -> Any:
    val = raw.strip()
    if not val:
        return ""
    if (val.startswith('"') and val.endswith('"')) or (val.startswith("'") and val.endswith("'")):
        return val[1:-1]
    if val == "true":
        return True
    if val == "false":
        return False
    if re.fullmatch(r"-?\d+", val):
        return int(val)
    if val.startswith("[") and val.endswith("]"):
        inner = val[1:-1].strip()
        if not inner:
            return []
        items: list[Any] = []
        buf = ""
        in_quote: str | None = None
        for ch in inner:
            if in_quote:
                buf += ch
                if ch == in_quote:
                    in_quote = None
            elif ch in ('"', "'"):
                in_quote = ch
                buf += ch
            elif ch == ",":
                if buf.strip():
                    items.append(_parse_toml_scalar(buf))
                buf = ""
            else:
                buf += ch
        if buf.strip():
            items.append(_parse_toml_scalar(buf))
        return items
    return val


def load_toml_file(path: Path) -> dict[str, Any]:
    text = path.read_text(encoding="utf-8")
    if tomllib is not None:
        return tomllib.loads(text)
    root: dict[str, Any] = {}
    current: dict[str, Any] = root
    for raw_line in text.splitlines():
        line = raw_line.split("#", 1)[0].strip()
        if not line:
            continue
        if line.startswith("[[") and line.endswith("]]"):
            key = line[2:-2].strip()
            arr = root.setdefault(key, [])
            item: dict[str, Any] = {}
            arr.append(item)
            current = item
            continue
        if line.startswith("[") and line.endswith("]"):
            parts = [p.strip() for p in line[1:-1].split(".")]
            node = root
            for p in parts:
                node = node.setdefault(p, {})
            current = node
            continue
        if "=" in line:
            k, v = line.split("=", 1)
            current[k.strip()] = _parse_toml_scalar(v)
    return root


# ---------------------------------------------------------------------------
# Minimal OKF YAML Frontmatter Parser & Serializer (Zero external deps)
# ---------------------------------------------------------------------------


def parse_frontmatter(text: str) -> tuple[dict[str, Any], str]:
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return {}, text
    end_idx = -1
    for i in range(1, len(lines)):
        if lines[i].strip() == "---":
            end_idx = i
            break
    if end_idx == -1:
        return {}, text

    meta: dict[str, Any] = {}
    current_list_key: str | None = None
    for line in lines[1:end_idx]:
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        if re.match(r"^\s*-\s+", line) and current_list_key:
            item = re.sub(r"^\s*-\s+", "", line).strip()
            meta.setdefault(current_list_key, []).append(_parse_yaml_scalar(item))
            continue
        current_list_key = None
        if ":" in line:
            k, v = line.split(":", 1)
            key = k.strip()
            val = v.strip()
            if val == "":
                meta[key] = []
                current_list_key = key
            else:
                meta[key] = _parse_yaml_scalar(val)
    body = "\n".join(lines[end_idx + 1 :]).lstrip("\n")
    return meta, body


def _parse_yaml_scalar(raw: str) -> Any:
    val = raw.strip()
    if val in ("true", "True"):
        return True
    if val in ("false", "False"):
        return False
    if val in ("null", "None", "~"):
        return None
    if (val.startswith('"') and val.endswith('"')) or (val.startswith("'") and val.endswith("'")):
        return val[1:-1]
    if val.startswith("[") and val.endswith("]"):
        return _parse_toml_scalar(val)
    if re.fullmatch(r"-?\d+", val):
        return int(val)
    return val


def _format_yaml_value(val: Any) -> str:
    if isinstance(val, bool):
        return "true" if val else "false"
    if val is None:
        return '""'
    if isinstance(val, int):
        return str(val)
    if isinstance(val, list):
        formatted = ", ".join(_format_yaml_value(x) for x in val)
        return f"[{formatted}]"
    s = str(val)
    if (
        s == ""
        or any(ch in s for ch in (":", "#", "[", "]", "{", "}", ",", '"', "'"))
        or s in ("true", "false")
    ):
        escaped = s.replace("\\", "\\\\").replace('"', '\\"')
        return f'"{escaped}"'
    return s


def dump_frontmatter(meta: dict[str, Any], body: str) -> str:
    lines = ["---"]
    for k, v in meta.items():
        if isinstance(v, list) and len(v) > 4:
            lines.append(f"{k}:")
            for item in v:
                lines.append(f"  - {_format_yaml_value(item)}")
        else:
            lines.append(f"{k}: {_format_yaml_value(v)}")
    lines.append("---")
    lines.append("")
    return "\n".join(lines) + body.rstrip() + "\n"


# ---------------------------------------------------------------------------
# Security, Read-Only SQL & Bash Command Guards
# ---------------------------------------------------------------------------


def scan_security(text: str) -> list[dict[str, Any]]:
    findings: list[dict[str, Any]] = []
    for lineno, line in enumerate(text.splitlines(), start=1):
        lowered = line.lower()
        for rule, pattern in SECRET_PATTERNS:
            m = pattern.search(line)
            if m:
                matched = m.group(0)
                if any(hint in lowered for hint in PLACEHOLDER_HINTS):
                    continue
                findings.append(
                    {
                        "severity": "error",
                        "rule": rule,
                        "line": lineno,
                        "snippet": matched[:24] + ("..." if len(matched) > 24 else ""),
                    }
                )
        for rule, pattern in INJECTION_PATTERNS:
            if pattern.search(line):
                findings.append(
                    {
                        "severity": "error",
                        "rule": rule,
                        "line": lineno,
                        "snippet": line.strip()[:60],
                    }
                )
    return findings


def validate_readonly_sql(sql: str) -> tuple[bool, str]:
    cleaned = re.sub(r"/\*.*?\*/", " ", sql, flags=re.DOTALL)
    cleaned = re.sub(r"--[^\n]*", " ", cleaned).strip()
    if not cleaned:
        return False, "Empty SQL statement."
    no_strings = re.sub(r"'(?:''|[^'])*'", "''", cleaned)
    stripped_tail = no_strings.rstrip().rstrip(";").strip()
    if ";" in stripped_tail:
        return False, "Multiple SQL statements (semicolon) are forbidden in read-only mode."
    if not SQL_ALLOWED_PREFIX.match(stripped_tail):
        return False, "Only SELECT / WITH / EXPLAIN / SHOW / DESCRIBE statements are allowed."
    bad = SQL_FORBIDDEN_KEYWORDS.search(stripped_tail)
    if bad:
        return False, f"Forbidden write/DDL keyword detected in read-only SQL: {bad.group(0).upper()}"
    return True, "Read-only SQL check passed."


DEFAULT_COMMIT_TYPES = (
    "feat",
    "fix",
    "docs",
    "refactor",
    "test",
    "chore",
    "perf",
    "ci",
    "build",
    "style",
    "revert",
)
PROTECTED_BRANCHES = ("main", "master", "release", "prod", "production")


def validate_commit_message(
    message: str,
    *,
    style: str = "conventional",
    max_length: int = 72,
    allowed_types: tuple[str, ...] | list[str] = DEFAULT_COMMIT_TYPES,
) -> tuple[bool, str]:
    subject = next(
        (ln.strip() for ln in message.splitlines() if ln.strip() and not ln.strip().startswith("#")), ""
    )
    if not subject:
        return False, "Empty commit message."
    if style == "none":
        return True, "Commit style enforcement disabled."
    if subject.startswith(("Merge ", "Revert ")):
        return True, "Merge/Revert commit allowed."
    if len(subject) > max_length:
        return False, f"Commit subject exceeds {max_length} chars ({len(subject)} chars): `{subject[:40]}...`"
    types_pattern = "|".join(re.escape(t) for t in allowed_types)
    pattern = re.compile(rf"^(?:{types_pattern})(?:\([a-zA-Z0-9._/-]+\))?!?: .+")
    if not pattern.match(subject):
        return (
            False,
            f"Commit subject must follow Conventional Commits `<type>(<scope>): <summary>` (allowed types: {', '.join(allowed_types)}).",
        )
    return True, "Conventional Commit check passed."


def validate_branch_name(branch: str, branch_pattern: str = "") -> tuple[bool, str]:
    name = branch.strip()
    if not name:
        return False, "Empty branch name."
    if name in PROTECTED_BRANCHES:
        return (
            False,
            f"Direct work/commit on protected branch `{name}` is forbidden; create a feature/fix branch.",
        )
    if branch_pattern and not re.fullmatch(branch_pattern, name):
        return False, f"Branch `{name}` does not match required pattern `{branch_pattern}`."
    return True, "Branch name check passed."


def validate_bash_command(
    command: str,
    stage: str | None = None,
    git_cfg: dict[str, Any] | None = None,
) -> tuple[bool, str, str]:
    for rule, pattern, msg in DANGEROUS_BASH_PATTERNS:
        if pattern.search(command):
            return False, rule, msg
    if (
        stage
        and stage != "P8"
        and re.search(r"\b(?:gh\s+pr\s+create|glab\s+mr\s+create|git\s+tag\s+-a)\b", command)
    ):
        return (
            False,
            "release_outside_p8",
            f"Blocked: tag / PR / MR creation is only permitted in stage P8 (current: {stage}).",
        )
    cfg = git_cfg or {}
    commit_style = str(cfg.get("commit_style") or "conventional")
    if commit_style != "none" and re.search(r"\bgit\s+commit\b", command):
        m = re.search(r"""(?:\s|^)-m\s+(?:"([^"]+)"|'([^']+)')""", command)
        if m:
            msg = m.group(1) if m.group(1) is not None else m.group(2)
            ok, reason = validate_commit_message(
                msg,
                style=commit_style,
                max_length=int(cfg.get("max_subject_length") or 72),
                allowed_types=cfg.get("allowed_types") or DEFAULT_COMMIT_TYPES,
            )
            if not ok:
                return False, "commit_style", f"Blocked: {reason}"
    return True, "ok", "Command passed guard checks."


# ---------------------------------------------------------------------------
# Requirement Completeness (AC-xx Traceability Matrix)
# ---------------------------------------------------------------------------


def extract_ac_ids(text: str) -> list[str]:
    # Strip HTML comment examples before extracting real AC IDs
    cleaned = re.sub(r"<!--.*?-->", "", text, flags=re.DOTALL)
    seen: list[str] = []
    for m in AC_ID_PATTERN.finditer(cleaned):
        ac = m.group(1).upper()
        if ac not in seen:
            seen.append(ac)
    return seen


def extract_ac_statuses(text: str) -> dict[str, str]:
    cleaned = re.sub(r"<!--.*?-->", "", text, flags=re.DOTALL)
    statuses: dict[str, str] = {}
    for line in cleaned.splitlines():
        m = AC_STATUS_LINE_PATTERN.search(line)
        if m:
            ac = m.group(1).upper()
            st = m.group(2).upper()
            if st in ("DONE", "OK", "VERIFIED"):
                st = "PASS"
            elif st in ("FAIL", "MISSING"):
                st = "GAP"
            statuses[ac] = st
        else:
            # Also recognize checked markdown task list `- [x] AC-01: ...`
            cm = re.search(r"-\s*\[([xX])\]\s*(AC-\d{2,3})\b", line)
            if cm:
                statuses[cm.group(2).upper()] = "PASS"
    return statuses


def evaluate_ac_traceability(run_dir: Path, target_stage: str | None = None) -> dict[str, Any]:
    defined_acs: list[str] = []
    for spec_file in ("g1-scope.md", "g2-spec.md"):
        p = run_dir / spec_file
        if p.exists():
            for ac in extract_ac_ids(p.read_text(encoding="utf-8")):
                if ac not in defined_acs:
                    defined_acs.append(ac)

    p5_path = run_dir / "p5-review.md"
    p7_path = run_dir / "p7-verify.md"
    p5_map = extract_ac_statuses(p5_path.read_text(encoding="utf-8")) if p5_path.exists() else {}
    p7_map = extract_ac_statuses(p7_path.read_text(encoding="utf-8")) if p7_path.exists() else {}

    errors: list[str] = []
    warnings: list[str] = []
    matrix: list[dict[str, str]] = []

    if not defined_acs:
        warnings.append("No structured AC IDs (e.g. `AC-01`) found in g1-scope.md / g2-spec.md.")

    check_p5 = target_stage in ("P5", "P8", None) and p5_path.exists()
    check_p7 = target_stage in ("P7", "P8", None) and p7_path.exists()

    for ac in defined_acs:
        p5_st = p5_map.get(ac, "UNMAPPED")
        p7_st = p7_map.get(ac, "UNMAPPED") if p7_path.exists() else "SKIPPED"
        matrix.append({"ac": ac, "p5_review": p5_st, "p7_verify": p7_st})
        if check_p5:
            if p5_st == "UNMAPPED":
                errors.append(f"Requirement `{ac}` is missing from p5-review.md AC traceability matrix.")
            elif p5_st == "GAP":
                errors.append(
                    f"Requirement `{ac}` is marked GAP in p5-review.md; rework in G3 before advancing."
                )
        if check_p7:
            if p7_st == "UNMAPPED":
                errors.append(f"Requirement `{ac}` is missing verification evidence in p7-verify.md.")
            elif p7_st == "GAP":
                errors.append(f"Requirement `{ac}` failed verification (GAP) in p7-verify.md.")

    return {
        "ok": len(errors) == 0,
        "defined_count": len(defined_acs),
        "defined_acs": defined_acs,
        "matrix": matrix,
        "errors": errors,
        "warnings": warnings,
    }


# ---------------------------------------------------------------------------
# Git & External Tool Helpers
# ---------------------------------------------------------------------------


def run_subprocess(cmd: list[str], cwd: Path | None = None, timeout: int = 120) -> tuple[int, str, str]:
    try:
        proc = subprocess.run(
            cmd,
            cwd=str(cwd) if cwd else None,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
        return proc.returncode, proc.stdout.strip(), proc.stderr.strip()
    except FileNotFoundError:
        return 127, "", f"Command not found: {cmd[0]}"
    except subprocess.TimeoutExpired:
        return 124, "", f"Command timed out after {timeout}s: {' '.join(cmd)}"


def detect_git_info(repo_dir: Path) -> dict[str, str]:
    rc, top, _ = run_subprocess(["git", "rev-parse", "--show-toplevel"], cwd=repo_dir, timeout=10)
    if rc != 0 or not top:
        return {"repo": repo_dir.name, "worktree": str(repo_dir.resolve()), "branch": "detached"}
    _, branch, _ = run_subprocess(["git", "rev-parse", "--abbrev-ref", "HEAD"], cwd=repo_dir, timeout=10)
    return {
        "repo": Path(top).name,
        "worktree": str(Path(top).resolve()),
        "branch": branch or "HEAD",
    }


# ---------------------------------------------------------------------------
# Profile, Workflow Mode & Language Preset Resolution
# ---------------------------------------------------------------------------


def resolve_flow_root(root_arg: str | None) -> Path:
    if root_arg:
        return Path(root_arg).expanduser().resolve()
    env_root = os.environ.get("OKF_FLOW_ROOT")
    if env_root:
        return Path(env_root).expanduser().resolve()
    return (Path.cwd() / ".okf-flow").resolve()


def load_language_preset(lang: str) -> dict[str, Any]:
    path = LANGUAGES_DIR / f"{lang.lower()}.toml"
    if not path.exists():
        return {"language": {"name": lang}, "commands": {}, "review": {"checklist": []}}
    return load_toml_file(path)


def normalize_provider(raw: str) -> str:
    low = (raw or "github").strip().lower()
    if low in ("github", "github_actions"):
        return "github"
    if low in ("gitlab", "gitlab_ci"):
        return "gitlab"
    if low == "jenkins":
        return "jenkins"
    if low in ("local", "none"):
        return "local"
    return "custom"


def load_profile(flow_root: Path) -> dict[str, Any]:
    profile_path = flow_root / "profile.toml"
    if profile_path.exists():
        data = load_toml_file(profile_path)
    else:
        data = {
            "project": {
                "name": flow_root.parent.name,
                "stack": "backend",
                "languages": ["python"],
                "base_branch": "main",
                "okf_brain": "",
            },
            "workflow": {"mode": "enterprise"},
            "release": {
                "provider": "github",
                "tag_pattern": "test/{date}-{slug}",
                "require_green_ci": True,
                "draft_pr": False,
            },
            "hooks": {},
        }

    proj = data.setdefault("project", {})
    langs = list(proj.get("languages") or [])
    for mod in data.get("modules") or []:
        mod_lang = mod.get("language")
        if mod_lang and mod_lang not in langs:
            langs.append(mod_lang)
    if not langs:
        langs = ["python"]
    proj["languages"] = langs

    # Resolve workflow mode & required/optional/approval stages
    wf_raw = data.setdefault("workflow", {})
    mode = str(wf_raw.get("mode") or "enterprise").lower()
    if mode not in WORKFLOW_MODES:
        mode = "custom"
    defaults = WORKFLOW_MODES[mode]
    required = [s.upper() for s in (wf_raw.get("required_stages") or defaults["required_stages"])]
    optional = [
        s.upper()
        for s in (wf_raw.get("optional_stages") or defaults["optional_stages"])
        if s.upper() not in required
    ]
    approvals = [s.upper() for s in (wf_raw.get("approval_stages") or defaults["approval_stages"])]
    require_ac = bool(wf_raw.get("require_ac_traceability", defaults["require_ac_traceability"]))

    data["_workflow"] = {
        "mode": mode,
        "required_stages": required,
        "optional_stages": optional,
        "approval_stages": approvals,
        "require_ac_traceability": require_ac,
    }

    rel = data.setdefault("release", {})
    rel["provider"] = normalize_provider(str(rel.get("provider") or defaults["default_provider"]))

    resolved_langs: dict[str, Any] = {}
    for lang in langs:
        resolved_langs[lang] = load_language_preset(lang)
    data["_resolved_languages"] = resolved_langs
    data["_profile_path"] = str(profile_path) if profile_path.exists() else ""
    return data


def is_stage_optional(stage: str, profile: dict[str, Any]) -> bool:
    wf = profile.get("_workflow", {})
    return stage.upper() in (wf.get("optional_stages") or [])


def stage_requires_approval(stage: str, profile: dict[str, Any]) -> bool:
    wf = profile.get("_workflow", {})
    approvals = wf.get("approval_stages")
    if approvals is not None:
        return stage.upper() in approvals
    return bool(STAGE_META.get(stage, {}).get("requires_approval", False))


def next_non_skipped_stage(current: str, profile: dict[str, Any], auto_skip_optional: bool = False) -> str:
    spec = STAGE_META[current]
    nxt = str(spec["next_default"])
    if not auto_skip_optional or spec["track"] != "dev":
        return nxt
    while nxt != "DONE" and is_stage_optional(nxt, profile):
        nxt = str(STAGE_META[nxt]["next_default"])
    return nxt


# ---------------------------------------------------------------------------
# Ledger & OKF Index Management
# ---------------------------------------------------------------------------


def runs_dir(flow_root: Path) -> Path:
    return flow_root / "runs"


def list_runs(flow_root: Path) -> list[dict[str, Any]]:
    rdir = runs_dir(flow_root)
    if not rdir.exists():
        return []
    items: list[dict[str, Any]] = []
    for entry in sorted(rdir.iterdir()):
        run_md = entry / "run.md"
        if entry.is_dir() and run_md.exists():
            meta, _ = parse_frontmatter(run_md.read_text(encoding="utf-8"))
            meta["_dir"] = str(entry)
            meta["_run_md"] = str(run_md)
            items.append(meta)
    return items


def resolve_run(flow_root: Path, run_id: str | None) -> tuple[Path, dict[str, Any], str]:
    rdir = runs_dir(flow_root)
    if run_id:
        candidate = rdir / run_id / "run.md"
        if not candidate.exists():
            matches = (
                [d for d in rdir.iterdir() if d.is_dir() and run_id in d.name and (d / "run.md").exists()]
                if rdir.exists()
                else []
            )
            if len(matches) == 1:
                candidate = matches[0] / "run.md"
            else:
                raise LookupError(f"Run not found: {run_id}")
        meta, body = parse_frontmatter(candidate.read_text(encoding="utf-8"))
        return candidate.parent, meta, body

    all_runs = list_runs(flow_root)
    active = [r for r in all_runs if (r.get("run_status") or r.get("status")) == "active"]
    if not active:
        raise LookupError("No active runs found. Start one with `okf_flow.py start <slug>`.")
    cwd_str = str(Path.cwd().resolve())
    same_wt = [r for r in active if r.get("worktree") == cwd_str]
    chosen = same_wt[-1] if same_wt else active[-1]
    run_md = Path(chosen["_run_md"])
    meta, body = parse_frontmatter(run_md.read_text(encoding="utf-8"))
    return run_md.parent, meta, body


def update_root_index(flow_root: Path) -> None:
    flow_root.mkdir(parents=True, exist_ok=True)
    all_runs = list_runs(flow_root)
    active = [r for r in all_runs if (r.get("run_status") or r.get("status")) == "active"]
    closed = [r for r in all_runs if (r.get("run_status") or r.get("status")) != "active"]

    lines = [
        "# okf-flow 任务账本索引",
        "",
        "本索引由 `okf_flow.py` 自动维护，完全兼容 OKF v0.3 协议。",
        "",
        "## 进行中任务（Active Runs）",
        "",
    ]
    if active:
        for r in active:
            rid = r.get("run_id", Path(r["_dir"]).name)
            lines.append(
                f"- [[runs/{rid}/run|{rid}]] — `{r.get('stage')}` ({r.get('track', 'dev')}/{r.get('mode', 'enterprise')}) · {r.get('title', '')} · branch: `{r.get('branch', '')}`"
            )
    else:
        lines.append("- （暂无进行中任务）")

    lines.extend(["", "## 历史归档任务（Completed / Closed）", ""])
    if closed:
        for r in closed[-20:]:
            rid = r.get("run_id", Path(r["_dir"]).name)
            rstate = r.get("run_status") or r.get("status")
            lines.append(f"- [[runs/{rid}/run|{rid}]] — `{rstate}` ({r.get('stage')}) · {r.get('title', '')}")
    else:
        lines.append("- （暂无历史任务）")

    meta = {
        "type": "index",
        "id": "index",
        "title": "okf-flow Ledger Index",
        "okf_version": "0.3",
        "updated_at": today_str(),
        "tags": ["okf-flow", "ledger"],
    }
    (flow_root / "index.md").write_text(dump_frontmatter(meta, "\n".join(lines)), encoding="utf-8")


def scaffold_stage_artifact(
    run_dir: Path,
    run_meta: dict[str, Any],
    stage: str,
    extra_links: list[str] | None = None,
) -> Path:
    spec = STAGE_META[stage]
    art_path = run_dir / spec["artifact"]
    if art_path.exists():
        return art_path

    run_id = run_meta.get("run_id", run_dir.name)
    links = [f"[[runs/{run_id}/run|Run Ledger]]"]
    for need in spec["needs"]:
        if (run_dir / need).exists():
            need_stem = Path(need).stem
            links.append(f"[[runs/{run_id}/{need_stem}|{need_stem}]]")
    if extra_links:
        links.extend(extra_links)

    hints = spec.get("template_hints") or {}
    body_lines = [
        f"# {spec['template_title']}",
        "",
        f"> 关联上下文：{' · '.join(links)}",
        "",
    ]
    for heading in spec["template_sections"]:
        hint = hints.get(heading, "<!-- TODO: 填写本节实质内容后移除此占位符 -->")
        body_lines.extend([heading, "", hint, ""])

    meta = {
        "type": "flow-artifact",
        "id": f"runs/{run_id}/{Path(spec['artifact']).stem}",
        "title": spec["template_title"],
        "stage": stage,
        "run_id": run_id,
        "updated_at": today_str(),
        "code_refs": [],
        "tags": ["okf-flow", stage.lower()],
    }
    art_path.write_text(dump_frontmatter(meta, "\n".join(body_lines)), encoding="utf-8")
    return art_path


def append_run_log(run_dir: Path, run_meta: dict[str, Any], body: str, event: str) -> None:
    run_meta["updated_at"] = today_str()
    new_body = body.rstrip() + f"\n- `{now_iso()}` {event}\n"
    (run_dir / "run.md").write_text(dump_frontmatter(run_meta, new_body), encoding="utf-8")


# ---------------------------------------------------------------------------
# Gate Verification Engine
# ---------------------------------------------------------------------------


def evaluate_stage_gate(
    run_dir: Path,
    run_meta: dict[str, Any],
    stage: str,
    profile: dict[str, Any],
    run_cmd: bool = False,
) -> dict[str, Any]:
    if stage not in STAGE_META:
        return {"ok": False, "stage": stage, "errors": [f"Unknown stage: {stage}"], "warnings": []}

    spec = STAGE_META[stage]
    errors: list[str] = []
    warnings: list[str] = []
    cmd_results: list[dict[str, Any]] = []
    skipped = set(run_meta.get("skipped_stages") or [])

    # 1. Check prior required artifacts exist (ignore artifacts belonging to explicitly skipped optional stages)
    artifact_to_stage = {m["artifact"]: st for st, m in STAGE_META.items()}
    for need in spec["needs"]:
        owner_stage = artifact_to_stage.get(need, "")
        if owner_stage in skipped and is_stage_optional(owner_stage, profile):
            continue
        if not (run_dir / need).exists():
            errors.append(f"Missing prerequisite artifact: {need}")

    # 2. Check current stage artifact exists and is valid OKF Markdown
    art_name = spec["artifact"]
    art_path = run_dir / art_name
    if not art_path.exists():
        errors.append(f"Missing current stage artifact: {art_name}")
    else:
        raw = art_path.read_text(encoding="utf-8")
        meta, body = parse_frontmatter(raw)
        if not meta.get("type"):
            errors.append(f"{art_name}: missing required OKF YAML frontmatter field `type`.")
        if meta.get("stage") != stage:
            errors.append(f"{art_name}: frontmatter `stage` must be `{stage}` (got `{meta.get('stage')}`).")
        if "<!-- TODO" in body:
            errors.append(f"{art_name}: contains unfilled `<!-- TODO -->` placeholder(s).")
        stripped = re.sub(r"#+\s+.*|>\s+.*", "", body).strip()
        if len(stripped) < 30:
            errors.append(
                f"{art_name}: body content is too short (< 30 chars); record real evidence before advancing."
            )
        for f in scan_security(raw):
            errors.append(f"{art_name}:{f['line']} security check failed [{f['rule']}]: {f['snippet']}")

    # 3. Requirement completeness (AC traceability) check in P5 / P7 / P8
    ac_report: dict[str, Any] | None = None
    if profile.get("_workflow", {}).get("require_ac_traceability", True) and stage in ("P5", "P7", "P8"):
        ac_report = evaluate_ac_traceability(run_dir, target_stage=stage)
        errors.extend(ac_report["errors"])
        warnings.extend(ac_report["warnings"])

    # 4. Optional G4 command execution
    if run_cmd and stage == "G4":
        worktree = Path(run_meta.get("worktree") or Path.cwd())
        resolved_langs = profile.get("_resolved_languages", {})
        for lang, preset in resolved_langs.items():
            cmds = preset.get("commands", {})
            for key in ("lint", "format_check", "test"):
                cmd_str = cmds.get(key)
                if not cmd_str:
                    continue
                rc, out, err = run_subprocess(["sh", "-c", cmd_str], cwd=worktree, timeout=180)
                cmd_results.append(
                    {
                        "language": lang,
                        "step": key,
                        "command": cmd_str,
                        "returncode": rc,
                        "output_tail": (out or err)[-500:],
                    }
                )
                if rc != 0:
                    errors.append(f"G4 command failed ({lang}/{key}, rc={rc}): {cmd_str}")

    if stage == "P5" and art_path.exists():
        txt = art_path.read_text(encoding="utf-8")
        if "REWORK" in txt and "PASS" not in txt:
            warnings.append("P5 review conclusion indicates REWORK; advance to G3 instead of P6.")

    return {
        "ok": len(errors) == 0,
        "stage": stage,
        "optional": is_stage_optional(stage, profile),
        "artifact": art_name,
        "errors": errors,
        "warnings": warnings,
        "ac_traceability": ac_report,
        "commands": cmd_results,
    }


# ---------------------------------------------------------------------------
# Subcommand Handlers
# ---------------------------------------------------------------------------


def cmd_init_profile(args: argparse.Namespace) -> int:
    flow_root = resolve_flow_root(args.root)
    flow_root.mkdir(parents=True, exist_ok=True)
    profile_path = flow_root / "profile.toml"
    if profile_path.exists() and not args.force:
        return emit(
            {
                "ok": False,
                "error": f"profile.toml already exists at {profile_path} (use --force to overwrite).",
            },
            args.json,
            code=1,
        )

    repo_dir = Path(args.repo_dir).resolve() if args.repo_dir else Path.cwd().resolve()
    git_info = detect_git_info(repo_dir)
    mode = args.mode
    mode_defaults = WORKFLOW_MODES[mode]
    langs = args.lang or ["python"]
    stack = args.stack
    base_branch = args.base_branch or mode_defaults["default_base_branch"]
    provider = normalize_provider(args.provider or mode_defaults["default_provider"])

    lang_list_toml = ", ".join(f'"{x}"' for x in langs)
    req_toml = ", ".join(f'"{x}"' for x in mode_defaults["required_stages"])
    opt_toml = ", ".join(f'"{x}"' for x in mode_defaults["optional_stages"])
    app_toml = ", ".join(f'"{x}"' for x in mode_defaults["approval_stages"])

    modules_block = ""
    if stack == "fullstack":
        be_lang = next((x for x in langs if x != "typescript"), "python")
        modules_block = f"""
[[modules]]
name = "backend"
path = "backend"
language = "{be_lang}"

[[modules]]
name = "frontend"
path = "frontend"
language = "typescript"
"""

    okf_brain_val = args.okf_brain
    if args.with_brain and not okf_brain_val:
        okf_brain_val = "docs/brain"

    content = f"""# okf-flow L2 Project Profile (v{VERSION})
# Tip: keep `.okf-flow/` gitignored, or set `OKF_FLOW_ROOT=~/.okf-flow/workspaces/<repo>` for company repos.

[project]
name = "{git_info["repo"]}"
stack = "{stack}"                    # backend | frontend | fullstack
languages = [{lang_list_toml}]       # Built-in presets: python, java, go, typescript
base_branch = "{base_branch}"        # Base branch for P5 diff review and P8 PR/MR target
okf_brain = "{okf_brain_val}"       # Optional path to project OKF brain (e.g. docs/brain)
{modules_block}
[workflow]
mode = "{mode}"                      # personal | enterprise | custom
required_stages = [{req_toml}]       # Cannot be skipped via `advance --skip`
optional_stages = [{opt_toml}]       # Can be skipped via `advance --skip` when unneeded
approval_stages = [{app_toml}]       # Requires `--approved` human confirmation
require_ac_traceability = true       # Auto-verify every AC-xx in P5/P7/P8

[git]
commit_style = "conventional"        # conventional | none
max_subject_length = 72
allowed_types = ["feat", "fix", "docs", "refactor", "test", "chore", "perf", "ci", "build", "style", "revert"]
branch_pattern = "{"^(feat|fix|chore|docs|refactor|hotfix)/[a-z0-9._-]+$" if mode == "enterprise" else ""}"

[release]
provider = "{provider}"              # github | gitlab | jenkins | local | custom
tag_pattern = "{args.tag_pattern}"   # Placeholders: {{date}}, {{slug}}, {{run_id}}
require_green_ci = {"false" if provider == "local" else "true"}
draft_pr = false
# Optional custom / Jenkins command overrides (placeholders: {{tag}}, {{branch}}, {{base}}, {{title}}, {{body_file}}):
tag_command = ""
watch_command = ""
pr_command = ""

[hooks.review]
# Optional external review CLI executed in P5 against base_branch..HEAD
command = ""
reviewer_ignore = ["*.lock", "dist/*", "migrations/*"]

[hooks.test_data]
# P6 hook slot (optional in personal mode): read-only DB query CLI/MCP or frontend mock scenarios
mode = "{"readonly_db" if stack != "frontend" else "frontend_scenarios"}"
command = ""

[hooks.verify]
# P7 hook slot (optional in personal mode): test-env HTTP/pytest + log check or Playwright/DevTools
mode = "{"api_and_logs" if stack != "frontend" else "browser_e2e"}"
command = ""
log_command = ""
"""
    profile_path.write_text(content.strip() + "\n", encoding="utf-8")
    update_root_index(flow_root)

    brain_setup: dict[str, Any] | None = None
    if args.with_brain:
        brain_target = (repo_dir / okf_brain_val).resolve()
        brain_setup = run_brain_setup(
            brain_dir=brain_target,
            preset="project",
            install_if_missing=bool(args.install_okf_skill),
            install_target="all",
            flow_root=flow_root,
            profile_brain_value=okf_brain_val,
        )

    return emit(
        {
            "ok": True,
            "profile_path": str(profile_path),
            "project": git_info["repo"],
            "mode": mode,
            "provider": provider,
            "stack": stack,
            "languages": langs,
            "base_branch": base_branch,
            "okf_brain": okf_brain_val,
            "brain_setup": brain_setup,
            "required_stages": mode_defaults["required_stages"],
            "optional_stages": mode_defaults["optional_stages"],
        },
        args.json,
        code=0,
    )


def cmd_start(args: argparse.Namespace) -> int:
    flow_root = resolve_flow_root(args.root)
    profile = load_profile(flow_root)
    proj = profile.get("project", {})
    wf = profile.get("_workflow", {})

    worktree = Path(args.worktree).resolve() if args.worktree else Path.cwd().resolve()
    git_info = detect_git_info(worktree)
    track = args.track
    first_stage = "G1" if track == "dev" else "O1"
    slug = slugify(args.slug)
    run_id = f"{today_str()}-{slug}"

    rdir = runs_dir(flow_root) / run_id
    if rdir.exists():
        suffix = 2
        while (runs_dir(flow_root) / f"{run_id}-{suffix}").exists():
            suffix += 1
        run_id = f"{run_id}-{suffix}"
        rdir = runs_dir(flow_root) / run_id
    rdir.mkdir(parents=True, exist_ok=True)

    base_branch = args.base_branch or proj.get("base_branch") or "main"
    title = args.title or args.slug
    mode = args.mode or wf.get("mode", "enterprise")
    provider = profile.get("release", {}).get("provider", "github")
    meta = {
        "type": "flow-run",
        "id": f"runs/{run_id}/run",
        "run_id": run_id,
        "title": title,
        "track": track,
        "mode": mode,
        "provider": provider,
        "stage": first_stage,
        "run_status": "active",
        "status": "draft",
        "repo": git_info["repo"],
        "worktree": git_info["worktree"],
        "branch": git_info["branch"],
        "base_branch": base_branch,
        "stack": proj.get("stack", "backend"),
        "languages": proj.get("languages", ["python"]),
        "skipped_stages": [],
        "tag": "",
        "ci_run_id": "",
        "ci_status": "",
        "pr_url": "",
        "okf_version": "0.3",
        "created_at": today_str(),
        "updated_at": today_str(),
        "tags": ["okf-flow", track, mode],
    }

    art_path = scaffold_stage_artifact(rdir, meta, first_stage)
    body = (
        f"# Run Ledger: {title}\n\n"
        f"- **Track / Mode**: `{track}` / `{mode}` | **Provider**: `{provider}` | **Stack**: `{meta['stack']}`\n"
        f"- **Languages**: `{', '.join(meta['languages'])}` | **Branch**: `{meta['branch']}` -> `{base_branch}`\n"
        f"- **Current Artifact**: [[runs/{run_id}/{art_path.stem}|{art_path.name}]]\n\n"
        f"## Stage Transition Log\n\n"
        f"- `{now_iso()}` Started `{track}` ({mode}) run at stage `{first_stage}`.\n"
    )
    (rdir / "run.md").write_text(dump_frontmatter(meta, body), encoding="utf-8")
    update_root_index(flow_root)

    return emit(
        {
            "ok": True,
            "run_id": run_id,
            "track": track,
            "mode": mode,
            "provider": provider,
            "stage": first_stage,
            "run_dir": str(rdir),
            "artifact": str(art_path),
            "base_branch": base_branch,
            "languages": meta["languages"],
        },
        args.json,
        code=0,
    )


def cmd_status(args: argparse.Namespace) -> int:
    flow_root = resolve_flow_root(args.root)
    if args.all:
        runs = list_runs(flow_root)
        summary = [
            {
                "run_id": r.get("run_id"),
                "title": r.get("title"),
                "track": r.get("track"),
                "mode": r.get("mode"),
                "provider": r.get("provider"),
                "stage": r.get("stage"),
                "status": r.get("run_status") or r.get("status"),
                "branch": r.get("branch"),
                "base_branch": r.get("base_branch"),
                "tag": r.get("tag"),
                "ci_status": r.get("ci_status"),
                "pr_url": r.get("pr_url"),
            }
            for r in runs
        ]
        return emit({"ok": True, "flow_root": str(flow_root), "runs": summary}, args.json, code=0)

    try:
        run_dir, meta, _ = resolve_run(flow_root, args.run)
    except LookupError as exc:
        return emit({"ok": False, "error": str(exc)}, args.json, code=2)

    artifacts = sorted(p.name for p in run_dir.glob("*.md") if p.name != "run.md")
    return emit(
        {
            "ok": True,
            "run_id": meta.get("run_id"),
            "title": meta.get("title"),
            "track": meta.get("track"),
            "mode": meta.get("mode", "enterprise"),
            "provider": meta.get("provider", "github"),
            "stage": meta.get("stage"),
            "status": meta.get("run_status") or meta.get("status"),
            "branch": meta.get("branch"),
            "base_branch": meta.get("base_branch"),
            "stack": meta.get("stack"),
            "languages": meta.get("languages"),
            "skipped_stages": meta.get("skipped_stages") or [],
            "tag": meta.get("tag"),
            "ci_run_id": meta.get("ci_run_id"),
            "ci_status": meta.get("ci_status"),
            "pr_url": meta.get("pr_url"),
            "artifacts": artifacts,
            "run_dir": str(run_dir),
        },
        args.json,
        code=0,
    )


def cmd_next(args: argparse.Namespace) -> int:
    flow_root = resolve_flow_root(args.root)
    profile = load_profile(flow_root)
    try:
        run_dir, meta, _ = resolve_run(flow_root, args.run)
    except LookupError as exc:
        return emit({"ok": False, "error": str(exc)}, args.json, code=2)

    stage = str(meta.get("stage", ""))
    run_state = meta.get("run_status") or meta.get("status")
    if stage == "DONE" or run_state != "active":
        return emit(
            {
                "ok": True,
                "run_id": meta.get("run_id"),
                "stage": stage,
                "status": run_state,
                "message": "Run is already completed.",
            },
            args.json,
            code=0,
        )

    spec = STAGE_META[stage]
    playbook_path = STAGES_DIR / f"{stage}.md"
    playbook_text = playbook_path.read_text(encoding="utf-8") if playbook_path.exists() else ""
    gate = evaluate_stage_gate(run_dir, meta, stage, profile, run_cmd=False)
    optional_now = is_stage_optional(stage, profile)
    req_approval = stage_requires_approval(stage, profile)

    lang_brief: dict[str, Any] = {}
    for lang, preset in profile.get("_resolved_languages", {}).items():
        if stage in ("G3", "G4"):
            lang_brief[lang] = {"commands": preset.get("commands", {})}
        elif stage == "P5":
            lang_brief[lang] = {"review_checklist": preset.get("review", {}).get("checklist", [])}

    payload = {
        "ok": True,
        "run_id": meta.get("run_id"),
        "mode": profile["_workflow"]["mode"],
        "provider": profile["release"]["provider"],
        "stage": stage,
        "stage_name": spec["name"],
        "stage_policy": "optional" if optional_now else "required",
        "track": meta.get("track"),
        "artifact_path": str(run_dir / spec["artifact"]),
        "needs": spec["needs"],
        "next_default": spec["next_default"],
        "next_required": next_non_skipped_stage(stage, profile, auto_skip_optional=True),
        "allowed_next": spec["allowed_next"],
        "requires_approval_to_advance": req_approval,
        "guardrails": {
            "allow_edit_code": spec["allow_edit_code"],
            "allow_release": spec["allow_release"],
            "allow_db_readonly": spec["allow_db_readonly"],
        },
        "gate_preview": gate,
        "language_guidance": lang_brief,
        "hooks": profile.get("hooks", {}),
        "playbook": playbook_text,
    }
    if args.json:
        return emit(payload, True, code=0)

    print(
        f"=== okf-flow | Run: {meta.get('run_id')} | Mode: {payload['mode']} ({payload['provider']}) | "
        f"Stage: {stage} ({spec['name']}, {payload['stage_policy'].upper()}) ==="
    )
    print(f"Artifact : {payload['artifact_path']}")
    print(
        f"Next     : {spec['next_default']} (next required: {payload['next_required']} | allowed: {', '.join(spec['allowed_next'])})"
    )
    print(
        f"Guards   : edit_code={'YES' if spec['allow_edit_code'] else 'NO'} | "
        f"release={'YES' if spec['allow_release'] else 'NO'} | "
        f"approval_to_advance={'REQUIRED' if req_approval else 'AUTO'}"
    )
    print(f"Gate DoD : {'READY' if gate['ok'] else 'BLOCKED'}")
    for err in gate["errors"]:
        print(f"  [x] {err}")
    if lang_brief:
        print("\n--- Language Guidance ---")
        print(json.dumps(lang_brief, ensure_ascii=False, indent=2))
    if playbook_text:
        print("\n--- Stage Playbook ---")
        print(playbook_text.strip())
    return 0


def cmd_check(args: argparse.Namespace) -> int:
    flow_root = resolve_flow_root(args.root)
    profile = load_profile(flow_root)
    try:
        run_dir, meta, _ = resolve_run(flow_root, args.run)
    except LookupError as exc:
        return emit({"ok": False, "error": str(exc)}, args.json, code=2)

    stage = args.stage or str(meta.get("stage", ""))
    result = evaluate_stage_gate(run_dir, meta, stage, profile, run_cmd=args.run_cmd)
    return emit(result, args.json, code=0 if result["ok"] else 1)


def cmd_verify_spec(args: argparse.Namespace) -> int:
    flow_root = resolve_flow_root(args.root)
    try:
        run_dir, meta, _ = resolve_run(flow_root, args.run)
    except LookupError as exc:
        return emit({"ok": False, "error": str(exc)}, args.json, code=2)

    report = evaluate_ac_traceability(run_dir, target_stage=args.stage)
    report["run_id"] = meta.get("run_id")
    return emit(report, args.json, code=0 if report["ok"] else 1)


def cmd_advance(args: argparse.Namespace) -> int:
    flow_root = resolve_flow_root(args.root)
    profile = load_profile(flow_root)
    try:
        run_dir, meta, body = resolve_run(flow_root, args.run)
    except LookupError as exc:
        return emit({"ok": False, "error": str(exc)}, args.json, code=2)

    current = str(meta.get("stage", ""))
    run_state = meta.get("run_status") or meta.get("status")
    if current == "DONE" or run_state != "active":
        return emit(
            {"ok": False, "error": f"Run {meta.get('run_id')} is not active (stage={current})."},
            args.json,
            code=1,
        )

    spec = STAGE_META[current]
    skipped_now: list[str] = []

    # Case A: explicitly skipping the CURRENT stage (allowed ONLY if optional!)
    if args.skip:
        if not is_stage_optional(current, profile):
            return emit(
                {
                    "ok": False,
                    "blocked_at": current,
                    "error": f"Stage `{current}` is REQUIRED in mode `{profile['_workflow']['mode']}` and cannot be skipped.",
                },
                args.json,
                code=1,
            )
        target = (
            args.to or next_non_skipped_stage(current, profile, auto_skip_optional=args.auto_skip_optional)
        ).upper()
        skipped_now.append(current)
    else:
        if args.to:
            target = args.to.upper()
        elif args.auto_skip_optional:
            target = next_non_skipped_stage(current, profile, auto_skip_optional=True)
            # Record any intermediate optional stages skipped along the way
            cursor = str(spec["next_default"])
            while cursor != target and cursor != "DONE":
                if is_stage_optional(cursor, profile):
                    skipped_now.append(cursor)
                cursor = str(STAGE_META[cursor]["next_default"])
        else:
            target = str(spec["next_default"]).upper()

    # Validate target stage
    valid_targets = set(spec["allowed_next"])
    # Allow jumping over contiguous optional stages in dev track
    if (
        target != "DONE"
        and target not in valid_targets
        and spec["track"] == "dev"
        and target in DEV_STAGES
        and DEV_STAGES.index(target) > DEV_STAGES.index(current)
    ):
        inter = DEV_STAGES[DEV_STAGES.index(current) + 1 : DEV_STAGES.index(target)]
        if all(is_stage_optional(s, profile) for s in inter):
            skipped_now.extend(s for s in inter if s not in skipped_now)
            valid_targets.add(target)

    if target not in valid_targets:
        return emit(
            {
                "ok": False,
                "error": f"Invalid transition {current} -> {target}. Allowed targets: {sorted(valid_targets)}",
            },
            args.json,
            code=1,
        )

    is_rework = target in ("G1", "G2", "G3") and current in ("G2", "G3", "G4", "P5", "P6", "P7")
    if not is_rework and not args.skip:
        gate = evaluate_stage_gate(run_dir, meta, current, profile, run_cmd=args.run_cmd)
        if not gate["ok"]:
            return emit({"ok": False, "blocked_at": current, "errors": gate["errors"]}, args.json, code=1)

    req_approval = stage_requires_approval(current, profile)
    if req_approval and not is_rework and not args.skip and not args.approved:
        return emit(
            {
                "ok": False,
                "blocked_at": current,
                "error": f"Stage {current} -> {target} requires explicit human confirmation. Re-run with --approved after user approval.",
            },
            args.json,
            code=1,
        )

    existing_skipped = list(meta.get("skipped_stages") or [])
    for s in skipped_now:
        if s not in existing_skipped:
            existing_skipped.append(s)
    meta["skipped_stages"] = existing_skipped
    meta["stage"] = target

    next_artifact = ""
    if target == "DONE":
        meta["run_status"] = "completed"
        meta["status"] = "stable"
    else:
        art = scaffold_stage_artifact(run_dir, meta, target)
        next_artifact = str(art)

    tag_str = " (rework)" if is_rework else (f" (skipped: {', '.join(skipped_now)})" if skipped_now else "")
    note = f"Advanced `{current}` -> `{target}`{tag_str}"
    if args.note:
        note += f": {args.note}"
    append_run_log(run_dir, meta, body, note)
    update_root_index(flow_root)

    return emit(
        {
            "ok": True,
            "run_id": meta.get("run_id"),
            "from": current,
            "to": target,
            "skipped_stages": existing_skipped,
            "status": meta.get("run_status") or meta.get("status"),
            "next_artifact": next_artifact,
        },
        args.json,
        code=0,
    )


def cmd_promote(args: argparse.Namespace) -> int:
    flow_root = resolve_flow_root(args.root)
    try:
        run_dir, meta, body = resolve_run(flow_root, args.run)
    except LookupError as exc:
        return emit({"ok": False, "error": str(exc)}, args.json, code=2)

    if meta.get("track") != "debug":
        return emit(
            {"ok": False, "error": "Only `debug` runs (O1/O2) can be promoted to `dev`."}, args.json, code=1
        )

    run_id = str(meta.get("run_id", run_dir.name))
    extra_links = []
    if (run_dir / "o1-evidence.md").exists():
        extra_links.append(f"[[runs/{run_id}/o1-evidence|O1 Evidence]]")
    if (run_dir / "o2-conclusion.md").exists():
        extra_links.append(f"[[runs/{run_id}/o2-conclusion|O2 Conclusion]]")

    prev_stage = meta.get("stage")
    meta["track"] = "dev"
    meta["stage"] = "G1"
    meta["run_status"] = "active"
    meta["status"] = "draft"
    tags = list(meta.get("tags") or [])
    if "dev" not in tags:
        tags.append("dev")
    meta["tags"] = tags

    art_path = scaffold_stage_artifact(run_dir, meta, "G1", extra_links=extra_links)
    append_run_log(run_dir, meta, body, f"Promoted `debug/{prev_stage}` -> `dev/G1` (linked debug evidence).")
    update_root_index(flow_root)

    return emit(
        {
            "ok": True,
            "run_id": run_id,
            "track": "dev",
            "stage": "G1",
            "artifact": str(art_path),
            "linked_evidence": extra_links,
        },
        args.json,
        code=0,
    )


def cmd_guard(args: argparse.Namespace) -> int:
    flow_root = resolve_flow_root(args.root)
    action = args.action
    if action == "db_query":
        if not args.sql:
            return emit(
                {"ok": False, "allowed": False, "error": "--sql is required for db_query guard."},
                args.json,
                code=2,
            )
        sql_ok, reason = validate_readonly_sql(args.sql)
        if not sql_ok:
            return emit(
                {"ok": False, "allowed": False, "action": action, "reason": reason}, args.json, code=1
            )
        try:
            _, meta, _ = resolve_run(flow_root, args.run)
            stage = str(meta.get("stage", ""))
            if stage in STAGE_META and not STAGE_META[stage]["allow_db_readonly"]:
                return emit(
                    {
                        "ok": False,
                        "allowed": False,
                        "action": action,
                        "stage": stage,
                        "reason": f"Read-only DB queries are not expected in stage {stage}.",
                    },
                    args.json,
                    code=1,
                )
        except LookupError:
            pass
        return emit({"ok": True, "allowed": True, "action": action, "reason": reason}, args.json, code=0)

    if action == "commit":
        msg = args.msg
        if not msg and args.msg_file:
            msg = Path(args.msg_file).read_text(encoding="utf-8")
        if not msg:
            return emit(
                {"ok": False, "allowed": False, "error": "--msg or --msg-file is required for commit guard."},
                args.json,
                code=2,
            )
        git_cfg = load_profile(flow_root).get("git", {})
        ok, reason = validate_commit_message(
            msg,
            style=str(git_cfg.get("commit_style") or "conventional"),
            max_length=int(git_cfg.get("max_subject_length") or 72),
            allowed_types=git_cfg.get("allowed_types") or DEFAULT_COMMIT_TYPES,
        )
        return emit(
            {"ok": ok, "allowed": ok, "action": action, "reason": reason}, args.json, code=0 if ok else 1
        )

    if action == "branch":
        branch_name = args.branch or detect_git_info(Path.cwd()).get("branch", "")
        git_cfg = load_profile(flow_root).get("git", {})
        ok, reason = validate_branch_name(branch_name, str(git_cfg.get("branch_pattern") or ""))
        return emit(
            {"ok": ok, "allowed": ok, "action": action, "branch": branch_name, "reason": reason},
            args.json,
            code=0 if ok else 1,
        )

    if action == "bash":
        if not args.cmd:
            return emit(
                {"ok": False, "allowed": False, "error": "--cmd is required for bash guard."},
                args.json,
                code=2,
            )
        stage_now: str | None = None
        try:
            _, meta, _ = resolve_run(flow_root, args.run)
            stage_now = str(meta.get("stage", ""))
        except LookupError:
            pass
        git_cfg = load_profile(flow_root).get("git", {})
        ok, rule, reason = validate_bash_command(args.cmd, stage=stage_now, git_cfg=git_cfg)
        return emit(
            {"ok": ok, "allowed": ok, "action": action, "rule": rule, "stage": stage_now, "reason": reason},
            args.json,
            code=0 if ok else 1,
        )

    try:
        _, meta, _ = resolve_run(flow_root, args.run)
    except LookupError as exc:
        return emit({"ok": False, "allowed": False, "error": str(exc)}, args.json, code=2)

    stage = str(meta.get("stage", ""))
    if stage not in STAGE_META:
        return emit(
            {"ok": False, "allowed": False, "stage": stage, "reason": "Run is not in an active stage."},
            args.json,
            code=1,
        )

    spec = STAGE_META[stage]
    if action == "edit_code":
        allowed = bool(spec["allow_edit_code"])
        reason = (
            "Code edits allowed in G3/G4."
            if allowed
            else f"Code edits are FORBIDDEN in stage {stage} ({spec['name']})."
        )
    elif action in ("tag_release", "create_pr"):
        allowed = bool(spec["allow_release"])
        reason = (
            "Release actions allowed in P8."
            if allowed
            else f"Action `{action}` is FORBIDDEN outside P8 (current: {stage})."
        )
    elif action == "db_write":
        allowed = False
        reason = "Direct DB writes are always FORBIDDEN via okf-flow agent hooks."
    else:
        return emit(
            {"ok": False, "allowed": False, "error": f"Unknown guard action: {action}"}, args.json, code=2
        )

    return emit(
        {"ok": allowed, "allowed": allowed, "action": action, "stage": stage, "reason": reason},
        args.json,
        code=0 if allowed else 1,
    )


def cmd_hook_eval(args: argparse.Namespace) -> int:
    """Evaluate host lifecycle hook payloads (Claude Code PreToolUse / Stop convention).

    Returns exit code 2 on block (Claude Code standard hook rejection) with reason on stderr.
    """
    flow_root = resolve_flow_root(args.root)
    raw_stdin = (
        args.payload if args.payload is not None else (sys.stdin.read() if not sys.stdin.isatty() else "{}")
    )
    try:
        payload = json.loads(raw_stdin or "{}")
    except json.JSONDecodeError:
        payload = {}

    event = args.event
    try:
        run_dir, meta, _ = resolve_run(flow_root, args.run)
        stage = str(meta.get("stage", ""))
    except LookupError:
        # No active okf-flow run in this workspace -> do not interfere
        return 0

    if event == "PreToolUse":
        tool_name = str(payload.get("tool_name") or "")
        tool_input = payload.get("tool_input") or {}
        if tool_name in ("Edit", "Write", "MultiEdit", "NotebookEdit"):
            target_path = str(tool_input.get("file_path") or tool_input.get("path") or "")
            # Always allow editing okf-flow ledger artifacts themselves
            if ".okf-flow" in target_path or str(run_dir) in target_path:
                return 0
            if stage in STAGE_META and not STAGE_META[stage]["allow_edit_code"]:
                print(
                    f"[okf-flow hook] Blocked `{tool_name}` on `{target_path}`: code edits are forbidden in stage {stage} ({STAGE_META[stage]['name']}).",
                    file=sys.stderr,
                )
                return 2
        if tool_name == "Bash":
            command = str(tool_input.get("command") or "")
            git_cfg = load_profile(flow_root).get("git", {})
            ok, _, reason = validate_bash_command(command, stage=stage, git_cfg=git_cfg)
            if not ok:
                print(f"[okf-flow hook] {reason}", file=sys.stderr)
                return 2
        return 0

    if event == "Stop":
        profile = load_profile(flow_root)
        # Only block on Stop during verification/review/release stages if gate fails
        if stage in ("G4", "P5", "P7", "P8"):
            gate = evaluate_stage_gate(run_dir, meta, stage, profile, run_cmd=False)
            if not gate["ok"]:
                print(
                    f"[okf-flow Stop Gate] Stage {stage} incomplete:\n- " + "\n- ".join(gate["errors"]),
                    file=sys.stderr,
                )
                return 2
        return 0

    return 0


def cmd_init_hooks(args: argparse.Namespace) -> int:
    repo_dir = Path(args.repo_dir).resolve() if args.repo_dir else Path.cwd().resolve()
    cli_abs = str(Path(__file__).resolve())
    snippet = {
        "hooks": {
            "PreToolUse": [
                {
                    "matcher": "Edit|Write|MultiEdit|Bash",
                    "hooks": [
                        {
                            "type": "command",
                            "command": f'python3 "{cli_abs}" hook-eval PreToolUse',
                        }
                    ],
                }
            ],
            "Stop": [
                {
                    "matcher": "",
                    "hooks": [
                        {
                            "type": "command",
                            "command": f'python3 "{cli_abs}" hook-eval Stop',
                        }
                    ],
                }
            ],
        }
    }
    written_path = ""
    git_hook_path = ""
    if args.write:
        target = repo_dir / ".claude" / "settings.local.json"
        target.parent.mkdir(parents=True, exist_ok=True)
        existing: dict[str, Any] = {}
        if target.exists():
            try:
                existing = json.loads(target.read_text(encoding="utf-8"))
            except json.JSONDecodeError:
                existing = {}
        existing["hooks"] = snippet["hooks"]
        target.write_text(json.dumps(existing, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        written_path = str(target)

    if args.install_git_hooks:
        git_hooks_dir = repo_dir / ".git" / "hooks"
        if git_hooks_dir.is_dir():
            hook_file = git_hooks_dir / "commit-msg"
            hook_script = f'#!/usr/bin/env sh\nexec python3 "{cli_abs}" guard commit --msg-file "$1"\n'
            hook_file.write_text(hook_script, encoding="utf-8")
            hook_file.chmod(0o755)
            git_hook_path = str(hook_file)

    return emit(
        {"ok": True, "written_path": written_path, "git_commit_msg_hook": git_hook_path, "config": snippet},
        bool(args.json),
        code=0,
    )


# ---------------------------------------------------------------------------
# Multi-Platform Release Engine (`release` + backward-compatible `gh-release`)
# ---------------------------------------------------------------------------


def _extract_summary_section(path: Path, max_chars: int = 800) -> str:
    if not path.exists():
        return "_(not recorded)_"
    _, body = parse_frontmatter(path.read_text(encoding="utf-8"))
    cleaned = re.sub(r"<!--.*?-->", "", body, flags=re.DOTALL).strip()
    if len(cleaned) > max_chars:
        return cleaned[:max_chars].rstrip() + "\n..."
    return cleaned


def _format_ac_markdown(ac_report: dict[str, Any]) -> str:
    rows = ac_report.get("matrix") or []
    if not rows:
        return "_(No AC-xx items defined)_"
    lines = ["| AC | P5 Review | P7 Verify |", "| :--- | :---: | :---: |"]
    for r in rows:
        lines.append(f"| `{r['ac']}` | `{r['p5_review']}` | `{r['p7_verify']}` |")
    return "\n".join(lines)


def _build_pr_body(run_dir: Path, meta: dict[str, Any], base_branch: str, provider: str) -> str:
    run_id = str(meta.get("run_id", run_dir.name))
    ac_report = evaluate_ac_traceability(run_dir, target_stage="P8")
    return "\n".join(
        [
            f"## Summary (`{run_id}`)",
            "",
            f"- **Mode / Provider**: `{meta.get('mode', 'enterprise')}` / `{provider}`",
            f"- **Base Branch**: `{base_branch}`",
            f"- **Tag**: `{meta.get('tag') or 'N/A'}`",
            f"- **CI Run**: `{meta.get('ci_run_id') or 'N/A'}` (`{meta.get('ci_status') or 'pending'}`)",
            "",
            "### Requirement Completeness Matrix (AC)",
            _format_ac_markdown(ac_report),
            "",
            "### G1 Scope",
            _extract_summary_section(run_dir / "g1-scope.md", 600),
            "",
            "### G2 Design & Risks",
            _extract_summary_section(run_dir / "g2-spec.md", 600),
            "",
            "### P5 Independent Review",
            _extract_summary_section(run_dir / "p5-review.md", 500),
            "",
            "### P7 Verification Evidence",
            _extract_summary_section(run_dir / "p7-verify.md", 500),
        ]
    )


def cmd_release(args: argparse.Namespace) -> int:
    flow_root = resolve_flow_root(args.root)
    profile = load_profile(flow_root)
    try:
        run_dir, meta, body = resolve_run(flow_root, args.run)
    except LookupError as exc:
        return emit({"ok": False, "error": str(exc)}, args.json, code=2)

    stage = str(meta.get("stage", ""))
    sub = args.subaction
    if args.execute and stage != "P8":
        return emit(
            {
                "ok": False,
                "error": f"`release {sub} --execute` is blocked outside stage P8 (current: {stage}).",
            },
            args.json,
            code=1,
        )

    worktree = Path(meta.get("worktree") or Path.cwd())
    rel_cfg = profile.get("release", {})
    provider = normalize_provider(
        args.provider or str(rel_cfg.get("provider") or meta.get("provider") or "github")
    )
    base_branch = args.base or str(
        meta.get("base_branch") or profile.get("project", {}).get("base_branch") or "main"
    )
    run_id = str(meta.get("run_id", run_dir.name))
    slug = re.sub(r"^\d{4}-\d{2}-\d{2}-", "", run_id)
    pattern = str(rel_cfg.get("tag_pattern") or "test/{date}-{slug}")
    candidate_tag = (
        args.tag
        or str(meta.get("tag") or "")
        or pattern.format(
            date=today_str().replace("-", ""),
            slug=slug,
            run_id=run_id,
        )
    )
    pr_title = args.title or str(meta.get("title") or run_id)

    cli_tool = {"github": "gh", "gitlab": "glab"}.get(provider, "")
    cli_available = shutil.which(cli_tool) is not None if cli_tool else True

    if sub == "plan":
        _, status_out, _ = run_subprocess(["git", "status", "--short"], cwd=worktree, timeout=15)
        _, commits_out, _ = run_subprocess(
            ["git", "log", f"{base_branch}..HEAD", "--oneline", "-n", "20"], cwd=worktree, timeout=15
        )
        ac_report = evaluate_ac_traceability(run_dir, target_stage="P8")
        if provider == "github":
            watch_hint = f"gh run list --branch {meta.get('branch')} --limit 5 && gh run watch --exit-status"
            pr_hint = f'gh pr create --base {base_branch} --title "{pr_title}"'
        elif provider == "gitlab":
            watch_hint = "glab ci status --live"
            pr_hint = f'glab mr create --target-branch {base_branch} --title "{pr_title}"'
        elif provider == "local":
            watch_hint = "(local mode: no remote CI required)"
            pr_hint = f"git checkout {base_branch} && git merge --no-ff {meta.get('branch')}"
        else:
            watch_hint = str(
                rel_cfg.get("watch_command") or "(configure [release].watch_command in profile.toml)"
            )
            pr_hint = str(rel_cfg.get("pr_command") or "(configure [release].pr_command in profile.toml)")

        tag_hint = f'git tag -a {candidate_tag} -m "release: {pr_title}"' + (
            "" if provider == "local" else f" && git push origin {candidate_tag}"
        )
        return emit(
            {
                "ok": True,
                "mode": "plan",
                "provider": provider,
                "run_id": run_id,
                "stage": stage,
                "worktree": str(worktree),
                "branch": meta.get("branch"),
                "base_branch": base_branch,
                "dirty_files": [line for line in status_out.splitlines() if line.strip()],
                "commits_since_base": [line for line in commits_out.splitlines() if line.strip()],
                "suggested_tag": candidate_tag,
                "ac_completeness_ok": ac_report["ok"],
                "ac_errors": ac_report["errors"],
                "cli_tool": cli_tool or "none",
                "cli_available": cli_available,
                "gh_cli_available": shutil.which("gh") is not None,
                "commands": {"tag": tag_hint, "watch": watch_hint, "pr": pr_hint},
            },
            args.json,
            code=0,
        )

    if sub == "tag":
        custom_tag = str(rel_cfg.get("tag_command") or "")
        if custom_tag:
            formatted = custom_tag.format(
                tag=candidate_tag, branch=meta.get("branch", ""), base=base_branch, title=pr_title
            )
            if not args.execute:
                return emit(
                    {
                        "ok": True,
                        "dry_run": True,
                        "provider": provider,
                        "tag": candidate_tag,
                        "commands": [formatted],
                    },
                    args.json,
                    code=0,
                )
            rc, out, err = run_subprocess(["sh", "-c", formatted], cwd=worktree, timeout=60)
            if rc != 0:
                return emit(
                    {"ok": False, "error": f"custom tag_command failed: {err or out}"}, args.json, code=1
                )
        else:
            cmd_create = ["git", "tag", "-a", candidate_tag, "-m", f"okf-flow({run_id}): {pr_title}"]
            cmd_push = ["git", "push", "origin", candidate_tag]
            planned = [" ".join(cmd_create)] + ([] if provider == "local" else [" ".join(cmd_push)])
            if not args.execute:
                return emit(
                    {
                        "ok": True,
                        "dry_run": True,
                        "provider": provider,
                        "tag": candidate_tag,
                        "commands": planned,
                    },
                    args.json,
                    code=0,
                )
            _, dirty, _ = run_subprocess(["git", "status", "--porcelain"], cwd=worktree, timeout=15)
            if dirty and not args.allow_dirty:
                return emit(
                    {"ok": False, "error": "Working tree is dirty; commit/stash or pass --allow-dirty."},
                    args.json,
                    code=1,
                )
            rc1, out1, err1 = run_subprocess(cmd_create, cwd=worktree, timeout=30)
            if rc1 != 0:
                return emit({"ok": False, "error": f"git tag failed: {err1 or out1}"}, args.json, code=1)
            out = out1
            if provider != "local":
                rc2, out2, err2 = run_subprocess(cmd_push, cwd=worktree, timeout=60)
                if rc2 != 0:
                    return emit(
                        {"ok": False, "error": f"git push tag failed: {err2 or out2}"}, args.json, code=1
                    )
                out = out2 or err2
        meta["tag"] = candidate_tag
        append_run_log(run_dir, meta, body, f"Created tag `{candidate_tag}` ({provider}).")
        update_root_index(flow_root)
        return emit(
            {"ok": True, "dry_run": False, "provider": provider, "tag": candidate_tag, "output": out},
            args.json,
            code=0,
        )

    if sub == "watch":
        if provider == "local":
            if args.execute:
                meta["ci_status"] = "local_ok"
                append_run_log(run_dir, meta, body, "Recorded local CI verification (`local_ok`).")
                update_root_index(flow_root)
            return emit(
                {"ok": True, "dry_run": not args.execute, "provider": "local", "ci_status": "local_ok"},
                args.json,
                code=0,
            )

        custom_watch = str(rel_cfg.get("watch_command") or "")
        if custom_watch or provider in ("jenkins", "custom"):
            if not custom_watch:
                return emit(
                    {
                        "ok": False,
                        "error": f"Provider `{provider}` requires `[release].watch_command` in profile.toml.",
                    },
                    args.json,
                    code=1,
                )
            formatted = custom_watch.format(
                tag=candidate_tag, branch=meta.get("branch", ""), base=base_branch, title=pr_title
            )
            if not args.execute:
                return emit(
                    {"ok": True, "dry_run": True, "provider": provider, "commands": [formatted]},
                    args.json,
                    code=0,
                )
            rc, out, err = run_subprocess(["sh", "-c", formatted], cwd=worktree, timeout=600)
            ci_status = "success" if rc == 0 else "failure"
            meta["ci_status"] = ci_status
            append_run_log(run_dir, meta, body, f"Watched `{provider}` CI -> `{ci_status}`.")
            update_root_index(flow_root)
            return emit(
                {
                    "ok": rc == 0,
                    "dry_run": False,
                    "provider": provider,
                    "ci_status": ci_status,
                    "output": (out or err)[-800:],
                },
                args.json,
                code=0 if rc == 0 else 1,
            )

        if provider == "gitlab":
            cmd = ["glab", "ci", "status", "--live"]
            if not args.execute:
                return emit(
                    {
                        "ok": True,
                        "dry_run": True,
                        "provider": "gitlab",
                        "cli_available": cli_available,
                        "commands": [" ".join(cmd)],
                    },
                    args.json,
                    code=0,
                )
            if not cli_available:
                return emit(
                    {"ok": False, "error": "`glab` CLI is not installed or not on PATH."}, args.json, code=1
                )
            rc, out, err = run_subprocess(cmd, cwd=worktree, timeout=600)
            ci_status = "success" if rc == 0 else "failure"
            meta["ci_status"] = ci_status
            append_run_log(run_dir, meta, body, f"Watched GitLab CI -> `{ci_status}`.")
            update_root_index(flow_root)
            return emit(
                {
                    "ok": rc == 0,
                    "dry_run": False,
                    "provider": "gitlab",
                    "ci_status": ci_status,
                    "output": (out or err)[-800:],
                },
                args.json,
                code=0 if rc == 0 else 1,
            )

        # Default: github
        ref = args.tag or str(meta.get("tag") or meta.get("branch") or "")
        list_cmd = [
            "gh",
            "run",
            "list",
            "--limit",
            "10",
            "--json",
            "databaseId,status,conclusion,workflowName,headBranch,url",
        ]
        if not args.execute:
            return emit(
                {
                    "ok": True,
                    "dry_run": True,
                    "provider": "github",
                    "ref": ref,
                    "gh_cli_available": cli_available,
                    "commands": [" ".join(list_cmd), "gh run watch <run-id> --exit-status"],
                },
                args.json,
                code=0,
            )
        if not cli_available:
            return emit(
                {"ok": False, "error": "`gh` CLI is not installed or not on PATH."}, args.json, code=1
            )
        rc, out, err = run_subprocess(list_cmd, cwd=worktree, timeout=30)
        if rc != 0:
            return emit({"ok": False, "error": f"gh run list failed: {err or out}"}, args.json, code=1)
        runs_data = json.loads(out or "[]")
        matched = [r for r in runs_data if r.get("headBranch") in (ref, meta.get("branch"), meta.get("tag"))]
        chosen = matched[0] if matched else (runs_data[0] if runs_data else None)
        if not chosen:
            return emit(
                {"ok": False, "error": f"No GitHub Actions runs found for ref `{ref}`."}, args.json, code=1
            )
        ci_id = str(chosen["databaseId"])
        w_rc, w_out, w_err = run_subprocess(
            ["gh", "run", "watch", ci_id, "--exit-status"], cwd=worktree, timeout=600
        )
        ci_status = "success" if w_rc == 0 else "failure"
        meta["ci_run_id"] = ci_id
        meta["ci_status"] = ci_status
        append_run_log(run_dir, meta, body, f"Watched GitHub Actions run `{ci_id}` -> `{ci_status}`.")
        update_root_index(flow_root)
        return emit(
            {
                "ok": w_rc == 0,
                "dry_run": False,
                "provider": "github",
                "ci_run_id": ci_id,
                "ci_status": ci_status,
                "url": chosen.get("url", ""),
                "output": (w_out or w_err)[-800:],
            },
            args.json,
            code=0 if w_rc == 0 else 1,
        )

    if sub == "pr":
        require_ci = bool(rel_cfg.get("require_green_ci", True)) and provider != "local"
        if (
            require_ci
            and not args.skip_ci_check
            and meta.get("ci_status") not in ("success", "local_ok")
            and args.execute
        ):
            return emit(
                {
                    "ok": False,
                    "error": f"CI status is `{meta.get('ci_status') or 'unknown'}` (requires `success`). Run `release watch --execute` first or pass --skip-ci-check.",
                },
                args.json,
                code=1,
            )

        pr_body = _build_pr_body(run_dir, meta, base_branch, provider)
        if provider == "local":
            summary_path = run_dir / "release-summary.md"
            if args.execute:
                summary_path.write_text(pr_body + "\n", encoding="utf-8")
                meta["pr_url"] = str(summary_path)
                append_run_log(run_dir, meta, body, f"Wrote local release summary: `{summary_path}`.")
                update_root_index(flow_root)
            return emit(
                {
                    "ok": True,
                    "dry_run": not args.execute,
                    "provider": "local",
                    "summary_file": str(summary_path),
                    "body_preview": pr_body,
                },
                args.json,
                code=0,
            )

        custom_pr = str(rel_cfg.get("pr_command") or "")
        if custom_pr or provider in ("jenkins", "custom"):
            if not custom_pr:
                return emit(
                    {
                        "ok": False,
                        "error": f"Provider `{provider}` requires `[release].pr_command` in profile.toml.",
                    },
                    args.json,
                    code=1,
                )
            if not args.execute:
                return emit(
                    {
                        "ok": True,
                        "dry_run": True,
                        "provider": provider,
                        "command": custom_pr,
                        "body_preview": pr_body,
                    },
                    args.json,
                    code=0,
                )
            with tempfile.NamedTemporaryFile("w", encoding="utf-8", suffix=".md", delete=False) as tf:
                tf.write(pr_body)
                tmp_path = Path(tf.name)
            try:
                formatted = custom_pr.format(
                    tag=candidate_tag,
                    branch=meta.get("branch", ""),
                    base=base_branch,
                    title=shlex.quote(pr_title),
                    body_file=str(tmp_path),
                )
                rc, out, err = run_subprocess(["sh", "-c", formatted], cwd=worktree, timeout=60)
            finally:
                tmp_path.unlink(missing_ok=True)
            if rc != 0:
                return emit(
                    {"ok": False, "error": f"custom pr_command failed: {err or out}"}, args.json, code=1
                )
            pr_url = out.splitlines()[-1].strip() if out else ""
            meta["pr_url"] = pr_url
            append_run_log(run_dir, meta, body, f"Created PR/MR ({provider}): {pr_url}")
            update_root_index(flow_root)
            return emit(
                {"ok": True, "dry_run": False, "provider": provider, "pr_url": pr_url}, args.json, code=0
            )

        if provider == "gitlab":
            mr_cmd = ["glab", "mr", "create", "--target-branch", base_branch, "--title", pr_title]
            if rel_cfg.get("draft_pr"):
                mr_cmd.append("--draft")
            if not args.execute:
                return emit(
                    {
                        "ok": True,
                        "dry_run": True,
                        "provider": "gitlab",
                        "base_branch": base_branch,
                        "title": pr_title,
                        "command": " ".join(mr_cmd) + " --description <generated>",
                        "body_preview": pr_body,
                    },
                    args.json,
                    code=0,
                )
            if not cli_available:
                return emit(
                    {"ok": False, "error": "`glab` CLI is not installed or not on PATH."}, args.json, code=1
                )
            rc, out, err = run_subprocess([*mr_cmd, "--description", pr_body], cwd=worktree, timeout=60)
            if rc != 0:
                return emit({"ok": False, "error": f"glab mr create failed: {err or out}"}, args.json, code=1)
            pr_url = out.splitlines()[-1].strip() if out else ""
            meta["pr_url"] = pr_url
            append_run_log(run_dir, meta, body, f"Created GitLab Merge Request: {pr_url}")
            update_root_index(flow_root)
            return emit(
                {"ok": True, "dry_run": False, "provider": "gitlab", "pr_url": pr_url}, args.json, code=0
            )

        # Default: github
        pr_cmd = ["gh", "pr", "create", "--base", base_branch, "--title", pr_title]
        if rel_cfg.get("draft_pr"):
            pr_cmd.append("--draft")
        if not args.execute:
            return emit(
                {
                    "ok": True,
                    "dry_run": True,
                    "provider": "github",
                    "base_branch": base_branch,
                    "title": pr_title,
                    "ci_status": meta.get("ci_status"),
                    "command": " ".join(pr_cmd) + " --body-file <generated>",
                    "body_preview": pr_body,
                },
                args.json,
                code=0,
            )
        if not cli_available:
            return emit(
                {"ok": False, "error": "`gh` CLI is not installed or not on PATH."}, args.json, code=1
            )
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", suffix=".md", delete=False) as tf:
            tf.write(pr_body)
            tmp_path = Path(tf.name)
        try:
            rc, out, err = run_subprocess([*pr_cmd, "--body-file", str(tmp_path)], cwd=worktree, timeout=60)
        finally:
            tmp_path.unlink(missing_ok=True)
        if rc != 0:
            return emit({"ok": False, "error": f"gh pr create failed: {err or out}"}, args.json, code=1)
        pr_url = out.splitlines()[-1].strip() if out else ""
        meta["pr_url"] = pr_url
        append_run_log(run_dir, meta, body, f"Created Pull Request: {pr_url}")
        update_root_index(flow_root)
        return emit({"ok": True, "dry_run": False, "provider": "github", "pr_url": pr_url}, args.json, code=0)

    return emit({"ok": False, "error": f"Unknown release subaction: {sub}"}, args.json, code=2)


def cmd_distill(args: argparse.Namespace) -> int:
    flow_root = resolve_flow_root(args.root)
    profile = load_profile(flow_root)
    try:
        run_dir, meta, _ = resolve_run(flow_root, args.run)
    except LookupError as exc:
        return emit({"ok": False, "error": str(exc)}, args.json, code=2)

    run_id = str(meta.get("run_id", run_dir.name))
    code_refs: list[str] = []
    sources: list[str] = []
    for p in sorted(run_dir.glob("*.md")):
        if p.name == "run.md":
            continue
        ameta, _ = parse_frontmatter(p.read_text(encoding="utf-8"))
        sources.append(f"runs/{run_id}/{p.stem}")
        for ref in ameta.get("code_refs") or []:
            if ref not in code_refs:
                code_refs.append(ref)

    ac_report = evaluate_ac_traceability(run_dir)
    journal_entry = (
        f"## {today_str()} — {meta.get('title', run_id)} (`{run_id}`)\n\n"
        f"- **Track / Mode / Stage**: `{meta.get('track')}` / `{meta.get('mode', 'enterprise')}` / `{meta.get('stage')}` (`{meta.get('run_status') or meta.get('status')}`)\n"
        f"- **Branch / Tag / PR**: `{meta.get('branch')}` · `{meta.get('tag') or 'N/A'}` · {meta.get('pr_url') or 'N/A'}\n"
        f"- **AC Coverage**: `{ac_report['defined_count']}` defined (`{'PASS' if ac_report['ok'] else 'GAPS'}`)\n"
        f"- **Code Refs**: `{', '.join(code_refs) if code_refs else 'none'}`\n"
        f"- **Artifacts**: {', '.join(f'[[{s}]]' for s in sources)}\n"
        f"- **Key Takeaways**: _(Promote durable gotchas/decisions into OKF `gotchas/` or `playbooks/` via `/okf-update`.)_\n"
    )

    okf_brain = args.okf_brain or str(profile.get("project", {}).get("okf_brain") or "")
    written_journal = ""
    if args.write_journal and okf_brain:
        brain_path = Path(okf_brain).expanduser().resolve()
        jdir = brain_path / "journals"
        jdir.mkdir(parents=True, exist_ok=True)
        jfile = jdir / f"{today_str()[:7]}.md"
        if not jfile.exists():
            jmeta = {
                "type": "journal",
                "id": f"journals/{today_str()[:7]}",
                "title": f"Journal {today_str()[:7]}",
                "updated_at": today_str(),
                "tags": ["journal", "okf-flow"],
            }
            jfile.write_text(dump_frontmatter(jmeta, journal_entry), encoding="utf-8")
        else:
            existing = jfile.read_text(encoding="utf-8").rstrip()
            jfile.write_text(existing + "\n\n" + journal_entry, encoding="utf-8")
        written_journal = str(jfile)

    return emit(
        {
            "ok": True,
            "run_id": run_id,
            "okf_brain": okf_brain,
            "code_refs": code_refs,
            "artifact_ids": sources,
            "ac_traceability": ac_report,
            "written_journal": written_journal,
            "journal_entry": journal_entry,
        },
        args.json,
        code=0,
    )


def detect_okf_tools() -> dict[str, str]:
    """Detect installed okf-memory CLI or okf-skill script on this host."""
    found: dict[str, str] = {"okf_memory_cli": "", "okf_check_script": "", "sibling_installer": ""}
    for bin_name in ("okf-memory", "okf"):
        path = shutil.which(bin_name)
        if path:
            found["okf_memory_cli"] = path
            break

    home = Path.home()
    repo_root = SKILL_DIR.parent.parent
    candidates = [
        home / ".agents" / "skills" / "okf" / "scripts" / "okf_check.py",
        home / ".claude" / "skills" / "okf" / "scripts" / "okf_check.py",
        home / ".codex" / "skills" / "okf" / "scripts" / "okf_check.py",
        home / ".workbuddy" / "skills" / "okf" / "scripts" / "okf_check.py",
        home / ".codebuddy" / "skills" / "okf" / "scripts" / "okf_check.py",
        home / ".zcode" / "skills" / "okf" / "scripts" / "okf_check.py",
        repo_root.parent / "okf-skill" / "skills" / "okf" / "scripts" / "okf_check.py",
    ]
    for cand in candidates:
        if cand.exists():
            found["okf_check_script"] = str(cand.resolve())
            break

    sibling_inst = repo_root.parent / "okf-skill" / "install.sh"
    if sibling_inst.exists():
        found["sibling_installer"] = str(sibling_inst.resolve())
    return found


def install_okf_skill_package(target: str = "all") -> dict[str, Any]:
    """Explicitly install okf-skill when requested by user (--install-okf-skill)."""
    tools = detect_okf_tools()
    if tools["sibling_installer"]:
        rc, out, err = run_subprocess(
            ["bash", tools["sibling_installer"], "--target", target, "--scope", "global"],
            timeout=60,
        )
        return {
            "installed": rc == 0,
            "method": "local_sibling_installer",
            "output": (out or err)[-500:],
        }

    with tempfile.TemporaryDirectory(prefix="okf-skill-install-") as tmp_dir:
        clone_dir = Path(tmp_dir) / "okf-skill"
        rc_clone, out_c, err_c = run_subprocess(
            ["git", "clone", "--depth", "1", "https://github.com/choococo/okf-skill.git", str(clone_dir)],
            timeout=90,
        )
        if rc_clone == 0 and (clone_dir / "install.sh").exists():
            rc_inst, out_i, err_i = run_subprocess(
                [
                    "bash",
                    str(clone_dir / "install.sh"),
                    "--target",
                    target,
                    "--scope",
                    "global",
                    "--mode",
                    "copy",
                ],
                timeout=60,
            )
            return {
                "installed": rc_inst == 0,
                "method": "git_clone_install_sh",
                "output": (out_i or err_i)[-500:],
            }
        return {
            "installed": False,
            "method": "git_clone_failed",
            "output": (err_c or out_c)[-500:],
        }


def scaffold_minimal_okf_brain(brain_dir: Path, project_name: str) -> list[str]:
    """Offline zero-dependency fallback creating an OKF v0.3-compliant project brain."""
    brain_dir.mkdir(parents=True, exist_ok=True)
    created: list[str] = []
    today = today_str()
    month = today[:7]

    root_idx = brain_dir / "index.md"
    if not root_idx.exists():
        meta = {
            "type": "index",
            "id": "index",
            "title": f"{project_name} OKF Brain",
            "okf_version": "0.3",
            "updated_at": today,
            "tags": ["index", "okf"],
        }
        body = (
            f"# {project_name} Project Brain\n\n"
            "## Domains\n\n"
            "- [[gotchas/index|Gotchas & Lessons]] — 研发与线上踩坑沉淀\n"
            f"- [[journals/{month}|Journal {month}]] — 过程日志与待蒸馏条目\n"
        )
        root_idx.write_text(dump_frontmatter(meta, body), encoding="utf-8")
        created.append(str(root_idx))

    g_dir = brain_dir / "gotchas"
    g_dir.mkdir(parents=True, exist_ok=True)
    g_idx = g_dir / "index.md"
    if not g_idx.exists():
        g_meta = {
            "type": "index",
            "id": "gotchas/index",
            "title": "Gotchas & Lessons",
            "okf_version": "0.3",
            "updated_at": today,
            "tags": ["gotcha", "index"],
        }
        g_body = "# Gotchas & Lessons\n\n通过 `okf_flow.py distill` 与 `/okf-update` 沉淀项目踩坑。\n"
        g_idx.write_text(dump_frontmatter(g_meta, g_body), encoding="utf-8")
        created.append(str(g_idx))

    j_dir = brain_dir / "journals"
    j_dir.mkdir(parents=True, exist_ok=True)
    j_file = j_dir / f"{month}.md"
    if not j_file.exists():
        j_meta = {
            "type": "journal",
            "id": f"journals/{month}",
            "title": f"Journal {month}",
            "okf_version": "0.3",
            "updated_at": today,
            "tags": ["journal"],
        }
        j_body = f"# Journal {month}\n\n- `{today}` Initialized minimal OKF v0.3 brain via `okf-flow`.\n"
        j_file.write_text(dump_frontmatter(j_meta, j_body), encoding="utf-8")
        created.append(str(j_file))

    return created


def run_brain_setup(
    *,
    brain_dir: Path,
    preset: str = "project",
    install_if_missing: bool = False,
    install_target: str = "all",
    flow_root: Path | None = None,
    profile_brain_value: str = "",
) -> dict[str, Any]:
    tools = detect_okf_tools()
    install_result: dict[str, Any] | None = None
    if not tools["okf_check_script"] and not tools["okf_memory_cli"] and install_if_missing:
        install_result = install_okf_skill_package(target=install_target)
        tools = detect_okf_tools()

    init_method = "already_initialized"
    created_files: list[str] = []
    if not (brain_dir / "index.md").exists():
        if tools["okf_check_script"]:
            rc, out, err = run_subprocess(
                [sys.executable, tools["okf_check_script"], "init", str(brain_dir), "--preset", preset],
                timeout=30,
            )
            if rc == 0:
                init_method = "okf_skill_check_py"
            else:
                created_files = scaffold_minimal_okf_brain(brain_dir, brain_dir.parent.name)
                init_method = f"builtin_fallback (okf_check failed: {(err or out)[:120]})"
        elif tools["okf_memory_cli"]:
            rc, out, err = run_subprocess(
                [tools["okf_memory_cli"], "init", str(brain_dir), "--preset", preset],
                timeout=30,
            )
            if rc == 0:
                init_method = "okf_memory_cli"
            else:
                created_files = scaffold_minimal_okf_brain(brain_dir, brain_dir.parent.name)
                init_method = f"builtin_fallback (okf_memory failed: {(err or out)[:120]})"
        else:
            created_files = scaffold_minimal_okf_brain(brain_dir, brain_dir.parent.name)
            init_method = "builtin_okf_v03_fallback"

    updated_profile = False
    if flow_root and (flow_root / "profile.toml").exists():
        pfile = flow_root / "profile.toml"
        raw = pfile.read_text(encoding="utf-8")
        val = profile_brain_value or str(brain_dir)
        new_raw, count = re.subn(r'(?m)^okf_brain\s*=\s*"[^"]*"', f'okf_brain = "{val}"', raw, count=1)
        if count > 0 and new_raw != raw:
            pfile.write_text(new_raw, encoding="utf-8")
            updated_profile = True

    return {
        "ok": True,
        "brain_dir": str(brain_dir),
        "init_method": init_method,
        "created_files": created_files,
        "detected_tools": tools,
        "install_result": install_result,
        "updated_profile": updated_profile,
        "tip": (
            ""
            if (tools["okf_check_script"] or tools["okf_memory_cli"])
            else "okf-skill is not installed yet; pass --install-okf-skill (or run okf-flow/install.sh --with-okf-skill) to enable /okf, /okf-update, and BM25F search."
        ),
    }


def cmd_setup_brain(args: argparse.Namespace) -> int:
    flow_root = resolve_flow_root(args.root)
    repo_dir = Path(args.repo_dir).resolve() if args.repo_dir else Path.cwd().resolve()
    brain_rel = args.brain_dir or "docs/brain"
    brain_path = Path(brain_rel).expanduser()
    if not brain_path.is_absolute():
        brain_path = (repo_dir / brain_path).resolve()
    result = run_brain_setup(
        brain_dir=brain_path,
        preset=args.preset,
        install_if_missing=bool(args.install_okf_skill),
        install_target=args.target,
        flow_root=flow_root,
        profile_brain_value=brain_rel,
    )
    return emit(result, args.json, code=0)


def cmd_schema(args: argparse.Namespace) -> int:
    schema = {
        "name": "okf-flow",
        "version": VERSION,
        "okf_version": "0.3",
        "exit_codes": {"0": "ok", "1": "gate_blocked_or_guard_denied", "2": "usage_or_hook_block"},
        "tracks": {"dev": list(DEV_STAGES), "debug": list(DEBUG_STAGES)},
        "workflow_modes": {
            k: {
                fk: v[fk]
                for fk in ("required_stages", "optional_stages", "approval_stages", "default_provider")
            }
            for k, v in WORKFLOW_MODES.items()
        },
        "release_providers": list(RELEASE_PROVIDERS),
        "builtin_languages": sorted(p.stem for p in LANGUAGES_DIR.glob("*.toml"))
        if LANGUAGES_DIR.exists()
        else [],
        "commands": [
            "init-profile",
            "init-hooks",
            "setup-brain",
            "start",
            "status",
            "next",
            "check",
            "verify-spec",
            "advance",
            "promote",
            "guard",
            "hook-eval",
            "release",
            "gh-release",
            "distill",
            "schema",
        ],
    }
    return emit(schema, bool(args.json), code=0)


def emit(data: dict[str, Any], as_json: bool, code: int = 0) -> int:
    if as_json:
        print(json.dumps(data, ensure_ascii=False, indent=2))
    else:
        for k, v in data.items():
            if isinstance(v, (dict, list)):
                print(f"{k}: {json.dumps(v, ensure_ascii=False)}")
            else:
                print(f"{k}: {v}")
    return code


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="okf_flow.py",
        description="Zero-dependency OKF-Native Agent Coding Workflow CLI engine.",
    )
    parser.add_argument("--version", action="version", version=f"okf-flow {VERSION}")
    sub = parser.add_subparsers(dest="command", required=True)

    def add_common(p: argparse.ArgumentParser) -> None:
        p.add_argument("--root", help="Ledger root directory (default: $OKF_FLOW_ROOT or ./.okf-flow)")
        p.add_argument("--json", action="store_true", help="Emit machine-readable JSON output")

    p_init = sub.add_parser("init-profile", help="Create L2 profile.toml (personal / enterprise / custom)")
    add_common(p_init)
    p_init.add_argument(
        "--mode", choices=list(WORKFLOW_MODES.keys()), default="enterprise", help="Workflow strictness preset"
    )
    p_init.add_argument(
        "--provider", choices=list(RELEASE_PROVIDERS), help="Release/CI provider (default follows mode)"
    )
    p_init.add_argument("--stack", choices=["backend", "frontend", "fullstack"], default="backend")
    p_init.add_argument(
        "--lang", action="append", help="Language preset (repeatable): python, java, go, typescript"
    )
    p_init.add_argument("--base-branch", help="Base branch for P5 diff & P8 PR/MR (default follows mode)")
    p_init.add_argument("--tag-pattern", default="test/{date}-{slug}", help="Release tag template")
    p_init.add_argument(
        "--okf-brain", default="", help="Optional path to project OKF brain (e.g. docs/brain)"
    )
    p_init.add_argument(
        "--with-brain",
        action="store_true",
        help="Enable full OKF loop: initialize project OKF brain (default docs/brain) and bind okf_brain",
    )
    p_init.add_argument(
        "--install-okf-skill",
        action="store_true",
        help="If okf-skill is missing when --with-brain is set, install okf-skill automatically",
    )
    p_init.add_argument("--repo-dir", help="Target git repo directory (default: cwd)")
    p_init.add_argument("--force", action="store_true", help="Overwrite existing profile.toml")
    p_init.set_defaults(func=cmd_init_profile)

    p_brain = sub.add_parser(
        "setup-brain",
        help="Initialize or connect a project OKF brain (uses okf-skill/okf-memory, optional auto-install, or offline fallback)",
    )
    add_common(p_brain)
    p_brain.add_argument(
        "--brain-dir", default="docs/brain", help="Project OKF brain directory (default: docs/brain)"
    )
    p_brain.add_argument("--preset", choices=["project", "memory", "company"], default="project")
    p_brain.add_argument("--repo-dir", help="Target repo directory (default: cwd)")
    p_brain.add_argument(
        "--install-okf-skill",
        action="store_true",
        help="Automatically install okf-skill globally if not already installed",
    )
    p_brain.add_argument(
        "--target", default="all", help="Target platform when installing okf-skill (default: all)"
    )
    p_brain.set_defaults(func=cmd_setup_brain)

    p_hooks = sub.add_parser(
        "init-hooks", help="Generate host PreToolUse/Stop hook config and optional git commit-msg hook"
    )
    p_hooks.add_argument("--repo-dir", help="Target repo directory (default: cwd)")
    p_hooks.add_argument(
        "--write", action="store_true", help="Write directly into .claude/settings.local.json"
    )
    p_hooks.add_argument(
        "--install-git-hooks",
        action="store_true",
        help="Install .git/hooks/commit-msg Conventional Commits checker",
    )
    p_hooks.add_argument("--json", action="store_true", help="Emit JSON output")
    p_hooks.set_defaults(func=cmd_init_hooks)

    p_start = sub.add_parser("start", help="Start a new dev or debug workflow run")
    add_common(p_start)
    p_start.add_argument("slug", help="Short task slug (e.g. order-timeout)")
    p_start.add_argument("--title", help="Human-readable task title")
    p_start.add_argument("--track", choices=["dev", "debug"], default="dev")
    p_start.add_argument("--mode", choices=list(WORKFLOW_MODES.keys()), help="Override profile workflow mode")
    p_start.add_argument("--base-branch", help="Override profile base_branch")
    p_start.add_argument("--worktree", help="Git worktree path (default: cwd)")
    p_start.set_defaults(func=cmd_start)

    p_status = sub.add_parser("status", help="Show active run or list all runs")
    add_common(p_status)
    p_status.add_argument("--run", help="Run ID (optional; defaults to active run)")
    p_status.add_argument("--all", action="store_true", help="List all runs in ledger")
    p_status.set_defaults(func=cmd_status)

    p_next = sub.add_parser("next", help="Show progressive-disclosure playbook, stage policy, and DoD")
    add_common(p_next)
    p_next.add_argument("--run", help="Run ID")
    p_next.set_defaults(func=cmd_next)

    p_check = sub.add_parser("check", help="Run deterministic stage gate, AC check, and security scan")
    add_common(p_check)
    p_check.add_argument("--run", help="Run ID")
    p_check.add_argument("--stage", help="Stage override (default: current stage)")
    p_check.add_argument(
        "--run-cmd", action="store_true", help="Execute configured language lint/test commands in G4"
    )
    p_check.set_defaults(func=cmd_check)

    p_vspec = sub.add_parser("verify-spec", help="Verify AC-xx requirement completeness across G1/G2/P5/P7")
    add_common(p_vspec)
    p_vspec.add_argument("--run", help="Run ID")
    p_vspec.add_argument("--stage", help="Target stage scope (P5, P7, or P8)")
    p_vspec.set_defaults(func=cmd_verify_spec)

    p_adv = sub.add_parser("advance", help="Advance run to the next stage after passing gates")
    add_common(p_adv)
    p_adv.add_argument("--run", help="Run ID")
    p_adv.add_argument("--to", help="Explicit target stage (e.g. G3 for rework, P11 for observe)")
    p_adv.add_argument("--approved", action="store_true", help="Confirm human approval for gated stages")
    p_adv.add_argument(
        "--skip", action="store_true", help="Skip current stage (allowed ONLY for optional stages)"
    )
    p_adv.add_argument(
        "--auto-skip-optional", action="store_true", help="Jump over subsequent optional stages automatically"
    )
    p_adv.add_argument("--run-cmd", action="store_true", help="Run G4 commands before advancing")
    p_adv.add_argument("--note", help="Optional transition note")
    p_adv.set_defaults(func=cmd_advance)

    p_prom = sub.add_parser("promote", help="Promote a read-only debug run (O1/O2) to dev track (G1)")
    add_common(p_prom)
    p_prom.add_argument("--run", help="Run ID")
    p_prom.set_defaults(func=cmd_promote)

    p_guard = sub.add_parser(
        "guard", help="Check whether an action, commit msg, branch, bash cmd, or SQL is permitted"
    )
    add_common(p_guard)
    p_guard.add_argument(
        "action",
        choices=["edit_code", "tag_release", "create_pr", "db_query", "db_write", "bash", "commit", "branch"],
    )
    p_guard.add_argument("--run", help="Run ID")
    p_guard.add_argument("--sql", help="SQL query string (required for db_query)")
    p_guard.add_argument("--cmd", help="Shell command string (required for bash)")
    p_guard.add_argument("--msg", help="Commit message string (for commit)")
    p_guard.add_argument("--msg-file", help="Path to commit message file (for git commit-msg hook)")
    p_guard.add_argument("--branch", help="Branch name override (for branch)")
    p_guard.set_defaults(func=cmd_guard)

    p_heval = sub.add_parser("hook-eval", help="Evaluate stdin JSON payload from host PreToolUse/Stop hooks")
    p_heval.add_argument("event", choices=["PreToolUse", "Stop"])
    p_heval.add_argument("--root", help="Ledger root directory")
    p_heval.add_argument("--run", help="Run ID")
    p_heval.add_argument("--payload", help="Optional JSON string payload (defaults to stdin)")
    p_heval.set_defaults(func=cmd_hook_eval)

    def add_release_args(p: argparse.ArgumentParser) -> None:
        add_common(p)
        p.add_argument("subaction", choices=["plan", "tag", "watch", "pr"])
        p.add_argument("--run", help="Run ID")
        p.add_argument("--provider", choices=list(RELEASE_PROVIDERS), help="Override release provider")
        p.add_argument("--tag", help="Override candidate git tag")
        p.add_argument("--base", help="Override PR/MR base branch")
        p.add_argument("--title", help="Override PR/MR title")
        p.add_argument(
            "--execute", action="store_true", help="Execute mutating git/CI/PR commands (requires stage P8)"
        )
        p.add_argument("--allow-dirty", action="store_true", help="Allow tagging with uncommitted changes")
        p.add_argument(
            "--skip-ci-check", action="store_true", help="Allow PR/MR creation even if CI is not green"
        )
        p.set_defaults(func=cmd_release)

    add_release_args(
        sub.add_parser(
            "release", help="Multi-platform P8 release pipeline (github/gitlab/jenkins/local/custom)"
        )
    )
    add_release_args(
        sub.add_parser("gh-release", help="Alias for `release` (backward-compatible GitHub pipeline)")
    )

    p_dist = sub.add_parser("distill", help="Export OKF knowledge distillation summary from a run")
    add_common(p_dist)
    p_dist.add_argument("--run", help="Run ID")
    p_dist.add_argument("--okf-brain", help="Target OKF brain root path")
    p_dist.add_argument(
        "--write-journal",
        action="store_true",
        help="Append distilled summary to <okf_brain>/journals/YYYY-MM.md",
    )
    p_dist.set_defaults(func=cmd_distill)

    p_schema = sub.add_parser("schema", help="Print machine-readable CLI contract")
    p_schema.add_argument("--json", action="store_true", help="Emit JSON")
    p_schema.set_defaults(func=cmd_schema)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    sys.exit(main())

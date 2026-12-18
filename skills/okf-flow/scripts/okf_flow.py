#!/usr/bin/env python3
"""okf_flow.py — Zero-dependency OKF-Native Agent Coding Workflow CLI engine (v0.6.0).

Pure Python 3 standard library implementation combining OKF v0.3 theory with
proven industry SDD & agent-verification patterns:
- Workflow Modes: `personal` (lean, optional skips) | `enterprise` (full gates) | `custom`
- Required vs Optional stage policy (`--skip` allowed ONLY on optional stages)
- Automated Requirement Completeness (`AC-01`, `AC-02`...) traceability verification (`verify-spec`)
- Multi-platform Release / CI providers: `github` | `gitlab` | `jenkins` | `local` | `custom`
  (with `gh-release` preserved as a backward-compatible alias for `release`)
- Dual-track deterministic stage machine (`G1..P11` dev track + `O1..O2` debug track)
- Cross-tool Global Project Registry (`~/.okf-flow/registry.toml`) & Multi-Repo Kanban Board (`board` / `--html`)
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
import contextlib
import datetime as dt
import html
import json
import math
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import webbrowser
from pathlib import Path
from typing import Any

try:
    import fcntl
except ImportError:  # pragma: no cover (non-POSIX)
    fcntl = None  # type: ignore[assignment]

try:
    import tomllib  # Python 3.11+
except ModuleNotFoundError:  # pragma: no cover
    tomllib = None  # type: ignore[assignment]

VERSION = "0.6.0"
SCRIPT_DIR = Path(__file__).resolve().parent
SKILL_DIR = SCRIPT_DIR.parent
ASSETS_DIR = SKILL_DIR / "assets"
STAGES_DIR = ASSETS_DIR / "stages"
LANGUAGES_DIR = ASSETS_DIR / "languages"
FLOWS_DIR = ASSETS_DIR / "flows"
UI_ASSETS_DIR = ASSETS_DIR / "ui"

DEV_STAGES = ("G1", "G2", "G3", "G4", "P5", "P6", "P7", "P8", "P11")
DEBUG_STAGES = ("O1", "O2")
RISK_LEVELS = ("L0", "L1", "L2", "L3")
RISK_DESCRIPTIONS: dict[str, str] = {
    "L0": "极简变更（文案/文档/单行配置）",
    "L1": "低风险小改（局部修复/已有模式微调）",
    "L2": "标准需求（新功能/多模块逻辑变更）",
    "L3": "高危变更（核心链路/账务/DB 结构变更）",
}
GATE_TYPES = ("manual", "conditional", "on_demand", "auto", "deploy_verify")
GATE_LABELS: dict[str, str] = {
    "manual": "人工审核",
    "conditional": "条件审核",
    "on_demand": "按需核验",
    "auto": "自动通过",
    "deploy_verify": "部署核验",
}
DEFAULT_STAGE_GATES: dict[str, str] = {
    "G1": "manual",
    "G2": "manual",
    "G3": "auto",
    "G4": "conditional",
    "P5": "manual",
    "P6": "manual",
    "P7": "conditional",
    "P8": "deploy_verify",
    "P11": "on_demand",
    "O1": "auto",
    "O2": "manual",
}
SQL_DIFF_PATTERN = re.compile(
    r"(?:^|/)(?:migrations?|alembic|flyway|liquibase|ddl)/|\.sql$|(?:^|/)schema\.(?:sql|prisma)$",
    re.IGNORECASE,
)
BUILTIN_CAPABILITIES: dict[str, dict[str, Any]] = {
    "git": {
        "description": "Git version control CLI",
        "check_cmd": "git --version",
        "required_env": [],
        "hint": "Install git and ensure it is on PATH.",
    },
    "python": {
        "description": "Python 3 runtime",
        "check_cmd": "python3 --version",
        "required_env": [],
        "hint": "Install Python 3.9+ and ensure python3 is on PATH.",
    },
    "ruff": {
        "description": "Ruff Python linter & formatter",
        "check_cmd": "ruff --version",
        "required_env": [],
        "hint": "Install ruff (e.g. `uv tool install ruff` or `pip install ruff`).",
    },
    "gh_cli": {
        "description": "GitHub CLI (`gh`) for CI watch and PR creation",
        "check_cmd": "gh --version",
        "required_env": [],
        "hint": "Install GitHub CLI (`brew install gh`) and run `gh auth login`.",
    },
    "glab_cli": {
        "description": "GitLab CLI (`glab`) for CI watch and MR creation",
        "check_cmd": "glab --version",
        "required_env": [],
        "hint": "Install GitLab CLI (`brew install glab`) and run `glab auth login`.",
    },
    "dbx_test": {
        "description": "Read-only test database query capability",
        "check_cmd": "",
        "required_env": ["TEST_DB_DSN"],
        "hint": "Configure [capabilities.dbx_test] in profile.toml and export TEST_DB_DSN.",
    },
    "logs_test": {
        "description": "Test environment log query capability",
        "check_cmd": "",
        "required_env": ["TEST_LOG_ENDPOINT"],
        "hint": "Configure [capabilities.logs_test] in profile.toml and export TEST_LOG_ENDPOINT.",
    },
}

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


UTC_TZ = dt.timezone.utc  # noqa: UP017


def today_str() -> str:
    return dt.date.today().isoformat()


def now_utc() -> dt.datetime:
    return dt.datetime.now(UTC_TZ)


def now_iso() -> str:
    return now_utc().replace(microsecond=0).isoformat().replace("+00:00", "Z")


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


def _strip_toml_comment(raw_line: str) -> str:
    in_quote: str | None = None
    escaped = False
    for idx, ch in enumerate(raw_line):
        if escaped:
            escaped = False
            continue
        if in_quote == '"' and ch == "\\":
            escaped = True
            continue
        if ch in ('"', "'"):
            if in_quote is None:
                in_quote = ch
            elif in_quote == ch:
                in_quote = None
            continue
        if ch == "#" and in_quote is None:
            return raw_line[:idx].strip()
    return raw_line.strip()


def load_toml_file(path: Path) -> dict[str, Any]:
    text = path.read_text(encoding="utf-8")
    if tomllib is not None:
        return tomllib.loads(text)
    root: dict[str, Any] = {}
    current: dict[str, Any] = root
    pending_key: str | None = None
    pending_buf = ""
    for raw_line in text.splitlines():
        line = _strip_toml_comment(raw_line)
        if not line:
            continue
        if pending_key is not None:
            pending_buf += " " + line
            if line.endswith("]"):
                current[pending_key] = _parse_toml_scalar(pending_buf)
                pending_key = None
                pending_buf = ""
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
            val = v.strip()
            if val.startswith("[") and not val.endswith("]"):
                pending_key = k.strip()
                pending_buf = val
            else:
                current[k.strip()] = _parse_toml_scalar(val)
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

    routing_raw = data.get("flow_routing") or {}
    lite_levels_raw = routing_raw.get("lite_levels")
    lite_levels = (
        [str(x).upper() for x in lite_levels_raw] if isinstance(lite_levels_raw, list) else ["L0", "L1"]
    )
    data["_flow_routing"] = {
        "default_flow": str(routing_raw.get("default_flow") or "development"),
        "lite_flow": str(routing_raw.get("lite_flow") or "development-lite"),
        "lite_levels": lite_levels,
        "escalate_on_sql": bool(routing_raw.get("escalate_on_sql", True)),
    }
    data["_profile_path"] = str(profile_path) if profile_path.exists() else ""
    return data


# ---------------------------------------------------------------------------
# Multi-Flow Templates, Risk Routing, 5-State Gates & Capabilities
# ---------------------------------------------------------------------------


def _normalize_flow_step(
    raw_step: dict[str, Any], index: int, all_steps: list[dict[str, Any]], kind: str
) -> dict[str, Any]:
    step_id = str(raw_step.get("id") or f"S{index + 1}").upper()
    base = STAGE_META.get(step_id)
    prev_artifact = ""
    if index > 0:
        prev_raw = all_steps[index - 1]
        prev_id = str(prev_raw.get("id") or f"S{index}").upper()
        prev_base = STAGE_META.get(prev_id)
        prev_artifact = str(
            prev_raw.get("artifact") or (prev_base["artifact"] if prev_base else f"{prev_id.lower()}.md")
        )

    next_id = "DONE"
    if index + 1 < len(all_steps):
        next_raw = all_steps[index + 1]
        next_cand = str(next_raw.get("id") or f"S{index + 2}").upper()
        if step_id == "P8" and next_cand == "P11" and bool(next_raw.get("optional", True)):
            next_id = "DONE"
        else:
            next_id = next_cand

    gate = str(raw_step.get("gate") or DEFAULT_STAGE_GATES.get(step_id, "auto")).strip().lower()
    if gate not in GATE_TYPES:
        gate = "manual"
    when_expr = str(raw_step.get("when") or "always").strip()
    optional = bool(raw_step.get("optional", gate == "on_demand"))

    if base:
        allowed_next = [next_id]
        for cand in base["allowed_next"]:
            if cand not in allowed_next and (
                cand == "DONE" or any(str(s.get("id", "")).upper() == cand for s in all_steps)
            ):
                allowed_next.append(cand)
        return {
            "id": step_id,
            "name": str(raw_step.get("name") or base["name"]),
            "track": kind,
            "artifact": str(raw_step.get("artifact") or base["artifact"]),
            "needs": [prev_artifact] if prev_artifact else [],
            "next_default": next_id,
            "allowed_next": allowed_next,
            "gate": gate,
            "gate_label": GATE_LABELS[gate],
            "when": when_expr,
            "optional": optional,
            "requires_approval": gate in ("manual", "deploy_verify"),
            "allow_edit_code": bool(raw_step.get("allow_edit_code", base["allow_edit_code"])),
            "allow_release": bool(raw_step.get("allow_release", base["allow_release"])),
            "allow_db_readonly": bool(raw_step.get("allow_db_readonly", base["allow_db_readonly"])),
            "template_title": str(raw_step.get("template_title") or base["template_title"]),
            "template_sections": list(raw_step.get("template_sections") or base["template_sections"]),
            "template_hints": dict(base.get("template_hints") or {}),
            "is_custom": False,
        }

    # Custom SOP step (e.g. S1..S4)
    allowed_next = [next_id]
    if index > 0:
        prev_id = str(all_steps[index - 1].get("id") or f"S{index}").upper()
        if prev_id not in allowed_next:
            allowed_next.append(prev_id)
    sections = raw_step.get("template_sections")
    if not isinstance(sections, list) or not sections:
        sections = ["## 执行目标与输入", "## 执行记录与客观证据", "## 核对结论与风险"]
    return {
        "id": step_id,
        "name": str(raw_step.get("name") or step_id),
        "track": kind,
        "artifact": str(raw_step.get("artifact") or f"{step_id.lower()}.md"),
        "needs": [prev_artifact] if prev_artifact else [],
        "next_default": next_id,
        "allowed_next": allowed_next,
        "gate": gate,
        "gate_label": GATE_LABELS[gate],
        "when": when_expr,
        "optional": optional,
        "requires_approval": gate in ("manual", "deploy_verify"),
        "allow_edit_code": bool(raw_step.get("allow_edit_code", False)),
        "allow_release": bool(raw_step.get("allow_release", False)),
        "allow_db_readonly": bool(raw_step.get("allow_db_readonly", True)),
        "template_title": str(
            raw_step.get("template_title") or f"{step_id} {raw_step.get('name') or step_id}"
        ),
        "template_sections": [str(s) for s in sections],
        "template_hints": {},
        "is_custom": True,
    }


def load_flow_file(path: Path, source: str = "builtin") -> dict[str, Any]:
    data = load_toml_file(path)
    meta = data.get("flow") or {}
    flow_id = str(meta.get("id") or path.stem).strip()
    kind = str(meta.get("kind") or "dev").strip().lower()
    if kind not in ("dev", "debug", "sop"):
        kind = "sop"
    raw_steps = data.get("steps") or []
    if not isinstance(raw_steps, list):
        raw_steps = []
    steps = [
        _normalize_flow_step(s, idx, raw_steps, kind)
        for idx, s in enumerate(raw_steps)
        if isinstance(s, dict)
    ]
    opt_from_header = {str(s).upper() for s in (meta.get("optional_stages") or [])}
    for st in steps:
        if st["id"] in opt_from_header:
            st["optional"] = True
    requires = [str(x) for x in (meta.get("requires") or [])]
    return {
        "id": flow_id,
        "name": str(meta.get("name") or flow_id),
        "kind": kind,
        "description": str(meta.get("description") or ""),
        "requires": requires,
        "optional_stages": sorted({st["id"] for st in steps if st["optional"]} | opt_from_header),
        "steps": steps,
        "step_map": {st["id"]: st for st in steps},
        "step_ids": [st["id"] for st in steps],
        "source": source,
        "path": str(path),
    }


def load_available_flows(flow_root: Path) -> dict[str, dict[str, Any]]:
    flows: dict[str, dict[str, Any]] = {}
    if FLOWS_DIR.exists():
        for toml_path in sorted(FLOWS_DIR.glob("*.toml")):
            fdef = load_flow_file(toml_path, source="builtin")
            flows[fdef["id"]] = fdef
    custom_dir = flow_root / "flows"
    if custom_dir.exists():
        for toml_path in sorted(custom_dir.glob("*.toml")):
            fdef = load_flow_file(toml_path, source="project")
            flows[fdef["id"]] = fdef
    return flows


def detect_diff_touches_sql(repo_dir: Path, base_branch: str = "main") -> tuple[bool, list[str]]:
    changed: set[str] = set()
    if repo_dir.exists():
        try:
            proc = subprocess.run(
                ["git", "-c", "core.quotepath=false", "status", "--porcelain", "-uall"],
                cwd=str(repo_dir),
                capture_output=True,
                text=True,
                timeout=10,
                check=False,
            )
            if proc.returncode == 0 and proc.stdout:
                for line in proc.stdout.splitlines():
                    if len(line) >= 4:
                        path_part = line[3:].strip().strip('"')
                        if " -> " in path_part:
                            path_part = path_part.split(" -> ", 1)[1].strip().strip('"')
                        if path_part:
                            changed.add(path_part)
        except (FileNotFoundError, subprocess.TimeoutExpired):
            pass
        rc_df, out_df, _ = run_subprocess(
            ["git", "-c", "core.quotepath=false", "diff", "--name-only", f"{base_branch}...HEAD"],
            cwd=repo_dir,
            timeout=10,
        )
        if rc_df == 0 and out_df:
            for line in out_df.splitlines():
                if line.strip():
                    changed.add(line.strip())
    matched = sorted(p for p in changed if SQL_DIFF_PATTERN.search(p))
    return bool(matched), matched


def evaluate_when_condition(when_expr: str, repo_dir: Path, base_branch: str = "main") -> tuple[bool, str]:
    expr = (when_expr or "always").strip().lower()
    if expr in ("", "always"):
        return True, "always active"
    if expr == "never":
        return False, "disabled (when=never)"
    if expr == "diff_touches_sql":
        touched, files = detect_diff_touches_sql(repo_dir, base_branch)
        if touched:
            return True, f"SQL/migration files changed: {', '.join(files[:5])}"
        return False, "no SQL/migration files detected in diff"
    return True, f"condition `{when_expr}` defaulted to active"


def select_flow_for_risk(
    flow_root: Path,
    profile: dict[str, Any],
    *,
    explicit_flow: str | None = None,
    risk_level: str | None = None,
    track: str = "dev",
    worktree: Path | None = None,
) -> dict[str, Any]:
    flows = load_available_flows(flow_root)
    routing = profile.get("_flow_routing", {})
    default_flow = str(routing.get("default_flow") or "development")
    lite_flow = str(routing.get("lite_flow") or "development-lite")
    lite_levels = [str(x).upper() for x in (routing.get("lite_levels") or ["L0", "L1"])]
    escalate_on_sql = bool(routing.get("escalate_on_sql", True))
    base_branch = str(profile.get("project", {}).get("base_branch") or "main")
    repo_dir = worktree or flow_root.parent

    if explicit_flow:
        if explicit_flow not in flows:
            raise LookupError(f"Unknown flow `{explicit_flow}`. Available flows: {', '.join(sorted(flows))}")
        chosen = flows[explicit_flow]
        return {
            "flow": chosen,
            "flow_id": chosen["id"],
            "risk_level": (risk_level or "").upper(),
            "reason": f"explicit --flow {chosen['id']}",
            "escalated": False,
            "sql_files": [],
            "flow_strict": True,
        }

    if track == "debug":
        chosen = flows.get("debug")
        return {
            "flow": chosen,
            "flow_id": "debug",
            "risk_level": (risk_level or "").upper(),
            "reason": "debug track",
            "escalated": False,
            "sql_files": [],
            "flow_strict": False,
        }

    if risk_level:
        lvl = risk_level.upper()
        if lvl not in RISK_LEVELS:
            raise ValueError(f"Invalid risk level `{risk_level}` (expected one of {', '.join(RISK_LEVELS)})")
        touches_sql, sql_files = (
            detect_diff_touches_sql(repo_dir, base_branch) if escalate_on_sql else (False, [])
        )
        if lvl in lite_levels and not touches_sql:
            fid = (
                lite_flow
                if lite_flow in flows
                else (default_flow if default_flow in flows else next(iter(flows)))
            )
            return {
                "flow": flows[fid],
                "flow_id": fid,
                "risk_level": lvl,
                "reason": f"risk {lvl} routed to lite flow `{fid}`",
                "escalated": False,
                "sql_files": [],
                "flow_strict": True,
            }
        fid = default_flow if default_flow in flows else next(iter(flows))
        escalated = lvl in lite_levels and touches_sql
        reason = (
            f"risk {lvl} escalated to `{fid}` because diff touches SQL/migrations ({', '.join(sql_files[:3])})"
            if escalated
            else f"risk {lvl} routed to standard flow `{fid}`"
        )
        return {
            "flow": flows[fid],
            "flow_id": fid,
            "risk_level": lvl,
            "reason": reason,
            "escalated": escalated,
            "sql_files": sql_files,
            "flow_strict": True,
        }

    mode = str(profile.get("_workflow", {}).get("mode") or "enterprise")
    fallback_id = lite_flow if mode == "personal" and lite_flow in flows else default_flow
    chosen = flows.get(fallback_id)
    return {
        "flow": chosen,
        "flow_id": fallback_id if chosen else "development",
        "risk_level": "",
        "reason": f"default for mode `{mode}`",
        "escalated": False,
        "sql_files": [],
        "flow_strict": False,
    }


def resolve_run_flow(flow_root: Path, run_meta: dict[str, Any]) -> dict[str, Any] | None:
    flow_id = str(run_meta.get("flow") or "").strip()
    if not flow_id:
        return None
    return load_available_flows(flow_root).get(flow_id)


def resolve_step_spec(
    stage: str,
    run_meta: dict[str, Any],
    profile: dict[str, Any],
    flow_def: dict[str, Any] | None = None,
) -> dict[str, Any] | None:
    st_upper = stage.upper()
    flow_strict = bool(run_meta.get("flow_strict")) or (
        flow_def is not None and flow_def.get("kind") == "sop"
    )
    if flow_def and st_upper in flow_def.get("step_map", {}):
        fstep = dict(flow_def["step_map"][st_upper])
        if not flow_strict and st_upper in STAGE_META:
            # Legacy non-strict run: preserve STAGE_META navigation/approval & default non-conditional gate
            base = dict(STAGE_META[st_upper])
            gate = DEFAULT_STAGE_GATES.get(st_upper, "manual" if base["requires_approval"] else "auto")
            base["id"] = st_upper
            base["gate"] = gate
            base["gate_label"] = GATE_LABELS[gate]
            base["when"] = "always"
            base["optional"] = is_stage_optional(st_upper, profile)
            base["is_custom"] = False
            return base
        return fstep
    if st_upper in STAGE_META:
        base = dict(STAGE_META[st_upper])
        gate = DEFAULT_STAGE_GATES.get(st_upper, "manual" if base["requires_approval"] else "auto")
        base["id"] = st_upper
        base["gate"] = gate
        base["gate_label"] = GATE_LABELS[gate]
        base["when"] = "always"
        base["optional"] = is_stage_optional(st_upper, profile)
        base["is_custom"] = False
        return base
    return None


def step_requires_approval(
    stage: str,
    step_spec: dict[str, Any],
    run_meta: dict[str, Any],
    profile: dict[str, Any],
) -> bool:
    flow_strict = bool(run_meta.get("flow_strict")) or bool(step_spec.get("is_custom"))
    if not flow_strict:
        return stage_requires_approval(stage, profile)
    gate = str(step_spec.get("gate") or "auto")
    if gate in ("manual", "deploy_verify"):
        return True
    if gate == "conditional":
        return str(run_meta.get("risk_level") or "").upper() == "L3"
    return False


def evaluate_capabilities(
    flow_root: Path,
    profile: dict[str, Any],
    *,
    flow_id: str | None = None,
) -> dict[str, Any]:
    merged: dict[str, dict[str, Any]] = {k: dict(v) for k, v in BUILTIN_CAPABILITIES.items()}
    proj_caps = profile.get("capabilities") or {}
    if isinstance(proj_caps, dict):
        for cid, cfg in proj_caps.items():
            if not isinstance(cfg, dict):
                continue
            base = dict(merged.get(cid, {}))
            base.update(cfg)
            merged[cid] = base

    required_ids: list[str] = []
    if flow_id:
        flows = load_available_flows(flow_root)
        if flow_id not in flows:
            raise LookupError(f"Unknown flow `{flow_id}`. Available flows: {', '.join(sorted(flows))}")
        required_ids.extend(flows[flow_id].get("requires") or [])
    else:
        if "git" not in required_ids:
            required_ids.append("git")
        if isinstance(proj_caps, dict):
            for cid in proj_caps:
                if cid not in required_ids:
                    required_ids.append(cid)

    checks: list[dict[str, Any]] = []
    all_ok = True
    for cid in required_ids:
        configured = cid in merged
        cfg = merged.get(
            cid,
            {
                "description": f"Undefined capability `{cid}`",
                "check_cmd": "",
                "required_env": [],
                "hint": f"Define [capabilities.{cid}] in profile.toml.",
            },
        )
        check_cmd = str(cfg.get("check_cmd") or "").strip()
        cmd_ok: bool | None = None
        cmd_binary = ""
        if check_cmd:
            try:
                parts = shlex.split(check_cmd)
                cmd_binary = parts[0] if parts else ""
                cmd_ok = bool(cmd_binary and shutil.which(cmd_binary))
            except ValueError:
                cmd_binary = check_cmd
                cmd_ok = False

        req_envs = [str(e) for e in (cfg.get("required_env") or [])]
        env_checks = [
            {"name": name, "present": bool((os.environ.get(name) or "").strip())} for name in req_envs
        ]
        cap_ok = configured and (cmd_ok is not False) and all(item["present"] for item in env_checks)
        if not cap_ok:
            all_ok = False
        checks.append(
            {
                "id": cid,
                "description": str(cfg.get("description") or cid),
                "configured": configured,
                "ok": cap_ok,
                "check_cmd": check_cmd,
                "cmd_binary": cmd_binary,
                "cmd_ok": cmd_ok,
                "env_checks": env_checks,
                "hint": str(cfg.get("hint") or ""),
            }
        )
    return {"ok": all_ok, "flow": flow_id or "", "capabilities": checks}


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
    step_spec: dict[str, Any] | None = None,
) -> Path:
    spec = step_spec or STAGE_META[stage]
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
    ts = now_iso()
    run_meta["updated_at"] = today_str()
    run_meta["updated_at_iso"] = ts
    new_body = body.rstrip() + f"\n- `{ts}` {event}\n"
    (run_dir / "run.md").write_text(dump_frontmatter(run_meta, new_body), encoding="utf-8")


# ---------------------------------------------------------------------------
# Global Cross-Tool Project Registry & Age/Staleness Helpers
# ---------------------------------------------------------------------------


def resolve_registry_path(registry_arg: str | None = None) -> Path:
    if registry_arg:
        return Path(registry_arg).expanduser().resolve()
    env_reg = os.environ.get("OKF_FLOW_REGISTRY")
    if env_reg:
        return Path(env_reg).expanduser().resolve()
    return (Path.home() / ".okf-flow" / "registry.toml").resolve()


def resolve_global_vars_path(registry_arg: str | None = None) -> Path:
    env_vars = os.environ.get("OKF_FLOW_VARS")
    if env_vars:
        return Path(env_vars).expanduser().resolve()
    return (resolve_registry_path(registry_arg).parent / "vars.toml").resolve()


_SENSITIVE_VAR_KEY_RE = re.compile(
    r"(?i)(?:token|secret|password|passwd|api_?key|access_?key|private_?key|dsn|credential|cookie|auth)"
)
_SENSITIVE_VAR_VAL_RE = re.compile(
    r"(?:github_pat_[A-Za-z0-9_]{16,}|(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{12,}|"
    r"sk-[A-Za-z0-9_\-]{16,}|AKIA[0-9A-Z]{16}|(?i:bearer\s+[A-Za-z0-9._\-]{16,})|"
    r"[a-z][a-z0-9+.-]*://[^/\s:@]+:[^/\s@]+@)"
)
_TEMPLATE_VAR_RE = re.compile(r"\{\{\s*([A-Za-z_][A-Za-z0-9_.-]*)\s*\}\}")
_ENV_REF_RE = re.compile(r"^\$([A-Za-z_][A-Za-z0-9_]*)$")


def is_sensitive_var(key: str, value: str = "") -> bool:
    return bool(_SENSITIVE_VAR_KEY_RE.search(key) or (value and _SENSITIVE_VAR_VAL_RE.search(value)))


def load_global_vars(vars_path: Path | None = None) -> dict[str, str]:
    """Load non-empty global defaults from `~/.okf-flow/vars.toml` (`[vars]` or top-level scalars)."""
    path = vars_path or resolve_global_vars_path()
    if not path.is_file():
        return {}
    try:
        data = load_toml_file(path)
    except Exception:
        return {}
    raw_table = data.get("vars")
    source_dict = raw_table if isinstance(raw_table, dict) else data
    out: dict[str, str] = {}
    for k, v in source_dict.items():
        if isinstance(v, (dict, list)):
            continue
        key = str(k).strip()
        if key:
            out[key] = str(v)
    return out


def _collect_var_usage(
    flows: dict[str, dict[str, Any]],
    profile: dict[str, Any],
) -> tuple[dict[str, list[str]], dict[str, list[str]]]:
    """Return `(var_to_flows, var_to_steps)` from explicit `{{var}}` placeholders and built-in conventions."""
    var_flows: dict[str, list[str]] = {}
    var_steps: dict[str, list[str]] = {}

    def _add(var_name: str, fid: str = "", sid: str = "") -> None:
        if fid:
            lst = var_flows.setdefault(var_name, [])
            if fid not in lst:
                lst.append(fid)
        if sid:
            slst = var_steps.setdefault(var_name, [])
            if sid not in slst:
                slst.append(sid)

    # Implicit well-known bindings
    builtin_step_hints = {
        "base_branch": ["P5", "P8"],
        "provider": ["P8"],
        "tag_pattern": ["P8"],
        "okf_brain": ["G1", "P5", "P8"],
        "test_cmd": ["G4", "P7"],
        "lint_cmd": ["G4", "P5"],
        "staging_url": ["P6", "P7", "P11"],
        "service_name": ["P7", "P11", "O1"],
    }
    for vname, sids in builtin_step_hints.items():
        for sid in sids:
            _add(vname, "", sid)

    for fid, fdef in flows.items():
        for m in _TEMPLATE_VAR_RE.finditer(str(fdef.get("description") or "")):
            _add(m.group(1), fid, "")
        for st in fdef.get("steps") or []:
            sid = str(st.get("id") or "")
            blob = " ".join(
                [
                    str(st.get("template_title") or ""),
                    str(st.get("when") or ""),
                    str(st.get("artifact") or ""),
                    " ".join(str(x) for x in (st.get("template_sections") or [])),
                ]
            )
            for m in _TEMPLATE_VAR_RE.finditer(blob):
                _add(m.group(1), fid, sid)
            if sid in ("P5", "P8"):
                _add("base_branch", fid, "")
            if sid == "P8":
                _add("provider", fid, "")
                _add("tag_pattern", fid, "")

    hooks = profile.get("hooks") or {}
    if isinstance(hooks, dict):
        for hval in hooks.values():
            if isinstance(hval, str):
                for m in _TEMPLATE_VAR_RE.finditer(hval):
                    _add(m.group(1), "", "hooks")
    return var_flows, var_steps


def evaluate_layered_vars(
    flow_root: Path,
    profile: dict[str, Any],
    *,
    global_vars: dict[str, str] | None = None,
    flows: dict[str, dict[str, Any]] | None = None,
    capabilities: list[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """Compute effective layered variables (`builtin` < `global` < `project`, plus `env` bindings).

    Never returns plaintext values for sensitive keys/values or `$ENV` references.
    """
    loaded_flows = flows if flows is not None else load_available_flows(flow_root)
    var_flows, var_steps = _collect_var_usage(loaded_flows, profile)

    proj_cfg = profile.get("project") or {}
    wf_cfg = profile.get("_workflow") or {}
    rel_cfg = profile.get("release") or {}

    builtin_map: dict[str, tuple[str, str]] = {
        "base_branch": (str(proj_cfg.get("base_branch") or "main"), "默认合并与代码评审基线分支"),
        "provider": (str(rel_cfg.get("provider") or "github"), "CI / PR 发布平台"),
        "mode": (str(wf_cfg.get("mode") or "enterprise"), "工作流门禁模式（enterprise / personal）"),
        "stack": (str(proj_cfg.get("stack") or "backend"), "项目技术栈类型"),
        "languages": (
            ", ".join(str(x) for x in (proj_cfg.get("languages") or ["python"])),
            "项目启用语言检查集",
        ),
        "tag_pattern": (str(rel_cfg.get("tag_pattern") or "test/{date}-{slug}"), "P8 测试发版 Tag 命名模板"),
    }
    okf_brain = str(proj_cfg.get("okf_brain") or "").strip()
    if okf_brain:
        builtin_map["okf_brain"] = (okf_brain, "关联的 OKF 项目大脑目录")

    g_vars = dict(global_vars) if global_vars is not None else {}
    raw_proj_vars = profile.get("vars")
    p_vars: dict[str, str] = {}
    if isinstance(raw_proj_vars, dict):
        for k, v in raw_proj_vars.items():
            if isinstance(v, (dict, list)):
                continue
            key = str(k).strip()
            if key:
                p_vars[key] = str(v)

    ordered_keys: list[str] = []
    for key in list(p_vars.keys()) + list(g_vars.keys()) + list(builtin_map.keys()):
        if key not in ordered_keys:
            ordered_keys.append(key)

    entries: list[dict[str, Any]] = []
    seen_env_names: set[str] = set()

    for key in ordered_keys:
        overrides: list[str] = []
        desc = ""
        if key in p_vars:
            scope = "project"
            raw_val = p_vars[key]
            if key in g_vars:
                overrides.append("global")
            if key in builtin_map:
                overrides.append("builtin")
                desc = builtin_map[key][1]
        elif key in g_vars:
            scope = "global"
            raw_val = g_vars[key]
            if key in builtin_map:
                overrides.append("builtin")
                desc = builtin_map[key][1]
        else:
            scope = "builtin"
            raw_val, desc = builtin_map[key]

        env_match = _ENV_REF_RE.match(raw_val.strip())
        if env_match:
            env_name = env_match.group(1)
            seen_env_names.add(env_name)
            present = bool(os.environ.get(env_name))
            entries.append(
                {
                    "key": key,
                    "scope": scope,
                    "value": f"${env_name} · {'已配置 (脱敏)' if present else '未配置'}",
                    "redacted": True,
                    "status": "ok" if present else "missing",
                    "overrides": overrides,
                    "description": desc or f"引用本机环境变量 ${env_name}",
                    "used_by_flows": var_flows.get(key, []),
                    "used_by_steps": var_steps.get(key, []),
                }
            )
            continue

        sensitive = is_sensitive_var(key, raw_val)
        entries.append(
            {
                "key": key,
                "scope": scope,
                "value": "***REDACTED***" if sensitive else raw_val,
                "redacted": sensitive,
                "status": "ok",
                "overrides": overrides,
                "description": desc or ("项目自定义变量" if scope == "project" else "全局默认变量"),
                "used_by_flows": var_flows.get(key, []),
                "used_by_steps": var_steps.get(key, []),
            }
        )

    # Also surface capability-required env vars as redacted `env` entries
    for cap in capabilities or []:
        cap_flows = list(cap.get("used_by_flows") or [])
        cap_id = str(cap.get("id") or "")
        for env_item in cap.get("env_checks") or []:
            ename = str(env_item.get("name") or "").strip()
            if not ename or ename in seen_env_names:
                continue
            seen_env_names.add(ename)
            present = bool(env_item.get("present"))
            entries.append(
                {
                    "key": f"${ename}",
                    "scope": "env",
                    "value": "SET (已脱敏)" if present else "MISSING",
                    "redacted": True,
                    "status": "ok" if present else "missing",
                    "overrides": [],
                    "description": f"能力 `{cap_id}` 依赖的本机环境变量（绝不读取明文）",
                    "used_by_flows": cap_flows,
                    "used_by_steps": [],
                }
            )

    return entries


def load_registry(registry_path: Path | None = None) -> list[dict[str, Any]]:
    path = registry_path or resolve_registry_path()
    if not path.exists():
        return []
    try:
        data = load_toml_file(path)
    except Exception:
        return []
    raw_projects = data.get("projects")
    if not isinstance(raw_projects, list):
        return []
    result: list[dict[str, Any]] = []
    seen_roots: set[str] = set()
    for item in raw_projects:
        if not isinstance(item, dict):
            continue
        flow_root_str = str(item.get("flow_root") or "").strip()
        if not flow_root_str:
            continue
        norm_root = str(Path(flow_root_str).expanduser().resolve())
        if norm_root in seen_roots:
            continue
        seen_roots.add(norm_root)
        langs = item.get("languages")
        result.append(
            {
                "name": str(item.get("name") or Path(norm_root).parent.name),
                "flow_root": norm_root,
                "repo_dir": str(item.get("repo_dir") or Path(norm_root).parent),
                "stack": str(item.get("stack") or "backend"),
                "mode": str(item.get("mode") or "enterprise"),
                "provider": str(item.get("provider") or "github"),
                "languages": [str(x) for x in langs] if isinstance(langs, list) else ["python"],
                "last_seen": str(item.get("last_seen") or ""),
            }
        )
    return result


def _toml_str(val: str) -> str:
    return json.dumps(str(val), ensure_ascii=False)


def _toml_str_list(items: list[str]) -> str:
    return "[" + ", ".join(_toml_str(x) for x in items) + "]"


def save_registry(projects: list[dict[str, Any]], registry_path: Path | None = None) -> Path:
    path = registry_path or resolve_registry_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = [
        "# okf-flow Global Cross-Tool Project Registry",
        "# Automatically maintained by okf_flow.py across Codex / Antigravity / ZCode / Claude Code / dsh.",
        "version = 1",
        f"updated_at = {_toml_str(now_iso())}",
        "",
    ]
    ordered = sorted(projects, key=lambda p: (str(p.get("name", "")).lower(), str(p.get("flow_root", ""))))
    for proj in ordered:
        langs = [str(x) for x in (proj.get("languages") or ["python"])]
        lines.extend(
            [
                "[[projects]]",
                f"name = {_toml_str(str(proj.get('name') or 'project'))}",
                f"flow_root = {_toml_str(str(proj.get('flow_root') or ''))}",
                f"repo_dir = {_toml_str(str(proj.get('repo_dir') or ''))}",
                f"stack = {_toml_str(str(proj.get('stack') or 'backend'))}",
                f"mode = {_toml_str(str(proj.get('mode') or 'enterprise'))}",
                f"provider = {_toml_str(str(proj.get('provider') or 'github'))}",
                f"languages = {_toml_str_list(langs)}",
                f"last_seen = {_toml_str(str(proj.get('last_seen') or now_iso()))}",
                "",
            ]
        )
    path.write_text("\n".join(lines), encoding="utf-8")
    return path


def register_project(
    flow_root: Path,
    repo_dir: Path | None = None,
    profile: dict[str, Any] | None = None,
    registry_path: Path | None = None,
) -> dict[str, Any] | None:
    if os.environ.get("OKF_FLOW_NO_REGISTRY") == "1":
        return None
    try:
        resolved_root = flow_root.expanduser().resolve()
        prof = profile if profile is not None else load_profile(resolved_root)
        proj = prof.get("project", {})
        wf = prof.get("_workflow", {})
        rel = prof.get("release", {})
        inferred_repo = repo_dir.expanduser().resolve() if repo_dir else resolved_root.parent
        entry = {
            "name": str(proj.get("name") or inferred_repo.name),
            "flow_root": str(resolved_root),
            "repo_dir": str(inferred_repo),
            "stack": str(proj.get("stack") or "backend"),
            "mode": str(wf.get("mode") or "enterprise"),
            "provider": str(rel.get("provider") or "github"),
            "languages": [str(x) for x in (proj.get("languages") or ["python"])],
            "last_seen": now_iso(),
        }
        reg_path = registry_path or resolve_registry_path()
        entries = load_registry(reg_path)
        updated = False
        for idx, existing in enumerate(entries):
            if existing["flow_root"] == entry["flow_root"]:
                entries[idx] = entry
                updated = True
                break
        if not updated:
            entries.append(entry)
        save_registry(entries, reg_path)
        return entry
    except OSError:
        return None


def _parse_run_timestamp(meta: dict[str, Any], run_dir: Path | None = None) -> dt.datetime:
    iso_val = str(meta.get("updated_at_iso") or "").strip()
    if iso_val:
        try:
            parsed = dt.datetime.fromisoformat(iso_val.replace("Z", "+00:00"))
            return parsed.astimezone(UTC_TZ) if parsed.tzinfo else parsed.replace(tzinfo=UTC_TZ)
        except ValueError:
            pass
    date_val = str(meta.get("updated_at") or meta.get("created_at") or "").strip()
    if date_val and date_val != today_str():
        try:
            return dt.datetime.strptime(date_val, "%Y-%m-%d").replace(tzinfo=UTC_TZ)
        except ValueError:
            pass
    if run_dir is not None:
        run_md = run_dir / "run.md"
        if run_md.exists():
            return dt.datetime.fromtimestamp(run_md.stat().st_mtime, tz=UTC_TZ)
    if date_val:
        try:
            return dt.datetime.strptime(date_val, "%Y-%m-%d").replace(tzinfo=UTC_TZ)
        except ValueError:
            pass
    return now_utc()


def _format_age(seconds: float) -> str:
    sec = max(0, int(seconds))
    if sec < 60:
        return "<1m"
    if sec < 3600:
        return f"{sec // 60}m"
    if sec < 86400:
        hours = sec // 3600
        mins = (sec % 3600) // 60
        return f"{hours}h{mins:02d}m"
    return f"{sec // 86400}d"


def _classify_staleness(age_hours: float, stale_hours: float) -> str:
    if age_hours < stale_hours:
        return "fresh"
    if age_hours < max(stale_hours * 3.0, 72.0):
        return "warning"
    return "critical"


# ---------------------------------------------------------------------------
# Gate Verification Engine
# ---------------------------------------------------------------------------


def evaluate_stage_gate(
    run_dir: Path,
    run_meta: dict[str, Any],
    stage: str,
    profile: dict[str, Any],
    run_cmd: bool = False,
    flow_def: dict[str, Any] | None = None,
) -> dict[str, Any]:
    spec = resolve_step_spec(stage, run_meta, profile, flow_def=flow_def)
    if spec is None:
        return {"ok": False, "stage": stage, "errors": [f"Unknown stage: {stage}"], "warnings": []}

    gate_type = str(spec.get("gate") or "auto")
    when_expr = str(spec.get("when") or "always")
    worktree = Path(run_meta.get("worktree") or Path.cwd())
    base_branch = str(run_meta.get("base_branch") or profile.get("project", {}).get("base_branch") or "main")
    when_active, when_reason = evaluate_when_condition(when_expr, worktree, base_branch)

    flow_strict = bool(run_meta.get("flow_strict")) or bool(spec.get("is_custom"))
    if flow_strict and gate_type == "on_demand" and not when_active:
        return {
            "ok": True,
            "stage": stage,
            "optional": True,
            "gate": gate_type,
            "gate_label": GATE_LABELS[gate_type],
            "when": when_expr,
            "triggered": False,
            "when_reason": when_reason,
            "artifact": spec["artifact"],
            "errors": [],
            "warnings": [],
            "ac_traceability": None,
            "commands": [],
        }

    errors: list[str] = []
    warnings: list[str] = []
    cmd_results: list[dict[str, Any]] = []
    skipped = set(run_meta.get("skipped_stages") or [])

    # 1. Check prior required artifacts exist (ignore artifacts belonging to explicitly skipped optional stages)
    artifact_to_stage = {m["artifact"]: st for st, m in STAGE_META.items()}
    if flow_def:
        for fst in flow_def.get("steps", []):
            artifact_to_stage[fst["artifact"]] = fst["id"]
    for need in spec["needs"]:
        owner_stage = artifact_to_stage.get(need, "")
        owner_optional = (
            owner_stage in (flow_def.get("optional_stages") or [])
            if (flow_def and bool(run_meta.get("flow_strict")))
            else is_stage_optional(owner_stage, profile)
        )
        if owner_stage in skipped and owner_optional:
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
        "optional": bool(spec.get("optional", is_stage_optional(stage, profile))),
        "gate": gate_type,
        "gate_label": GATE_LABELS[gate_type],
        "when": when_expr,
        "triggered": when_active,
        "when_reason": when_reason,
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
    register_project(flow_root, repo_dir=repo_dir)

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
    try:
        routing = select_flow_for_risk(
            flow_root,
            profile,
            explicit_flow=getattr(args, "flow", None),
            risk_level=getattr(args, "risk", None),
            track=args.track,
            worktree=worktree,
        )
    except (LookupError, ValueError) as exc:
        return emit({"ok": False, "error": str(exc)}, args.json, code=2)

    flow_def = routing["flow"]
    flow_id = str(routing["flow_id"])
    flow_kind = str(flow_def["kind"]) if flow_def else args.track
    track = flow_kind if flow_kind in ("dev", "debug", "sop") else args.track
    if flow_def and flow_def.get("steps"):
        first_step = flow_def["steps"][0]
        first_stage = str(first_step["id"])
    else:
        first_stage = "G1" if track == "dev" else "O1"
        first_step = None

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
        "flow": flow_id,
        "flow_kind": flow_kind,
        "flow_strict": bool(routing["flow_strict"]),
        "risk_level": str(routing["risk_level"]),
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
        "updated_at_iso": now_iso(),
        "tags": ["okf-flow", track, mode, flow_id],
    }

    step_spec = resolve_step_spec(first_stage, meta, profile, flow_def=flow_def)
    art_path = scaffold_stage_artifact(rdir, meta, first_stage, step_spec=step_spec)
    risk_suffix = f" | **Risk**: `{meta['risk_level']}`" if meta["risk_level"] else ""
    body = (
        f"# Run Ledger: {title}\n\n"
        f"- **Flow / Track / Mode**: `{flow_id}` ({flow_kind}) / `{track}` / `{mode}`{risk_suffix}\n"
        f"- **Provider / Stack**: `{provider}` / `{meta['stack']}` | **Languages**: `{', '.join(meta['languages'])}`\n"
        f"- **Branch**: `{meta['branch']}` -> `{base_branch}`\n"
        f"- **Current Artifact**: [[runs/{run_id}/{art_path.stem}|{art_path.name}]]\n\n"
        f"## Stage Transition Log\n\n"
        f"- `{now_iso()}` Started `{flow_id}` (`{track}`/{mode}) run at stage `{first_stage}` ({routing['reason']}).\n"
    )
    (rdir / "run.md").write_text(dump_frontmatter(meta, body), encoding="utf-8")
    update_root_index(flow_root)
    register_project(flow_root, repo_dir=worktree, profile=profile)

    return emit(
        {
            "ok": True,
            "run_id": run_id,
            "flow": flow_id,
            "flow_kind": flow_kind,
            "risk_level": meta["risk_level"],
            "routing_reason": routing["reason"],
            "escalated": routing["escalated"],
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
                "flow": r.get("flow", ""),
                "risk_level": r.get("risk_level", ""),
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
            "flow": meta.get("flow", ""),
            "risk_level": meta.get("risk_level", ""),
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

    flow_def = resolve_run_flow(flow_root, meta)
    spec = resolve_step_spec(stage, meta, profile, flow_def=flow_def)
    if spec is None:
        return emit({"ok": False, "error": f"Unknown stage: {stage}"}, args.json, code=2)

    playbook_path = STAGES_DIR / f"{stage}.md"
    playbook_text = playbook_path.read_text(encoding="utf-8") if playbook_path.exists() else ""
    gate = evaluate_stage_gate(run_dir, meta, stage, profile, run_cmd=False, flow_def=flow_def)
    optional_now = bool(spec.get("optional", is_stage_optional(stage, profile)))
    req_approval = step_requires_approval(stage, spec, meta, profile)

    lang_brief: dict[str, Any] = {}
    for lang, preset in profile.get("_resolved_languages", {}).items():
        if stage in ("G3", "G4"):
            lang_brief[lang] = {"commands": preset.get("commands", {})}
        elif stage == "P5":
            lang_brief[lang] = {"review_checklist": preset.get("review", {}).get("checklist", [])}

    next_req = (
        spec["next_default"]
        if bool(meta.get("flow_strict")) or spec.get("is_custom")
        else next_non_skipped_stage(stage, profile, auto_skip_optional=True)
    )
    payload = {
        "ok": True,
        "run_id": meta.get("run_id"),
        "flow": meta.get("flow") or "",
        "risk_level": meta.get("risk_level") or "",
        "mode": profile["_workflow"]["mode"],
        "provider": profile["release"]["provider"],
        "stage": stage,
        "stage_name": spec["name"],
        "stage_policy": "optional" if optional_now else "required",
        "gate": spec.get("gate", "auto"),
        "gate_label": spec.get("gate_label", ""),
        "when": spec.get("when", "always"),
        "triggered": gate.get("triggered", True),
        "track": meta.get("track"),
        "artifact_path": str(run_dir / spec["artifact"]),
        "needs": spec["needs"],
        "next_default": spec["next_default"],
        "next_required": next_req,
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

    flow_tag = f" | Flow: {payload['flow']}" if payload["flow"] else ""
    risk_tag = f" ({payload['risk_level']})" if payload["risk_level"] else ""
    print(
        f"=== okf-flow | Run: {meta.get('run_id')}{flow_tag}{risk_tag} | Mode: {payload['mode']} ({payload['provider']}) | "
        f"Stage: {stage} ({spec['name']}, {payload['gate_label']}/{payload['stage_policy'].upper()}) ==="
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
    flow_def = resolve_run_flow(flow_root, meta)
    result = evaluate_stage_gate(run_dir, meta, stage, profile, run_cmd=args.run_cmd, flow_def=flow_def)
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

    flow_def = resolve_run_flow(flow_root, meta)
    spec = resolve_step_spec(current, meta, profile, flow_def=flow_def)
    if spec is None:
        return emit({"ok": False, "error": f"Unknown stage: {current}"}, args.json, code=2)

    flow_strict = bool(meta.get("flow_strict")) or bool(spec.get("is_custom"))
    skipped_now: list[str] = []
    worktree = Path(meta.get("worktree") or Path.cwd())
    base_branch = str(meta.get("base_branch") or profile.get("project", {}).get("base_branch") or "main")

    def _is_step_optional(st_id: str) -> bool:
        if flow_strict and flow_def:
            st_cfg = flow_def.get("step_map", {}).get(st_id)
            return bool(st_cfg and st_cfg.get("optional"))
        return is_stage_optional(st_id, profile)

    def _next_in_sequence(st_id: str) -> str:
        st_spec = resolve_step_spec(st_id, meta, profile, flow_def=flow_def)
        return str(st_spec["next_default"]).upper() if st_spec else "DONE"

    # Case A: explicitly skipping the CURRENT stage (allowed ONLY if optional!)
    if args.skip:
        if not _is_step_optional(current):
            return emit(
                {
                    "ok": False,
                    "blocked_at": current,
                    "error": f"Stage `{current}` is REQUIRED in mode `{profile['_workflow']['mode']}` and cannot be skipped.",
                },
                args.json,
                code=1,
            )
        if args.to:
            target = args.to.upper()
        elif flow_strict:
            target = _next_in_sequence(current)
        else:
            target = next_non_skipped_stage(
                current, profile, auto_skip_optional=args.auto_skip_optional
            ).upper()
        skipped_now.append(current)
    else:
        if args.to:
            target = args.to.upper()
        elif args.auto_skip_optional and not flow_strict:
            target = next_non_skipped_stage(current, profile, auto_skip_optional=True)
            cursor = str(spec["next_default"])
            while cursor != target and cursor != "DONE":
                if is_stage_optional(cursor, profile):
                    skipped_now.append(cursor)
                cursor = str(STAGE_META[cursor]["next_default"])
        else:
            target = str(spec["next_default"]).upper()

    # In strict flow mode, automatically hop over subsequent `on_demand` steps whose `when` condition is inactive
    if flow_strict and not args.to and target != "DONE":
        while target != "DONE":
            t_spec = resolve_step_spec(target, meta, profile, flow_def=flow_def)
            if not t_spec or t_spec.get("gate") != "on_demand":
                break
            when_active, _ = evaluate_when_condition(
                str(t_spec.get("when") or "always"), worktree, base_branch
            )
            if when_active:
                break
            if target not in skipped_now:
                skipped_now.append(target)
            target = str(t_spec["next_default"]).upper()

    # Validate target stage
    valid_targets = set(spec["allowed_next"])
    if skipped_now and target != "DONE":
        valid_targets.add(target)
    if skipped_now and target == "DONE":
        valid_targets.add("DONE")
    # Allow jumping over contiguous optional stages in dev track
    if (
        target != "DONE"
        and target not in valid_targets
        and spec["track"] == "dev"
        and target in DEV_STAGES
        and current in DEV_STAGES
        and DEV_STAGES.index(target) > DEV_STAGES.index(current)
    ):
        inter = DEV_STAGES[DEV_STAGES.index(current) + 1 : DEV_STAGES.index(target)]
        if all(_is_step_optional(s) for s in inter):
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

    is_rework = (target in ("G1", "G2", "G3") and current in ("G2", "G3", "G4", "P5", "P6", "P7")) or (
        bool(spec.get("is_custom"))
        and flow_def is not None
        and target in flow_def.get("step_ids", [])
        and flow_def["step_ids"].index(target) < flow_def["step_ids"].index(current)
    )
    gate_result: dict[str, Any] | None = None
    if not is_rework and not args.skip:
        gate_result = evaluate_stage_gate(
            run_dir, meta, current, profile, run_cmd=args.run_cmd, flow_def=flow_def
        )
        if not gate_result["ok"]:
            return emit(
                {"ok": False, "blocked_at": current, "errors": gate_result["errors"]}, args.json, code=1
            )

    req_approval = step_requires_approval(current, spec, meta, profile)
    if (
        gate_result is not None
        and gate_result.get("gate") == "on_demand"
        and not gate_result.get("triggered", True)
    ):
        req_approval = False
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
        next_spec = resolve_step_spec(target, meta, profile, flow_def=flow_def)
        art = scaffold_stage_artifact(run_dir, meta, target, step_spec=next_spec)
        next_artifact = str(art)

    tag_str = " (rework)" if is_rework else (f" (skipped: {', '.join(skipped_now)})" if skipped_now else "")
    note = f"Advanced `{current}` -> `{target}`{tag_str}"
    if args.note:
        note += f": {args.note}"
    append_run_log(run_dir, meta, body, note)
    update_root_index(flow_root)
    register_project(flow_root, profile=profile)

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
    profile = load_profile(flow_root)
    dev_routing = select_flow_for_risk(flow_root, profile, track="dev")
    meta["track"] = "dev"
    meta["flow"] = dev_routing["flow_id"]
    meta["flow_kind"] = "dev"
    meta["flow_strict"] = False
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
    register_project(flow_root)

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
            profile = load_profile(flow_root)
            flow_def = resolve_run_flow(flow_root, meta)
            spec = resolve_step_spec(stage, meta, profile, flow_def=flow_def)
            if spec is not None and not spec["allow_db_readonly"]:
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
    profile = load_profile(flow_root)
    flow_def = resolve_run_flow(flow_root, meta)
    spec = resolve_step_spec(stage, meta, profile, flow_def=flow_def)
    if spec is None:
        return emit(
            {"ok": False, "allowed": False, "stage": stage, "reason": "Run is not in an active stage."},
            args.json,
            code=1,
        )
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

    profile = load_profile(flow_root)
    flow_def = resolve_run_flow(flow_root, meta)
    step_spec = resolve_step_spec(stage, meta, profile, flow_def=flow_def)

    if event == "PreToolUse":
        tool_name = str(payload.get("tool_name") or "")
        tool_input = payload.get("tool_input") or {}
        if tool_name in ("Edit", "Write", "MultiEdit", "NotebookEdit"):
            target_path = str(tool_input.get("file_path") or tool_input.get("path") or "")
            # Always allow editing okf-flow ledger artifacts themselves
            if ".okf-flow" in target_path or str(run_dir) in target_path:
                return 0
            if step_spec is not None and not step_spec["allow_edit_code"]:
                print(
                    f"[okf-flow hook] Blocked `{tool_name}` on `{target_path}`: code edits are forbidden in stage {stage} ({step_spec['name']}).",
                    file=sys.stderr,
                )
                return 2
        if tool_name == "Bash":
            command = str(tool_input.get("command") or "")
            git_cfg = profile.get("git", {})
            ok, _, reason = validate_bash_command(command, stage=stage, git_cfg=git_cfg)
            if not ok:
                print(f"[okf-flow hook] {reason}", file=sys.stderr)
                return 2
        return 0

    if event == "Stop":
        # Only block on Stop during verification/review/release stages if gate fails
        if stage in ("G4", "P5", "P7", "P8") or (step_spec is not None and step_spec.get("is_custom")):
            gate = evaluate_stage_gate(run_dir, meta, stage, profile, run_cmd=False, flow_def=flow_def)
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


def cmd_finish(args: argparse.Namespace) -> int:
    flow_root = resolve_flow_root(args.root)
    try:
        run_dir, meta, body = resolve_run(flow_root, args.run)
    except LookupError as exc:
        return emit({"ok": False, "error": str(exc)}, args.json, code=2)

    target_status = args.status
    prev_status = str(meta.get("run_status") or meta.get("status") or "active")
    meta["run_status"] = target_status
    meta["status"] = "stable" if target_status == "completed" else "deprecated"
    if target_status == "completed" and meta.get("track") == "debug":
        meta["stage"] = "DONE"
    reason = f": {args.reason}" if args.reason else ""
    append_run_log(run_dir, meta, body, f"Closed run (`{prev_status}` -> `{target_status}`){reason}.")
    update_root_index(flow_root)
    register_project(flow_root)

    return emit(
        {
            "ok": True,
            "run_id": meta.get("run_id", run_dir.name),
            "previous_status": prev_status,
            "status": target_status,
            "stage": meta.get("stage"),
            "run_dir": str(run_dir),
        },
        args.json,
        code=0,
    )


def cmd_clean(args: argparse.Namespace) -> int:
    flow_root = resolve_flow_root(args.root)
    now = now_utc()
    candidates: list[dict[str, Any]] = []

    if args.run:
        try:
            run_dir, meta, _ = resolve_run(flow_root, args.run)
        except LookupError as exc:
            return emit({"ok": False, "error": str(exc)}, args.json, code=2)
        candidates.append(
            {
                "run_id": str(meta.get("run_id") or run_dir.name),
                "title": str(meta.get("title") or ""),
                "stage": str(meta.get("stage") or ""),
                "status": str(meta.get("run_status") or meta.get("status") or "active"),
                "dir": str(run_dir),
            }
        )
    else:
        for meta in list_runs(flow_root):
            rdir = Path(meta["_dir"])
            rstatus = str(meta.get("run_status") or meta.get("status") or "active")
            ts = _parse_run_timestamp(meta, rdir)
            age_days = max(0.0, (now - ts).total_seconds() / 86400.0)
            matched = False
            if args.older_than_days is not None:
                if age_days >= float(args.older_than_days) and (args.include_active or rstatus != "active"):
                    matched = True
            elif rstatus != "active":
                matched = True
            if matched:
                candidates.append(
                    {
                        "run_id": str(meta.get("run_id") or rdir.name),
                        "title": str(meta.get("title") or ""),
                        "stage": str(meta.get("stage") or ""),
                        "status": rstatus,
                        "age_days": round(age_days, 2),
                        "dir": str(rdir),
                    }
                )

    action = "purge" if args.purge else "archive"
    if not args.execute:
        return emit(
            {
                "ok": True,
                "dry_run": True,
                "action": action,
                "count": len(candidates),
                "candidates": candidates,
                "hint": "Re-run with --execute to archive (or --execute --purge to permanently delete).",
            },
            args.json,
            code=0,
        )

    archive_root = flow_root / "archive"
    processed: list[dict[str, Any]] = []
    for item in candidates:
        src = Path(item["dir"])
        if not src.exists():
            continue
        if args.purge:
            shutil.rmtree(src)
            processed.append({**item, "result": "purged"})
        else:
            archive_root.mkdir(parents=True, exist_ok=True)
            dest = archive_root / src.name
            if dest.exists():
                suffix = dt.datetime.now().strftime("%H%M%S")
                dest = archive_root / f"{src.name}-{suffix}"
            shutil.move(str(src), str(dest))
            processed.append({**item, "result": "archived", "archive_dir": str(dest)})

    update_root_index(flow_root)
    register_project(flow_root)
    return emit(
        {
            "ok": True,
            "dry_run": False,
            "action": action,
            "count": len(processed),
            "processed": processed,
        },
        args.json,
        code=0,
    )


def _summarize_root_counts(flow_root: Path, stale_hours: float, now: dt.datetime) -> dict[str, int]:
    counts = {"active": 0, "stuck": 0, "readonly": 0, "closed": 0, "total": 0}
    if not flow_root.exists():
        return counts
    for meta in list_runs(flow_root):
        counts["total"] += 1
        rstatus = str(meta.get("run_status") or meta.get("status") or "active")
        if rstatus != "active":
            counts["closed"] += 1
            continue
        counts["active"] += 1
        if str(meta.get("track") or "dev") == "debug":
            counts["readonly"] += 1
        ts = _parse_run_timestamp(meta, Path(meta["_dir"]))
        age_hours = max(0.0, (now - ts).total_seconds() / 3600.0)
        if age_hours >= stale_hours:
            counts["stuck"] += 1
    return counts


def cmd_projects(args: argparse.Namespace) -> int:
    reg_path = resolve_registry_path(args.registry)

    if args.register:
        flow_root = resolve_flow_root(args.root)
        repo_dir = Path(args.repo_dir).resolve() if args.repo_dir else flow_root.parent
        entry = register_project(flow_root, repo_dir=repo_dir, registry_path=reg_path)
        return emit(
            {"ok": entry is not None, "registry_path": str(reg_path), "project": entry},
            args.json,
            code=0 if entry is not None else 1,
        )

    entries = load_registry(reg_path)

    if args.unregister:
        target = args.unregister.strip()
        target_path = str(Path(target).expanduser().resolve()) if "/" in target or "\\" in target else ""
        kept = [
            p
            for p in entries
            if p["name"] != target and p["flow_root"] != target_path and p["repo_dir"] != target_path
        ]
        removed = len(entries) - len(kept)
        save_registry(kept, reg_path)
        return emit(
            {"ok": True, "registry_path": str(reg_path), "removed": removed, "remaining": len(kept)},
            args.json,
            code=0,
        )

    if args.prune:
        kept = [p for p in entries if Path(p["flow_root"]).exists()]
        removed = len(entries) - len(kept)
        save_registry(kept, reg_path)
        return emit(
            {"ok": True, "registry_path": str(reg_path), "pruned": removed, "remaining": len(kept)},
            args.json,
            code=0,
        )

    now = now_utc()
    enriched: list[dict[str, Any]] = []
    for p in entries:
        froot = Path(p["flow_root"])
        exists = froot.exists()
        counts = _summarize_root_counts(froot, stale_hours=float(args.stale_hours), now=now)
        enriched.append({**p, "exists": exists, **counts})

    if args.json:
        return emit(
            {"ok": True, "registry_path": str(reg_path), "count": len(enriched), "projects": enriched},
            True,
            code=0,
        )

    print(f"okf-flow 全局项目注册表 ({reg_path}) · 共 {len(enriched)} 个项目")
    if not enriched:
        print("  （暂无已登记项目；运行 init-profile / start 或 projects --register 自动登记）")
        return 0
    for item in enriched:
        mark = "OK" if item["exists"] else "MISSING"
        langs = ",".join(item.get("languages") or [])
        print(
            f"  - [{mark}] {item['name']} ({item['mode']}/{item['stack']} · {langs}) "
            f"| 在办:{item['active']} 卡住:{item['stuck']} 只读:{item['readonly']} 已归档:{item['closed']}"
        )
        print(f"      root: {item['flow_root']}")
    return 0


# ---------------------------------------------------------------------------
# Cross-Project Kanban Board (Terminal + Self-Contained Single-File HTML)
# ---------------------------------------------------------------------------


def collect_board_data(
    flow_roots: list[tuple[Path, dict[str, Any] | None]],
    *,
    project_filter: str | None = None,
    stage_filter: str | None = None,
    include_closed: bool = False,
    stale_hours: float = 24.0,
    now: dt.datetime | None = None,
) -> dict[str, Any]:
    ref_now = (now.astimezone(UTC_TZ) if now.tzinfo else now.replace(tzinfo=UTC_TZ)) if now else now_utc()
    local_now = ref_now.astimezone()
    today = local_now.strftime("%Y-%m-%d")
    stage_order = list(DEV_STAGES) + list(DEBUG_STAGES)
    stage_counts: dict[str, int] = dict.fromkeys(stage_order, 0)

    seen_roots: set[str] = set()
    projects: list[dict[str, Any]] = []
    cards: list[dict[str, Any]] = []
    summary = {
        "projects": 0,
        "active": 0,
        "stuck": 0,
        "readonly": 0,
        "updated_today": 0,
        "closed": 0,
        "total": 0,
    }

    for froot, reg_entry in flow_roots:
        resolved = froot.expanduser().resolve()
        key = str(resolved)
        if key in seen_roots or not resolved.exists():
            continue
        seen_roots.add(key)

        profile = load_profile(resolved)
        proj_cfg = profile.get("project", {})
        wf_cfg = profile.get("_workflow", {})
        rel_cfg = profile.get("release", {})
        proj_name = str(
            (reg_entry.get("name") if reg_entry else "") or proj_cfg.get("name") or resolved.parent.name
        )
        repo_dir = str((reg_entry.get("repo_dir") if reg_entry else "") or resolved.parent)

        if project_filter and project_filter.lower() not in proj_name.lower():
            continue

        proj_active = 0
        proj_stuck = 0
        proj_closed = 0

        for meta in list_runs(resolved):
            rdir = Path(meta["_dir"])
            run_id = str(meta.get("run_id") or rdir.name)
            stage = str(meta.get("stage") or "G1").upper()
            rstatus = str(meta.get("run_status") or meta.get("status") or "active")
            is_active = rstatus == "active"

            if not is_active:
                proj_closed += 1
                summary["closed"] += 1
                if not include_closed:
                    continue

            if stage_filter and stage != stage_filter.upper():
                continue

            ts = _parse_run_timestamp(meta, rdir)
            age_seconds = max(0.0, (ref_now - ts).total_seconds())
            age_hours = age_seconds / 3600.0
            staleness = _classify_staleness(age_hours, stale_hours) if is_active else "closed"
            is_stuck = is_active and age_hours >= stale_hours
            track = str(meta.get("track") or ("debug" if stage in DEBUG_STAGES else "dev"))
            is_readonly = is_active and track == "debug"
            updated_date = str(meta.get("updated_at") or ts.strftime("%Y-%m-%d"))
            is_updated_today = is_active and (updated_date == today or ts.strftime("%Y-%m-%d") == today)

            if is_active:
                proj_active += 1
                summary["active"] += 1
                if is_stuck:
                    proj_stuck += 1
                    summary["stuck"] += 1
                if is_readonly:
                    summary["readonly"] += 1
                if is_updated_today:
                    summary["updated_today"] += 1
                stage_counts[stage] = stage_counts.get(stage, 0) + 1
            summary["total"] += 1

            tag_val = str(meta.get("tag") or "")
            pr_url = str(meta.get("pr_url") or "")
            ci_status = str(meta.get("ci_status") or "")
            release_badge = ""
            if pr_url:
                release_badge = "PR 已提"
            elif tag_val:
                release_badge = "仅测试已发布"

            flow_def = resolve_run_flow(resolved, meta)
            step_spec = resolve_step_spec(stage, meta, profile, flow_def=flow_def)
            stage_name = (
                str(step_spec["name"]) if step_spec else str(STAGE_META.get(stage, {}).get("name", stage))
            )
            gate_type = (
                str(step_spec.get("gate") or DEFAULT_STAGE_GATES.get(stage, "auto")) if step_spec else "auto"
            )
            gate_label = GATE_LABELS.get(gate_type, gate_type)
            flow_id = str(meta.get("flow") or ("debug" if track == "debug" else "development"))
            flow_kind = str(meta.get("flow_kind") or (flow_def["kind"] if flow_def else track))
            risk_level = str(meta.get("risk_level") or "")

            artifacts = sorted(p.name for p in rdir.glob("*.md") if p.name != "run.md")
            cards.append(
                {
                    "run_id": run_id,
                    "title": str(meta.get("title") or run_id),
                    "project": proj_name,
                    "flow_root": key,
                    "repo_dir": repo_dir,
                    "track": track,
                    "flow": flow_id,
                    "flow_kind": flow_kind,
                    "risk_level": risk_level,
                    "mode": str(meta.get("mode") or wf_cfg.get("mode") or "enterprise"),
                    "provider": str(meta.get("provider") or rel_cfg.get("provider") or "github"),
                    "stage": stage,
                    "stage_name": stage_name,
                    "gate_type": gate_type,
                    "gate_label": gate_label,
                    "run_status": rstatus,
                    "branch": str(meta.get("branch") or "HEAD"),
                    "base_branch": str(meta.get("base_branch") or proj_cfg.get("base_branch") or "main"),
                    "worktree": str(meta.get("worktree") or repo_dir),
                    "stack": str(meta.get("stack") or proj_cfg.get("stack") or "backend"),
                    "languages": [str(x) for x in (meta.get("languages") or proj_cfg.get("languages") or [])],
                    "tag": tag_val,
                    "ci_status": ci_status,
                    "pr_url": pr_url,
                    "release_badge": release_badge,
                    "created_at": str(meta.get("created_at") or ""),
                    "updated_at": updated_date,
                    "updated_at_iso": ts.isoformat(timespec="seconds"),
                    "age_seconds": int(age_seconds),
                    "age_hours": round(age_hours, 2),
                    "age_label": _format_age(age_seconds),
                    "staleness": staleness,
                    "is_stuck": is_stuck,
                    "is_readonly": is_readonly,
                    "is_updated_today": is_updated_today,
                    "artifacts": artifacts,
                    "swarm": summarize_run_swarm(rdir),
                    "run_md": str(rdir / "run.md"),
                }
            )

        projects.append(
            {
                "name": proj_name,
                "flow_root": key,
                "repo_dir": repo_dir,
                "stack": str(proj_cfg.get("stack") or "backend"),
                "mode": str(wf_cfg.get("mode") or "enterprise"),
                "provider": str(rel_cfg.get("provider") or "github"),
                "languages": [str(x) for x in (proj_cfg.get("languages") or ["python"])],
                "active": proj_active,
                "stuck": proj_stuck,
                "closed": proj_closed,
            }
        )

    summary["projects"] = len(projects)
    cards.sort(key=lambda c: (0 if c["run_status"] == "active" else 1, -c["age_seconds"], c["run_id"]))
    return {
        "ok": True,
        "version": VERSION,
        "generated_at": local_now.strftime("%Y-%m-%d %H:%M"),
        "stale_hours": stale_hours,
        "summary": summary,
        "stage_counts": stage_counts,
        "projects": projects,
        "cards": cards,
    }


def render_board_terminal(board: dict[str, Any]) -> str:
    s = board["summary"]
    sc = board["stage_counts"]
    lines = [
        f"okf-flow 开发流程看板  (生成于 {board['generated_at']} · {s['projects']} 个项目)",
        f"在办: {s['active']}  |  卡住(>={int(board['stale_hours'])}h): {s['stuck']}  |  "
        f"只读(O1-O2): {s['readonly']}  |  今日更新: {s['updated_today']}  |  已归档: {s['closed']}",
        "",
        "门禁: "
        + "  ".join(f"{st}({sc.get(st, 0)})" for st in ("G1", "G2", "G3", "G4"))
        + "  >  交付: "
        + "  ".join(f"{st}({sc.get(st, 0)})" for st in ("P5", "P6", "P7", "P8", "P11"))
        + "  >  排查: "
        + "  ".join(f"{st}({sc.get(st, 0)})" for st in ("O1", "O2")),
        "-" * 96,
    ]
    cards = board["cards"]
    if not cards:
        lines.append("（当前无匹配任务；运行 `okf_flow.py start <slug>` 开始一个新任务）")
        return "\n".join(lines)

    order = [*list(DEV_STAGES), *list(DEBUG_STAGES), "DONE"]
    by_stage: dict[str, list[dict[str, Any]]] = {}
    for card in cards:
        by_stage.setdefault(card["stage"], []).append(card)
        if card["stage"] not in order:
            order.append(card["stage"])

    for st in order:
        group = by_stage.get(st)
        if not group:
            continue
        st_name = group[0].get("stage_name") or STAGE_META.get(st, {}).get("name", st)
        lines.append(f"[{st} {st_name}] ({len(group)})")
        for c in group:
            flags = []
            if c.get("risk_level"):
                flags.append(c["risk_level"])
            if c.get("flow") and c["flow"] not in ("development", "debug"):
                flags.append(c["flow"])
            if c.get("gate_label"):
                flags.append(c["gate_label"])
            if c["run_status"] != "active":
                flags.append(c["run_status"].upper())
            else:
                if c["is_stuck"]:
                    flags.append("STUCK")
                if c["is_readonly"]:
                    flags.append("READONLY")
                if c["release_badge"]:
                    flags.append(c["release_badge"])
            flag_str = f" [{' · '.join(flags)}]" if flags else ""
            lines.append(
                f"  - {c['project']} | {c['title']} ({c['age_label']}){flag_str}\n"
                f"      run: {c['run_id']}  branch: {c['branch']} -> {c['base_branch']}"
            )
    return "\n".join(lines)


def render_board_html(board: dict[str, Any]) -> str:
    safe_json = json.dumps(board, ensure_ascii=False).replace("</", "<\\/")
    generated_at = html.escape(str(board.get("generated_at", "")))
    cli_path_escaped = html.escape(str(Path(__file__).resolve()))
    groups = [
        {"id": "gate", "label": "门禁 G1–G4 (项目 .GATE)", "stages": ["G1", "G2", "G3", "G4"]},
        {"id": "delivery", "label": "交付 P5–P11", "stages": ["P5", "P6", "P7", "P8", "P11"]},
        {"id": "debug", "label": "只读排查 O1–O2", "stages": ["O1", "O2"]},
    ]
    names = {k: v["name"] for k, v in STAGE_META.items()}
    sop_stages: list[str] = []
    for card in board.get("cards", []):
        st = str(card.get("stage") or "")
        if st and st not in names and st != "DONE":
            names[st] = str(card.get("stage_name") or st)
            if st not in sop_stages:
                sop_stages.append(st)
    if sop_stages:
        groups.append({"id": "sop", "label": "专项 SOP", "stages": sop_stages})
    stage_meta_json = json.dumps(
        {
            "groups": groups,
            "names": names,
            "cli_path": str(Path(__file__).resolve()),
        },
        ensure_ascii=False,
    ).replace("</", "<\\/")

    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8" />
<meta name="viewport" content="width=device-width, initial-scale=1.0" />
<title>okf-flow 开发流程看板 · {generated_at}</title>
<style>
  :root {{
    --bg: #f6f7f9;
    --surface: #ffffff;
    --surface-muted: #f1f3f6;
    --border: #e5e7eb;
    --text: #111827;
    --text-muted: #6b7280;
    --text-subtle: #9ca3af;
    --accent: #2563eb;
    --accent-soft: #eff6ff;
    --fresh: #cbd5e1;
    --warning: #f59e0b;
    --critical: #dc2626;
    --readonly-bg: #eef2ff;
    --readonly-fg: #4338ca;
    --shadow: 0 1px 2px rgba(15, 23, 42, 0.05);
  }}
  [data-theme="dark"] {{
    --bg: #0f172a;
    --surface: #1e293b;
    --surface-muted: #162033;
    --border: #334155;
    --text: #f1f5f9;
    --text-muted: #94a3b8;
    --text-subtle: #64748b;
    --accent: #60a5fa;
    --accent-soft: rgba(59, 130, 246, 0.16);
    --fresh: #475569;
    --warning: #fbbf24;
    --critical: #f87171;
    --readonly-bg: rgba(99, 102, 241, 0.18);
    --readonly-fg: #a5b4fc;
    --shadow: 0 1px 3px rgba(0, 0, 0, 0.35);
  }}
  * {{ box-sizing: border-box; }}
  body {{
    margin: 0;
    background: var(--bg);
    color: var(--text);
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", "PingFang SC", "Hiragino Sans GB", sans-serif;
    font-size: 13px;
    line-height: 1.45;
  }}
  .topbar {{
    position: sticky;
    top: 0;
    z-index: 20;
    background: var(--surface);
    border-bottom: 1px solid var(--border);
    padding: 12px 20px 10px;
  }}
  .header-row {{
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    justify-content: space-between;
    gap: 12px;
  }}
  .title-block {{ display: flex; align-items: baseline; gap: 10px; }}
  .title-block h1 {{ margin: 0; font-size: 16px; font-weight: 700; letter-spacing: -0.01em; }}
  .gen-time {{ color: var(--text-muted); font-size: 12px; }}
  .kpi-row {{ display: flex; flex-wrap: wrap; align-items: center; gap: 8px; margin-top: 8px; }}
  .kpi-pill {{
    display: inline-flex;
    align-items: center;
    gap: 6px;
    padding: 4px 10px;
    border-radius: 999px;
    border: 1px solid var(--border);
    background: var(--surface-muted);
    color: var(--text);
    cursor: pointer;
    font-size: 12px;
    transition: all 0.15s ease;
  }}
  .kpi-pill strong {{ font-weight: 700; }}
  .kpi-pill.active {{ border-color: var(--accent); background: var(--accent-soft); color: var(--accent); }}
  .kpi-pill.warn strong {{ color: var(--critical); }}
  .controls {{ display: flex; flex-wrap: wrap; align-items: center; gap: 8px; }}
  .controls input, .controls select, .btn {{
    height: 30px;
    padding: 0 10px;
    border: 1px solid var(--border);
    border-radius: 6px;
    background: var(--surface);
    color: var(--text);
    font-size: 12px;
  }}
  .controls input {{ width: 190px; }}
  .btn {{ cursor: pointer; display: inline-flex; align-items: center; gap: 4px; }}
  .btn:hover {{ border-color: var(--accent); }}
  .stage-bar {{
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 6px;
    margin-top: 10px;
    padding-top: 8px;
    border-top: 1px dashed var(--border);
  }}
  .stage-pill {{
    display: inline-flex;
    align-items: center;
    gap: 5px;
    padding: 3px 9px;
    border-radius: 999px;
    border: 1px solid var(--border);
    background: var(--surface);
    color: var(--text);
    font-size: 12px;
    cursor: pointer;
  }}
  .stage-pill .cnt {{ color: var(--text-muted); font-weight: 600; }}
  .stage-pill.active {{ border-color: var(--accent); background: var(--accent-soft); color: var(--accent); }}
  .stage-pill.empty {{ opacity: 0.55; }}
  .stage-sep {{ color: var(--text-subtle); padding: 0 2px; font-weight: 600; }}
  .board-wrap {{
    display: flex;
    gap: 20px;
    padding: 16px 20px 28px;
    overflow-x: auto;
    align-items: flex-start;
  }}
  .lane-group {{ display: flex; flex-direction: column; gap: 8px; }}
  .group-label {{
    font-size: 11px;
    font-weight: 600;
    letter-spacing: 0.03em;
    color: var(--text-muted);
    padding-left: 4px;
  }}
  .group-cols {{ display: flex; gap: 12px; align-items: flex-start; }}
  .col {{
    width: 248px;
    min-width: 248px;
    background: var(--surface-muted);
    border: 1px solid var(--border);
    border-radius: 10px;
    padding: 10px;
  }}
  .col-head {{
    display: flex;
    justify-content: space-between;
    align-items: center;
    margin-bottom: 8px;
    padding: 0 2px;
    font-weight: 600;
    font-size: 12px;
  }}
  .col-count {{
    font-size: 11px;
    color: var(--text-muted);
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 999px;
    padding: 1px 7px;
  }}
  .col-body {{ display: flex; flex-direction: column; gap: 8px; min-height: 44px; }}
  .empty-hint {{ color: var(--text-subtle); font-size: 12px; text-align: center; padding: 14px 4px; }}
  .card {{
    position: relative;
    background: var(--surface);
    border: 1px solid var(--border);
    border-left: 3.5px solid var(--fresh);
    border-radius: 8px;
    padding: 10px 11px;
    box-shadow: var(--shadow);
    cursor: pointer;
    transition: transform 0.12s ease, border-color 0.12s ease;
  }}
  .card:hover {{ transform: translateY(-1px); border-color: var(--accent); }}
  .card.warning {{ border-left-color: var(--warning); }}
  .card.critical {{ border-left-color: var(--critical); }}
  .card.closed {{ opacity: 0.65; border-left-style: dashed; }}
  .card-title {{
    font-weight: 600;
    font-size: 13px;
    color: var(--text);
    margin-bottom: 6px;
    word-break: break-word;
  }}
  .card-meta {{
    display: flex;
    align-items: center;
    gap: 6px;
    font-size: 11.5px;
    color: var(--text-muted);
    margin-bottom: 5px;
  }}
  .proj-dot {{ width: 7px; height: 7px; border-radius: 50%; flex-shrink: 0; }}
  .age {{ margin-left: auto; font-variant-numeric: tabular-nums; }}
  .badges {{ display: flex; flex-wrap: wrap; gap: 4px; margin-bottom: 5px; }}
  .badge {{
    font-size: 10.5px;
    padding: 1px 6px;
    border-radius: 4px;
    border: 1px solid var(--border);
    background: var(--surface-muted);
    color: var(--text-muted);
  }}
  .badge.readonly {{ background: var(--readonly-bg); color: var(--readonly-fg); border-color: transparent; }}
  .badge.release {{ background: #ecfdf5; color: #047857; border-color: #a7f3d0; }}
  .card-branch {{
    font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
    font-size: 11px;
    color: var(--text-subtle);
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
  }}
  .drawer-backdrop {{
    position: fixed;
    inset: 0;
    background: rgba(15, 23, 42, 0.35);
    display: none;
    justify-content: flex-end;
    z-index: 40;
  }}
  .drawer-backdrop.open {{ display: flex; }}
  .drawer {{
    width: min(460px, 94vw);
    height: 100%;
    background: var(--surface);
    border-left: 1px solid var(--border);
    padding: 18px 20px;
    overflow-y: auto;
    display: flex;
    flex-direction: column;
    gap: 14px;
  }}
  .drawer-head {{ display: flex; justify-content: space-between; align-items: flex-start; gap: 12px; }}
  .drawer-head h2 {{ margin: 0; font-size: 15px; }}
  .kv-grid {{ display: grid; grid-template-columns: 92px 1fr; gap: 6px 10px; font-size: 12px; }}
  .kv-k {{ color: var(--text-muted); }}
  .kv-v {{ word-break: break-all; }}
  .cmd-box {{
    border: 1px solid var(--border);
    border-radius: 8px;
    padding: 8px 10px;
    background: var(--surface-muted);
  }}
  .cmd-head {{
    display: flex;
    justify-content: space-between;
    align-items: center;
    margin-bottom: 5px;
    font-size: 11.5px;
    color: var(--text-muted);
  }}
  .cmd-code {{
    font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
    font-size: 11px;
    white-space: pre-wrap;
    word-break: break-all;
    margin: 0;
  }}
</style>
</head>
<body>
  <header class="topbar">
    <div class="header-row">
      <div>
        <div class="title-block">
          <h1>okf-flow 开发流程看板</h1>
          <span class="gen-time">生成于 {generated_at} · 跨工具静态只读快照</span>
        </div>
        <div class="kpi-row" id="kpi-row"></div>
      </div>
      <div class="controls">
        <input id="search-input" type="search" placeholder="搜索需求 / 分支 / Run ID" />
        <select id="project-select"><option value="">全部项目</option></select>
        <select id="stage-select"><option value="">全部阶段</option></select>
        <button class="btn" id="theme-toggle" type="button">深色/浅色</button>
      </div>
    </div>
    <div class="stage-bar" id="stage-bar"></div>
  </header>

  <main class="board-wrap" id="board-wrap"></main>

  <div class="drawer-backdrop" id="drawer-backdrop">
    <aside class="drawer" id="drawer-content"></aside>
  </div>

  <script id="board-data" type="application/json">{safe_json}</script>
  <script id="stage-meta" type="application/json">{stage_meta_json}</script>
  <script>
    const BOARD = JSON.parse(document.getElementById("board-data").textContent);
    const META = JSON.parse(document.getElementById("stage-meta").textContent);
    const CLI_PATH = META.cli_path || "{cli_path_escaped}";
    const state = {{ q: "", project: "", stage: "", quick: "all" }};

    function esc(s) {{
      return String(s ?? "").replace(/[&<>"']/g, c => ({{ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }}[c]));
    }}
    function projectColor(name) {{
      let h = 0;
      for (let i = 0; i < name.length; i++) h = (h * 31 + name.charCodeAt(i)) % 360;
      return `hsl(${{h}}, 62%, 48%)`;
    }}
    function shellQuote(s) {{
      return "'" + String(s).replace(/'/g, "'\\''") + "'";
    }}
    function filteredCards() {{
      const q = state.q.trim().toLowerCase();
      return BOARD.cards.filter(c => {{
        if (state.project && c.project !== state.project) return false;
        if (state.stage && c.stage !== state.stage) return false;
        if (state.quick === "active" && c.run_status !== "active") return false;
        if (state.quick === "stuck" && !c.is_stuck) return false;
        if (state.quick === "readonly" && !c.is_readonly) return false;
        if (state.quick === "today" && !c.is_updated_today) return false;
        if (q) {{
          const hay = `${{c.title}} ${{c.run_id}} ${{c.branch}} ${{c.project}} ${{c.stage}}`.toLowerCase();
          if (!hay.includes(q)) return false;
        }}
        return true;
      }});
    }}
    function renderKpis() {{
      const s = BOARD.summary;
      const items = [
        ["all", "在办", s.active, false],
        ["stuck", "卡住", s.stuck, s.stuck > 0],
        ["readonly", "只读", s.readonly, false],
        ["today", "今日更新", s.updated_today, false],
      ];
      const el = document.getElementById("kpi-row");
      el.innerHTML = items.map(([key, label, val, warn]) =>
        `<button type="button" class="kpi-pill ${{state.quick === key ? "active" : ""}} ${{warn ? "warn" : ""}}" data-quick="${{key}}">${{label}} <strong>${{val}}</strong></button>`
      ).join("");
      el.querySelectorAll(".kpi-pill").forEach(btn => {{
        btn.addEventListener("click", () => {{
          const k = btn.getAttribute("data-quick");
          state.quick = state.quick === k ? "all" : k;
          render();
        }});
      }});
    }}
    function renderStageBar(cards) {{
      const counts = {{}};
      cards.forEach(c => {{ counts[c.stage] = (counts[c.stage] || 0) + 1; }});
      const bar = document.getElementById("stage-bar");
      const chunks = [];
      META.groups.forEach((g, idx) => {{
        if (idx > 0) chunks.push(`<span class="stage-sep">›</span>`);
        g.stages.forEach(st => {{
          const cnt = counts[st] || 0;
          const active = state.stage === st ? "active" : "";
          const empty = cnt === 0 ? "empty" : "";
          chunks.push(`<button type="button" class="stage-pill ${{active}} ${{empty}}" data-stage="${{st}}">${{st}} ${{esc(META.names[st] || st)}} <span class="cnt">${{cnt}}</span></button>`);
        }});
      }});
      bar.innerHTML = chunks.join("");
      bar.querySelectorAll(".stage-pill").forEach(btn => {{
        btn.addEventListener("click", () => {{
          const st = btn.getAttribute("data-stage");
          state.stage = state.stage === st ? "" : st;
          document.getElementById("stage-select").value = state.stage;
          render();
        }});
      }});
    }}
    function openDrawer(card) {{
      const rootArg = `--root ${{shellQuote(card.flow_root)}} --run ${{shellQuote(card.run_id)}}`;
      const cmds = [
        ["查看当前阶段与下一步 (next)", `python3 ${{shellQuote(CLI_PATH)}} next ${{rootArg}}`],
        ["标记结束任务 (finish)", `python3 ${{shellQuote(CLI_PATH)}} finish ${{rootArg}}`],
        ["归档清理任务 (clean)", `python3 ${{shellQuote(CLI_PATH)}} clean ${{rootArg}} --execute`],
      ];
      const drawer = document.getElementById("drawer-content");
      drawer.innerHTML = `
        <div class="drawer-head">
          <div>
            <h2>${{esc(card.title)}}</h2>
            <div class="gen-time">${{esc(card.run_id)}} · ${{esc(card.stage)}} ${{esc(card.stage_name)}}</div>
          </div>
          <button class="btn" id="close-drawer" type="button">关闭</button>
        </div>
        <div class="kv-grid">
          <div class="kv-k">项目</div><div class="kv-v">${{esc(card.project)}} (${{esc(card.stack)}} / ${{esc(card.mode)}})</div>
          <div class="kv-k">流程 / 风险</div><div class="kv-v">${{esc(card.flow || "development")}} ${{card.risk_level ? "· " + esc(card.risk_level) : ""}} · 门禁: ${{esc(card.gate_label || card.gate_type || "—")}}</div>
          <div class="kv-k">分支</div><div class="kv-v"><code>${{esc(card.branch)}}</code> → <code>${{esc(card.base_branch)}}</code></div>
          <div class="kv-k">状态 / 耗时</div><div class="kv-v">${{esc(card.run_status)}} · ${{esc(card.age_label)}} ${{card.is_stuck ? "(卡住)" : ""}}</div>
          <div class="kv-k">更新时间</div><div class="kv-v">${{esc(card.updated_at_iso)}}</div>
          <div class="kv-k">工作目录</div><div class="kv-v"><code>${{esc(card.worktree)}}</code></div>
          <div class="kv-k">账本文件</div><div class="kv-v"><code>${{esc(card.run_md)}}</code></div>
          <div class="kv-k">阶段产物</div><div class="kv-v">${{card.artifacts.length ? card.artifacts.map(a => `<code>${{esc(a)}}</code>`).join(" ") : "—"}}</div>
          ${{card.tag ? `<div class="kv-k">Tag</div><div class="kv-v"><code>${{esc(card.tag)}}</code></div>` : ""}}
          ${{card.pr_url ? `<div class="kv-k">PR / MR</div><div class="kv-v">${{esc(card.pr_url)}}</div>` : ""}}
        </div>
        <div style="font-weight:600;margin-top:4px;">跨工具快捷命令（复制到 Codex / Antigravity / ZCode / dsh 执行）</div>
        ${{cmds.map(([label, cmd], i) => `
          <div class="cmd-box">
            <div class="cmd-head">
              <span>${{esc(label)}}</span>
              <button class="btn copy-btn" type="button" data-idx="${{i}}">复制</button>
            </div>
            <pre class="cmd-code">${{esc(cmd)}}</pre>
          </div>
        `).join("")}}
      `;
      drawer.querySelector("#close-drawer").addEventListener("click", closeDrawer);
      drawer.querySelectorAll(".copy-btn").forEach(btn => {{
        btn.addEventListener("click", async () => {{
          const idx = Number(btn.getAttribute("data-idx"));
          try {{
            await navigator.clipboard.writeText(cmds[idx][1]);
            btn.textContent = "已复制";
            setTimeout(() => {{ btn.textContent = "复制"; }}, 1400);
          }} catch (_) {{}}
        }});
      }});
      document.getElementById("drawer-backdrop").classList.add("open");
    }}
    function closeDrawer() {{
      document.getElementById("drawer-backdrop").classList.remove("open");
    }}
    function renderBoard(cards) {{
      const byStage = {{}};
      cards.forEach(c => {{
        byStage[c.stage] = byStage[c.stage] || [];
        byStage[c.stage].push(c);
      }});
      const wrap = document.getElementById("board-wrap");
      wrap.innerHTML = META.groups.map(group => `
        <section class="lane-group">
          <div class="group-label">${{esc(group.label)}}</div>
          <div class="group-cols">
            ${{group.stages.map(st => {{
              const list = byStage[st] || [];
              return `
                <div class="col">
                  <div class="col-head">
                    <span>${{st}} ${{esc(META.names[st] || st)}}</span>
                    <span class="col-count">${{list.length}}</span>
                  </div>
                  <div class="col-body">
                    ${{list.length === 0 ? `<div class="empty-hint">暂无任务</div>` : list.map(c => {{
                      const badges = [];
                      if (c.risk_level) badges.push(`<span class="badge">${{esc(c.risk_level)}}</span>`);
                      if (c.flow && c.flow !== "development" && c.flow !== "debug") badges.push(`<span class="badge">${{esc(c.flow)}}</span>`);
                      if (c.gate_label) badges.push(`<span class="badge">${{esc(c.gate_label)}}</span>`);
                      if (c.is_readonly) badges.push(`<span class="badge readonly">只读</span>`);
                      if (c.release_badge) badges.push(`<span class="badge release">${{esc(c.release_badge)}}</span>`);
                      if (c.mode === "personal") badges.push(`<span class="badge">personal</span>`);
                      if (c.run_status !== "active") badges.push(`<span class="badge">${{esc(c.run_status)}}</span>`);
                      return `
                        <article class="card ${{esc(c.staleness)}}" data-key="${{esc(c.flow_root + "::" + c.run_id)}}">
                          <div class="card-title">${{esc(c.title)}}</div>
                          <div class="card-meta">
                            <span class="proj-dot" style="background:${{projectColor(c.project)}}"></span>
                            <span>${{esc(c.project)}}</span>
                            <span class="age">${{esc(c.age_label)}}</span>
                          </div>
                          ${{badges.length ? `<div class="badges">${{badges.join("")}}</div>` : ""}}
                          <div class="card-branch" title="${{esc(c.branch)}}">${{esc(c.branch)}}</div>
                        </article>
                      `;
                    }}).join("")}}
                  </div>
                </div>
              `;
            }}).join("")}}
          </div>
        </section>
      `).join("");
      const cardMap = new Map(cards.map(c => [c.flow_root + "::" + c.run_id, c]));
      wrap.querySelectorAll(".card").forEach(el => {{
        el.addEventListener("click", () => {{
          const c = cardMap.get(el.getAttribute("data-key"));
          if (c) openDrawer(c);
        }});
      }});
    }}
    function render() {{
      renderKpis();
      const cards = filteredCards();
      renderStageBar(cards);
      renderBoard(cards);
    }}
    function init() {{
      const pSel = document.getElementById("project-select");
      BOARD.projects.forEach(p => {{
        const opt = document.createElement("option");
        opt.value = p.name;
        opt.textContent = `${{p.name}} (${{p.active}})`;
        pSel.appendChild(opt);
      }});
      const sSel = document.getElementById("stage-select");
      META.groups.forEach(g => g.stages.forEach(st => {{
        const opt = document.createElement("option");
        opt.value = st;
        opt.textContent = `${{st}} ${{META.names[st] || st}}`;
        sSel.appendChild(opt);
      }}));
      document.getElementById("search-input").addEventListener("input", e => {{ state.q = e.target.value; render(); }});
      pSel.addEventListener("change", e => {{ state.project = e.target.value; render(); }});
      sSel.addEventListener("change", e => {{ state.stage = e.target.value; render(); }});
      document.getElementById("drawer-backdrop").addEventListener("click", e => {{
        if (e.target.id === "drawer-backdrop") closeDrawer();
      }});
      document.addEventListener("keydown", e => {{ if (e.key === "Escape") closeDrawer(); }});
      document.getElementById("theme-toggle").addEventListener("click", () => {{
        const next = document.documentElement.getAttribute("data-theme") === "dark" ? "light" : "dark";
        document.documentElement.setAttribute("data-theme", next);
      }});
      render();
    }}
    init();
  </script>
</body>
</html>
"""


def cmd_board(args: argparse.Namespace) -> int:
    reg_path = resolve_registry_path(args.registry)
    flow_roots: list[tuple[Path, dict[str, Any] | None]] = []

    if args.root and not args.all_projects:
        flow_roots.append((resolve_flow_root(args.root), None))
    else:
        for entry in load_registry(reg_path):
            flow_roots.append((Path(entry["flow_root"]), entry))
        if args.root or not args.registry:
            local_root = resolve_flow_root(args.root)
            if local_root.exists():
                flow_roots.append((local_root, None))

    board = collect_board_data(
        flow_roots,
        project_filter=args.project,
        stage_filter=args.stage,
        include_closed=bool(args.include_closed),
        stale_hours=float(args.stale_hours),
    )

    html_out_path = ""
    if args.html or args.open:
        target_html = (
            Path(args.html).expanduser().resolve()
            if args.html
            else (reg_path.parent / "board.html").resolve()
        )
        target_html.parent.mkdir(parents=True, exist_ok=True)
        target_html.write_text(render_board_html(board), encoding="utf-8")
        html_out_path = str(target_html)
        board["html_path"] = html_out_path
        if args.open:
            webbrowser.open(target_html.as_uri())

    if args.json:
        return emit(board, True, code=0)

    print(render_board_terminal(board))
    if html_out_path:
        print(f"\nHTML 看板已生成: {html_out_path}")
    return 0


def cmd_flows(args: argparse.Namespace) -> int:
    flow_root = resolve_flow_root(args.root)
    profile = load_profile(flow_root)
    flows = load_available_flows(flow_root)

    if args.recommend:
        worktree = Path(args.worktree).resolve() if args.worktree else Path.cwd().resolve()
        try:
            rec = select_flow_for_risk(
                flow_root,
                profile,
                risk_level=args.risk,
                track=args.track,
                worktree=worktree,
            )
        except (LookupError, ValueError) as exc:
            return emit({"ok": False, "error": str(exc)}, args.json, code=2)
        chosen = rec["flow"]
        payload = {
            "ok": True,
            "recommended_flow": rec["flow_id"],
            "flow_name": chosen["name"] if chosen else rec["flow_id"],
            "kind": chosen["kind"] if chosen else args.track,
            "risk_level": rec["risk_level"],
            "reason": rec["reason"],
            "escalated": rec["escalated"],
            "sql_files": rec["sql_files"],
            "steps": [
                {
                    "id": s["id"],
                    "name": s["name"],
                    "gate": s["gate"],
                    "gate_label": s["gate_label"],
                    "when": s["when"],
                }
                for s in (chosen["steps"] if chosen else [])
            ],
            "requires": chosen["requires"] if chosen else [],
        }
        return emit(payload, args.json, code=0)

    if args.show:
        fid = args.show.strip()
        if fid not in flows:
            return emit(
                {"ok": False, "error": f"Flow not found: `{fid}`. Available: {', '.join(sorted(flows))}"},
                args.json,
                code=2,
            )
        fdef = flows[fid]
        payload = {
            "ok": True,
            "flow": {
                "id": fdef["id"],
                "name": fdef["name"],
                "kind": fdef["kind"],
                "source": fdef["source"],
                "description": fdef["description"],
                "requires": fdef["requires"],
                "optional_stages": fdef["optional_stages"],
                "path": fdef["path"],
                "steps": [
                    {
                        "id": s["id"],
                        "name": s["name"],
                        "artifact": s["artifact"],
                        "gate": s["gate"],
                        "gate_label": s["gate_label"],
                        "when": s["when"],
                        "optional": s["optional"],
                        "allow_edit_code": s["allow_edit_code"],
                        "allow_db_readonly": s["allow_db_readonly"],
                    }
                    for s in fdef["steps"]
                ],
            },
        }
        return emit(payload, args.json, code=0)

    summary = [
        {
            "id": f["id"],
            "name": f["name"],
            "kind": f["kind"],
            "source": f["source"],
            "description": f["description"],
            "step_count": len(f["steps"]),
            "steps": [{"id": s["id"], "gate": s["gate"], "gate_label": s["gate_label"]} for s in f["steps"]],
            "requires": f["requires"],
        }
        for f in flows.values()
    ]
    if args.json:
        return emit(
            {
                "ok": True,
                "count": len(summary),
                "flow_routing": profile.get("_flow_routing", {}),
                "flows": summary,
            },
            True,
            code=0,
        )

    print(f"okf-flow 可用流程模板 ({len(summary)} 个):")
    for item in summary:
        seq = " -> ".join(f"{s['id']}({s['gate_label']})" for s in item["steps"])
        req = f" | 依赖能力: {', '.join(item['requires'])}" if item["requires"] else ""
        print(
            f"  - {item['id']} [{item['kind']}/{item['source']}] {item['name']} ({item['step_count']} 步){req}"
        )
        print(f"      {seq}")
    return 0


def cmd_doctor(args: argparse.Namespace) -> int:
    flow_root = resolve_flow_root(args.root)
    profile = load_profile(flow_root)
    repo_dir = Path(args.repo_dir).resolve() if args.repo_dir else flow_root.parent

    try:
        cap_report = evaluate_capabilities(flow_root, profile, flow_id=args.flow)
    except LookupError as exc:
        return emit({"ok": False, "error": str(exc)}, args.json, code=2)

    profile_exists = (flow_root / "profile.toml").exists()
    okf_brain_cfg = str(profile.get("project", {}).get("okf_brain") or "").strip()
    brain_status = "not_configured"
    if okf_brain_cfg:
        brain_path = (repo_dir / okf_brain_cfg).resolve()
        brain_status = "ok" if (brain_path / "index.md").exists() else "missing"

    global_vars_path = resolve_global_vars_path()
    layered_vars = evaluate_layered_vars(
        flow_root,
        profile,
        global_vars=load_global_vars(global_vars_path),
        capabilities=cap_report["capabilities"],
    )

    payload = {
        "ok": cap_report["ok"],
        "flow_root": str(flow_root),
        "profile_exists": profile_exists,
        "flow": args.flow or "",
        "okf_brain": okf_brain_cfg,
        "okf_brain_status": brain_status,
        "global_vars_path": str(global_vars_path),
        "capabilities": cap_report["capabilities"],
        "vars": layered_vars,
    }
    code = 0 if cap_report["ok"] else 1
    if args.json:
        return emit(payload, True, code=code)

    print(f"okf-flow doctor 能力与环境预检 ({'READY' if payload['ok'] else 'MISSING REQUIRED CAPABILITIES'})")
    print(f"  profile.toml : {'OK' if profile_exists else 'NOT INITIALIZED'} ({flow_root})")
    print(f"  okf_brain    : {brain_status}{f' ({okf_brain_cfg})' if okf_brain_cfg else ''}")
    for cap in cap_report["capabilities"]:
        status = "OK" if cap["ok"] else "FAIL"
        details = []
        if cap["cmd_binary"]:
            details.append(f"cmd:{cap['cmd_binary']}={'OK' if cap['cmd_ok'] else 'MISSING'}")
        for env_item in cap["env_checks"]:
            details.append(f"env:{env_item['name']}={'SET' if env_item['present'] else 'MISSING'}")
        detail_str = f" ({', '.join(details)})" if details else ""
        print(f"  - [{status}] {cap['id']}: {cap['description']}{detail_str}")
        if not cap["ok"] and cap["hint"]:
            print(f"      hint: {cap['hint']}")
    return code


def cmd_ui(args: argparse.Namespace) -> int:
    if not math.isfinite(args.stale_hours) or args.stale_hours <= 0:
        return emit(
            {"ok": False, "error": "--stale-hours must be a finite number > 0"}, bool(args.json), code=2
        )
    if args.port < 0 or args.port > 65535:
        return emit({"ok": False, "error": "--port must be between 0 and 65535"}, bool(args.json), code=2)

    script_dir_str = str(SCRIPT_DIR)
    if script_dir_str not in sys.path:
        sys.path.insert(0, script_dir_str)
    import okf_flow_ui

    try:
        return okf_flow_ui.serve_ui(
            sys.modules[__name__],
            host=args.host,
            port=int(args.port),
            root=args.root,
            registry=args.registry,
            all_projects=bool(args.all_projects),
            stale_hours=float(args.stale_hours),
            open_browser=bool(args.open),
            as_json=bool(args.json),
        )
    except OSError as exc:
        return emit({"ok": False, "error": f"Failed to start UI server: {exc}"}, bool(args.json), code=2)


# ---------------------------------------------------------------------------
# Host-Agnostic Multi-Worker Swarm Blackboard, Sharded Slices & Brief Generator
# ---------------------------------------------------------------------------

SWARM_ROLES = ("author", "reviewer", "verifier")
SWARM_POST_KINDS = ("info", "handoff", "decision", "blocker")
SWARM_ROLE_WORKSPACE: dict[str, str] = {
    "author": "share",
    "reviewer": "inherit",
    "verifier": "inherit",
}
_SWARM_TASK_ID_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,47}$")


def _swarm_dir(run_dir: Path) -> Path:
    return run_dir / "swarm"


def _swarm_state_path(run_dir: Path) -> Path:
    return _swarm_dir(run_dir) / "tasks.json"


def _swarm_board_path(run_dir: Path) -> Path:
    return _swarm_dir(run_dir) / "board.md"


def _atomic_write_utf8(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(content)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp_name, path)
    except Exception:
        with contextlib.suppress(OSError):
            os.unlink(tmp_name)
        raise


@contextlib.contextmanager
def _swarm_lock(run_dir: Path):
    sdir = _swarm_dir(run_dir)
    sdir.mkdir(parents=True, exist_ok=True)
    lock_path = sdir / ".swarm.lock"
    fh = lock_path.open("a+", encoding="utf-8")
    try:
        if fcntl is not None:
            fcntl.flock(fh.fileno(), fcntl.LOCK_EX)
        yield
    finally:
        if fcntl is not None:
            with contextlib.suppress(OSError):
                fcntl.flock(fh.fileno(), fcntl.LOCK_UN)
        fh.close()


def load_swarm_state(run_dir: Path) -> dict[str, Any] | None:
    spath = _swarm_state_path(run_dir)
    if not spath.is_file():
        return None
    try:
        raw = json.loads(spath.read_text(encoding="utf-8", errors="replace"))
    except (OSError, ValueError):
        return None
    if not isinstance(raw, dict):
        return None
    raw.setdefault("tasks", [])
    raw.setdefault("posts", [])
    return raw


def summarize_run_swarm(run_dir: Path) -> dict[str, Any] | None:
    """Return a compact Swarm progress summary for board cards, or None if unused."""
    state = load_swarm_state(run_dir)
    if not state:
        return None
    tasks = state.get("tasks") or []
    if not isinstance(tasks, list) or not tasks:
        return None
    total = len(tasks)
    done = sum(1 for t in tasks if t.get("status") == "done")
    claimed = sum(1 for t in tasks if t.get("status") == "claimed")
    blocked = sum(1 for t in tasks if t.get("status") == "blocked")
    pending = total - done - claimed - blocked
    return {
        "total": total,
        "done": done,
        "claimed": claimed,
        "blocked": blocked,
        "pending": pending,
        "ready_for_review": total > 0 and done == total,
        "posts_count": len(state.get("posts") or []),
        "updated_at": str(state.get("updated_at") or ""),
    }


def _render_swarm_board_md(
    run_id: str,
    run_meta: dict[str, Any],
    state: dict[str, Any],
) -> str:
    tasks = state.get("tasks") or []
    posts = state.get("posts") or []
    done = sum(1 for t in tasks if t.get("status") == "done")
    blocked = sum(1 for t in tasks if t.get("status") == "blocked")
    title = str(run_meta.get("title") or run_id)

    lines = [
        f"# Swarm Shared Blackboard — {title}",
        "",
        f"> Run: [[runs/{run_id}/run|{run_id}]] · Stage: `{run_meta.get('stage', 'G3')}` · "
        f"Progress: **{done}/{len(tasks)} done**" + (f" · **{blocked} blocked**" if blocked else ""),
        "",
        "## Worker Slices",
        "",
        "| Task ID | Role | Workspace | Status | Owner | Scope | Brief |",
        "| :--- | :--- | :--- | :--- | :--- | :--- | :--- |",
    ]
    for t in tasks:
        tid = str(t.get("id") or "")
        role = str(t.get("role") or "author")
        wmode = str(t.get("workspace_mode") or SWARM_ROLE_WORKSPACE.get(role, "inherit"))
        st = str(t.get("status") or "pending")
        owner = str(t.get("owner") or "—")
        scope = str(t.get("scope") or "—").replace("|", "\\|")
        brief_rel = str(t.get("brief_path") or f"swarm/briefs/{tid}.md")
        lines.append(f"| `{tid}` | `{role}` | `{wmode}` | `{st}` | {owner} | {scope} | `{brief_rel}` |")

    lines.extend(["", "## Shared Handoff & Blocker Log", ""])
    if posts:
        for post in posts[-50:]:
            ts = str(post.get("ts") or "")
            worker = str(post.get("worker") or "coordinator")
            kind = str(post.get("kind") or "info").upper()
            task_tag = f" `{post['task_id']}`" if post.get("task_id") else ""
            msg = str(post.get("message") or "").strip()
            lines.append(f"- `{ts}` **[{kind}]** @{worker}{task_tag}: {msg}")
    else:
        lines.append("- （暂无公共留言）")

    fm = {
        "type": "swarm-board",
        "id": f"runs/{run_id}/swarm/board",
        "title": f"Swarm Blackboard ({run_id})",
        "run_id": run_id,
        "updated_at": today_str(),
        "tags": ["okf-flow", "swarm"],
    }
    return dump_frontmatter(fm, "\n".join(lines) + "\n")


def _render_worker_brief_md(
    flow_root: Path,
    run_id: str,
    run_meta: dict[str, Any],
    profile: dict[str, Any],
    task: dict[str, Any],
    all_tasks: list[dict[str, Any]],
) -> str:
    tid = str(task["id"])
    role = str(task.get("role") or "author")
    wmode = str(task.get("workspace_mode") or SWARM_ROLE_WORKSPACE.get(role, "inherit"))
    scope = str(task.get("scope") or "See G1/G2 artifacts")
    ac_ids = list(task.get("ac_ids") or [])
    peer_scopes = [
        f"- `{p['id']}` ({p.get('role', 'author')}): {p.get('scope') or '—'}"
        for p in all_tasks
        if p["id"] != tid
    ]
    proj_cfg = profile.get("project") or {}
    okf_brain = str(proj_cfg.get("okf_brain") or "").strip()
    base_branch = str(run_meta.get("base_branch") or proj_cfg.get("base_branch") or "main")
    cli_hint = "python3 ~/.agents/skills/okf-flow/scripts/okf_flow.py"
    q_root = shlex.quote(str(flow_root))
    q_run = shlex.quote(run_id)

    if role == "author":
        role_rules = [
            '- **Workspace Isolation**: Use an isolated working copy (`workspace: "share"` in Antigravity `/swarm`, or a dedicated `git worktree`) so parallel authors never collide.',
            f"- **Owned Boundary**: Edit ONLY files inside your assigned scope (`{scope}`). Never modify files owned by sibling slices without posting a handoff on `swarm/board.md`.",
            "- **Verification**: Run targeted unit tests/lints before calling `swarm complete`.",
        ]
    elif role == "reviewer":
        role_rules = [
            '- **Read-Only Isolation**: Stay in `workspace: "inherit"` (strict read-only; do NOT modify source files).',
            f"- **Independent Review**: Compare `git diff {base_branch}..HEAD` against `g1-scope.md` / `g2-spec.md` and every `AC-xx`, then record verdict in `p5-review.md`.",
            "- **Conflict Check**: Flag scope drift, untested risky paths, and security regressions explicitly on `swarm/board.md`.",
        ]
    else:
        role_rules = [
            '- **Verification Mode**: Stay in `workspace: "inherit"`; run build, test, lint, and end-to-end verification against `AC-xx` without rewriting feature logic.',
            "- **Evidence First**: Post exact command outputs and failing test IDs to `swarm/board.md` (use `--kind blocker` if any gate fails).",
        ]

    lines = [
        f"# Worker Brief: `{tid}` ({role})",
        "",
        "> Host-agnostic brief for Antigravity `/swarm`, Claude Code Subagents/Teams, Codex, or ZCode.",
        f"> Run: `{run_id}` · Title: **{run_meta.get('title') or run_id}** · Base branch: `{base_branch}`",
        "",
        "## 1. Ownership & Done Criteria",
        "",
        f"- **Task ID**: `{tid}`",
        f"- **Role**: `{role}` (recommended workspace mode: `{wmode}`)",
        f"- **Owned Scope**: `{scope}`",
        f"- **Assigned AC**: {', '.join(f'`{a}`' for a in ac_ids) if ac_ids else 'Follow run `g1-scope.md` / `g2-spec.md`'}",
        "- **Done When**: Changes/checks in owned scope pass cleanly, artifacts are listed, and `swarm complete` is recorded on the shared blackboard.",
        "",
        "## 2. Role Guardrails",
        "",
        *role_rules,
        "",
        "## 3. Sibling Slices (Do Not Overlap)",
        "",
        *(peer_scopes if peer_scopes else ["- （当前无其他并行分片）"]),
        "",
        "## 4. Shared Blackboard Commands (Required)",
        "",
        "```bash",
        "# 1) Claim this slice when starting",
        f"{cli_hint} swarm claim {tid} --worker {tid} --root {q_root} --run {q_run}",
        "",
        "# 2) Post handoffs, decisions, or blockers publicly (never rely on private chatter)",
        f'{cli_hint} swarm post --worker {tid} --task {tid} --kind handoff --message "..." --root {q_root} --run {q_run}',
        "",
        "# 3) Mark slice done with concise summary & artifacts",
        f'{cli_hint} swarm complete {tid} --worker {tid} --summary "..." --root {q_root} --run {q_run}',
        "```",
        "",
        "## 5. Shared OKF Memory Safety",
        "",
        f"- **OKF Brain**: `{okf_brain or '(not configured in profile.toml)'}`",
        "- Always read shared project constraints before editing, and capture new gotchas via `journals/` (Stage-1) rather than force-overwriting `protected`/`verified` concepts — conflicting rules will route through `okf-memory` `ConflictCandidate` review.",
    ]

    fm = {
        "type": "swarm-brief",
        "id": f"runs/{run_id}/swarm/briefs/{tid}",
        "title": f"Worker Brief: {tid}",
        "run_id": run_id,
        "task_id": tid,
        "role": role,
        "updated_at": today_str(),
        "tags": ["okf-flow", "swarm", role],
    }
    return dump_frontmatter(fm, "\n".join(lines) + "\n")


def _parse_swarm_task_spec(raw: str) -> dict[str, Any]:
    parts = [p.strip() for p in raw.split(":", 2)]
    raw_id = parts[0] if parts else ""
    tid = slugify(raw_id)
    if not tid or not _SWARM_TASK_ID_RE.match(tid):
        raise ValueError(f"Invalid swarm task id `{raw_id}` (use lowercase letters, digits, - or _).")
    role = (parts[1].lower() if len(parts) >= 2 and parts[1] else "author").strip()
    if role not in SWARM_ROLES:
        raise ValueError(f"Unsupported swarm role `{role}`; choose from {', '.join(SWARM_ROLES)}.")
    scope = parts[2].strip() if len(parts) >= 3 else ""
    return {
        "id": tid,
        "role": role,
        "workspace_mode": SWARM_ROLE_WORKSPACE[role],
        "scope": scope or f"Owned scope for `{tid}`",
        "ac_ids": [],
        "status": "pending",
        "owner": "",
        "worktree": "",
        "summary": "",
        "artifacts": [],
        "brief_path": f"swarm/briefs/{tid}.md",
        "updated_at": now_iso(),
    }


def _derive_swarm_tasks_from_spec(
    run_dir: Path,
    profile: dict[str, Any],
) -> list[dict[str, Any]]:
    ac_ids: list[str] = []
    for fname in ("g1-scope.md", "g2-spec.md"):
        p = run_dir / fname
        if p.is_file():
            for aid in extract_ac_ids(p.read_text(encoding="utf-8", errors="replace")):
                if aid not in ac_ids:
                    ac_ids.append(aid)

    modules = profile.get("modules") or []
    tasks: list[dict[str, Any]] = []
    if isinstance(modules, list) and modules:
        for mod in modules:
            if not isinstance(mod, dict):
                continue
            mname = slugify(str(mod.get("name") or "module")) or "module"
            mpath = str(mod.get("path") or mname)
            tasks.append(
                {
                    "id": mname,
                    "role": "author",
                    "workspace_mode": "share",
                    "scope": mpath,
                    "ac_ids": list(ac_ids),
                    "status": "pending",
                    "owner": "",
                    "worktree": "",
                    "summary": "",
                    "artifacts": [],
                    "brief_path": f"swarm/briefs/{mname}.md",
                    "updated_at": now_iso(),
                }
            )
    elif ac_ids:
        for idx, aid in enumerate(ac_ids, start=1):
            tid = slugify(aid.lower()) or f"slice-{idx}"
            tasks.append(
                {
                    "id": tid,
                    "role": "author",
                    "workspace_mode": "share",
                    "scope": f"Deliver acceptance criterion {aid}",
                    "ac_ids": [aid],
                    "status": "pending",
                    "owner": "",
                    "worktree": "",
                    "summary": "",
                    "artifacts": [],
                    "brief_path": f"swarm/briefs/{tid}.md",
                    "updated_at": now_iso(),
                }
            )
    else:
        tasks.append(
            {
                "id": "impl-core",
                "role": "author",
                "workspace_mode": "share",
                "scope": "Core implementation slice (see g1-scope.md)",
                "ac_ids": [],
                "status": "pending",
                "owner": "",
                "worktree": "",
                "summary": "",
                "artifacts": [],
                "brief_path": "swarm/briefs/impl-core.md",
                "updated_at": now_iso(),
            }
        )
    return tasks


def _save_swarm_state(
    run_dir: Path,
    run_meta: dict[str, Any],
    state: dict[str, Any],
) -> None:
    run_id = str(run_meta.get("run_id") or run_dir.name)
    state["updated_at"] = now_iso()
    _atomic_write_utf8(_swarm_state_path(run_dir), json.dumps(state, ensure_ascii=False, indent=2) + "\n")
    _atomic_write_utf8(_swarm_board_path(run_dir), _render_swarm_board_md(run_id, run_meta, state))


def cmd_swarm(args: argparse.Namespace) -> int:
    flow_root = resolve_flow_root(args.root)
    try:
        run_dir, meta, body = resolve_run(flow_root, args.run)
    except LookupError as exc:
        return emit({"ok": False, "error": str(exc)}, args.json, code=2)

    run_id = str(meta.get("run_id") or run_dir.name)
    profile = load_profile(flow_root)
    subaction = args.swarm_action

    if subaction == "plan":
        with _swarm_lock(run_dir):
            existing = load_swarm_state(run_dir)
            if existing and not args.force:
                return emit(
                    {
                        "ok": False,
                        "error": f"Swarm plan already exists for `{run_id}` (pass --force to replace).",
                    },
                    args.json,
                    code=1,
                )
            tasks: list[dict[str, Any]] = []
            seen_ids: set[str] = set()
            if args.task:
                for spec in args.task:
                    try:
                        parsed = _parse_swarm_task_spec(spec)
                    except ValueError as exc:
                        return emit({"ok": False, "error": str(exc)}, args.json, code=2)
                    if parsed["id"] in seen_ids:
                        return emit(
                            {"ok": False, "error": f"Duplicate swarm task id `{parsed['id']}`."},
                            args.json,
                            code=2,
                        )
                    seen_ids.add(parsed["id"])
                    tasks.append(parsed)
            elif args.from_spec:
                for parsed in _derive_swarm_tasks_from_spec(run_dir, profile):
                    if parsed["id"] not in seen_ids:
                        seen_ids.add(parsed["id"])
                        tasks.append(parsed)
            else:
                return emit(
                    {"ok": False, "error": "Specify at least one --task `id[:role[:scope]]` or --from-spec."},
                    args.json,
                    code=2,
                )

            if args.with_verifier and "qa-verifier" not in seen_ids:
                seen_ids.add("qa-verifier")
                tasks.append(
                    _parse_swarm_task_spec("qa-verifier:verifier:Run tests, lints, and AC verification")
                )
            if args.with_reviewer and "p5-reviewer" not in seen_ids:
                seen_ids.add("p5-reviewer")
                tasks.append(_parse_swarm_task_spec("p5-reviewer:reviewer:Independent P5 diff and AC review"))

            ts = now_iso()
            state: dict[str, Any] = {
                "version": 1,
                "run_id": run_id,
                "updated_at": ts,
                "tasks": tasks,
                "posts": [
                    {
                        "ts": ts,
                        "worker": "coordinator",
                        "kind": "info",
                        "task_id": "",
                        "message": f"Planned {len(tasks)} parallel worker slice(s): {', '.join(t['id'] for t in tasks)}",
                    }
                ],
            }
            brief_paths: list[str] = []
            for t in tasks:
                bpath = run_dir / t["brief_path"]
                _atomic_write_utf8(
                    bpath,
                    _render_worker_brief_md(flow_root, run_id, meta, profile, t, tasks),
                )
                brief_paths.append(str(bpath))
            _save_swarm_state(run_dir, meta, state)
            slice_labels = ", ".join(f"`{t['id']}`" for t in tasks)
            append_run_log(
                run_dir,
                meta,
                body,
                f"Planned Swarm blackboard with {len(tasks)} slice(s): {slice_labels}.",
            )

        return emit(
            {
                "ok": True,
                "run_id": run_id,
                "board_path": str(_swarm_board_path(run_dir)),
                "tasks_path": str(_swarm_state_path(run_dir)),
                "task_count": len(tasks),
                "tasks": tasks,
                "briefs": brief_paths,
            },
            args.json,
            code=0,
        )

    if subaction == "status":
        state = load_swarm_state(run_dir)
        if not state:
            return emit(
                {"ok": False, "error": f"No Swarm plan found for `{run_id}`. Run `swarm plan` first."},
                args.json,
                code=2,
            )
        summary = summarize_run_swarm(run_dir) or {}
        return emit(
            {
                "ok": True,
                "run_id": run_id,
                "board_path": str(_swarm_board_path(run_dir)),
                "summary": summary,
                "tasks": state.get("tasks") or [],
                "recent_posts": (state.get("posts") or [])[-10:],
            },
            args.json,
            code=0,
        )

    if subaction == "claim":
        tid = slugify(args.task_id or "")
        worker = (args.worker or "").strip()
        if not tid or not worker:
            return emit(
                {"ok": False, "error": "swarm claim requires <task_id> and --worker."}, args.json, code=2
            )
        with _swarm_lock(run_dir):
            state = load_swarm_state(run_dir)
            if not state:
                return emit({"ok": False, "error": f"No Swarm plan found for `{run_id}`."}, args.json, code=2)
            target = next((t for t in state["tasks"] if t.get("id") == tid), None)
            if target is None:
                return emit({"ok": False, "error": f"Swarm task `{tid}` not found."}, args.json, code=2)
            prev_owner = str(target.get("owner") or "")
            if target.get("status") == "done" and not args.force:
                return emit(
                    {"ok": False, "error": f"Swarm task `{tid}` is already done (pass --force to reclaim)."},
                    args.json,
                    code=1,
                )
            if prev_owner and prev_owner != worker and target.get("status") == "claimed" and not args.force:
                return emit(
                    {
                        "ok": False,
                        "error": f"Swarm task `{tid}` is already claimed by `{prev_owner}` (pass --force to take over).",
                    },
                    args.json,
                    code=1,
                )
            ts = now_iso()
            target["status"] = "claimed"
            target["owner"] = worker
            if args.worktree:
                target["worktree"] = str(Path(args.worktree).expanduser())
            target["updated_at"] = ts
            wt_note = f" (worktree: `{target['worktree']}`)" if target.get("worktree") else ""
            state["posts"].append(
                {
                    "ts": ts,
                    "worker": worker,
                    "kind": "info",
                    "task_id": tid,
                    "message": f"Claimed slice `{tid}`{wt_note}.",
                }
            )
            _save_swarm_state(run_dir, meta, state)
        return emit(
            {
                "ok": True,
                "run_id": run_id,
                "task": target,
                "brief_path": str(run_dir / target["brief_path"]),
                "board_path": str(_swarm_board_path(run_dir)),
            },
            args.json,
            code=0,
        )

    if subaction == "post":
        worker = (args.worker or "").strip()
        message = (args.message or "").strip()
        kind = (args.kind or "info").strip().lower()
        tid = slugify(args.task or "") if args.task else ""
        if not worker or not message:
            return emit(
                {"ok": False, "error": "swarm post requires --worker and --message."},
                args.json,
                code=2,
            )
        if kind not in SWARM_POST_KINDS:
            return emit(
                {
                    "ok": False,
                    "error": f"Invalid --kind `{kind}`; choose from {', '.join(SWARM_POST_KINDS)}.",
                },
                args.json,
                code=2,
            )
        with _swarm_lock(run_dir):
            state = load_swarm_state(run_dir)
            if not state:
                return emit({"ok": False, "error": f"No Swarm plan found for `{run_id}`."}, args.json, code=2)
            ts = now_iso()
            if tid:
                target = next((t for t in state["tasks"] if t.get("id") == tid), None)
                if target is None:
                    return emit({"ok": False, "error": f"Swarm task `{tid}` not found."}, args.json, code=2)
                if kind == "blocker":
                    target["status"] = "blocked"
                    target["updated_at"] = ts
            post = {
                "ts": ts,
                "worker": worker,
                "kind": kind,
                "task_id": tid,
                "message": message,
            }
            state["posts"].append(post)
            _save_swarm_state(run_dir, meta, state)
        return emit(
            {"ok": True, "run_id": run_id, "post": post, "board_path": str(_swarm_board_path(run_dir))},
            args.json,
            code=0,
        )

    if subaction == "complete":
        tid = slugify(args.task_id or "")
        worker = (args.worker or "").strip()
        summary = (args.summary or "").strip()
        if not tid or not worker or not summary:
            return emit(
                {"ok": False, "error": "swarm complete requires <task_id>, --worker, and --summary."},
                args.json,
                code=2,
            )
        with _swarm_lock(run_dir):
            state = load_swarm_state(run_dir)
            if not state:
                return emit({"ok": False, "error": f"No Swarm plan found for `{run_id}`."}, args.json, code=2)
            target = next((t for t in state["tasks"] if t.get("id") == tid), None)
            if target is None:
                return emit({"ok": False, "error": f"Swarm task `{tid}` not found."}, args.json, code=2)
            ts = now_iso()
            target["status"] = "done"
            target["owner"] = worker
            target["summary"] = summary
            existing_arts = list(target.get("artifacts") or [])
            for art in args.artifact or []:
                cleaned_art = str(art).strip()
                if cleaned_art and cleaned_art not in existing_arts:
                    existing_arts.append(cleaned_art)
            target["artifacts"] = existing_arts
            target["updated_at"] = ts
            state["posts"].append(
                {
                    "ts": ts,
                    "worker": worker,
                    "kind": "handoff",
                    "task_id": tid,
                    "message": f"Completed `{tid}`: {summary}",
                }
            )
            _save_swarm_state(run_dir, meta, state)
            swarm_sum = summarize_run_swarm(run_dir) or {}
            if swarm_sum.get("ready_for_review"):
                append_run_log(
                    run_dir,
                    meta,
                    body,
                    f"All {swarm_sum['total']} Swarm worker slice(s) completed; ready for P5 review.",
                )
        return emit(
            {
                "ok": True,
                "run_id": run_id,
                "task": target,
                "summary": swarm_sum,
                "board_path": str(_swarm_board_path(run_dir)),
            },
            args.json,
            code=0,
        )

    return emit({"ok": False, "error": f"Unsupported swarm action: {subaction}"}, args.json, code=2)


def cmd_schema(args: argparse.Namespace) -> int:
    schema = {
        "name": "okf-flow",
        "version": VERSION,
        "okf_version": "0.3",
        "exit_codes": {"0": "ok", "1": "gate_blocked_or_guard_denied", "2": "usage_or_hook_block"},
        "tracks": {"dev": list(DEV_STAGES), "debug": list(DEBUG_STAGES)},
        "risk_levels": list(RISK_LEVELS),
        "gate_types": list(GATE_TYPES),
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
        "builtin_flows": sorted(p.stem for p in FLOWS_DIR.glob("*.toml")) if FLOWS_DIR.exists() else [],
        "commands": [
            "init-profile",
            "init-hooks",
            "setup-brain",
            "flows",
            "doctor",
            "start",
            "status",
            "next",
            "check",
            "verify-spec",
            "advance",
            "promote",
            "finish",
            "clean",
            "projects",
            "board",
            "ui",
            "swarm",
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

    p_flows = sub.add_parser(
        "flows", help="List available flow templates (builtin + project custom) or preview risk routing"
    )
    add_common(p_flows)
    p_flows.add_argument("--show", help="Show detailed step/gate contract for a specific flow ID")
    p_flows.add_argument(
        "--recommend", action="store_true", help="Preview automatic flow selection for --risk level"
    )
    p_flows.add_argument("--risk", choices=list(RISK_LEVELS), help="Risk level (L0/L1/L2/L3)")
    p_flows.add_argument("--track", choices=["dev", "debug"], default="dev")
    p_flows.add_argument("--worktree", help="Git worktree path for SQL diff escalation check")
    p_flows.set_defaults(func=cmd_flows)

    p_doc = sub.add_parser(
        "doctor", help="Pre-flight check required capabilities, CLI binaries, and env vars (redacted)"
    )
    add_common(p_doc)
    p_doc.add_argument("--flow", help="Validate capabilities required by a specific flow ID")
    p_doc.add_argument("--repo-dir", help="Target repo directory (default: flow_root parent)")
    p_doc.set_defaults(func=cmd_doctor)

    p_start = sub.add_parser("start", help="Start a new dev, debug, or custom SOP workflow run")
    add_common(p_start)
    p_start.add_argument("slug", help="Short task slug (e.g. order-timeout)")
    p_start.add_argument("--title", help="Human-readable task title")
    p_start.add_argument("--track", choices=["dev", "debug"], default="dev")
    p_start.add_argument("--flow", help="Explicit flow ID (e.g. development, development-lite, sql-delivery)")
    p_start.add_argument(
        "--risk", choices=list(RISK_LEVELS), help="Risk level (L0/L1/L2/L3) for automatic flow routing"
    )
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

    p_finish = sub.add_parser("finish", help="Explicitly close a run (completed / cancelled / archived)")
    add_common(p_finish)
    p_finish.add_argument("--run", help="Run ID")
    p_finish.add_argument(
        "--status", choices=["completed", "cancelled", "archived"], default="completed", help="Closing status"
    )
    p_finish.add_argument("--reason", help="Optional closeout note")
    p_finish.set_defaults(func=cmd_finish)

    p_clean = sub.add_parser("clean", help="Archive or purge closed/stale runs (dry-run by default)")
    add_common(p_clean)
    p_clean.add_argument("--run", help="Specific Run ID to archive/purge")
    p_clean.add_argument("--closed", action="store_true", help="Select all non-active runs (default)")
    p_clean.add_argument("--older-than-days", type=float, help="Select runs idle for >= N days")
    p_clean.add_argument(
        "--include-active", action="store_true", help="Allow --older-than-days to include active runs"
    )
    p_clean.add_argument("--execute", action="store_true", help="Actually move runs to archive/ (or purge)")
    p_clean.add_argument(
        "--purge", action="store_true", help="Permanently delete instead of moving to archive/"
    )
    p_clean.set_defaults(func=cmd_clean)

    p_proj = sub.add_parser(
        "projects", help="Manage global cross-tool project registry (~/.okf-flow/registry.toml)"
    )
    add_common(p_proj)
    p_proj.add_argument(
        "--registry", help="Registry TOML path (default: $OKF_FLOW_REGISTRY or ~/.okf-flow/registry.toml)"
    )
    p_proj.add_argument(
        "--register", action="store_true", help="Explicitly register --root / current project"
    )
    p_proj.add_argument("--repo-dir", help="Repo directory override when using --register")
    p_proj.add_argument("--unregister", help="Remove a project by name or path")
    p_proj.add_argument(
        "--prune", action="store_true", help="Remove entries whose flow_root no longer exists"
    )
    p_proj.add_argument(
        "--stale-hours", type=float, default=24.0, help="Hours threshold for stuck count (default: 24)"
    )
    p_proj.set_defaults(func=cmd_projects)

    p_board = sub.add_parser(
        "board", help="Cross-project Kanban board (terminal summary + optional single-file HTML snapshot)"
    )
    add_common(p_board)
    p_board.add_argument("--registry", help="Registry TOML path")
    p_board.add_argument(
        "--all-projects",
        action="store_true",
        help="Aggregate all registered projects even when --root is set",
    )
    p_board.add_argument("--project", help="Filter by project name substring")
    p_board.add_argument("--stage", help="Filter by stage (e.g. G3, P5, O1)")
    p_board.add_argument("--include-closed", action="store_true", help="Include completed/cancelled runs")
    p_board.add_argument(
        "--stale-hours", type=float, default=24.0, help="Hours before marking a run stuck (default: 24)"
    )
    p_board.add_argument("--html", help="Export self-contained single-file HTML board to path")
    p_board.add_argument("--open", action="store_true", help="Export HTML board and open in default browser")
    p_board.set_defaults(func=cmd_board)

    p_ui = sub.add_parser(
        "ui",
        help="Start local read-only Web console (127.0.0.1:8765) for Kanban, Config Overview & Doctor",
    )
    add_common(p_ui)
    p_ui.add_argument("--host", default="127.0.0.1", help="Bind host (default: 127.0.0.1)")
    p_ui.add_argument("--port", type=int, default=8765, help="Bind port (default: 8765; 0 for ephemeral)")
    p_ui.add_argument("--registry", help="Registry TOML path")
    p_ui.add_argument(
        "--all-projects",
        action="store_true",
        help="Aggregate all registered projects even when --root is set",
    )
    p_ui.add_argument(
        "--stale-hours", type=float, default=24.0, help="Hours before marking a run stuck (default: 24)"
    )
    p_ui.add_argument("--open", action="store_true", help="Open Web console in default browser")
    p_ui.set_defaults(func=cmd_ui)

    p_swarm = sub.add_parser(
        "swarm",
        help="Host-agnostic multi-worker Swarm blackboard, sharded slices, and worker briefs",
    )
    swarm_sub = p_swarm.add_subparsers(dest="swarm_action", required=True)

    p_sp = swarm_sub.add_parser("plan", help="Scaffold sharded worker slices, board.md, and briefs/*.md")
    add_common(p_sp)
    p_sp.add_argument("--run", help="Run ID")
    p_sp.add_argument(
        "--task",
        action="append",
        help="Worker slice spec `id[:role[:scope]]` (repeatable; roles: author, reviewer, verifier)",
    )
    p_sp.add_argument(
        "--from-spec",
        action="store_true",
        help="Auto-derive slices from profile [[modules]] or AC-xx items in g1-scope.md/g2-spec.md",
    )
    p_sp.add_argument("--with-reviewer", action="store_true", help="Append read-only P5 reviewer slice")
    p_sp.add_argument("--with-verifier", action="store_true", help="Append QA verifier slice")
    p_sp.add_argument("--force", action="store_true", help="Overwrite existing swarm plan for this run")
    p_sp.set_defaults(func=cmd_swarm)

    p_ss = swarm_sub.add_parser("status", help="Show Swarm slice progress and recent blackboard handoffs")
    add_common(p_ss)
    p_ss.add_argument("--run", help="Run ID")
    p_ss.set_defaults(func=cmd_swarm)

    p_sc = swarm_sub.add_parser("claim", help="Atomically claim a worker slice on the shared blackboard")
    add_common(p_sc)
    p_sc.add_argument("task_id", help="Target slice ID")
    p_sc.add_argument("--worker", required=True, help="Worker name (e.g. api-author)")
    p_sc.add_argument("--worktree", help="Optional isolated worktree path")
    p_sc.add_argument("--force", action="store_true", help="Force reclaim an already claimed/done slice")
    p_sc.add_argument("--run", help="Run ID")
    p_sc.set_defaults(func=cmd_swarm)

    p_spost = swarm_sub.add_parser("post", help="Append a handoff, decision, or blocker to swarm/board.md")
    add_common(p_spost)
    p_spost.add_argument("--worker", required=True, help="Worker name")
    p_spost.add_argument("--message", required=True, help="Message body")
    p_spost.add_argument("--kind", choices=list(SWARM_POST_KINDS), default="info")
    p_spost.add_argument("--task", help="Optional related slice ID")
    p_spost.add_argument("--run", help="Run ID")
    p_spost.set_defaults(func=cmd_swarm)

    p_sdone = swarm_sub.add_parser("complete", help="Mark a worker slice done with summary and artifacts")
    add_common(p_sdone)
    p_sdone.add_argument("task_id", help="Completed slice ID")
    p_sdone.add_argument("--worker", required=True, help="Worker name")
    p_sdone.add_argument("--summary", required=True, help="Concise completion summary")
    p_sdone.add_argument("--artifact", action="append", help="Delivered artifact path (repeatable)")
    p_sdone.add_argument("--run", help="Run ID")
    p_sdone.set_defaults(func=cmd_swarm)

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

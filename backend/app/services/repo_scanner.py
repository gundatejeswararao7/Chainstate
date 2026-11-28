from __future__ import annotations

import re
from dataclasses import asdict, dataclass
from typing import Any

RULES: list[tuple[str, re.Pattern[str], str, str, str, str]] = [
    (
        "Unsafe shell execution",
        re.compile(r"\b(os\.system|subprocess\.(?:call|run|Popen)\s*\(.*shell\s*=\s*True)"),
        "critical",
        "User-controlled input reaching a shell command can cause Remote Code Execution (RCE).",
        "Avoid shell=True / os.system; pass an argument list and validate against an allow-list.",
        "CWE-78 / PayloadsAllTheThings Command Injection",
    ),
    (
        "Dynamic code evaluation (eval/exec)",
        re.compile(r"\b(eval|exec)\s*\("),
        "high",
        "Executing dynamic strings allows attackers to run arbitrary code on the server.",
        "Replace eval/exec with safe parsing (e.g., ast.literal_eval or json.loads).",
        "CWE-95",
    ),
    (
        "Potential SQL injection",
        re.compile(r"(SELECT|INSERT|UPDATE|DELETE)\b.*(\+|%s|\{.*\}|f[\"'])", re.I),
        "high",
        "String interpolation in SQL queries can allow attackers to read or modify the database.",
        "Use parameterized queries / prepared statements.",
        "CWE-89 / PayloadsAllTheThings SQL Injection",
    ),
    (
        "Hard-coded AWS access key",
        re.compile(r"AKIA[0-9A-Z]{16}"),
        "critical",
        "Exposed AWS credentials in source code can give attackers full cloud account access.",
        "Revoke the key immediately and use IAM Roles (STS AssumeRole) or Secrets Manager.",
        "CWE-798",
    ),
    (
        "TLS verification disabled",
        re.compile(r"verify\s*=\s*False"),
        "medium",
        "Disabling TLS certificate checks exposes traffic to man-in-the-middle attacks.",
        "Remove verify=False and use valid CA certificates.",
        "CWE-295",
    ),
]


@dataclass
class CodeFinding:
    file_path: str
    line_number: int
    issue: str
    severity: str
    reason: str
    suggested_fix: str
    reference: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def scan_code_text(file_path: str, content: str) -> list[CodeFinding]:
    """Scan source code text line-by-line for common security weaknesses and secrets."""
    findings: list[CodeFinding] = []
    for idx, line in enumerate(content.splitlines(), start=1):
        for issue, pattern, severity, reason, fix, ref in RULES:
            if pattern.search(line):
                findings.append(
                    CodeFinding(
                        file_path=file_path,
                        line_number=idx,
                        issue=issue,
                        severity=severity,
                        reason=reason,
                        suggested_fix=fix,
                        reference=ref,
                    )
                )
    return findings

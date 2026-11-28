from __future__ import annotations

import io
import json
import re
import shutil
import subprocess
import tempfile
import zipfile
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from backend.app.services.waf_engine import WAFEngine

SCAN_EXTENSIONS = {
    ".py", ".js", ".ts", ".jsx", ".tsx", ".java", ".go", ".php", ".rb", ".env", ".yml", ".yaml", ".json"
}

RULES: list[tuple[str, re.Pattern[str], str, str, str, str]] = [
    (
        "Unsafe shell execution (RCE)",
        re.compile(r"\b(os\.system|subprocess\.(?:call|run|Popen)\s*\(.*shell\s*=\s*True|child_process\.exec\s*\()"),
        "critical",
        "User-controlled input reaching a shell command can cause Remote Code Execution (RCE).",
        "Avoid shell=True / os.system / exec(); pass an argument list and validate against an allow-list.",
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
        "String interpolation in SQL queries can allow attackers to leak or modify the database.",
        "Use parameterized queries / prepared statements.",
        "CWE-89 / PayloadsAllTheThings SQL Injection",
    ),
    (
        "Unescaped HTML / XSS sink",
        re.compile(r"(dangerouslySetInnerHTML|\.innerHTML\s*=|document\.write\s*\(|render_template_string\s*\()"),
        "medium",
        "Unescaped user input rendered in HTML/templates can lead to Cross-Site Scripting (XSS) and session theft.",
        "Escape output, use safe templating, and add a strict Content Security Policy.",
        "CWE-79 / PayloadsAllTheThings XSS Injection",
    ),
    (
        "Unsafe deserialization",
        re.compile(r"\b(pickle\.loads|yaml\.load\s*\(|marshal\.loads)\b"),
        "high",
        "Deserializing untrusted data can execute arbitrary code.",
        "Use json.loads or yaml.safe_load instead.",
        "CWE-502",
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
        "Hard-coded secret / API key",
        re.compile(r"(?i)(password|secret_key|api_key|token)\s*=\s*[\"'][^\"']{8,}[\"']"),
        "high",
        "Hard-coded credentials in source files can be leaked via repository access or logs.",
        "Move secrets to environment variables or AWS Secrets Manager.",
        "CWE-798",
    ),
    (
        "TLS verification disabled",
        re.compile(r"verify\s*=\s*False|rejectUnauthorized\s*:\s*false"),
        "medium",
        "Disabling TLS certificate checks exposes traffic to man-in-the-middle attacks.",
        "Remove verify=False and use valid CA certificates.",
        "CWE-295",
    ),
    (
        "Insecure wildcard CORS",
        re.compile(r"allow_origins\s*=\s*\[\s*[\"']\*[\"']\s*\]|Access-Control-Allow-Origin.*\*"),
        "medium",
        "Wildcard CORS allows any external website to make authenticated requests if credentials are enabled.",
        "Restrict allow_origins to explicit trusted frontend domains.",
        "CWE-942",
    ),
    (
        "Suspicious backdoor / hidden admin route",
        re.compile(r"(?i)(/backdoor|/hidden_admin|shell_exec|base64_decode\s*\(\s*\$_(GET|POST|REQUEST))"),
        "critical",
        "Pattern resembles a hidden backdoor or web shell.",
        "Remove the suspicious route/code immediately and rotate all credentials.",
        "CWE-506",
    ),
]

KNOWN_VULN_PACKAGES: dict[str, tuple[str, str, str]] = {
    "lodash": ("4.17.21", "high", "Known prototype pollution CVEs in lodash < 4.17.21 (CVE-2021-23337)."),
    "pyyaml": ("5.4", "high", "Arbitrary code execution in PyYAML < 5.4 (CVE-2020-14343)."),
    "urllib3": ("1.26.18", "medium", "Known header/redirect CVEs in older urllib3 releases."),
    "pillow": ("10.2.0", "high", "Known buffer overflow / DoS CVEs in older Pillow versions."),
    "requests": ("2.31.0", "medium", "Proxy-Authorization header leak in older requests versions."),
}


@dataclass
class CodeFinding:
    file_path: str
    line_number: int
    issue: str
    severity: str
    reason: str
    suggested_fix: str
    reference: str
    ml_confidence: float = 0.85

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _score_with_waf(waf: WAFEngine | None, line: str) -> float:
    if waf is None or not waf.is_ready:
        return 0.85
    try:
        return max(0.5, waf.inspect(line).confidence)
    except Exception:
        return 0.85


def scan_code_text(
    file_path: str,
    content: str,
    waf: WAFEngine | None = None,
) -> list[CodeFinding]:
    """Scan source code text line-by-line for security weaknesses, secrets, and backdoors."""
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
                        ml_confidence=round(_score_with_waf(waf, line), 4),
                    )
                )
    return findings


def scan_dependencies(file_path: str, content: str) -> list[CodeFinding]:
    """Check requirements.txt and package.json for known vulnerable dependency versions."""
    findings: list[CodeFinding] = []
    name_lower = Path(file_path).name.lower()

    if name_lower == "requirements.txt":
        for idx, raw in enumerate(content.splitlines(), start=1):
            line = raw.strip()
            if not line or line.startswith("#"):
                continue
            pkg = re.split(r"[=<>!~]", line)[0].strip().lower()
            if pkg in KNOWN_VULN_PACKAGES and "==" in line:
                fixed_ver, sev, reason = KNOWN_VULN_PACKAGES[pkg]
                cur_ver = line.split("==", 1)[1].strip()
                if cur_ver < fixed_ver:
                    findings.append(
                        CodeFinding(
                            file_path=file_path,
                            line_number=idx,
                            issue=f"Vulnerable dependency: {pkg}=={cur_ver}",
                            severity=sev,
                            reason=reason,
                            suggested_fix=f"Upgrade {pkg} to >= {fixed_ver}.",
                            reference="NVD / CVE",
                            ml_confidence=0.95,
                        )
                    )
    elif name_lower == "package.json":
        try:
            data = json.loads(content)
        except json.JSONDecodeError:
            return findings
        deps = {**data.get("dependencies", {}), **data.get("devDependencies", {})}
        for pkg, ver in deps.items():
            pkg_l = pkg.lower()
            if pkg_l in KNOWN_VULN_PACKAGES:
                fixed_ver, sev, reason = KNOWN_VULN_PACKAGES[pkg_l]
                clean_ver = re.sub(r"^[\^~>=< ]+", "", str(ver))
                if clean_ver and clean_ver < fixed_ver:
                    findings.append(
                        CodeFinding(
                            file_path=file_path,
                            line_number=1,
                            issue=f"Vulnerable npm package: {pkg}@{ver}",
                            severity=sev,
                            reason=reason,
                            suggested_fix=f"Upgrade {pkg} to >= {fixed_ver}.",
                            reference="NVD / GitHub Advisory",
                            ml_confidence=0.95,
                        )
                    )
    return findings


def scan_directory(root_dir: Path, waf: WAFEngine | None = None) -> list[CodeFinding]:
    """Recursively scan a directory of source files and dependency manifests."""
    all_findings: list[CodeFinding] = []
    for path in root_dir.rglob("*"):
        if not path.is_file():
            continue
        if any(part in {".git", "node_modules", ".venv", "venv", "__pycache__"} for part in path.parts):
            continue
        rel = str(path.relative_to(root_dir)).replace("\\", "/")
        if path.name.lower() in {"requirements.txt", "package.json"}:
            text = path.read_text(encoding="utf-8", errors="ignore")
            all_findings.extend(scan_dependencies(rel, text))
        elif path.suffix.lower() in SCAN_EXTENSIONS and path.stat().st_size <= 512_000:
            text = path.read_text(encoding="utf-8", errors="ignore")
            all_findings.extend(scan_code_text(rel, text, waf=waf))
    return all_findings


def scan_zip_bytes(zip_bytes: bytes, waf: WAFEngine | None = None) -> list[CodeFinding]:
    """Extract ZIP into an isolated temp directory, scan it, and clean up immediately."""
    tmp_dir = Path(tempfile.mkdtemp(prefix="chainstate_zip_"))
    try:
        with zipfile.ZipFile(io.BytesIO(zip_bytes)) as zf:
            zf.extractall(tmp_dir)
        return scan_directory(tmp_dir, waf=waf)
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


def scan_github_repo(repo_full_name: str, branch: str = "main", waf: WAFEngine | None = None) -> list[CodeFinding]:
    """Shallow-clone a GitHub repository into a temp directory, scan it, and delete it."""
    tmp_dir = Path(tempfile.mkdtemp(prefix="chainstate_gh_"))
    try:
        url = f"https://github.com/{repo_full_name}.git"
        subprocess.run(
            ["git", "clone", "--depth", "1", "--branch", branch, url, str(tmp_dir)],
            check=True,
            capture_output=True,
            text=True,
        )
        return scan_directory(tmp_dir, waf=waf)
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)

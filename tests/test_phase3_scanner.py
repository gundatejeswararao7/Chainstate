from __future__ import annotations

import io
import zipfile
from pathlib import Path

from backend.app.api.projects import FixDecisionRequest, QuickScanRequest, decide_scan_fixes, quick_code_scan
from backend.app.services.repo_scanner import scan_dependencies, scan_zip_bytes
from backend.app.services.scan_report import generate_scan_html_report


def test_zip_scanner_and_dependency_audit() -> None:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("app/routes.py", "os.system(cmd)\n")
        zf.writestr("requirements.txt", "pyyaml==5.3\n")
        zf.writestr("package.json", '{"dependencies": {"lodash": "4.17.15"}}')

    findings = scan_zip_bytes(buf.getvalue())
    issues = [f.issue for f in findings]
    assert any("Unsafe shell execution" in i for i in issues)
    assert any("pyyaml==5.3" in i for i in issues)
    assert any("lodash@4.17.15" in i for i in issues)

    dep_findings = scan_dependencies("requirements.txt", "requests==2.25.0\n")
    assert len(dep_findings) == 1


def test_scan_report_and_fix_decision(tmp_path: Path) -> None:
    scan = quick_code_scan(
        QuickScanRequest(
            project_name="DemoApp",
            file_path="server.py",
            code="eval(user_data)\n",
        )
    )
    assert scan["findings_count"] >= 1
    assert scan["prompt_next"] == "Close these backdoors and fix these issues?"

    out_html = tmp_path / "scan_report.html"
    generate_scan_html_report(scan, out_html)
    assert out_html.exists()
    html = out_html.read_text(encoding="utf-8")
    assert "DemoApp" in html
    assert "Close these backdoors and fix these issues?" in html

    decision = decide_scan_fixes(scan["id"], FixDecisionRequest(approved=True))
    assert decision["approved"] is True
    assert decision["fix_status"] == "approved_and_queued"

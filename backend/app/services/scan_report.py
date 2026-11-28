from __future__ import annotations

from pathlib import Path
from typing import Any

from jinja2 import Template

SCAN_REPORT_TEMPLATE = Template(
    """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <title>ChainState Vulnerability Scan Report — {{ scan.project_name }}</title>
  <style>
    body { font-family: system-ui, -apple-system, sans-serif; margin: 32px; color: #1f2937; background: #f8fafc; }
    .card { background: #fff; border: 1px solid #e2e8f0; border-radius: 8px; padding: 20px; margin-bottom: 20px; }
    table { width: 100%; border-collapse: collapse; font-size: 14px; }
    th, td { border: 1px solid #e2e8f0; padding: 10px; text-align: left; vertical-align: top; }
    th { background: #f1f5f9; }
    .badge { padding: 3px 8px; border-radius: 4px; font-weight: 600; font-size: 12px; text-transform: uppercase; }
    .critical { background: #fee2e2; color: #991b1b; }
    .high { background: #ffedd5; color: #9a3412; }
    .medium { background: #fef9c3; color: #854d0e; }
    .low { background: #e0f2fe; color: #075985; }
  </style>
</head>
<body>
  <h1>ChainState — Vulnerability &amp; Code Security Report</h1>
  <div class="card">
    <p><strong>Project:</strong> {{ scan.project_name }} |
       <strong>Scan ID:</strong> {{ scan.id }} |
       <strong>Trigger:</strong> {{ scan.trigger_type }} |
       <strong>Total Findings:</strong> {{ scan.findings_count }}</p>
    <p><em>Scanner did not modify any source files. Review findings below before approving fixes.</em></p>
  </div>

  <div class="card">
    <h2>Findings</h2>
    {% if scan.findings_count == 0 %}
      <p style="color:#16a34a;font-weight:600;">No vulnerabilities or backdoors detected.</p>
    {% else %}
    <table>
      <thead>
        <tr>
          <th>#</th><th>File : Line</th><th>Issue</th><th>Why It Is Dangerous</th>
          <th>Severity</th><th>ML Confidence</th><th>Reference</th><th>Suggested Fix</th>
        </tr>
      </thead>
      <tbody>
        {% for f in scan.findings %}
        <tr>
          <td>{{ loop.index }}</td>
          <td><code>{{ f.file_path }} : {{ f.line_number }}</code></td>
          <td><strong>{{ f.issue }}</strong></td>
          <td>{{ f.reason }}</td>
          <td><span class="badge {{ f.severity }}">{{ f.severity }}</span></td>
          <td>{{ f.ml_confidence }}</td>
          <td>{{ f.reference }}</td>
          <td>{{ f.suggested_fix }}</td>
        </tr>
        {% endfor %}
      </tbody>
    </table>
    <p style="margin-top:16px;font-weight:600;">Next Step: Close these backdoors and fix these issues? (Yes / No)</p>
    {% endif %}
  </div>
</body>
</html>
"""
)


def generate_scan_html_report(scan: dict[str, Any], output_html: Path) -> Path:
    """Render a client-facing HTML Vulnerability Report for a completed scan."""
    html = SCAN_REPORT_TEMPLATE.render(scan=scan)
    output_html.parent.mkdir(parents=True, exist_ok=True)
    output_html.write_text(html, encoding="utf-8")
    return output_html

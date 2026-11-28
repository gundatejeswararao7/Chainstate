from __future__ import annotations

import base64
import io
from pathlib import Path
from typing import Any

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from jinja2 import Template

REPORT_HTML_TEMPLATE = Template(
    """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <title>ChainState AutoML Model Justification Report</title>
  <style>
    body { font-family: system-ui, -apple-system, sans-serif; margin: 32px; color: #1f2937; background: #f9fafb; }
    h1, h2 { color: #111827; }
    .card { background: #fff; border: 1px solid #e5e7eb; border-radius: 8px; padding: 20px; margin-bottom: 24px; }
    table { width: 100%; border-collapse: collapse; margin-top: 12px; font-size: 14px; }
    th, td { border: 1px solid #e5e7eb; padding: 8px 10px; text-align: left; }
    th { background: #f3f4f6; }
    .selected { background: #ecfdf5; font-weight: 600; }
    .runner { background: #eff6ff; }
    .charts { display: grid; grid-template-columns: repeat(auto-fit, minmax(320px, 1fr)); gap: 16px; }
    img { max-width: 100%; border: 1px solid #e5e7eb; border-radius: 6px; }
  </style>
</head>
<body>
  <h1>ChainState — AutoML Model Justification Report</h1>
  <div class="card">
    <p><strong>Learning Mode Selected:</strong> {{ summary.learning_mode }} |
       <strong>Total Samples:</strong> {{ summary.dataset_rows }}
       (Attack: {{ summary.attack_rows }}, Benign: {{ summary.benign_rows }})</p>
    <p><strong>Selected Supervised WAF Model:</strong> {{ summary.winner_supervised }} |
       <strong>Selected Zero-Day Unsupervised Model:</strong> {{ summary.winner_unsupervised }} |
       <strong>Selected Semi-Supervised Model:</strong> {{ summary.winner_semi_supervised }}</p>
  </div>

  <div class="card">
    <h2>Supervised Candidate Comparison (Known Attacks)</h2>
    <table>
      <thead>
        <tr>
          <th>Model</th><th>Accuracy</th><th>Precision</th><th>Recall</th>
          <th>F1</th><th>ROC-AUC</th><th>FPR</th><th>Latency (ms)</th><th>Score</th><th>Verdict &amp; Reason</th>
        </tr>
      </thead>
      <tbody>
        {% for r in summary.supervised_results %}
        <tr class="{% if r.verdict == 'Selected' %}selected{% elif r.verdict == 'Runner-up' %}runner{% endif %}">
          <td>{{ r.name }}</td><td>{{ r.accuracy }}</td><td>{{ r.precision }}</td>
          <td>{{ r.recall }}</td><td>{{ r.f1 }}</td><td>{{ r.roc_auc }}</td>
          <td>{{ r.fpr }}</td><td>{{ r.latency_ms }}</td><td>{{ r.final_score }}</td>
          <td><strong>{{ r.verdict }}</strong> — {{ r.reason }}</td>
        </tr>
        {% endfor %}
      </tbody>
    </table>
  </div>

  <div class="card">
    <h2>Unsupervised Candidate Comparison (Zero-Day Anomaly Detection)</h2>
    <table>
      <thead>
        <tr>
          <th>Model</th><th>Accuracy</th><th>Precision</th><th>Recall</th>
          <th>F1</th><th>FPR</th><th>Latency (ms)</th><th>Score</th><th>Verdict &amp; Reason</th>
        </tr>
      </thead>
      <tbody>
        {% for r in summary.unsupervised_results %}
        <tr class="{% if r.verdict == 'Selected' %}selected{% elif r.verdict == 'Runner-up' %}runner{% endif %}">
          <td>{{ r.name }}</td><td>{{ r.accuracy }}</td><td>{{ r.precision }}</td>
          <td>{{ r.recall }}</td><td>{{ r.f1 }}</td><td>{{ r.fpr }}</td>
          <td>{{ r.latency_ms }}</td><td>{{ r.final_score }}</td>
          <td><strong>{{ r.verdict }}</strong> — {{ r.reason }}</td>
        </tr>
        {% endfor %}
      </tbody>
    </table>
  </div>

  <div class="card">
    <h2>Semi-Supervised Candidate Comparison (20% Labeled + 80% Unlabeled)</h2>
    <table>
      <thead>
        <tr>
          <th>Model</th><th>Accuracy</th><th>Precision</th><th>Recall</th>
          <th>F1</th><th>ROC-AUC</th><th>FPR</th><th>Latency (ms)</th><th>Score</th><th>Verdict &amp; Reason</th>
        </tr>
      </thead>
      <tbody>
        {% for r in summary.semi_supervised_results %}
        <tr class="{% if r.verdict == 'Selected' %}selected{% elif r.verdict == 'Runner-up' %}runner{% endif %}">
          <td>{{ r.name }}</td><td>{{ r.accuracy }}</td><td>{{ r.precision }}</td>
          <td>{{ r.recall }}</td><td>{{ r.f1 }}</td><td>{{ r.roc_auc }}</td>
          <td>{{ r.fpr }}</td><td>{{ r.latency_ms }}</td><td>{{ r.final_score }}</td>
          <td><strong>{{ r.verdict }}</strong> — {{ r.reason }}</td>
        </tr>
        {% endfor %}
      </tbody>
    </table>
  </div>

  <div class="card">
    <h2>Visual Diagnostics</h2>
    <div class="charts">
      <div><img src="data:image/png;base64,{{ charts.bar_b64 }}" alt="Model Scores" /></div>
      <div><img src="data:image/png;base64,{{ charts.cm_b64 }}" alt="Confusion Matrix" /></div>
      <div><img src="data:image/png;base64,{{ charts.roc_b64 }}" alt="ROC Curve" /></div>
    </div>
  </div>
</body>
</html>
"""
)


def _fig_to_b64(fig: plt.Figure) -> str:
    buf = io.BytesIO()
    fig.savefig(buf, format="png", bbox_inches="tight", dpi=120)
    plt.close(fig)
    return base64.b64encode(buf.getvalue()).decode("ascii")


def generate_justification_report(summary: dict[str, Any], output_html: Path) -> Path:
    """Render HTML Model Justification Report with comparison tables and charts."""
    sup = summary["supervised_results"]
    names = [r["name"] for r in sup]
    scores = [r["final_score"] for r in sup]

    fig1, ax1 = plt.subplots(figsize=(6, 4))
    ax1.barh(names[::-1], scores[::-1], color="#2563eb")
    ax1.set_xlim(0, 1.05)
    ax1.set_title("Supervised WAF Model Weighted Score")
    ax1.set_xlabel("Weighted Score")
    bar_b64 = _fig_to_b64(fig1)

    cm = np.asarray(summary["winner_confusion_matrix"])
    fig2, ax2 = plt.subplots(figsize=(4.5, 4))
    ax2.imshow(cm, cmap="Blues")
    ax2.set_title(f"Confusion Matrix ({summary['winner_supervised']})")
    ax2.set_xticks([0, 1], labels=["Benign", "Attack"])
    ax2.set_yticks([0, 1], labels=["Benign", "Attack"])
    for i in range(2):
        for j in range(2):
            ax2.text(j, i, str(cm[i, j]), ha="center", va="center", color="black")
    cm_b64 = _fig_to_b64(fig2)

    roc = summary["winner_roc"]
    fig3, ax3 = plt.subplots(figsize=(4.5, 4))
    ax3.plot(roc["fpr"], roc["tpr"], label=summary["winner_supervised"], color="#16a34a")
    ax3.plot([0, 1], [0, 1], "--", color="#9ca3af")
    ax3.set_title("ROC Curve (Selected Winner)")
    ax3.set_xlabel("False Positive Rate")
    ax3.set_ylabel("True Positive Rate")
    ax3.legend()
    roc_b64 = _fig_to_b64(fig3)

    html = REPORT_HTML_TEMPLATE.render(
        summary=summary,
        charts={"bar_b64": bar_b64, "cm_b64": cm_b64, "roc_b64": roc_b64},
    )
    output_html.parent.mkdir(parents=True, exist_ok=True)
    output_html.write_text(html, encoding="utf-8")
    return output_html

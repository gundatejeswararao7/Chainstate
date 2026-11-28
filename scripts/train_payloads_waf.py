from __future__ import annotations

import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[1]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from backend.app.core.config import settings
from ml.automl.engine import AutoMLEngine
from ml.automl.report import generate_justification_report
from ml.datasets.payloads_loader import build_waf_dataset


def main() -> None:
    raw_dir = settings.data_dir / "raw" / "PayloadsAllTheThings"
    out_csv = settings.data_dir / "processed" / "waf_dataset.csv"
    report_html = settings.reports_dir / "waf_model_justification.html"

    print("[1/3] Syncing & parsing PayloadsAllTheThings...")
    df = build_waf_dataset(raw_dir, out_csv, clone_if_missing=True, max_per_category=1200)
    print(f"      Dataset built: {len(df)} rows -> {out_csv}")

    print("[2/3] Running AutoML (Supervised + Unsupervised)...")
    summary = AutoMLEngine().train_and_select(df, settings.models_dir)
    print(f"      Supervised Winner:   {summary['winner_supervised']}")
    print(f"      Unsupervised Winner: {summary['winner_unsupervised']}")

    print("[3/3] Generating Model Justification Report...")
    generate_justification_report(summary, report_html)
    print(f"      Report saved -> {report_html}")


if __name__ == "__main__":
    main()

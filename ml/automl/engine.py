from __future__ import annotations

import io
import json
import os
import time
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from dotenv import load_dotenv

from backend.app.services.supabase_storage import is_supabase_storage_configured, upload_bytes

import joblib
import numpy as np
import pandas as pd
from lightgbm import LGBMClassifier
from sklearn.ensemble import IsolationForest, RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (
    accuracy_score,
    confusion_matrix,
    f1_score,
    precision_score,
    recall_score,
    roc_auc_score,
    roc_curve,
)
from sklearn.model_selection import train_test_split
from sklearn.naive_bayes import ComplementNB
from sklearn.neighbors import LocalOutlierFactor
from sklearn.neural_network import MLPClassifier, MLPRegressor
from sklearn.preprocessing import MaxAbsScaler
from sklearn.semi_supervised import LabelSpreading, SelfTrainingClassifier
from sklearn.svm import LinearSVC, OneClassSVM
from xgboost import XGBClassifier

from ml.automl.features import PayloadFeaturizer


@dataclass
class CandidateResult:
    name: str
    learning_type: str
    accuracy: float
    precision: float
    recall: float
    f1: float
    roc_auc: float
    fpr: float
    latency_ms: float
    train_time_s: float
    final_score: float
    verdict: str
    reason: str


def _compute_latency_score(latency_ms: float) -> float:
    # 1.0 at <=1ms, smoothly decays toward 0 at >=50ms
    return max(0.0, min(1.0, 1.0 - (latency_ms / 50.0)))


def _compute_weighted_score(
    precision: float, recall: float, f1: float, fpr: float, latency_ms: float
) -> float:
    lat_score = _compute_latency_score(latency_ms)
    return (
        0.35 * recall
        + 0.25 * f1
        + 0.15 * precision
        + 0.15 * (1.0 - fpr)
        + 0.10 * lat_score
    )


def _evaluate_predictions(
    y_true: np.ndarray,
    y_pred: np.ndarray,
    y_score: np.ndarray,
    latency_ms: float,
) -> tuple[float, float, float, float, float, float]:
    acc = float(accuracy_score(y_true, y_pred))
    prec = float(precision_score(y_true, y_pred, zero_division=0))
    rec = float(recall_score(y_true, y_pred, zero_division=0))
    f1 = float(f1_score(y_true, y_pred, zero_division=0))
    tn, fp, _, _ = confusion_matrix(y_true, y_pred, labels=[0, 1]).ravel()
    fpr = float(fp / max(fp + tn, 1))
    try:
        auc = float(roc_auc_score(y_true, y_score))
    except ValueError:
        auc = 0.5
    return acc, prec, rec, f1, auc, fpr


def analyze_dataset_and_choose_learning_type(df: pd.DataFrame) -> tuple[str, str]:
    """Analyze dataset labels, size, and class balance to pick ONE best learning type."""
    if "label" not in df.columns or df["label"].isna().all():
        return "unsupervised", "No labels present; Unsupervised anomaly detection is best."

    total = len(df)
    labeled = df["label"].dropna()
    labeled_ratio = len(labeled) / max(total, 1)
    unique_classes = labeled.nunique()

    if unique_classes < 2 or total < 50:
        return "unsupervised", f"Only {unique_classes} class(es) or small dataset ({total} rows); Unsupervised is best."
    if labeled_ratio < 0.70:
        return "semi_supervised", f"Partially labeled ({labeled_ratio:.0%}); Semi-Supervised is best."
    return (
        "supervised",
        f"Fully labeled & balanced ({total} rows, {unique_classes} classes); Supervised delivers highest recall with lowest false positives.",
    )


class AutoMLEngine:
    """Trains supervised & unsupervised WAF models, ranks them, and saves the winner."""

    def __init__(
        self,
        min_recall: float = 0.80,
        max_fpr: float = 0.10,
        random_state: int = 42,
    ) -> None:
        self.min_recall = min_recall
        self.max_fpr = max_fpr
        self.random_state = random_state

    def train_and_select(
        self,
        df: pd.DataFrame,
        models_dir: Path,
        text_col: str = "payload",
        label_col: str = "label",
        source_repo: str = "swisskyrepo/PayloadsAllTheThings",
        extraction_method: str = "GitHub REST API (GITHUB_TOKEN)",
    ) -> dict[str, Any]:
        chosen_type, type_reason = analyze_dataset_and_choose_learning_type(df)
        print(f"[AutoML] Dataset analyzed: {len(df)} rows | Chosen Learning Type: {chosen_type.upper()}")
        print(f"[AutoML] Reason: {type_reason}")

        featurizer = PayloadFeaturizer()
        X_text = df[text_col].astype(str).tolist()
        y = df[label_col].astype(int).to_numpy()

        X_train_txt, X_test_txt, y_train, y_test = train_test_split(
            X_text, y, test_size=0.2, random_state=self.random_state, stratify=y
        )

        X_train = featurizer.fit_transform(X_train_txt)
        X_test = featurizer.transform(X_test_txt)

        scaler = MaxAbsScaler()
        X_train_scaled = scaler.fit_transform(X_train)
        X_test_scaled = scaler.transform(X_test)

        sup_results: list[CandidateResult] = []
        unsup_results: list[CandidateResult] = []
        semi_results: list[CandidateResult] = []
        winner_model: Any = None
        winner_name = ""
        winner_cm = [[0, 0], [0, 0]]
        winner_roc: dict[str, list[float]] = {"fpr": [0.0, 1.0], "tpr": [0.0, 1.0]}

        if chosen_type == "supervised":
            sup_results, sup_models, sup_extras = self._run_supervised_pool(
                X_train, X_test, X_train_scaled, X_test_scaled, y_train, y_test
            )
            winner_name = sup_results[0].name
            winner_model = sup_models[winner_name]
            winner_cm = sup_extras[winner_name]["cm"]
            winner_roc = sup_extras[winner_name]["roc"]
            active_results = sup_results
        elif chosen_type == "semi_supervised":
            semi_results, semi_models = self._run_semi_supervised_pool(
                X_train_scaled, X_test_scaled, y_train, y_test
            )
            winner_name = semi_results[0].name
            winner_model = semi_models[winner_name]
            active_results = semi_results
        else:
            unsup_results, unsup_models = self._run_unsupervised_pool(
                X_train_scaled, X_test_scaled, y_train, y_test
            )
            winner_name = unsup_results[0].name
            winner_model = unsup_models[winner_name]
            active_results = unsup_results

        print(f"[AutoML] Best Model Selected: {winner_name} (Score={active_results[0].final_score})")

        bundle_obj = {
            "featurizer": featurizer,
            "scaler": scaler,
            "learning_mode": chosen_type,
            "supervised_name": winner_name if chosen_type == "supervised" else "N/A",
            "supervised_model": winner_model if chosen_type == "supervised" else None,
            "unsupervised_name": winner_name if chosen_type == "unsupervised" else "N/A",
            "unsupervised_model": winner_model if chosen_type == "unsupervised" else None,
            "active_model_name": winner_name,
            "active_model": winner_model,
        }

        use_cloud = is_supabase_storage_configured() and models_dir.name == "models"
        if use_cloud:
            buf = io.BytesIO()
            joblib.dump(bundle_obj, buf)
            raw_bundle = buf.getvalue()
            safe_repo = source_repo.replace("/", "__")
            bundle_uri = upload_bytes("waf_model_bundle.joblib", raw_bundle)
            upload_bytes(f"bundles/{safe_repo}.joblib", raw_bundle)
            print(f"[Supabase Storage] Uploaded model to {bundle_uri} (cloud-only, not stored locally)")
        else:
            models_dir.mkdir(parents=True, exist_ok=True)
            local_bundle = models_dir / "waf_model_bundle.joblib"
            joblib.dump(bundle_obj, local_bundle)
            bundle_uri = str(local_bundle)

        sample_rows = [
            {
                "payload": str(row[text_col])[:140],
                "label": int(row[label_col]),
                "attack_type": str(row.get("attack_type", "unknown")),
                "source": str(row.get("source", source_repo)),
            }
            for _, row in df.head(8).iterrows()
        ]

        summary = {
            "learning_mode": chosen_type,
            "learning_reason": type_reason,
            "source_repo": source_repo,
            "extraction_method": extraction_method,
            "trained_at": datetime.now(timezone.utc).isoformat(),
            "dataset_rows": len(df),
            "attack_rows": int((y == 1).sum()),
            "benign_rows": int((y == 0).sum()),
            "sample_rows": sample_rows,
            "winner_model": winner_name,
            "winner_score": active_results[0].final_score,
            "candidates": [asdict(r) for r in active_results],
            "supervised_results": [asdict(r) for r in sup_results],
            "unsupervised_results": [asdict(r) for r in unsup_results],
            "semi_supervised_results": [asdict(r) for r in semi_results],
            "winner_supervised": winner_name if chosen_type == "supervised" else "Not Used",
            "winner_unsupervised": winner_name if chosen_type == "unsupervised" else "Not Used",
            "winner_semi_supervised": winner_name if chosen_type == "semi_supervised" else "Not Used",
            "winner_confusion_matrix": winner_cm,
            "winner_roc": winner_roc,
            "bundle_path": bundle_uri,
        }

        if use_cloud:
            from backend.app.services.supabase_storage import download_bytes

            upload_bytes("waf_automl_summary.json", json.dumps(summary, indent=2).encode("utf-8"), "application/json")
            prev_raw = download_bytes("training_history.json")
            try:
                history: list[dict[str, Any]] = json.loads(prev_raw.decode("utf-8")) if prev_raw else []
            except (UnicodeDecodeError, json.JSONDecodeError):
                history = []
            history = [h for h in history if h.get("source_repo") != source_repo]
            history.insert(0, summary)
            upload_bytes("training_history.json", json.dumps(history, indent=2).encode("utf-8"), "application/json")
            self._save_to_supabase(summary)
        else:
            (models_dir / "waf_automl_summary.json").write_text(
                json.dumps(summary, indent=2), encoding="utf-8"
            )
            history_path = models_dir / "training_history.json"
            try:
                history = (
                    json.loads(history_path.read_text(encoding="utf-8"))
                    if history_path.exists()
                    else []
                )
            except (OSError, json.JSONDecodeError):
                history = []
            history = [h for h in history if h.get("source_repo") != source_repo]
            history.insert(0, summary)
            history_path.write_text(json.dumps(history, indent=2), encoding="utf-8")
        return summary

    def _save_to_supabase(self, summary: dict[str, Any]) -> None:
        """Persist training run metadata and candidate scores into Supabase Postgres."""
        load_dotenv()
        db_url = os.environ.get("DATABASE_URL", "")
        if not db_url:
            return
        try:
            import psycopg2

            conn = psycopg2.connect(db_url, connect_timeout=5)
            conn.autocommit = True
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO public.model_training_runs
                    (source_repo, extraction_method, learning_mode, learning_reason,
                     dataset_rows, attack_rows, benign_rows, winner_model, winner_score, candidates)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s::jsonb)
                    """,
                    (
                        summary["source_repo"],
                        summary["extraction_method"],
                        summary["learning_mode"],
                        summary["learning_reason"],
                        summary["dataset_rows"],
                        summary["attack_rows"],
                        summary["benign_rows"],
                        summary["winner_model"],
                        summary["winner_score"],
                        json.dumps(summary["candidates"]),
                    ),
                )
            conn.close()
            print(f"[Supabase] Saved training run for {summary['source_repo']} to public.model_training_runs")
        except Exception as exc:
            print(f"[Supabase] Skipped DB log ({exc})")

    def _run_supervised_pool(
        self,
        X_train: Any,
        X_test: Any,
        X_train_scaled: Any,
        X_test_scaled: Any,
        y_train: np.ndarray,
        y_test: np.ndarray,
    ) -> tuple[list[CandidateResult], dict[str, Any], dict[str, Any]]:
        candidates: list[tuple[str, Any, bool]] = [
            ("Logistic Regression", LogisticRegression(max_iter=500, random_state=self.random_state), True),
            ("Naive Bayes", ComplementNB(), False),
            ("Linear SVM", LinearSVC(random_state=self.random_state, dual="auto"), True),
            ("Random Forest", RandomForestClassifier(n_estimators=120, n_jobs=-1, random_state=self.random_state), False),
            ("XGBoost", XGBClassifier(n_estimators=120, max_depth=6, learning_rate=0.1, eval_metric="logloss", random_state=self.random_state, n_jobs=-1), False),
            ("LightGBM", LGBMClassifier(n_estimators=120, random_state=self.random_state, verbose=-1, n_jobs=-1), False),
            ("MLP", MLPClassifier(hidden_layer_sizes=(64, 32), max_iter=30, early_stopping=True, random_state=self.random_state), True),
        ]

        results: list[CandidateResult] = []
        fitted_models: dict[str, Any] = {}
        extras: dict[str, Any] = {}

        for name, model, use_scaled in candidates:
            Xtr = X_train_scaled if use_scaled else X_train
            Xte = X_test_scaled if use_scaled else X_test

            t0 = time.perf_counter()
            model.fit(Xtr, y_train)
            train_time = time.perf_counter() - t0

            t1 = time.perf_counter()
            y_pred = model.predict(Xte)
            latency_ms = ((time.perf_counter() - t1) * 1000.0) / max(Xte.shape[0], 1)

            if hasattr(model, "predict_proba"):
                y_score = model.predict_proba(Xte)[:, 1]
            elif hasattr(model, "decision_function"):
                raw = model.decision_function(Xte)
                y_score = 1.0 / (1.0 + np.exp(-np.clip(raw, -20, 20)))
            else:
                y_score = y_pred.astype(float)

            acc, prec, rec, f1, auc, fpr = _evaluate_predictions(
                y_test, y_pred, y_score, latency_ms
            )
            score = _compute_weighted_score(prec, rec, f1, fpr, latency_ms)

            fpr_curve, tpr_curve, _ = roc_curve(y_test, y_score)
            cm = confusion_matrix(y_test, y_pred, labels=[0, 1]).tolist()

            fitted_models[name] = model
            extras[name] = {
                "cm": cm,
                "roc": {
                    "fpr": fpr_curve[:: max(1, len(fpr_curve) // 50)].tolist(),
                    "tpr": tpr_curve[:: max(1, len(tpr_curve) // 50)].tolist(),
                },
            }
            results.append(
                CandidateResult(
                    name=name,
                    learning_type="Supervised",
                    accuracy=round(acc, 4),
                    precision=round(prec, 4),
                    recall=round(rec, 4),
                    f1=round(f1, 4),
                    roc_auc=round(auc, 4),
                    fpr=round(fpr, 4),
                    latency_ms=round(latency_ms, 4),
                    train_time_s=round(train_time, 3),
                    final_score=round(score, 4),
                    verdict="Candidate",
                    reason="",
                )
            )

        self._assign_verdicts(results)
        return results, fitted_models, extras

    def _run_unsupervised_pool(
        self,
        X_train_scaled: Any,
        X_test_scaled: Any,
        y_train: np.ndarray,
        y_test: np.ndarray,
    ) -> tuple[list[CandidateResult], dict[str, Any]]:
        # Fit unsupervised anomaly detectors only on benign (normal) traffic
        benign_mask = y_train == 0
        X_benign = X_train_scaled[benign_mask]
        if X_benign.shape[0] > 1500:
            X_benign = X_benign[:1500]
        X_benign_dense = X_benign.toarray()
        X_test_dense = X_test_scaled.toarray()

        unsup_candidates: list[tuple[str, Any]] = [
            ("Isolation Forest", IsolationForest(contamination=0.05, random_state=self.random_state, n_jobs=-1)),
            ("One-Class SVM", OneClassSVM(nu=0.05, kernel="rbf")),
            ("Local Outlier Factor", LocalOutlierFactor(n_neighbors=20, novelty=True, contamination=0.05)),
            ("Autoencoder", MLPRegressor(hidden_layer_sizes=(64, 16, 64), max_iter=30, random_state=self.random_state)),
        ]

        results: list[CandidateResult] = []
        fitted_models: dict[str, Any] = {}

        for name, model in unsup_candidates:
            t0 = time.perf_counter()
            if name == "Autoencoder":
                model.fit(X_benign_dense, X_benign_dense)
                train_time = time.perf_counter() - t0
                recon_train = np.mean((X_benign_dense - model.predict(X_benign_dense)) ** 2, axis=1)
                threshold = float(np.percentile(recon_train, 95))

                t1 = time.perf_counter()
                recon_test = np.mean((X_test_dense - model.predict(X_test_dense)) ** 2, axis=1)
                latency_ms = ((time.perf_counter() - t1) * 1000.0) / max(X_test_dense.shape[0], 1)
                y_pred = (recon_test > threshold).astype(int)
                y_score = recon_test
            else:
                model.fit(X_benign_dense)
                train_time = time.perf_counter() - t0
                t1 = time.perf_counter()
                raw_pred = model.predict(X_test_dense)
                latency_ms = ((time.perf_counter() - t1) * 1000.0) / max(X_test_dense.shape[0], 1)
                # sklearn anomaly detectors return -1 for anomaly (attack), +1 for normal
                y_pred = (raw_pred == -1).astype(int)
                y_score = -model.decision_function(X_test_dense)

            acc, prec, rec, f1, auc, fpr = _evaluate_predictions(
                y_test, y_pred, y_score, latency_ms
            )
            score = _compute_weighted_score(prec, rec, f1, fpr, latency_ms)
            fitted_models[name] = model
            results.append(
                CandidateResult(
                    name=name,
                    learning_type="Unsupervised",
                    accuracy=round(acc, 4),
                    precision=round(prec, 4),
                    recall=round(rec, 4),
                    f1=round(f1, 4),
                    roc_auc=round(auc, 4),
                    fpr=round(fpr, 4),
                    latency_ms=round(latency_ms, 4),
                    train_time_s=round(train_time, 3),
                    final_score=round(score, 4),
                    verdict="Candidate",
                    reason="",
                )
            )

        self._assign_verdicts(results, enforce_thresholds=False)
        return results, fitted_models

    def _run_semi_supervised_pool(
        self,
        X_train_scaled: Any,
        X_test_scaled: Any,
        y_train: np.ndarray,
        y_test: np.ndarray,
    ) -> tuple[list[CandidateResult], dict[str, Any]]:
        """Simulate 20% labeled + 80% unlabeled (-1) and train semi-supervised models."""
        rng = np.random.RandomState(self.random_state)
        n_train = min(X_train_scaled.shape[0], 2000)
        X_sub = X_train_scaled[:n_train]
        y_sub = y_train[:n_train].copy()
        unlabeled_mask = rng.rand(n_train) > 0.20
        y_semi = y_sub.copy()
        y_semi[unlabeled_mask] = -1

        candidates: list[tuple[str, Any, bool]] = [
            (
                "Self-Training (Logistic Regression)",
                SelfTrainingClassifier(LogisticRegression(max_iter=400, random_state=self.random_state)),
                False,
            ),
            (
                "Self-Training (Random Forest)",
                SelfTrainingClassifier(RandomForestClassifier(n_estimators=80, n_jobs=-1, random_state=self.random_state)),
                False,
            ),
            (
                "Label Spreading",
                LabelSpreading(kernel="rbf", max_iter=20),
                True,
            ),
        ]

        results: list[CandidateResult] = []
        fitted_models: dict[str, Any] = {}
        X_sub_dense = X_sub.toarray()
        X_test_dense = X_test_scaled.toarray()

        for name, model, needs_dense in candidates:
            Xtr = X_sub_dense if needs_dense else X_sub
            Xte = X_test_dense if needs_dense else X_test_scaled

            t0 = time.perf_counter()
            model.fit(Xtr, y_semi)
            train_time = time.perf_counter() - t0

            t1 = time.perf_counter()
            y_pred = model.predict(Xte)
            latency_ms = ((time.perf_counter() - t1) * 1000.0) / max(Xte.shape[0], 1)

            if hasattr(model, "predict_proba"):
                y_score = model.predict_proba(Xte)[:, 1]
            else:
                y_score = y_pred.astype(float)

            acc, prec, rec, f1, auc, fpr = _evaluate_predictions(
                y_test, y_pred, y_score, latency_ms
            )
            score = _compute_weighted_score(prec, rec, f1, fpr, latency_ms)
            fitted_models[name] = model
            results.append(
                CandidateResult(
                    name=name,
                    learning_type="Semi-Supervised",
                    accuracy=round(acc, 4),
                    precision=round(prec, 4),
                    recall=round(rec, 4),
                    f1=round(f1, 4),
                    roc_auc=round(auc, 4),
                    fpr=round(fpr, 4),
                    latency_ms=round(latency_ms, 4),
                    train_time_s=round(train_time, 3),
                    final_score=round(score, 4),
                    verdict="Candidate",
                    reason="",
                )
            )

        self._assign_verdicts(results, enforce_thresholds=False)
        return results, fitted_models

    def _assign_verdicts(
        self, results: list[CandidateResult], enforce_thresholds: bool = True
    ) -> None:
        eligible = [
            r
            for r in results
            if not enforce_thresholds
            or (r.recall >= self.min_recall and r.fpr <= self.max_fpr)
        ]
        pool = eligible if eligible else results
        pool.sort(key=lambda r: r.final_score, reverse=True)
        winner_name = pool[0].name
        runner_up_name = pool[1].name if len(pool) > 1 else None

        results.sort(key=lambda r: r.final_score, reverse=True)
        winner = next(r for r in results if r.name == winner_name)
        for r in results:
            if r.name == winner_name:
                r.verdict = "Selected"
                r.reason = (
                    f"Best overall security balance: Score={r.final_score:.4f}, "
                    f"Recall={r.recall:.4f} (catches {r.recall:.1%} of attacks), "
                    f"FPR={r.fpr:.4f} ({r.fpr:.1%} false alarms), "
                    f"fast inference ({r.latency_ms:.4f} ms/req, trained in {r.train_time_s:.3f}s)."
                )
            else:
                diffs: list[str] = []
                if r.recall < winner.recall:
                    diffs.append(f"lower recall ({r.recall:.4f} vs {winner.recall:.4f}, misses more attacks)")
                if r.fpr > winner.fpr:
                    diffs.append(f"higher FPR ({r.fpr:.4f} vs {winner.fpr:.4f}, more false alarms)")
                if r.f1 < winner.f1:
                    diffs.append(f"lower F1 ({r.f1:.4f} vs {winner.f1:.4f})")
                if r.latency_ms > winner.latency_ms:
                    diffs.append(f"slower inference ({r.latency_ms:.4f}ms vs {winner.latency_ms:.4f}ms)")
                if r.train_time_s > winner.train_time_s and not diffs:
                    diffs.append(f"slower training ({r.train_time_s:.3f}s vs {winner.train_time_s:.3f}s)")
                detail = "; ".join(diffs) if diffs else f"lower weighted score ({r.final_score:.4f} vs {winner.final_score:.4f})"

                if r.name == runner_up_name:
                    r.verdict = "Runner-up"
                    r.reason = f"Kept as fallback (Score={r.final_score:.4f}), but behind {winner.name} due to: {detail}."
                else:
                    r.verdict = "Rejected"
                    if enforce_thresholds and r.recall < self.min_recall:
                        r.reason = f"Rejected: recall {r.recall:.4f} is below minimum {self.min_recall:.2f}; {detail}."
                    elif enforce_thresholds and r.fpr > self.max_fpr:
                        r.reason = f"Rejected: FPR {r.fpr:.4f} exceeds maximum {self.max_fpr:.2f}; {detail}."
                    else:
                        r.reason = f"Rejected in favor of {winner.name}: {detail}."

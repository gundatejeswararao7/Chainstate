from __future__ import annotations

import math
import re
from typing import Iterable

import numpy as np
from scipy.sparse import csr_matrix, hstack
from sklearn.feature_extraction.text import TfidfVectorizer

SQL_RE = re.compile(r"\b(select|union|insert|update|delete|drop|sleep|benchmark|or|and)\b", re.I)
XSS_RE = re.compile(r"(<script|onerror|onload|javascript:|alert\(|document\.cookie|<img|<svg)", re.I)
RCE_RE = re.compile(r"(;|\|\||&&|\$\(|`|/bin/sh|/bin/bash|cmd\.exe|powershell|whoami|cat\s+/)", re.I)
PATH_RE = re.compile(r"(\.\./|\.\.\\|/etc/passwd|win\.ini)", re.I)
PCT_ENC_RE = re.compile(r"%[0-9a-fA-F]{2}")


def _shannon_entropy(text: str) -> float:
    if not text:
        return 0.0
    counts: dict[str, int] = {}
    for ch in text:
        counts[ch] = counts.get(ch, 0) + 1
    length = len(text)
    return -sum((c / length) * math.log2(c / length) for c in counts.values())


def extract_lexical_features(texts: Iterable[str]) -> np.ndarray:
    """Extract numeric security features from raw HTTP payloads/requests."""
    rows: list[list[float]] = []
    for raw in texts:
        text = str(raw)
        length = float(len(text))
        special_count = sum(1 for ch in text if not ch.isalnum() and not ch.isspace())
        digit_count = sum(1 for ch in text if ch.isdigit())
        rows.append(
            [
                length,
                _shannon_entropy(text),
                special_count / max(length, 1.0),
                digit_count / max(length, 1.0),
                float(len(SQL_RE.findall(text))),
                float(len(XSS_RE.findall(text))),
                float(len(RCE_RE.findall(text))),
                float(len(PATH_RE.findall(text))),
                float(len(PCT_ENC_RE.findall(text))),
            ]
        )
    return np.asarray(rows, dtype=np.float32)


class PayloadFeaturizer:
    """Combines char-level TF-IDF n-grams with lexical security features."""

    def __init__(self, max_features: int = 1200) -> None:
        self.tfidf = TfidfVectorizer(
            analyzer="char_wb",
            ngram_range=(2, 4),
            max_features=max_features,
            lowercase=True,
        )

    def fit_transform(self, texts: Iterable[str]) -> csr_matrix:
        text_list = [str(t) for t in texts]
        tfidf_mat = self.tfidf.fit_transform(text_list)
        lex_mat = csr_matrix(extract_lexical_features(text_list))
        return hstack([tfidf_mat, lex_mat]).tocsr()

    def transform(self, texts: Iterable[str]) -> csr_matrix:
        text_list = [str(t) for t in texts]
        tfidf_mat = self.tfidf.transform(text_list)
        lex_mat = csr_matrix(extract_lexical_features(text_list))
        return hstack([tfidf_mat, lex_mat]).tocsr()

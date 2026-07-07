"""Runbook retrieval: BM25 over the 18-entry corpus. The credibility signal
is citing the retrieved runbook entry, not the retrieval tech."""
import json
import re

from rank_bm25 import BM25Okapi

from ..app import config

_corpus_cache = None


def _tokenize(text: str) -> list[str]:
    return re.findall(r"[a-z0-9_]+", text.lower())


def _load():
    global _corpus_cache
    if _corpus_cache is None:
        with open(config.RUNBOOKS_PATH, "r", encoding="utf-8") as fh:
            runbooks = json.load(fh)
        docs = [_tokenize(" ".join([r["symptom"], r["likely_cause"],
                                    r["past_resolution"],
                                    " ".join(r["affected_systems"])]))
                for r in runbooks]
        _corpus_cache = (runbooks, BM25Okapi(docs))
    return _corpus_cache


def runbook_by_id(runbook_id: str) -> dict | None:
    runbooks, _ = _load()
    return next((r for r in runbooks if r["runbook_id"] == runbook_id), None)


def retrieve(exc: dict, detail: dict, top_k: int = 2) -> list[dict]:
    runbooks, bm25 = _load()
    query_parts = [exc.get("break_type", "").replace("_", " "),
                   exc.get("title", ""), detail.get("table", ""),
                   detail.get("source_system", ""), exc.get("source", "")]
    scores = bm25.get_scores(_tokenize(" ".join(query_parts)))
    ranked = sorted(range(len(runbooks)), key=lambda i: scores[i], reverse=True)
    return [{**runbooks[i], "retrieval_score": round(float(scores[i]), 3)}
            for i in ranked[:top_k]]

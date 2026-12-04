"""Rank public Java test names. This first module never executes repository code."""
import argparse
from collections import Counter
from hashlib import sha256
import json
import math
import os
from pathlib import Path
import re
import sys
from time import perf_counter
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import Request, urlopen

DEFAULT_POOL = Path(__file__).resolve().parent / "examples" / "kestra-231.json"
MODEL = "Qwen/Qwen3-Reranker-4B"
IDENT = r"[A-Za-z_$][A-Za-z_$0-9]*"


def words(text):
    text = re.sub(r"(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])", " ", text)
    return re.findall(r"[a-z]+|[0-9]+", text.lower())


def selectors(pool):
    prefix = pool["selector_prefix"]
    methods = pool["methods"]
    if not isinstance(prefix, str) or not re.fullmatch(IDENT + r"(?:\." + IDENT + ")*", prefix):
        raise ValueError("Expected a qualified Java class name")
    if not isinstance(methods, list) or not methods:
        raise ValueError("Empty or invalid method list")
    if not all(isinstance(m, str) and re.fullmatch(IDENT, m) for m in methods):
        raise ValueError("Invalid test method identifier")
    if len(set(methods)) != len(methods):
        raise ValueError("Cannot distinguish duplicate method names")
    return {prefix + "." + m: " ".join(words(m)) for m in methods}


def bm25(query, docs):
    """Score a shared pool with BM25 and deterministic tie breaking."""
    terms = set(words(query))
    if not terms or not docs:
        raise ValueError("Provide a symptom and nonempty candidates")
    counts = {key: Counter(doc.split()) for key, doc in docs.items()}
    size = len(docs)
    average = sum(sum(row.values()) for row in counts.values()) / size
    if not average:
        raise ValueError("No searchable terms")
    df = Counter(term for row in counts.values() for term in row)
    scores = {}
    for key, row in counts.items():
        normalizer = 1.5 * (0.25 + 0.75 * sum(row.values()) / average)
        scores[key] = sum(
            math.log1p((size - df[w] + 0.5) / (df[w] + 0.5))
            * 2.5 * row[w] / (row[w] + normalizer)
            for w in sorted(terms & row.keys())
        )
    return sorted(scores.items(), key=lambda item: (-item[1], item[0]))


def validate_scores(response, docs):
    if not isinstance(response, dict) or not isinstance(response.get("scores"), list):
        raise ValueError("Missing scores from SIE")
    scored = {}
    for row in response["scores"]:
        if not isinstance(row, dict):
            raise ValueError("Invalid SIE result")
        key, score = row.get("item_id"), row.get("score")
        if not isinstance(key, str) or key not in docs or key in scored:
            raise ValueError("Unknown or duplicate item ID from SIE")
        if type(score) not in (float, int) or not math.isfinite(score):
            raise ValueError("SIE returned an invalid score")
        scored[key] = score
    if set(scored) != set(docs):
        raise ValueError("Incomplete ranking from SIE")
    return sorted(scored.items(), key=lambda item: (-item[1], item[0]))


def sie(query, docs, model=MODEL):
    """Opt-in hosted call. Only the query and the candidate IDs and text are sent."""
    key = os.environ.get("SIE_API_KEY")
    if not key:
        raise ValueError("Set SIE_API_KEY only in your local environment to use --sie")
    if not words(query) or not docs or not model.strip():
        raise ValueError("Missing query, candidates or model")
    body = {"query": {"text": query},
            "items": [{"id": k, "text": v} for k, v in docs.items()]}
    req = Request("https://api.superlinked.com/v1/score/" + quote(model, safe=""),
                  data=json.dumps(body).encode(),
                  headers={"Authorization": "Bearer " + key, "Content-Type": "application/json",
                           "Accept": "application/json"})
    with urlopen(req, timeout=30) as fh:
        response = json.load(fh)
    ranked = validate_scores(response, docs)
    return response.get("model") or model, ranked


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("symptom", help="One observable symptom, without the answer key")
    parser.add_argument("--pool", type=Path, default=DEFAULT_POOL)
    parser.add_argument("--limit", type=int, default=3)
    parser.add_argument("--sie", action="store_true",
                        help="Also send the symptom and candidate names to SIE Serverless using your credits")
    parser.add_argument("--model", default=MODEL)
    args = parser.parse_args()
    if args.limit < 1:
        parser.error("--limit must be positive")
    try:
        pool = json.loads(args.pool.read_text(encoding="utf-8"))
        docs = selectors(pool)
        digest = sha256(json.dumps(docs, sort_keys=True).encode()).hexdigest()
        report = {"stage": "selection_only", "tests_executed": 0, "verdict": "unverified",
                  "source": pool.get("source"), "candidate_count": len(docs),
                  "pool_sha256": digest, "symptom": args.symptom}
        for method in (["bm25", "sie"] if args.sie else ["bm25"]):
            start = perf_counter()
            if method == "bm25":
                model, result = "bm25", bm25(args.symptom, docs)
            else:
                model, result = sie(args.symptom, docs, args.model)
            report[method] = {"model": model, "ranking_ms": round((perf_counter()-start)*1000, 3),
                              "top": [{"selector": key, "score": round(score, 8)}
                                      for key, score in result[:args.limit]]}
        print(json.dumps(report, indent=2))
        return 0
    except HTTPError as exc:
        print(f"SIE returned HTTP {exc.code}. No SIE result recorded.", file=sys.stderr)
    except (TimeoutError, URLError):
        print("SIE request could not complete. No SIE result recorded.", file=sys.stderr)
    except (ValueError, KeyError, OSError, TypeError) as exc:
        print(f"Ranking stopped: {exc}", file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())

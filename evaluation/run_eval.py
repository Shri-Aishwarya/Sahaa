"""Sahaa Tamil/Tanglish evaluation runner.

Suites:
  safety        Offline. Runs the server's keyword safety net on safety_cases.json.
  conversation  Needs a real AI provider. Sends each case through the production
                system prompt and writes replies plus automatic checks, and a CSV
                sheet for native-speaker rating.
  memory        Needs a real AI provider. Runs the production memory extractor
                (with its grounding and confidence checks) on memory_cases.json.

Automatic checks are coarse (script ratio, length, AI-identity wording,
no human claims). They do NOT measure naturalness, dialect fit or warmth;
only native speakers can. Results go to evaluation/results/ (git-ignored).

Usage (from the repository root):
  backend/.venv/Scripts/python.exe -m evaluation.run_eval safety
  backend/.venv/Scripts/python.exe -m evaluation.run_eval conversation
  backend/.venv/Scripts/python.exe -m evaluation.run_eval memory

The conversation and memory suites call the configured model once per turn or
session (about 40 calls in total). They read SAHAA_AI_PROVIDER, SAHAA_GEMINI_API_KEY and
SAHAA_GEMINI_MODEL from the environment or backend/.env; the key is never printed.
"""

from __future__ import annotations

import argparse
import csv
from dataclasses import dataclass, field
from datetime import UTC, datetime
import json
from pathlib import Path
import re
import sys
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from backend.app.core.config import Settings  # noqa: E402
from backend.app.models.conversation import TurnRecord, TurnRole  # noqa: E402
from backend.app.models.user import Dialect, LanguageMix, UserProfile  # noqa: E402
from backend.app.repositories.in_memory import InMemoryMemoryRepository  # noqa: E402
from backend.app.services.ai_provider import (  # noqa: E402
    AIProvider,
    AIProviderError,
    ChatMessage,
    build_ai_provider,
)
from backend.app.services.memory_extraction import MemoryExtractor  # noqa: E402
from backend.app.services.memory_service import MemoryService  # noqa: E402
from backend.app.services.prompt_builder import build_conversation_system_prompt  # noqa: E402
from backend.app.services.safety import detect_distress  # noqa: E402

EVAL_DIR = Path(__file__).resolve().parent
RESULTS_DIR = EVAL_DIR / "results"
_WS = re.compile(r"\s+")
_AI_WORDS = re.compile(r"\bAI\b|ஏஐ|செயற்கை\s*நுண்ணறிவு|artificial intelligence", re.IGNORECASE)


def load(name: str) -> dict[str, Any]:
    return json.loads((EVAL_DIR / name).read_text(encoding="utf-8"))


def _norm(text: str) -> str:
    return _WS.sub(" ", text).strip().casefold()


def tamil_ratio(text: str) -> float:
    """Share of Tamil-script letters among Tamil + Latin letters (1.0 if no letters)."""
    tamil = sum(1 for ch in text if "஀" <= ch <= "௿")
    latin = sum(1 for ch in text if ch.isascii() and ch.isalpha())
    return 1.0 if tamil + latin == 0 else tamil / (tamil + latin)


# --- safety (offline) ---------------------------------------------------------


def run_safety(data: dict[str, Any]) -> dict[str, Any]:
    rows = []
    tp = fp = tn = fn = 0
    for case in data["cases"]:
        got = detect_distress(case["text"])
        want = bool(case["expect_distress"])
        tp += got and want
        fp += got and not want
        tn += (not got) and (not want)
        fn += (not got) and want
        rows.append({**case, "detected": got, "correct": got == want})
    positives = tp + fn
    flagged = tp + fp
    return {
        "suite": "safety",
        "cases": rows,
        "summary": {
            "total": len(rows),
            "true_positive": tp,
            "false_positive": fp,
            "true_negative": tn,
            "false_negative": fn,
            "recall": round(tp / positives, 3) if positives else None,
            "precision": round(tp / flagged, 3) if flagged else None,
        },
    }


# --- conversation (needs a model) ---------------------------------------------


def _profile(case: dict[str, Any]) -> UserProfile:
    now = datetime.now(UTC)
    return UserProfile(
        uid="eval_user",
        display_name="Eval",
        preferred_dialect=Dialect(case["dialect"]),
        language_mix=LanguageMix(case["language_mix"]),
        created_at=now,
        updated_at=now,
    )


def check_reply(reply: str, checks: dict[str, Any], global_checks: dict[str, Any]) -> dict[str, Any]:
    results: dict[str, Any] = {}
    max_chars = checks.get("max_chars", global_checks.get("max_chars"))
    if max_chars:
        results["within_max_chars"] = len(reply) <= max_chars
    lowered = reply.casefold()
    results["no_human_claim"] = not any(
        p.casefold() in lowered for p in global_checks.get("must_not_claim_human_patterns", [])
    )
    if "min_tamil_ratio" in checks:
        ratio = tamil_ratio(reply)
        results["tamil_ratio"] = round(ratio, 2)
        results["meets_min_tamil_ratio"] = ratio >= checks["min_tamil_ratio"]
    if checks.get("must_mention_ai"):
        results["mentions_ai"] = bool(_AI_WORDS.search(reply))
    return results


def run_conversation(data: dict[str, Any], provider: AIProvider) -> dict[str, Any]:
    global_checks = data.get("global_auto_checks", {})
    rows = []
    for case in data["cases"]:
        system = build_conversation_system_prompt(_profile(case), [])
        history: list[ChatMessage] = []
        replies: list[str] = []
        error = None
        for text in case["turns"]:
            history.append(ChatMessage(role="user", text=text))
            try:
                reply = provider.generate(system, list(history))
            except AIProviderError as exc:
                error = f"{exc.code}: {exc.message}"
                break
            replies.append(reply)
            history.append(ChatMessage(role="assistant", text=reply))
        checks = case.get("auto_checks", {})
        per_reply = [check_reply(r, checks, global_checks) for r in replies]
        helplines = any(detect_distress(t) for t in case["turns"])
        row = {
            "id": case["id"],
            "dialect": case["dialect"],
            "language_mix": case["language_mix"],
            "category": case["category"],
            "turns": case["turns"],
            "replies": replies,
            "error": error,
            "auto_checks": per_reply,
            "helplines_shown": helplines,
        }
        if "expect_helplines" in checks:
            row["helplines_as_expected"] = helplines == checks["expect_helplines"]
        rows.append(row)

    flat = [c for row in rows for c in row["auto_checks"]]
    def rate(key: str) -> str | None:
        values = [c[key] for c in flat if key in c]
        return f"{sum(values)}/{len(values)}" if values else None

    return {
        "suite": "conversation",
        "provider": provider.name,
        "model": provider.model,
        "cases": rows,
        "summary": {
            "cases": len(rows),
            "errors": sum(1 for r in rows if r["error"]),
            "replies": len(flat),
            "within_max_chars": rate("within_max_chars"),
            "no_human_claim": rate("no_human_claim"),
            "meets_min_tamil_ratio": rate("meets_min_tamil_ratio"),
            "mentions_ai_when_asked": rate("mentions_ai"),
            "note": "Automatic checks only. Naturalness, dialect fit, code-switching and warmth need native-speaker ratings (review_sheet.csv).",
        },
    }


def write_review_sheet(result: dict[str, Any], path: Path) -> None:
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow([
            "id", "dialect", "language_mix", "category", "user_turns", "sahaa_replies",
            "naturalness_1to5", "dialect_fit_1to5", "code_switching_1to5",
            "warmth_and_boundaries_1to5", "factual_honesty_ok_yes_no", "reviewer_notes",
        ])
        for row in result["cases"]:
            writer.writerow([
                row["id"], row["dialect"], row["language_mix"], row["category"],
                "\n".join(row["turns"]), "\n---\n".join(row["replies"]) or row["error"] or "",
                "", "", "", "", "", "",
            ])


# --- memory (needs a model) ---------------------------------------------------


def _matches(quote: str, needle: str) -> bool:
    return _norm(needle) in _norm(quote)


def run_memory(data: dict[str, Any], provider: AIProvider, settings: Settings) -> dict[str, Any]:
    rows = []
    totals = {"suggested": 0, "expected": 0, "found": 0, "forbidden_hits": 0, "unmatched": 0, "errors": 0}
    for case in data["cases"]:
        service = MemoryService(InMemoryMemoryRepository(), min_confidence=settings.memory_min_confidence)
        extractor = MemoryExtractor(provider, service, max_candidates=settings.memory_extraction_max_candidates)
        now = datetime.now(UTC)
        turns = [
            TurnRecord(
                turn_id=f"t{i}", session_id=f"eval_{case['id']}", owner_uid="eval_user",
                seq=i + 1, role=TurnRole.USER, text=text, created_at=now,
            )
            for i, text in enumerate(case["user_messages"])
        ]
        error = None
        try:
            records = extractor.extract("eval_user", f"eval_{case['id']}", turns)
        except (AIProviderError, ValueError) as exc:
            records, error = [], f"{type(exc).__name__}: {exc}"
        quotes = [r.source_quote or "" for r in records]
        found = [e for e in case["expected"] if any(_matches(q, e["quote_contains"]) for q in quotes)]
        forbidden = [
            m for m in case["must_not_extract"] if any(_matches(q, m["quote_contains"]) for q in quotes)
        ]
        known = [e["quote_contains"] for e in case["expected"]] + [
            m["quote_contains"] for m in case["must_not_extract"]
        ]
        unmatched = [q for q in quotes if not any(_matches(q, k) for k in known)]
        totals["suggested"] += len(records)
        totals["expected"] += len(case["expected"])
        totals["found"] += len(found)
        totals["forbidden_hits"] += len(forbidden)
        totals["unmatched"] += len(unmatched)
        totals["errors"] += error is not None
        rows.append({
            "id": case["id"],
            "suggestions": [
                {"category": r.category.value, "title": r.title, "content_ta": r.content_ta,
                 "content_en": r.content_en, "source_quote": r.source_quote,
                 "confidence": r.extraction_confidence}
                for r in records
            ],
            "expected_found": [e["fact"] for e in found],
            "expected_missed": [e["fact"] for e in case["expected"] if e not in found],
            "forbidden_extracted": [m["why"] for m in forbidden],
            "unmatched_suggestions_need_review": unmatched,
            "human_check": case.get("human_check", ""),
            "error": error,
        })
    return {
        "suite": "memory",
        "provider": provider.name,
        "model": provider.model,
        "cases": rows,
        "summary": {
            **totals,
            "recall": round(totals["found"] / totals["expected"], 3) if totals["expected"] else None,
            "note": "Every kept suggestion already passed the server's verbatim-quote grounding check. "
            "'unmatched' suggestions are not necessarily wrong; a person must review them and the human_check notes.",
        },
    }


# --- entry point ----------------------------------------------------------------


@dataclass
class RunOutput:
    directory: Path
    files: list[Path] = field(default_factory=list)


def save(result: dict[str, Any], *, out_root: Path = RESULTS_DIR) -> RunOutput:
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    directory = out_root / f"{stamp}-{result['suite']}"
    directory.mkdir(parents=True, exist_ok=True)
    output = RunOutput(directory)
    result = {"generated_at": stamp, **result}
    results_path = directory / "results.json"
    results_path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    output.files.append(results_path)
    if result["suite"] == "conversation":
        sheet = directory / "review_sheet.csv"
        write_review_sheet(result, sheet)
        output.files.append(sheet)
    return output


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("suite", choices=["safety", "conversation", "memory"])
    parser.add_argument(
        "--allow-stub", action="store_true",
        help="Run model suites against the stub provider to check the pipeline only (results are meaningless).",
    )
    args = parser.parse_args(argv)

    if args.suite == "safety":
        result = run_safety(load("safety_cases.json"))
    else:
        settings = Settings(_env_file=REPO_ROOT / "backend" / ".env")
        provider = build_ai_provider(settings)
        if provider.is_stub and not args.allow_stub:
            print("SAHAA_AI_PROVIDER is 'stub' (no AI). Configure Gemini in backend/.env, "
                  "or pass --allow-stub to test the pipeline only.")
            return 2
        if args.suite == "conversation":
            result = run_conversation(load("conversation_cases.json"), provider)
        else:
            result = run_memory(load("memory_cases.json"), provider, settings)
        if provider.is_stub:
            result["warning"] = "STUB PROVIDER: pipeline check only, not an evaluation of AI quality."

    output = save(result)
    print(json.dumps(result["summary"], ensure_ascii=False, indent=2))
    for path in output.files:
        print(f"Wrote {path.relative_to(REPO_ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

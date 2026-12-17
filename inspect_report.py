"""Validate a transcription report and render a Markdown evidence pack.

The evidence pack is deterministic (no LLM): metadata, validation issues,
AssemblyAI-generated summary and action items, low-confidence words, and a
speaker-attributed, timestamped transcript. Downstream analysis (e.g. the
sales-conversation Claude Code skill) cites this evidence.

Usage:
    python inspect_report.py reports/wildfires_assemblyai_<ts>.json
    python inspect_report.py REPORT.json --reference samples/english.txt
    python inspect_report.py REPORT.json --json        # machine-readable summary
    python inspect_report.py REPORT.json --verify-analysis reports/x_analysis.json
"""

import argparse
import json
import sys
from pathlib import Path

REQUIRED = ["provider", "text"]
# Needed for evidence-based conversation analysis; absent in older reports.
ANALYSIS_FIELDS = ["transcript_id", "words", "utterances"]
OPTIONAL = [
    "speech_model_used",
    "language_code",
    "language_confidence",
    "audio_duration_seconds",
    "model_confidence",
]
DEFAULT_THRESHOLD = 0.6


def load_report(path):
    try:
        report = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as e:
        raise ValueError(f"Cannot read report {path}: {e}") from e
    if not isinstance(report, dict):
        raise ValueError(f"Report {path} is not a JSON object")
    return report


def validate(report):
    """Return {'errors': [...], 'warnings': [...], 'analysis_ready': bool}."""
    errors, warnings = [], []
    for f in REQUIRED:
        if not report.get(f):
            errors.append(f"missing required field '{f}'")
    if report.get("status") not in (None, "completed"):
        errors.append(f"transcript status is '{report.get('status')}'")
    for f in ANALYSIS_FIELDS:
        if not report.get(f):
            warnings.append(f"missing '{f}' (re-run transcribe.py for speaker-attributed analysis)")
    for f in OPTIONAL:
        if report.get(f) is None:
            warnings.append(f"optional metadata '{f}' not available")
    su = report.get("assemblyai_speech_understanding") or {}
    for feature in ("summarization", "action_items"):
        result = su.get(feature)
        if result is None:
            warnings.append(f"AssemblyAI {feature} not returned")
        elif result.get("status") != "success":
            warnings.append(f"AssemblyAI {feature} status: {result.get('status')}")
    for i, w in enumerate(report.get("words") or []):
        if not {"text", "start_ms", "end_ms", "confidence"} <= w.keys():
            errors.append(f"word {i} is missing text/timestamp/confidence")
            break
    return {
        "errors": errors,
        "warnings": warnings,
        "analysis_ready": not errors and bool(report.get("utterances")),
    }


def low_confidence_words(report, threshold=DEFAULT_THRESHOLD):
    """Words below the model-confidence threshold: review candidates, not confirmed errors."""
    return [w for w in report.get("words") or [] if w.get("confidence", 1) < threshold]


def _norm(text):
    return " ".join(text.lower().split())


def verify_analysis(report, analysis):
    """Return quotes in an analysis JSON that do not appear verbatim in the transcript."""
    transcript = _norm(report.get("text") or "")
    quotes = []
    for item in analysis.get("conversation_type_evidence", []):
        quotes.append(item.get("quote", ""))
    for insight in analysis.get("insights", []):
        quotes += [e.get("quote", "") for e in insight.get("evidence", [])]
    missing = [q for q in quotes if not q or _norm(q) not in transcript]
    return {"quotes_checked": len(quotes), "missing": missing}


def ts(ms):
    if ms is None:
        return "--:--"
    s = int(ms) // 1000
    return f"{s // 60:02d}:{s % 60:02d}"


def render_markdown(report, threshold=DEFAULT_THRESHOLD, wer=None):
    v = validate(report)
    low = low_confidence_words(report, threshold)
    words = report.get("words") or []
    out = ["# Transcript evidence pack", ""]

    out += ["## Metadata", "", "| Field | Value |", "|---|---|"]
    for f in ["provider", "transcript_id", "source", "status", "speech_model_used",
              "language_code", "language_confidence", "audio_duration_seconds",
              "processing_seconds", "model_confidence", "pii_redaction", "speakers"]:
        val = report.get(f)
        out.append(f"| {f} | {'_not available_' if val in (None, []) else val} |")
    out.append(f"| word_count | {len(words)} |")
    out += ["", "> `model_confidence` and word confidences are the model's self-reported "
            "certainty. They are not measured accuracy.", ""]

    out += ["## Accuracy evaluation", ""]
    if wer is None:
        out.append("No verified reference transcript supplied: accuracy was **not measured**.")
    else:
        out.append(f"WER vs. reference: **{wer.wer:.2%}** (hits {wer.hits}, substitutions "
                   f"{wer.substitutions}, deletions {wer.deletions}, insertions {wer.insertions}).")
    out.append("")

    out += ["## Validation", ""]
    for e in v["errors"]:
        out.append(f"- ERROR: {e}")
    for w in v["warnings"]:
        out.append(f"- Warning: {w}")
    if not v["errors"] and not v["warnings"]:
        out.append("- No issues found.")
    out += [f"- Analysis ready (speaker-attributed): **{v['analysis_ready']}**", ""]

    su = report.get("assemblyai_speech_understanding") or {}
    out += ["## AssemblyAI Speech Understanding (provider-generated)", ""]
    summ = su.get("summarization") or {}
    if summ.get("summary"):
        out.append("### Summary")
        for sec in summ["summary"]:
            head = f" **{sec['headline']}**" if sec.get("headline") else ""
            out.append(f"- [{ts(sec.get('start'))}–{ts(sec.get('end'))}]{head}")
            for b in sec.get("bullets") or []:
                out.append(f"  - {b}")
            if sec.get("text"):
                out.append(f"  - {sec['text']}")
    elif summ.get("block_summary"):
        out += ["### Summary", summ["block_summary"]]
    else:
        out.append("_Summary not available._")
    out.append("")
    items = (su.get("action_items") or {}).get("items")
    out.append("### Action items / decisions")
    if items:
        for it in items:
            quote = f' — "{it["quote"]}"' if it.get("quote") else ""
            out.append(f"- [{ts(it.get('timestamp'))}] {it.get('action_item')}{quote}")
    else:
        out.append("_None returned._")
    out.append("")

    out += [f"## Low-confidence words (< {threshold}) — manual review candidates", ""]
    if not words:
        out.append("_No word-level data._")
    elif not low:
        out.append("_None._")
    else:
        out.append(f"{len(low)} of {len(words)} words ({len(low) / len(words):.1%}). "
                   "These are candidates for review, not confirmed errors.")
        out.append("")
        for w in low:
            out.append(f"- [{ts(w.get('start_ms'))}] Speaker {w.get('speaker') or '?'}: "
                       f"\"{w['text']}\" ({w['confidence']:.2f})")
    out.append("")

    out += ["## Speaker-attributed transcript", ""]
    utts = report.get("utterances") or []
    if utts:
        for u in utts:
            out.append(f"**[{ts(u.get('start_ms'))}] Speaker {u.get('speaker') or '?'}:** {u.get('text')}")
            out.append("")
    else:
        out += ["_No utterances (speaker diarization not available). Full text:_", "",
                report.get("text") or ""]
    return "\n".join(out) + "\n"


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("report")
    parser.add_argument("--reference", help="Verified reference transcript for WER")
    parser.add_argument("--threshold", type=float, default=DEFAULT_THRESHOLD)
    parser.add_argument("--json", action="store_true", help="Print validation summary as JSON")
    parser.add_argument("--out", help="Write Markdown evidence pack to this path")
    parser.add_argument("--verify-analysis", help="Check an analysis JSON's quotes against the transcript")
    args = parser.parse_args(argv)

    try:
        report = load_report(args.report)
    except ValueError as e:
        sys.exit(f"Error: {e}")

    if args.verify_analysis:
        result = verify_analysis(report, load_report(args.verify_analysis))
        print(json.dumps(result, indent=2, ensure_ascii=False))
        sys.exit(1 if result["missing"] else 0)

    wer = None
    if args.reference and report.get("text"):
        from evaluate import score
        wer = score(Path(args.reference).read_text(encoding="utf-8"), report["text"])

    if args.json:
        summary = validate(report)
        summary["low_confidence_word_count"] = len(low_confidence_words(report, args.threshold))
        summary["word_count"] = len(report.get("words") or [])
        if wer is not None:
            summary["wer"] = round(wer.wer, 4)
        print(json.dumps(summary, indent=2))
        return

    md = render_markdown(report, args.threshold, wer)
    if args.out:
        Path(args.out).write_text(md, encoding="utf-8")
        print(f"Evidence pack saved to: {args.out}")
    else:
        print(md)


if __name__ == "__main__":
    main()

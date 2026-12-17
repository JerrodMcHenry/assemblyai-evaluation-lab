"""Optional utility: compare WER of several provider reports against one reference.

Usage:
    python compare.py samples/english.txt reports/english_assemblyai.json reports/english_openai.json
"""

import argparse
import json
from pathlib import Path

from evaluate import score


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("reference")
    parser.add_argument("reports", nargs="+")
    args = parser.parse_args(argv)

    reference = Path(args.reference).read_text(encoding="utf-8")

    print(f"{'Provider':<15}{'WER':>10}{'Time (s)':>12}{'Errors':>10}")
    print("-" * 47)

    for report_path in args.reports:
        report = json.loads(Path(report_path).read_text(encoding="utf-8"))
        result = score(reference, report["text"])
        errors = result.substitutions + result.deletions + result.insertions
        print(
            f"{report['provider']:<15}"
            f"{result.wer:>10.2%}"
            f"{report['processing_seconds']:>12.2f}"
            f"{errors:>10}"
        )


if __name__ == "__main__":
    main()

"""Measure word error rate (WER) of a report against a verified reference transcript.

Usage:
    python evaluate.py samples/english.txt reports/english_assemblyai.json
"""

import argparse
import json
from pathlib import Path

from jiwer import (
    Compose,
    ReduceToListOfListOfWords,
    RemoveMultipleSpaces,
    RemovePunctuation,
    Strip,
    ToLowerCase,
    process_words,
)

normalize = Compose([
    ToLowerCase(),
    RemovePunctuation(),
    RemoveMultipleSpaces(),
    Strip(),
    ReduceToListOfListOfWords(),
])


def score(reference, hypothesis):
    """Return jiwer's WordOutput (wer, hits, substitutions, deletions, insertions)."""
    if not reference.strip():
        raise ValueError("Reference transcript cannot be empty")
    return process_words(
        reference,
        hypothesis,
        reference_transform=normalize,
        hypothesis_transform=normalize,
    )


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("reference")
    parser.add_argument("report")
    args = parser.parse_args(argv)

    reference = Path(args.reference).read_text(encoding="utf-8")
    report = json.loads(Path(args.report).read_text(encoding="utf-8"))
    result = score(reference, report["text"])

    print(f"Provider: {report['provider']}")
    print(f"Word error rate: {result.wer:.2%}")
    print(f"Substitutions: {result.substitutions}")
    print(f"Deletions: {result.deletions}")
    print(f"Insertions: {result.insertions}")
    print(f"Correct words: {result.hits}")
    print(f"Processing time: {report['processing_seconds']}s")


if __name__ == "__main__":
    main()

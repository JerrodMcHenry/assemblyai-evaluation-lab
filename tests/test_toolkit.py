"""Offline tests: synthetic fixtures only, no API calls, no credentials."""

import tempfile
import unittest
from pathlib import Path

from evaluate import score
from inspect_report import low_confidence_words, render_markdown, validate, verify_analysis
from transcribe import TranscriptionFailed, build_report, output_path


def fake_response(**overrides):
    """Synthetic AssemblyAI transcript response (shape per SDK TranscriptResponse)."""
    words = [
        {"text": "We", "start": 0, "end": 200, "confidence": 0.99, "speaker": "A"},
        {"text": "need", "start": 200, "end": 400, "confidence": 0.95, "speaker": "A"},
        {"text": "SOC2.", "start": 400, "end": 900, "confidence": 0.41, "speaker": "A"},
        {"text": "Sure.", "start": 1200, "end": 1500, "confidence": 0.97, "speaker": "B"},
    ]
    response = {
        "id": "test-123",
        "status": "completed",
        "text": "We need SOC2. Sure.",
        "words": words,
        "utterances": [
            {"speaker": "A", "start": 0, "end": 900, "confidence": 0.78,
             "text": "We need SOC2.", "words": words[:3]},
            {"speaker": "B", "start": 1200, "end": 1500, "confidence": 0.97,
             "text": "Sure.", "words": words[3:]},
        ],
        "confidence": 0.83,
        "audio_duration": 2,
        "language_code": "en",
        "language_confidence": 0.98,
        "speech_model_used": "assemblyai-stt-3-7",
        "speech_understanding": {"response": {
            "summarization": {"status": "success", "summary": [
                {"start": 0, "end": 1500, "headline": "Compliance", "bullets": ["Needs SOC2"]}]},
            "action_items": {"status": "success", "items": [
                {"action_item": "Send SOC2 report", "quote": "We need SOC2.", "timestamp": 400}]},
        }},
    }
    response.update(overrides)
    return response


class TestWER(unittest.TestCase):
    ref = "the quick brown fox jumps"

    def test_perfect_match_ignores_case_and_punctuation(self):
        r = score(self.ref, "The quick, brown fox jumps.")
        self.assertEqual((r.wer, r.hits), (0.0, 5))

    def test_substitution(self):
        r = score(self.ref, "the quick brown box jumps")
        self.assertEqual((r.substitutions, r.deletions, r.insertions), (1, 0, 0))
        self.assertAlmostEqual(r.wer, 0.2)

    def test_missing_word(self):
        r = score(self.ref, "the quick fox jumps")
        self.assertEqual((r.substitutions, r.deletions, r.insertions), (0, 1, 0))

    def test_inserted_word(self):
        r = score(self.ref, "the very quick brown fox jumps")
        self.assertEqual((r.substitutions, r.deletions, r.insertions), (0, 0, 1))

    def test_empty_reference_rejected(self):
        with self.assertRaises(ValueError):
            score("   ", "anything")


class TestBuildReport(unittest.TestCase):
    def test_speaker_attributed_report(self):
        rep = build_report(fake_response(), 3.456, "call.mp3")
        self.assertEqual(rep["provider"], "AssemblyAI")
        self.assertEqual(rep["transcript_id"], "test-123")
        self.assertEqual(rep["processing_seconds"], 3.46)
        self.assertEqual(rep["speakers"], ["A", "B"])
        self.assertEqual(rep["utterances"][1],
                         {"speaker": "B", "start_ms": 1200, "end_ms": 1500,
                          "confidence": 0.97, "text": "Sure."})
        self.assertEqual(rep["words"][2]["speaker"], "A")
        self.assertEqual(rep["words"][2]["start_ms"], 400)
        su = rep["assemblyai_speech_understanding"]
        self.assertEqual(su["action_items"]["items"][0]["action_item"], "Send SOC2 report")
        self.assertTrue(validate(rep)["analysis_ready"])

    def test_missing_optional_metadata(self):
        resp = fake_response()
        for k in ("speech_model_used", "language_code", "language_confidence",
                  "audio_duration", "confidence", "utterances", "speech_understanding"):
            resp.pop(k)
        rep = build_report(resp, 1.0, "x.wav")
        self.assertIsNone(rep["speech_model_used"])
        self.assertEqual(rep["utterances"], [])
        self.assertIsNone(rep["assemblyai_speech_understanding"]["summarization"])
        v = validate(rep)
        self.assertEqual(v["errors"], [])
        self.assertFalse(v["analysis_ready"])
        self.assertTrue(any("language_code" in w for w in v["warnings"]))
        md = render_markdown(rep)  # must not crash
        self.assertIn("_not available_", md)
        self.assertIn("Summary not available", md)

    def test_error_status_raises(self):
        with self.assertRaises(TranscriptionFailed) as ctx:
            build_report({"id": "bad", "status": "error", "error": "Unsupported audio"}, 1, "x")
        self.assertIn("Unsupported audio", str(ctx.exception))

    def test_invalid_responses_raise(self):
        for bad in (None, {}, {"status": "processing"}, {"status": "completed", "text": None}):
            with self.assertRaises(TranscriptionFailed):
                build_report(bad, 1, "x")


class TestInspect(unittest.TestCase):
    def test_low_confidence_words_are_review_candidates(self):
        rep = build_report(fake_response(), 1, "call.mp3")
        low = low_confidence_words(rep, 0.6)
        self.assertEqual([w["text"] for w in low], ["SOC2."])
        md = render_markdown(rep)
        self.assertIn("not confirmed errors", md)
        self.assertIn("**[00:01] Speaker B:** Sure.", md)
        self.assertIn("accuracy was **not measured**", md)

    def test_legacy_report_still_valid_but_not_analysis_ready(self):
        legacy = {"provider": "OpenAI", "model": "gpt-transcribe",
                  "processing_seconds": 1.4, "text": "hello"}
        v = validate(legacy)
        self.assertEqual(v["errors"], [])
        self.assertFalse(v["analysis_ready"])

    def test_failed_status_and_missing_text_are_errors(self):
        v = validate({"provider": "AssemblyAI", "status": "error"})
        self.assertTrue(any("text" in e for e in v["errors"]))
        self.assertTrue(any("status" in e for e in v["errors"]))


class TestVerifyAnalysis(unittest.TestCase):
    def test_fabricated_quote_is_caught(self):
        rep = build_report(fake_response(), 1, "call.mp3")
        analysis = {"insights": [
            {"evidence": [{"quote": "we need soc2."}]},
            {"evidence": [{"quote": "We will sign by Friday."}]},
        ]}
        result = verify_analysis(rep, analysis)
        self.assertEqual(result["quotes_checked"], 2)
        self.assertEqual(result["missing"], ["We will sign by Friday."])


class TestOutputPath(unittest.TestCase):
    def test_descriptive_name_and_no_overwrite(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            p1 = output_path("https://assembly.ai/wildfires.mp3", reports_dir=d)
            self.assertTrue(p1.name.startswith("wildfires_assemblyai_"))
            p1.write_text("{}")
            p2 = output_path("https://assembly.ai/wildfires.mp3", reports_dir=d)
            self.assertNotEqual(p1, p2)


if __name__ == "__main__":
    unittest.main()

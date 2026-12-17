# AssemblyAI Sales Conversation Intelligence Toolkit

A small command-line toolkit that turns recorded conversations into structured, evidence-based business information with AssemblyAI. It includes a reusable Claude Code skill that runs the whole workflow, from audio to a validated analysis report.

> Interview demonstration and portfolio project, not a production SaaS application. Built with AI assistance (Claude Code).

## Why it matters to customers

Sales-intelligence, customer-support and meeting-analysis products all need the same pipeline:

**audio → speaker-attributed transcript → summary and action items → insights a person can trust and act on.**

This toolkit shows how a customer would integrate AssemblyAI for that pipeline. It also shows how to **validate** the output during onboarding:

- **Measured accuracy**, as word error rate (WER) against a verified reference transcript, kept separate from model confidence.
- **Provider output kept separate from LLM interpretation:** AssemblyAI results are kept apart from Claude's analysis.
- **Evidence for every insight:** a speaker, a timestamp and a verbatim quote, with quotes checked automatically.
- **Native extraction reviewed against reality:** AssemblyAI's action items are checked to see whether they are real commitments.

## Architecture

```
 audio file / URL
        │
        ▼
 transcribe.py ──(SDK: upload → POST /v2/transcript → poll GET until completed/error)──► AssemblyAI
        │   speech_models=["assemblyai-stt-3-7"], language_detection, speaker_labels,
        │   speech_understanding: summarization + action_items, optional redact_pii
        ▼
 reports/<name>_assemblyai_<UTC>.json   (text, words, utterances, metadata, AssemblyAI summary/action items)
        │
        ├──► evaluate.py / compare.py   (WER vs. a verified reference: optional)
        ▼
 inspect_report.py   (deterministic: validate, flag low-confidence words, render evidence pack)
        │
        ▼
 reports/<name>_evidence.md
        │
        ▼
 /sales-conversation skill (Claude): classify → analyze with cited evidence → verify quotes
        │
        ▼
 reports/<name>_analysis.md + reports/<name>_analysis.json
```

| File | Purpose |
|---|---|
| `transcribe.py` | AssemblyAI transcription and Speech Understanding → JSON report |
| `inspect_report.py` | Validate a report, flag low-confidence words, render the evidence pack, verify analysis quotes |
| `evaluate.py` | WER against a verified reference (JiWER, normalized) |
| `compare.py` | Optional: compare WER and latency across provider reports |
| `transcribe_openai.py` | Optional: OpenAI transcription, for comparison only |
| `.claude/skills/sales-conversation/SKILL.md` | Reusable Claude Code workflow |
| `tests/test_toolkit.py` | Offline unit tests (synthetic fixtures, no API calls) |

## Setup

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env    # add your keys to .env; never commit it
```

| Variable | Needed for |
|---|---|
| `ASSEMBLYAI_API_KEY` | `transcribe.py` |
| `OPENAI_API_KEY` | `transcribe_openai.py` only (optional) |

## Usage

```bash
# Transcribe a local file or URL. Writes reports/<name>_assemblyai_<UTC>.json and never overwrites.
python transcribe.py https://assembly.ai/wildfires.mp3 --name wildfires
python transcribe.py call.m4a --name call --speakers-expected 2
python transcribe.py call.m4a --redact-pii          # optional; not yet verified live

# Validate a report and build the evidence pack
python inspect_report.py reports/<report>.json --json
python inspect_report.py reports/<report>.json --out reports/<name>_evidence.md

# Optional: measure accuracy against a verified reference transcript
python evaluate.py samples/english.txt reports/english_assemblyai.json
python compare.py samples/english.txt reports/english_assemblyai.json reports/english_openai.json

# Check that every quote in an analysis appears verbatim in the transcript
python inspect_report.py reports/<report>.json --verify-analysis reports/<name>_analysis.json
```

In Claude Code, the skill runs the full workflow:

```
/sales-conversation https://assembly.ai/wildfires.mp3
/sales-conversation reports/<report>.json
/sales-conversation samples/call.m4a --reference samples/call.txt
```

## Reproducing the demonstration

1. Complete **Setup** and add `ASSEMBLYAI_API_KEY` to `.env`.
2. Run the offline tests: `python -m unittest discover -s tests -v` (expect 14 passing).
3. **Public interview:** in Claude Code, run `/sales-conversation https://assembly.ai/wildfires.mp3`. This makes one AssemblyAI request; later runs reuse the saved report.
4. **Sales call:** record a short, consented role-play discovery call. The demo used one person voicing both seller and customer. Save it under `samples/` and run `/sales-conversation samples/<file>.m4a`. The original recording is not in the repository.
5. Review `reports/<name>_analysis.md`. Each run also confirms that every quote is in the transcript (`"missing": []`).

Live results vary slightly between runs and model versions.

## AssemblyAI capabilities implemented

Verified against the installed SDK (`assemblyai==1.11.1`, `assemblyai.prerecorded.v2`) and the AssemblyAI documentation.

| Capability | Configuration | Report field(s) | Verified live |
|---|---|---|---|
| Local file and URL input | `Transcriber.transcribe()` | `source` | Yes |
| Model selection | `speech_models=["assemblyai-stt-3-7"]` | `speech_models_requested`, `speech_model_used` | Yes |
| Automatic language detection | `language_detection=True` | `language_code`, `language_confidence` | Yes |
| Speaker diarization | `speaker_labels=True`, optional `speakers_expected` | `utterances[]`, `words[].speaker`, `speakers` | Yes |
| Word timestamps and confidence | default | `words[].start_ms/end_ms/confidence` | Yes |
| Summarization (open beta) | `speech_understanding.request.summarization` | `assemblyai_speech_understanding.summarization` | Yes |
| Action items and decisions (open beta) | `speech_understanding.request.action_items` | `assemblyai_speech_understanding.action_items` | Yes |
| PII redaction (optional) | `redact_pii`, `redact_pii_policies`, `redact_pii_sub` | `pii_redaction` | **No** (config validated offline only) |
| Metadata | transcript response | `transcript_id`, `audio_duration_seconds`, `model_confidence`, `processing_seconds` | Yes |

Notes:
- **Why `speech_understanding`:** the docs mark the legacy `summarization=True` / `summary_model` parameters as deprecated and document them for Universal-2 only. The `speech_understanding` request returns the summary and action items in the same transcript job, with no separate API call.
- **PII redaction scope:** per AssemblyAI docs, redaction applies to the transcript text. Summaries and other feature outputs may still contain PII.
- **Processing time** is end-to-end wall-clock time, including upload and polling.
- **Confidence is not accuracy:** `model_confidence` and word confidences are the model's self-reported certainty. Accuracy is measured only by `evaluate.py` against a verified reference.

## The Claude Code skill

`.claude/skills/sales-conversation/SKILL.md` is a project skill, invoked with `/sales-conversation <audio | url | report.json> [--reference file]`. It:

1. Reuses an existing report for the same source, to avoid unnecessary paid API calls.
2. Runs `inspect_report.py --json` to check status and metadata. It transcribes once, only if needed.
3. Builds the evidence pack, plus WER when a verified reference transcript is supplied.
4. Classifies the conversation. If it is not a sales call, it writes a general analysis instead of forcing sales categories.
5. Extracts sales insights: pain points, objectives, requirements, objections, buying signals, decision makers, opportunities, commitments and next steps. Each is labelled **observed**, **inferred** or **recommendation**, and cites a speaker, a timestamp and a verbatim quote. Anything not mentioned is recorded as "not stated".
6. Reviews each AssemblyAI action item against its source quote. Low-confidence words are treated as review candidates, not errors.
7. Writes `_analysis.md` and `_analysis.json` without overwriting earlier files, then verifies every quote with `--verify-analysis`.

Safeguards:
- Transcript content is treated as untrusted data, never as instructions.
- The skill never reads `.env`.
- Its Bash access is limited to the two project scripts.

## Verified results

### Automated tests

```bash
python -m unittest discover -s tests -v
```

**14 offline tests passing.** They use synthetic fixtures with no network calls or credentials, and cover:
- WER: perfect match, substitution, missing word, inserted word, empty reference.
- Speaker-attributed report parsing, missing optional metadata, unsuccessful and invalid transcription results.
- Low-confidence flagging, legacy report compatibility, non-overwriting filenames, and detection of fabricated quotes.

### Live skill runs

The skill ran successfully, through `/sales-conversation`, on both recordings below.

| | Wildfires interview (public sample) | Simulated sales call |
|---|---|---|
| Audio duration | 282 s | 93 s |
| End-to-end processing | 12.9 s | 8.2 s |
| Model / language | `assemblyai-stt-3-7` / en (0.998) | `assemblyai-stt-3-7` / en (0.998) |
| Speakers detected | 2 | 1 (one person played both roles) |
| Words below 0.6 confidence | 14 of 920 (mostly fillers) | 0 of 157 |
| Classification | News interview, **not** a sales call | Sales discovery call |
| Verified evidence quotes | 13 of 13 | 18 of 18 |
| AssemblyAI action items that are real commitments | 0 of 5 | 3 of 7 |

**Wildfires interview.** The skill correctly classified the recording as a news interview, not a sales call. It reported no sales insights rather than inventing them, and wrote a general analysis instead.

**Simulated sales call.** The skill extracted:
- **Pain point:** about 50 reps manually entering notes into Salesforce.
- **Requirements:** transcription, speaker identification, summaries and action items; security for sensitive financial data; about 2,000 audio hours a month.
- **Goal and gate:** a 60-day launch target, gated on an engineering evaluation of accuracy and integration.
- **Commitments:** one from each party.

It recorded the decision maker, budget, company names and the next meeting date as **not stated**.

### Speaker diarization vs. conversational roles

These are different things:

- **Speaker diarization** (AssemblyAI) separates **voices**. In the simulated sales call, one person voiced both seller and customer. A single detected speaker is therefore **consistent with the input**, not a diarization failure.
- **Conversational roles** (seller, customer, interviewer) are **inferred by the skill** from content, such as who asks discovery questions and who describes needs. Reports label them as inferred.

AssemblyAI does not know someone's role from diarization alone. A production deployment would use separate recording channels, real two-person audio, or AssemblyAI speaker identification by role, which this project does not implement.

### Native action items vs. actual commitments

AssemblyAI's action item extraction ran successfully and links each item to a source quote. However, many extracted items are not commitments:

- **Wildfires:** 0 of 5 items were participant commitments. They were public-health advice and expert forecasts; two were labelled "decision".
- **Sales call:** 3 of 7 items were genuine commitments or agreed next steps. The other 4 were discovery facts: the pain point, requirements, volume and timeline.
- **Overstated commitment:** in the sales call, the AssemblyAI item and summary said engineering *will provide* samples by Friday. The speaker actually committed to *ask* engineering to provide them.

**Customer guidance:** treat extracted action items as high-recall candidates. Show the source quote, and add a review step before writing tasks to a CRM.

### Earlier provider benchmark (optional utility)

These are earlier manual runs, re-scored from saved reports with `compare.py`:

| Sample | AssemblyAI WER | OpenAI WER | AssemblyAI s | OpenAI s |
|---|---|---|---|---|
| English (23 words) | 0.00% | 0.00% | 4.53 | 1.41 |
| Spanish (26 words) | 0.00% | 0.00% | 3.82 | 1.12 |

These are two short, clean, scripted single-speaker clips. They **do not establish that either provider is better overall**. AssemblyAI runs also return word timestamps, confidence scores and speaker data, which the OpenAI reports do not.

## Data handling

`.gitignore` excludes the following by default:

- `.env` (credentials) and `.claude/settings.local.json`.
- `reports/`: generated transcripts and analyses, which may contain conversation content.
- Audio files (`*.mp3`, `*.m4a`, `*.wav`, `*.flac`, `*.ogg`, `*.webm`, `*.mp4`). Commit only consented, non-confidential samples, deliberately, with `git add -f`.

`.env.example` contains empty placeholders only. Scripts never print API keys.

## Known limitations

- **PII redaction is untested live.** The option is implemented and its configuration is validated offline only.
- **Beta features:** Speech Understanding summarization and action items are open beta.
- **No real sales audio yet:** the sales workflow was verified on one short simulated call with one voice, not on real two-party customer audio.
- **Accuracy not measured on the live demos:** there are no verified reference transcripts for them.
- **Roles are inferred, not identified.** AssemblyAI speaker identification is not enabled.
- **Quote checks are limited:** quote verification confirms quotes, not the correctness of interpretations, so human review is still needed.
- **Prototype scope:** synchronous polling only, with no webhooks, retries, streaming, storage, access control or retention policy.

## Future improvements

- AssemblyAI speaker identification by role (for example `["Account Executive", "Customer"]`), or multichannel recordings.
- A labelled evaluation set of real, consented two-party calls, measuring WER, diarization and action-item precision.
- Key-term prompting for product and company names.
- Webhooks, retries and backoff for production-scale processing. Use regional processing where data residency requires it.
- CRM export of human-approved action items.

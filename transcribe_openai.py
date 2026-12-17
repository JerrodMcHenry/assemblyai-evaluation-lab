import argparse
import json
import time
from pathlib import Path

from dotenv import load_dotenv
from openai import OpenAI

load_dotenv()

parser = argparse.ArgumentParser()
parser.add_argument("audio")
args = parser.parse_args()

client = OpenAI()

audio_path = Path(args.audio)

with audio_path.open("rb") as audio:
    start = time.perf_counter()

    result = client.audio.transcriptions.create(
        model="gpt-transcribe",
        file=audio,
    )

    elapsed = time.perf_counter() - start

report = {
    "provider": "OpenAI",
    "model": "gpt-transcribe",
    "processing_seconds": round(elapsed, 2),
    "text": result.text,
}

Path("reports").mkdir(exist_ok=True)

output = Path("reports") / f"{audio_path.stem}_openai.json"

output.write_text(
    json.dumps(report, indent=2, ensure_ascii=False),
    encoding="utf-8",
)

print(f"Processing time: {elapsed:.2f} seconds")
print(f"Report saved to: {output}")
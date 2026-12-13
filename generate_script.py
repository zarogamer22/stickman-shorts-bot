import asyncio
import json
import os
from pathlib import Path
import edge_tts
from google import genai
from google.genai import types

REPO_DIR = Path(__file__).resolve().parent
BUILD_DIR = REPO_DIR / "build"
BUILD_DIR.mkdir(parents=True, exist_ok=True)

VOICE = os.getenv("TTS_VOICE", "en-US-ChristopherNeural")
RATE = os.getenv("TTS_RATE", "+4%")


def ass_time(seconds: float) -> str:
    seconds = max(0.0, seconds)
    cs = int(round(seconds * 100))
    h = cs // 360000
    m = (cs % 360000) // 6000
    s = (cs % 6000) // 100
    c = cs % 100
    return f"{h}:{m:02d}:{s:02d}.{c:02d}"


def build_ass_from_words(word_events: list[dict], out_ass: Path) -> None:
    """
    Writes bottom-anchored (.ass) subtitles on a 1080x1920 canvas with
    word-by-word karaoke highlight timing so the active spoken word stands out.
    """
    header = """[Script Info]
ScriptType: v4.00+
PlayResX: 1080
PlayResY: 1920
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,Arial,70,&H0000FFFF,&H00FFFFFF,&H00101010,&H80000000,-1,0,0,0,100,100,0,0,1,4,2,2,80,80,240,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    chunks = []
    chunk_size = 5
    for i in range(0, len(word_events), chunk_size):
        group = word_events[i : i + chunk_size]
        if not group:
            continue
        start_t = group[0]["start"]
        end_t = max(group[-1]["end"], start_t + 0.35)

        karaoke_parts = []
        cursor = start_t
        for idx, item in enumerate(group):
            w_start = max(cursor, item["start"])
            w_end = max(w_start + 0.08, item["end"])
            if idx == len(group) - 1:
                w_end = max(w_end, end_t)
            dur_cs = max(8, int(round((w_end - w_start) * 100)))
            clean_word = item["word"].replace("{", "").replace("}", "").strip()
            if clean_word:
                karaoke_parts.append(f"{{\\kf{dur_cs}}}{clean_word}")
            cursor = w_end

        if karaoke_parts:
            chunks.append(
                f"Dialogue: 0,{ass_time(start_t)},{ass_time(end_t)},Default,,0,0,0,,{' '.join(karaoke_parts)}"
            )

    out_ass.write_text(header + "\n".join(chunks) + "\n", encoding="utf-8")


async def synth_voice_and_ass(narration_text: str, mp3_path: Path, ass_path: Path) -> None:
    communicate = edge_tts.Communicate(narration_text, VOICE, rate=RATE)
    word_events: list[dict] = []

    with mp3_path.open("wb") as audio_file:
        async for chunk in communicate.stream():
            ctype = chunk.get("type")
            if ctype == "audio":
                audio_file.write(chunk["data"])
            elif ctype == "WordBoundary":
                start_sec = chunk["offset"] / 10_000_000.0
                dur_sec = chunk["duration"] / 10_000_000.0
                word_events.append(
                    {
                        "word": chunk.get("text", ""),
                        "start": start_sec,
                        "end": start_sec + dur_sec,
                    }
                )

    if not word_events:
        words = narration_text.split()
        est_total = max(3.0, len(words) * 0.36)
        step = est_total / max(1, len(words))
        for idx, w in enumerate(words):
            s = idx * step
            word_events.append({"word": w, "start": s, "end": s + step})

    build_ass_from_words(word_events, ass_path)


def generate_plan() -> dict:
    api_key = os.environ.get("GEMINI_API_KEY")
    if not api_key:
        raise RuntimeError("GEMINI_API_KEY environment variable is not set.")

    client = genai.Client(api_key=api_key)
    prompt = """
Write a funny 7-scene YouTube Short script (target ~45-55 seconds spoken, about 105-125 total words)
in the style of "Bob Figures It Out": dry, deadpan internal narration about everyday life with his girlfriend.
Include natural mild swears where fitting (like damn, hell, crap, bullshit), without slurs.
Build a clear mini-story arc across the 7 scenes (setup -> girlfriend's request/question -> Bob's deadpan reaction -> escalation -> dry punchline).

Return ONLY valid JSON with this exact structure:
{
  "slug": "short_snake_case_slug",
  "title": "Catchy Short Title #shorts",
  "description": "Short description",
  "tags": ["shorts", "comedy", "relatable"],
  "scenes": [
    {
      "narration": "14-20 words of spoken narration for this beat.",
      "character": "dan",
      "visual_prompt": "Stylized 3D character scene prompt, consistent lighting, subtle motion, no text"
    }
  ]
}
Use "dan", "dan_alt", or "girlfriend" for "character" across the 7 scenes.
"""
    response = client.models.generate_content(
        model="gemini-2.5-flash",
        contents=prompt,
        config=types.GenerateContentConfig(response_mime_type="application/json"),
    )
    return json.loads(response.text)


async def main() -> None:
    plan = generate_plan()
    full_narration = " ".join(
        s["narration"].strip() for s in plan.get("scenes", []) if s.get("narration")
    ).strip()

    mp3_path = BUILD_DIR / "voiceover.mp3"
    ass_path = BUILD_DIR / "captions.ass"
    await synth_voice_and_ass(full_narration, mp3_path, ass_path)

    plan["full_narration"] = full_narration
    (BUILD_DIR / "current_plan.json").write_text(
        json.dumps(plan, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    print(f"Generated plan '{plan.get('slug', 'skit')}' + voiceover.mp3 + captions.ass")


if __name__ == "__main__":
    asyncio.run(main())

import asyncio
import json
import os
from pathlib import Path
from typing import List
import edge_tts
from google import genai
from pydantic import BaseModel, Field

HISTORY_FILE = Path("history.json")
BUILD_DIR = Path("build")
PLAN_FILE = BUILD_DIR / "current_plan.json"
VOICE_FILE = BUILD_DIR / "voiceover.mp3"
SRT_FILE = BUILD_DIR / "captions.srt"

VOICE_NAME = "en-US-AndrewNeural"
VOICE_RATE = "+8%"


class SceneBeat(BaseModel):
    scene_number: int
    narration: str = Field(description="Punchy first-person inner monologue line for this beat (8-16 words).")
    visual_prompt: str = Field(
        description="3D stylized character Dan (curly-haired teen in bedroom) expression, gesture, and subtle camera motion. No text or subtitles."
    )
    sfx: str = Field(description="One of: none, pop, whoosh, boom")


class ShortPlan(BaseModel):
    topic_slug: str = Field(description="Short 3-5 word snake_case topic ID.")
    title: str = Field(description="Relatable YouTube Short title under 75 chars including #shorts.")
    description: str = Field(description="Short punchy description with 4-5 hashtags.")
    tags: List[str] = Field(description="8 to 12 YouTube tags.")
    scenes: List[SceneBeat] = Field(description="Exactly 5 escalating comedic beats (hook, spiral, overthinking, false confidence, dry twist).")


def load_history() -> list[str]:
    if not HISTORY_FILE.exists():
        return []
    data = json.loads(HISTORY_FILE.read_text(encoding="utf-8"))
    return data.get("used_topics", [])


def save_history(topic_slug: str) -> None:
    topics = load_history()
    if topic_slug not in topics:
        topics.append(topic_slug)
    HISTORY_FILE.write_text(json.dumps({"used_topics": topics[-100:]}, indent=2), encoding="utf-8")


async def synthesize_voice_and_srt(full_text: str) -> None:
    communicate = edge_tts.Communicate(text=full_text, voice=VOICE_NAME, rate=VOICE_RATE)
    submaker = edge_tts.SubMaker()
    with open(VOICE_FILE, "wb") as audio_out:
        async for chunk in communicate.stream():
            if chunk["type"] == "audio":
                audio_out.write(chunk["data"])
            elif chunk["type"] in ("WordBoundary", "SentenceBoundary"):
                submaker.feed(chunk)
    SRT_FILE.write_text(submaker.get_srt(), encoding="utf-8")


def generate_plan() -> dict:
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("GEMINI_API_KEY environment variable is missing.")

    BUILD_DIR.mkdir(parents=True, exist_ok=True)
    used_topics = load_history()

    prompt = (
        "Write a funny, hyper-relatable 25-to-35 second vertical YouTube Short script in the style of "
        "'Bob Figures It Out' — deadpan, self-aware, slightly neurotic inner monologue about everyday teen/young-adult "
        "overthinking (e.g. replying to a text, pretending to understand something, calculating sleep left at 2 AM, "
        "rehearsing a 3-word order in your head, staring at a loading screen).\n"
        f"Do NOT repeat any of these already-used topics: {used_topics}.\n"
        "Structure into 5 fast beats:\n"
        "1. Immediate relatable hook\n"
        "2. Minor problem escalates in Dan's head\n"
        "3. Absurd mental math or fake scenario\n"
        "4. Confident terrible decision\n"
        "5. Dry comedic punchline.\n"
        "Each visual_prompt must describe Dan (a curly-haired teen in his bedroom) with clear facial expressions, "
        "head/hand gestures, and subtle camera motion suitable for a 2-second Image-to-Video clip."
    )

    client = genai.Client(api_key=api_key)
    response = client.models.generate_content(
        model="gemini-2.5-flash",
        contents=prompt,
        config={
            "response_mime_type": "application/json",
            "response_schema": ShortPlan,
        },
    )

    plan_obj = ShortPlan.model_validate_json(response.text)
    plan_dict = plan_obj.model_dump()

    full_narration = " ".join(beat["narration"].strip() for beat in plan_dict["scenes"])
    asyncio.run(synthesize_voice_and_srt(full_narration))

    PLAN_FILE.write_text(json.dumps(plan_dict, indent=2, ensure_ascii=False), encoding="utf-8")
    save_history(plan_dict["topic_slug"])
    print(f"Generated plan '{plan_dict['topic_slug']}' + voiceover + captions.")
    return plan_dict


if __name__ == "__main__":
    generate_plan()

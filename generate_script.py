import json
import os
import random
from google import genai
from google.genai import types

client = genai.Client(api_key=os.environ["GEMINI_API_KEY"])

TOPICS = [
    "ordering food when she says she isn't hungry",
    "getting ready to leave the house on time",
    "choosing a movie on Netflix for 45 minutes",
    "adjusting the thermostat or blanket at night",
    "driving together and giving last-second directions",
    "asking what is wrong when she says 'nothing'",
    "going to the store for 1 item and buying 14",
    "sharing a bed when one person takes 90% of the space",
    "deciding where to eat dinner",
    "taking a photo of her outfit until one looks right"
]

def main():
    with open("history.json", "r", encoding="utf-8") as f:
        history = json.load(f)

    topic_seed = random.choice(TOPICS)
    recent_titles = "\n".join(f"- {t}" for t in history[-60:])

    prompt = f"""
You are writing a viral 25-to-32 second vertical YouTube Short in the exact comedic style of 'bob.figures.it.out':
- Recurring character: Bob (a bald, minimal stickman in an orange hoodie) and his girlfriend (stickman with a ponytail in a purple top).
- Relatable, deadpan couple/everyday comedy with escalating absurdity and a punchy ending.
- Seed theme (adapt creatively, do not copy verbatim): {topic_seed}
- DO NOT repeat any premise or title from this past list:
{recent_titles}

Return ONLY valid JSON matching this schema:
{{
  "title": "Catchy Short title under 55 chars + #shorts #couplehumor #animation",
  "description": "Short relatable 1-sentence description with hashtags",
  "beats": [
    {{
      "scene": "couch | car | bed | kitchen | table",
      "bob_pose": "neutral | lean_in | facepalm | hands_up | shocked_back | slump",
      "bob_face": "blank | side_eye | shocked | smug | angry | sweat | deadpan",
      "gf_present": true,
      "gf_pose": "neutral | arms_crossed | pointing | phone | happy",
      "gf_face": "blank | smug | angry | innocent | side_eye",
      "caption": "Short punchy on-screen caption (max 9 words)",
      "duration": 2.4,
      "zoom": "none | punch_in | shake",
      "sfx": "none | pop | boom | crickets"
    }}
  ]
}}
Rules:
- Generate 7 to 9 beats.
- Each beat duration must be between 1.8 and 3.0 seconds (total 18–26 seconds).
- Keep captions crisp, readable, and funny like meme/comic subtitles.
"""

    response = client.models.generate_content(
        model="gemini-2.5-flash",
        contents=prompt,
        config=types.GenerateContentConfig(
            response_mime_type="application/json",
            temperature=0.95
        )
    )

    script_data = json.loads(response.text)
    with open("current_script.json", "w", encoding="utf-8") as f:
        json.dump(script_data, f, indent=2)

    history.append(script_data["title"])
    with open("history.json", "w", encoding="utf-8") as f:
        json.dump(history[-200:], f, indent=2)

    print("Generated:", script_data["title"])

if __name__ == "__main__":
    main()

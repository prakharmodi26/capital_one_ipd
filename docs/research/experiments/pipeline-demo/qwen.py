"""Ask Qwen about a photo. Reads QWEN_BASE_URL, QWEN_API_KEY and QWEN_MODEL from the environment."""

import base64
import io
import json
import math
import os

from openai import OpenAI
from PIL import Image

RULES_QUESTION = """You check photos against Capital One's photography guideline. Judge only what you see.
Return JSON only, no other text, in exactly this shape:
{
  "bright_light": {"status": "pass or fail or unsure", "reason": "one short sentence"},
  "natural_light": {"status": "...", "reason": "..."},
  "uncluttered": {"status": "...", "reason": "..."},
  "illustration_overlay": true or false,
  "ai_suspected": true or false,
  "mood_words": ["3 to 5 words"]
}
bright_light: bright and well lit, no dark shadows.
natural_light: no harsh, forced, filtered or colored light.
uncluttered: a bright, airy setting with simple details, not crowded.
illustration_overlay: drawings or graphics placed on top of the photo.
ai_suspected: the image looks AI-generated or heavily retouched."""

MOOD_QUESTION = (
    "Does this photo show A) a real moment where people seem natural and not performing for the camera, "
    "or B) an overly posed moment, like people smiling at the camera or at a phone? "   
    "Answer with one letter: A or B."
)


def client():
    return OpenAI(base_url=os.environ["QWEN_BASE_URL"].strip(), api_key=os.environ["QWEN_API_KEY"].strip())


def model():
    return os.environ.get("QWEN_MODEL", "qwen3-vl-32b").strip()


def image_part(path):
    """Shrink the photo and pack it into the message as base64 text."""
    img = Image.open(path).convert("RGB")
    img.thumbnail((1280, 1280))
    buffer = io.BytesIO()
    img.save(buffer, "JPEG", quality=90)
    data = base64.b64encode(buffer.getvalue()).decode()
    return {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + data}}


def judge_rules(path):
    reply = client().chat.completions.create(
        model=model(),
        messages=[{"role": "user", "content": [image_part(path), {"type": "text", "text": RULES_QUESTION}]}],
        max_tokens=600,
        temperature=0,
    )
    text = reply.choices[0].message.content
    return json.loads(text[text.find("{") : text.rfind("}") + 1])


def candid_score(path):
    reply = client().chat.completions.create(
        model=model(),
        messages=[{"role": "user", "content": [image_part(path), {"type": "text", "text": MOOD_QUESTION}]}],
        max_tokens=1,
        temperature=0,
        logprobs=True,
        top_logprobs=5,
    )
    top = reply.choices[0].logprobs.content[0].top_logprobs
    
    chance = {t.token.strip(): math.exp(t.logprob) for t in top}
    a, b = chance.get("A", 0.0), chance.get("B", 0.0)
    if a + b == 0:
        print("  (could not read A or B, Qwen's top tokens were:", [t.token for t in top], ")")
        return None
    return round(a / (a + b), 2)


def ask_qwen(path):
    answer = judge_rules(path)
    answer["candid_score"] = candid_score(path)
    return answer


if __name__ == "__main__":
    import sys

    print(json.dumps(ask_qwen(sys.argv[1]), indent=2))
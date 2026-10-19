"""Quick check that we can reach Qwen. Reads the address and key from the environment."""

import os

from openai import OpenAI

client = OpenAI(base_url=os.environ["QWEN_BASE_URL"], api_key=os.environ["QWEN_API_KEY"])

reply = client.chat.completions.create(
    model=os.environ.get("QWEN_MODEL", "qwen3-vl-32b"),
    messages=[{"role": "user", "content": "Reply with the single word: ready"}],
    max_tokens=10,
)
print(reply.choices[0].message.content, "| model:", reply.model)
# /// script
# requires-python = ">=3.12"
# dependencies = ["openai>=1.40", "python-dotenv>=1.0"]
# ///
"""Check that the Qwen endpoint is reachable with the credentials in .env.

Reads QWEN_BASE_URL, QWEN_API_KEY, and QWEN_MODEL from the .env file at the
repo root. Never prints the key or URL.

Run from the repo root:
  uv run scripts/unsplash/check_qwen.py
"""

import os
import sys
from pathlib import Path

from dotenv import load_dotenv
from openai import OpenAI

REPO_ROOT = Path(__file__).resolve().parents[2]
REQUIRED = ["QWEN_BASE_URL", "QWEN_API_KEY", "QWEN_MODEL"]


def main() -> None:
    load_dotenv(REPO_ROOT / ".env")

    missing = [name for name in REQUIRED if not os.getenv(name)]
    if missing:
        sys.exit(f"Missing in .env: {', '.join(missing)}")

    client = OpenAI(base_url=os.environ["QWEN_BASE_URL"], api_key=os.environ["QWEN_API_KEY"])

    response = client.chat.completions.create(
        model=os.environ["QWEN_MODEL"],
        messages=[{"role": "user", "content": "Reply with exactly: connection ok"}],
        temperature=0,
        max_tokens=20,
    )

    print(f"Model: {response.model}")
    print(f"Reply: {response.choices[0].message.content}")


if __name__ == "__main__":
    main()
"""
A1: Initializes the shared Groq LLM for Mohalla agents.
"""

import os
from functools import lru_cache

from dotenv import load_dotenv
from langchain_groq import ChatGroq

load_dotenv()

MODEL = os.getenv("MOHALLA_MODEL", "openai/gpt-oss-120b")


# A1: Reuse one LLM client per API key across all agents.
@lru_cache(maxsize=8)
def get_llm(api_key=None):

    api_key = api_key or os.getenv("GROQ_API_KEY_1")

    if not api_key:
        print("Groq API key not found. Running without LLM.")
        return None

    # A1: Connect Groq using the configured API key.
    return ChatGroq(
        api_key=api_key,
        model=MODEL,
        temperature=0,
        max_retries=1,
        timeout=60
    )

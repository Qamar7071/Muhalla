"""
A1: Initializes the shared Groq LLM for Mohalla agents.
"""

import os
from functools import lru_cache

from dotenv import load_dotenv
from langchain_groq import ChatGroq

load_dotenv()

MODEL = os.getenv("MOHALLA_MODEL", "openai/gpt-oss-120b")
TEMPERATURE = float(os.getenv("MOHALLA_TEMPERATURE", "0"))       # low for repeatable experiments
TIMEOUT = float(os.getenv("MOHALLA_LLM_TIMEOUT", "45"))           # A6: seconds per call
MAX_OUTPUT_TOKENS = int(os.getenv("MOHALLA_MAX_OUTPUT_TOKENS", "600"))  # token budget per call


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
        temperature=TEMPERATURE,
        max_retries=1,
        timeout=TIMEOUT,
        max_tokens=MAX_OUTPUT_TOKENS
    )

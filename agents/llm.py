
"""
A1: Initializes the shared Groq LLM for Mohalla agents.
"""

import os
from functools import lru_cache

from dotenv import load_dotenv
from langchain_groq import ChatGroq

load_dotenv()


# A1: Reuse one LLM client across all agents.
@lru_cache(maxsize=1)
def get_llm():

    api_key = os.getenv("GROQ_API_KEY_1")

    if not api_key:
        print("Groq API key not found. Running without LLM.")
        return None

    # A1: Connect Groq using the configured API key.
    return ChatGroq(
        api_key=api_key,
        model="openai/gpt-oss-120b",
        temperature=0,
        max_retries=2
    )

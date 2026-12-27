"""Language model access through Hugging Face Inference Providers (OpenAI-compatible), using langchain-openai.

HF_TOKEN      a fine-grained Hugging Face token with "Make calls to Inference Providers"
HF_MODEL      org/model, optionally with :fastest, :cheapest or :<provider>
LLM_BASE_URL  only to use another OpenAI-compatible server
No token means no language model: the agent then runs the same graph with its rule-based planner.
"""
import os
import re
from dataclasses import dataclass
from typing import Any

BASE_URL, MODEL = "https://router.huggingface.co/v1", "deepseek-ai/DeepSeek-V4.1-Flash"


@dataclass
class LLM:
    chat: Any      # a LangChain chat model
    label: str     # shown in answers, never contains the token


def from_env(env=None):
    e = os.environ if env is None else env; token = (e.get("HF_TOKEN") or "").strip()
    if not token: return None
    from langchain_openai import ChatOpenAI
    model = (e.get("HF_MODEL") or MODEL).strip()
    return LLM(ChatOpenAI(model=model, api_key=token, base_url=(e.get("LLM_BASE_URL") or BASE_URL).strip(), temperature=0, timeout=60, max_retries=1, max_completion_tokens=2000), f"Hugging Face: {model}")


def why(e):
    """Plain reason for a failed call. Never includes the token or the provider's raw text."""
    code = getattr(e, "status_code", None)
    return {400: "the provider refused the request; this model may not support tools, so try another HF_MODEL", 401: "the Hugging Face token was not accepted", 402: "the Hugging Face credit has run out", 403: "the token lacks the permission 'Make calls to Inference Providers'",
            404: "the model in HF_MODEL was not found", 422: "the provider refused the request; this model may not support tools, so try another HF_MODEL", 429: "the provider is limiting requests, try again later"}.get(code) or (f"the provider answered with status {code}" if code else f"the provider could not be reached or sent an unusable answer ({type(e).__name__})")


def text_of(message):
    """The visible text of a chat message, without any reasoning block."""
    c = message.content
    if isinstance(c, list): c = "\n".join(p.get("text", "") for p in c if isinstance(p, dict) and p.get("type") == "text")
    return re.sub(r"<think>.*?(</think>|$)", "", c or "", flags=re.S).strip()

"""
shared_llm.py — Single shared ChatNVIDIA instance from langchain_nvidia_ai_endpoints.
"""

import hashlib
import logging
import os

from langchain_nvidia_ai_endpoints import ChatNVIDIA

logger = logging.getLogger("julius.llm")


class LoggingChatNVIDIA(ChatNVIDIA):
    """ChatNVIDIA subclass that logs every call with a sha256 prompt hash for debugging."""

    def invoke(self, input_msgs, *args, **kwargs):
        prompt_str = str(input_msgs)
        phash = hashlib.sha256(prompt_str.encode("utf-8")).hexdigest()
        logger.info(f"🤖 LLM call (sync) — Model: {self.model} — Prompt Hash: {phash}")
        return super().invoke(input_msgs, *args, **kwargs)

    async def ainvoke(self, input_msgs, *args, **kwargs):
        prompt_str = str(input_msgs)
        phash = hashlib.sha256(prompt_str.encode("utf-8")).hexdigest()
        logger.info(f"🤖 LLM call (async) — Model: {self.model} — Prompt Hash: {phash}")
        return await super().ainvoke(input_msgs, *args, **kwargs)


_llm_instance = None
_creative_llm_instance = None


def get_swarm_llm() -> ChatNVIDIA:
    """Gets the ChatNVIDIA instance used by all 6 swarm agents (Singleton)."""
    global _llm_instance
    if _llm_instance is None:
        # Check both standard NVIDIA_API_KEY and custom NVIDIA_NIM_API_KEY for robustness
        api_key = os.getenv("NVIDIA_API_KEY") or os.getenv("NVIDIA_NIM_API_KEY")
        if not api_key:
            raise ValueError(
                "NVIDIA_API_KEY or NVIDIA_NIM_API_KEY environment variable not set"
            )

        model_name = os.getenv("NVIDIA_NIM_MODEL", "meta/llama-3.1-8b-instruct")
        _llm_instance = LoggingChatNVIDIA(
            model=model_name,
            api_key=api_key,
            temperature=0.0,
            top_p=0.1,
            seed=42,
            max_tokens=4096,
        )
        logger.info(f"🤖 LLM initialized (deterministic): {model_name}")
    return _llm_instance


def get_creative_llm() -> ChatNVIDIA:
    """Gets the creative ChatNVIDIA instance (Singleton) with temperature 0.3 for creative tasks (viz colors)."""
    global _creative_llm_instance
    if _creative_llm_instance is None:
        api_key = os.getenv("NVIDIA_API_KEY") or os.getenv("NVIDIA_NIM_API_KEY")
        if not api_key:
            raise ValueError(
                "NVIDIA_API_KEY or NVIDIA_NIM_API_KEY environment variable not set"
            )

        model_name = os.getenv("NVIDIA_NIM_MODEL", "meta/llama-3.1-8b-instruct")
        _creative_llm_instance = LoggingChatNVIDIA(
            model=model_name,
            api_key=api_key,
            temperature=0.3,
            top_p=0.1,
            seed=42,
            max_tokens=4096,
        )
        logger.info(f"🎨 Creative LLM initialized (temp=0.3): {model_name}")
    return _creative_llm_instance


def get_generator_llm() -> ChatNVIDIA:
    """Gets the ChatNVIDIA instance for code generation (Generator)."""
    return get_swarm_llm()


def get_shared_llm() -> ChatNVIDIA:
    """Legacy helper, alias to get_swarm_llm."""
    return get_swarm_llm()

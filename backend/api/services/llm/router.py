"""
LLM Router - Multi-provider routing for AI agents.

Supports:
- OpenAI (GPT-4o, GPT-4o-mini, etc.)
- DeepSeek (V3.2 - deepseek-chat, deepseek-reasoner)
- Google Gemini:
  * Gemini 3: gemini-3-pro-preview, gemini-3-flash-preview
  * Gemini 2.5: gemini-2.5-flash, gemini-2.5-flash-lite, gemini-2.5-pro
- Groq (Llama, Mixtral)
- OpenRouter (unified API for many providers)
"""

from __future__ import annotations

import logging
from typing import Any, Iterable

logger = logging.getLogger(__name__)

# Import OpenAI client (used for OpenAI, DeepSeek, Groq, OpenRouter)
try:
    from openai import AsyncOpenAI
except ImportError:
    AsyncOpenAI = None
    logger.warning("OpenAI package not installed. OpenAI/DeepSeek/Groq providers unavailable.")

# Import Google Generative AI
try:
    import google.generativeai as genai
    GOOGLE_AVAILABLE = True
except ImportError:
    genai = None
    GOOGLE_AVAILABLE = False
    logger.warning("google-generativeai package not installed. Google Gemini provider unavailable.")


class LLMRouter:
    """
    Routes LLM requests to the appropriate provider based on agent configuration.
    
    Configuration is loaded from api/config/llm_config.py
    """
    
    def __init__(self) -> None:
        from django.conf import settings
        
        # Initialize provider clients
        self._clients = {}
        
        # OpenAI client
        openai_key = getattr(settings, 'OPENAI_API_KEY', '')
        if AsyncOpenAI and openai_key:
            self._clients['openai'] = AsyncOpenAI(api_key=openai_key)
            logger.info("OpenAI client initialized")
        
        # DeepSeek client (OpenAI-compatible API)
        # Reference: https://api-docs.deepseek.com/quick_start/pricing
        deepseek_key = getattr(settings, 'DEEPSEEK_API_KEY', '')
        if AsyncOpenAI and deepseek_key:
            self._clients['deepseek'] = AsyncOpenAI(
                api_key=deepseek_key,
                base_url="https://api.deepseek.com"
            )
            logger.info("DeepSeek client initialized")
        
        # Groq client (OpenAI-compatible API)
        groq_key = getattr(settings, 'GROQ_API_KEY', '')
        if AsyncOpenAI and groq_key:
            self._clients['groq'] = AsyncOpenAI(
                api_key=groq_key,
                base_url="https://api.groq.com/openai/v1"
            )
            logger.info("Groq client initialized")
        
        # OpenRouter client (OpenAI-compatible API)
        openrouter_key = getattr(settings, 'OPENROUTER_API_KEY', '')
        if AsyncOpenAI and openrouter_key:
            self._clients['openrouter'] = AsyncOpenAI(
                api_key=openrouter_key,
                base_url="https://openrouter.ai/api/v1"
            )
            logger.info("OpenRouter client initialized")
        
        # Google Gemini
        google_key = getattr(settings, 'GOOGLE_API_KEY', '')
        if GOOGLE_AVAILABLE and google_key:
            genai.configure(api_key=google_key)
            self._clients['google'] = True  # Flag that Google is available
            logger.info("Google Gemini client initialized")

    async def generate(
        self,
        agent: str,
        messages: Iterable[dict[str, str]],
        *,
        temperature: float | None = None,
        model_override: str | None = None,
        use_cache: bool = True,
    ) -> str:
        """
        Generate a response using the configured model for the agent.
        
        Args:
            agent: Agent name (e.g., "product_manager", "backend_dev")
            messages: Chat messages in OpenAI format
            temperature: Override temperature (uses config default if None)
            model_override: Override model (format: "provider:model")
            use_cache: Whether to use LLM response caching (default: True)
            
        Returns:
            Generated response text
        """
        from api.config.llm_config import get_model_for_agent
        
        # Get configuration for this agent
        provider, model, config_temp = get_model_for_agent(agent)
        temp = temperature if temperature is not None else config_temp
        
        # Apply model override if provided
        if model_override:
            try:
                provider, model = model_override.split(":", 1)
                logger.info(f"LLM Router: {agent} using OVERRIDE {provider}:{model}")
            except ValueError:
                logger.warning(f"Invalid model_override format: {model_override}, using default")
        
        logger.info(f"LLM Router: {agent} -> {provider}:{model} (temp={temp})")
        
        # Convert messages to list for serialization
        messages_list = list(messages)
        
        # Check cache if enabled
        if use_cache:
            try:
                from ..cache import get_cached_llm_response
                import json
                
                prompt_str = json.dumps(messages_list, sort_keys=True)
                full_model = f"{provider}:{model}"
                
                cached = await get_cached_llm_response(full_model, prompt_str, temp)
                if cached:
                    logger.info(f"LLM Cache HIT for {agent} ({full_model})")
                    return cached
            except ImportError:
                pass  # Cache service not available
            except Exception as e:
                logger.warning(f"Cache lookup failed: {e}")
        
        # Route to the appropriate provider
        try:
            if provider == "openai":
                result = await self._call_openai(model, messages_list, temp)
            elif provider == "deepseek":
                result = await self._call_deepseek(model, messages_list, temp)
            elif provider == "google":
                result = await self._call_google(model, messages_list, temp)
            elif provider == "groq":
                result = await self._call_groq(model, messages_list, temp)
            elif provider == "openrouter":
                result = await self._call_openrouter(model, messages_list, temp)
            else:
                logger.error(f"Unknown provider: {provider}")
                return f"[ERROR] Unknown provider: {provider}"
            
            # Cache the result if enabled
            if use_cache and result and not result.startswith("[ERROR]"):
                try:
                    from ..cache import set_cached_llm_response
                    import json
                    
                    prompt_str = json.dumps(messages_list, sort_keys=True)
                    full_model = f"{provider}:{model}"
                    
                    await set_cached_llm_response(full_model, prompt_str, temp, result)
                except ImportError:
                    pass
                except Exception as e:
                    logger.warning(f"Cache save failed: {e}")
            
            return result
            
        except Exception as e:
            logger.exception(f"LLM API error for {provider}:{model}")
            return f"[ERROR] {provider} API failed: {str(e)}"

    async def _call_openai(
        self, model: str, messages: Iterable[dict[str, str]], temperature: float
    ) -> str:
        """Call OpenAI API."""
        client = self._clients.get('openai')
        if not client:
            raise RuntimeError("OpenAI client not configured. Set OPENAI_API_KEY in .env")
        
        response = await client.chat.completions.create(
            model=model,
            messages=list(messages),
            temperature=temperature,
        )
        return response.choices[0].message.content or ""

    async def _call_deepseek(
        self, model: str, messages: Iterable[dict[str, str]], temperature: float
    ) -> str:
        """
        Call DeepSeek API.
        
        DeepSeek V3.2 Models:
        - deepseek-chat: Non-thinking mode, general purpose
        - deepseek-reasoner: Thinking mode, for complex reasoning
        
        Reference: https://api-docs.deepseek.com/quick_start/pricing
        """
        client = self._clients.get('deepseek')
        if not client:
            raise RuntimeError("DeepSeek client not configured. Set DEEPSEEK_API_KEY in .env")
        
        response = await client.chat.completions.create(
            model=model,
            messages=list(messages),
            temperature=temperature,
        )
        return response.choices[0].message.content or ""

    async def _call_google(
        self, model: str, messages: Iterable[dict[str, str]], temperature: float
    ) -> str:
        """
        Call Google Gemini API.
        
        Models (as of Jan 2026):
        Gemini 3 (Preview):
        - gemini-3-pro-preview: Most intelligent, multimodal, agentic
        - gemini-3-flash-preview: Most balanced (speed + scale + intelligence)
        
        Gemini 2.5 (Stable):
        - gemini-2.5-flash: Fast + intelligent, best price-performance
        - gemini-2.5-flash-lite: Ultra fast, cost-efficient, high throughput
        - gemini-2.5-pro: Advanced thinking model, complex reasoning
        
        Reference: https://ai.google.dev/gemini-api/docs/models
        """
        if not GOOGLE_AVAILABLE or 'google' not in self._clients:
            raise RuntimeError("Google Gemini not configured. Set GOOGLE_API_KEY in .env")
        
        # Convert OpenAI message format to Gemini format
        gemini_messages = []
        system_instruction = None
        
        for msg in messages:
            role = msg.get("role", "user")
            content = msg.get("content", "")
            
            if role == "system":
                system_instruction = content
            elif role == "assistant":
                gemini_messages.append({"role": "model", "parts": [content]})
            else:  # user
                gemini_messages.append({"role": "user", "parts": [content]})
        
        # Create the model with system instruction
        # Gemini 2.5+ and 3.0 models support larger output tokens
        max_output_tokens = 65536 if model.startswith("gemini-2.5") or model.startswith("gemini-3") else 8192
        
        generation_config = {
            "temperature": temperature,
            "max_output_tokens": max_output_tokens,
        }
        
        gemini_model = genai.GenerativeModel(
            model_name=model,
            generation_config=generation_config,
            system_instruction=system_instruction
        )
        
        # Start chat and send messages
        chat = gemini_model.start_chat(history=gemini_messages[:-1] if len(gemini_messages) > 1 else [])
        
        # Send the last message
        last_message = gemini_messages[-1]["parts"][0] if gemini_messages else ""
        response = chat.send_message(last_message)
        
        return response.text

    async def _call_groq(
        self, model: str, messages: Iterable[dict[str, str]], temperature: float
    ) -> str:
        """
        Call Groq API.
        
        Models:
        - llama-3.1-8b-instant: Very fast
        - llama-3.1-70b-versatile: More capable
        - mixtral-8x7b-32768: Good balance
        """
        client = self._clients.get('groq')
        if not client:
            raise RuntimeError("Groq client not configured. Set GROQ_API_KEY in .env")
        
        response = await client.chat.completions.create(
            model=model,
            messages=list(messages),
            temperature=temperature,
        )
        return response.choices[0].message.content or ""

    async def _call_openrouter(
        self, model: str, messages: Iterable[dict[str, str]], temperature: float
    ) -> str:
        """
        Call OpenRouter API.
        
        OpenRouter provides access to many models via a unified API.
        Model format: provider/model (e.g., "anthropic/claude-3-sonnet")
        """
        client = self._clients.get('openrouter')
        if not client:
            raise RuntimeError("OpenRouter client not configured. Set OPENROUTER_API_KEY in .env")
        
        response = await client.chat.completions.create(
            model=model,
            messages=list(messages),
            temperature=temperature,
        )
        return response.choices[0].message.content or ""


# Global router instance (lazily initialized on first use)
_router_instance = None


def get_router() -> LLMRouter:
    """Get or create the global router instance."""
    global _router_instance
    if _router_instance is None:
        _router_instance = LLMRouter()
    return _router_instance


# For backwards compatibility
router = property(lambda self: get_router())


class _RouterProxy:
    """Proxy class to lazily initialize the router."""
    
    async def generate(self, *args, **kwargs):
        return await get_router().generate(*args, **kwargs)


router = _RouterProxy()

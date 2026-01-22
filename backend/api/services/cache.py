"""
Cache service for LLM responses and other expensive operations.
"""

import hashlib
import json
import logging
from datetime import datetime, timedelta
from typing import Optional, Any
from django.core.cache import cache
from django.conf import settings

logger = logging.getLogger(__name__)

# Cache configuration
LLM_CACHE_TTL = getattr(settings, 'LLM_CACHE_TTL', 60 * 60 * 24 * 7)  # 7 days default
LLM_CACHE_ENABLED = getattr(settings, 'LLM_CACHE_ENABLED', True)


def _generate_cache_key(model: str, prompt: str, temperature: float) -> str:
    """Generate a deterministic cache key for an LLM request."""
    content = f"{model}:{temperature}:{prompt}"
    return hashlib.sha256(content.encode()).hexdigest()


def _generate_prompt_hash(prompt: str) -> str:
    """Generate a hash of just the prompt for indexing."""
    return hashlib.sha256(prompt.encode()).hexdigest()


async def get_cached_llm_response(
    model: str, 
    prompt: str, 
    temperature: float
) -> Optional[str]:
    """
    Get a cached LLM response if available.
    
    Returns None if not cached or cache is disabled.
    """
    if not LLM_CACHE_ENABLED:
        return None
    
    cache_key = _generate_cache_key(model, prompt, temperature)
    
    # Try Django cache first (fast)
    cached = cache.get(f'llm:{cache_key}')
    if cached:
        logger.debug(f"LLM cache hit (Django cache): {cache_key[:16]}...")
        return cached
    
    # Try database cache (persistent)
    try:
        from ..models import LLMCache
        
        entry = await _get_db_cache_entry(cache_key)
        if entry:
            # Update hit count and refresh Django cache
            await _update_cache_hit(entry)
            cache.set(f'llm:{cache_key}', entry.response, timeout=LLM_CACHE_TTL)
            logger.debug(f"LLM cache hit (DB): {cache_key[:16]}... (hits: {entry.hit_count})")
            return entry.response
    except Exception as e:
        logger.warning(f"Error checking DB cache: {e}")
    
    return None


async def set_cached_llm_response(
    model: str,
    prompt: str,
    temperature: float,
    response: str,
    tokens_input: int = 0,
    tokens_output: int = 0
) -> None:
    """
    Cache an LLM response.
    
    Stores in both Django cache (fast) and database (persistent).
    """
    if not LLM_CACHE_ENABLED:
        return
    
    cache_key = _generate_cache_key(model, prompt, temperature)
    prompt_hash = _generate_prompt_hash(prompt)
    
    # Store in Django cache (fast access)
    cache.set(f'llm:{cache_key}', response, timeout=LLM_CACHE_TTL)
    
    # Store in database (persistent)
    try:
        from ..models import LLMCache
        from django.utils import timezone
        from asgiref.sync import sync_to_async
        
        expires_at = timezone.now() + timedelta(seconds=LLM_CACHE_TTL)
        
        @sync_to_async
        def save_cache_entry():
            LLMCache.objects.update_or_create(
                cache_key=cache_key,
                defaults={
                    'model': model,
                    'prompt_hash': prompt_hash,
                    'temperature': temperature,
                    'response': response,
                    'tokens_input': tokens_input,
                    'tokens_output': tokens_output,
                    'expires_at': expires_at,
                }
            )
        
        await save_cache_entry()
        logger.debug(f"LLM response cached: {cache_key[:16]}...")
    except Exception as e:
        logger.warning(f"Error saving to DB cache: {e}")


async def _get_db_cache_entry(cache_key: str):
    """Get cache entry from database."""
    from ..models import LLMCache
    from django.utils import timezone
    from asgiref.sync import sync_to_async
    
    @sync_to_async
    def get_entry():
        try:
            entry = LLMCache.objects.get(cache_key=cache_key)
            # Check if expired
            if entry.expires_at and entry.expires_at < timezone.now():
                entry.delete()
                return None
            return entry
        except LLMCache.DoesNotExist:
            return None
    
    return await get_entry()


async def _update_cache_hit(entry):
    """Update cache hit count."""
    from asgiref.sync import sync_to_async
    
    @sync_to_async
    def update():
        entry.increment_hit()
    
    await update()


def get_cache_stats() -> dict:
    """Get cache statistics."""
    stats = cache.get('llm_cache_stats', {'total': 0, 'by_model': {}})
    
    # Add Django cache info
    try:
        from django.core.cache import caches
        default_cache = caches['default']
        if hasattr(default_cache, '_cache'):
            stats['django_cache_size'] = len(default_cache._cache)
    except Exception:
        pass
    
    return stats


def clear_cache(model: str = None) -> int:
    """
    Clear LLM cache entries.
    
    Args:
        model: If specified, only clear entries for this model.
                If None, clear all entries.
    
    Returns:
        Number of entries cleared.
    """
    from ..models import LLMCache
    
    if model:
        entries = LLMCache.objects.filter(model=model)
    else:
        entries = LLMCache.objects.all()
    
    count = entries.count()
    
    # Clear from Django cache
    for entry in entries:
        cache.delete(f'llm:{entry.cache_key}')
    
    # Clear from database
    entries.delete()
    
    logger.info(f"Cleared {count} cache entries" + (f" for model {model}" if model else ""))
    return count


# Cache decorators for common operations

def cached_spec(ttl: int = 3600):
    """Decorator to cache spec generation."""
    def decorator(func):
        async def wrapper(prompt: str, *args, **kwargs):
            cache_key = f'spec:{hashlib.sha256(prompt.encode()).hexdigest()[:16]}'
            
            # Check cache
            cached = cache.get(cache_key)
            if cached:
                logger.debug(f"Spec cache hit: {cache_key}")
                return cached
            
            # Generate and cache
            result = await func(prompt, *args, **kwargs)
            cache.set(cache_key, result, timeout=ttl)
            return result
        
        return wrapper
    return decorator


def cached_validation(ttl: int = 1800):
    """Decorator to cache validation results."""
    def decorator(func):
        async def wrapper(spec: dict, backend_files: dict, frontend_files: dict, *args, **kwargs):
            # Generate key from content hashes
            content_hash = hashlib.sha256(
                json.dumps(spec, sort_keys=True).encode() +
                json.dumps(sorted(backend_files.keys())).encode() +
                json.dumps(sorted(frontend_files.keys())).encode()
            ).hexdigest()[:16]
            
            cache_key = f'validation:{content_hash}'
            
            # Check cache
            cached = cache.get(cache_key)
            if cached:
                logger.debug(f"Validation cache hit: {cache_key}")
                return cached
            
            # Validate and cache
            result = await func(spec, backend_files, frontend_files, *args, **kwargs)
            cache.set(cache_key, result, timeout=ttl)
            return result
        
        return wrapper
    return decorator

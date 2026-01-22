"""
Django Signals for AppBuilder - auto-cleanup, notifications, and event handling.
"""

import logging
from django.db.models.signals import post_save, pre_delete, post_delete
from django.dispatch import receiver, Signal
from django.core.cache import cache

logger = logging.getLogger(__name__)

# Custom signals
run_started = Signal()  # Sent when a run starts
run_completed = Signal()  # Sent when a run completes (success or failure)
run_status_changed = Signal()  # Sent when run status changes
agent_started = Signal()  # Sent when an agent starts processing
agent_completed = Signal()  # Sent when an agent finishes
sandbox_started = Signal()  # Sent when sandbox is deployed
sandbox_stopped = Signal()  # Sent when sandbox is stopped


# --- Run Model Signals ---

@receiver(post_save, sender='api.Run')
def on_run_saved(sender, instance, created, **kwargs):
    """Handle run creation and updates."""
    if created:
        logger.info(f"New run created: {instance.id}")
        # Notify WebSocket clients
        try:
            from .consumers import send_run_event_sync
            send_run_event_sync(
                str(instance.id), 
                'run', 
                'created', 
                f'New run started: {instance.prompt[:50]}...'
            )
        except Exception as e:
            logger.warning(f"Failed to send WebSocket notification: {e}")
    else:
        # Check for status changes
        if hasattr(instance, '_original_status') and instance._original_status != instance.status:
            logger.info(f"Run {instance.id} status changed: {instance._original_status} -> {instance.status}")
            run_status_changed.send(
                sender=sender,
                run=instance,
                old_status=instance._original_status,
                new_status=instance.status
            )


@receiver(pre_delete, sender='api.Run')
def on_run_pre_delete(sender, instance, **kwargs):
    """Cleanup before run is deleted."""
    logger.info(f"Preparing to delete run: {instance.id}")
    
    # Stop sandbox if running
    if instance.sandbox_running:
        try:
            from .services.sandbox import stop_sandbox
            import asyncio
            
            async def cleanup():
                await stop_sandbox(str(instance.id))
            
            try:
                loop = asyncio.get_event_loop()
                if loop.is_running():
                    asyncio.create_task(cleanup())
                else:
                    loop.run_until_complete(cleanup())
            except RuntimeError:
                asyncio.run(cleanup())
                
            logger.info(f"Stopped sandbox for run {instance.id}")
        except Exception as e:
            logger.warning(f"Failed to stop sandbox for run {instance.id}: {e}")
    
    # Clear related cache entries
    cache_keys = [
        f'run_{instance.id}_events',
        f'run_{instance.id}_state',
        f'run_{instance.id}_outputs',
    ]
    cache.delete_many(cache_keys)


@receiver(post_delete, sender='api.Run')
def on_run_deleted(sender, instance, **kwargs):
    """Cleanup after run is deleted."""
    logger.info(f"Run deleted: {instance.id}")
    
    # Clean up bundle files if they exist
    if instance.bundle_key:
        try:
            from .services import supabase as supa
            import asyncio
            
            async def delete_bundle():
                # Local storage cleanup
                if instance.bundle_key.startswith("local://"):
                    from pathlib import Path
                    _, rest = instance.bundle_key.split("local://", 1)
                    bucket, rel_path = rest.split("/", 1)
                    workspace_root = Path(__file__).parent.parent
                    bundle_path = workspace_root / ".storage" / bucket / rel_path
                    if bundle_path.exists():
                        bundle_path.unlink()
                        logger.info(f"Deleted local bundle: {bundle_path}")
            
            try:
                loop = asyncio.get_event_loop()
                if loop.is_running():
                    asyncio.create_task(delete_bundle())
                else:
                    loop.run_until_complete(delete_bundle())
            except RuntimeError:
                asyncio.run(delete_bundle())
                
        except Exception as e:
            logger.warning(f"Failed to delete bundle for run {instance.id}: {e}")
    
    # Clean up sandbox workspace directory
    try:
        from pathlib import Path
        import shutil
        
        workspace_root = Path(__file__).parent.parent
        sandbox_dir = workspace_root / ".sandboxes" / str(instance.id)
        if sandbox_dir.exists():
            shutil.rmtree(sandbox_dir)
            logger.info(f"Deleted sandbox directory: {sandbox_dir}")
    except Exception as e:
        logger.warning(f"Failed to delete sandbox directory for run {instance.id}: {e}")


# --- AgentOutput Model Signals ---

@receiver(post_save, sender='api.AgentOutput')
def on_agent_output_saved(sender, instance, created, **kwargs):
    """Handle agent output creation and updates."""
    if created:
        logger.debug(f"Agent output created: {instance.agent_type} for run {instance.run_id}")
    
    # Notify WebSocket clients about agent progress
    try:
        from .consumers import send_run_event_sync
        send_run_event_sync(
            str(instance.run_id),
            instance.agent_type,
            instance.status,
            instance.message
        )
    except Exception as e:
        logger.warning(f"Failed to send agent output notification: {e}")


# --- LLMCache Model Signals ---

@receiver(post_save, sender='api.LLMCache')
def on_llm_cache_saved(sender, instance, created, **kwargs):
    """Handle LLM cache entry creation."""
    if created:
        logger.debug(f"LLM response cached: {instance.model} (key: {instance.cache_key[:8]}...)")
        
        # Update cache stats
        cache_stats_key = 'llm_cache_stats'
        stats = cache.get(cache_stats_key, {'total': 0, 'by_model': {}})
        stats['total'] += 1
        stats['by_model'][instance.model] = stats['by_model'].get(instance.model, 0) + 1
        cache.set(cache_stats_key, stats, timeout=None)


# --- Custom Signal Handlers ---

@receiver(run_completed)
def on_run_completed(sender, run, success, **kwargs):
    """Handle run completion."""
    logger.info(f"Run {run.id} completed: {'success' if success else 'failed'}")
    
    # Update run metrics in cache
    metrics_key = 'run_metrics'
    metrics = cache.get(metrics_key, {
        'total_runs': 0,
        'successful_runs': 0,
        'failed_runs': 0,
    })
    
    metrics['total_runs'] += 1
    if success:
        metrics['successful_runs'] += 1
    else:
        metrics['failed_runs'] += 1
    
    cache.set(metrics_key, metrics, timeout=None)
    
    # Send notification
    try:
        from .consumers import send_run_event_sync
        send_run_event_sync(
            str(run.id),
            'run',
            'completed' if success else 'failed',
            f'Run {"completed successfully" if success else "failed"}'
        )
    except Exception as e:
        logger.warning(f"Failed to send completion notification: {e}")


@receiver(sandbox_started)
def on_sandbox_started(sender, run_id, frontend_url, backend_url, **kwargs):
    """Handle sandbox startup."""
    logger.info(f"Sandbox started for run {run_id}: {frontend_url}")
    
    # Notify WebSocket clients
    try:
        from .consumers import send_run_event_sync
        send_run_event_sync(
            run_id,
            'sandbox',
            'started',
            f'Sandbox running at {frontend_url}',
            {'frontend_url': frontend_url, 'backend_url': backend_url}
        )
    except Exception as e:
        logger.warning(f"Failed to send sandbox notification: {e}")


@receiver(sandbox_stopped)
def on_sandbox_stopped(sender, run_id, **kwargs):
    """Handle sandbox shutdown."""
    logger.info(f"Sandbox stopped for run {run_id}")
    
    # Clean up port reservations
    try:
        from .services.sandbox import _release_port, _sandboxes
        
        sandbox = _sandboxes.get(run_id)
        if sandbox:
            if sandbox.get('ports'):
                _release_port(sandbox['ports'].get('frontend'))
                _release_port(sandbox['ports'].get('backend'))
    except Exception as e:
        logger.warning(f"Failed to release ports for run {run_id}: {e}")


# --- Utility Functions ---

def emit_run_signal(signal_type: str, run, **kwargs):
    """Utility to emit run-related signals."""
    signals = {
        'started': run_started,
        'completed': run_completed,
        'status_changed': run_status_changed,
    }
    
    signal = signals.get(signal_type)
    if signal:
        signal.send(sender=run.__class__, run=run, **kwargs)


def emit_agent_signal(signal_type: str, agent_output, **kwargs):
    """Utility to emit agent-related signals."""
    signals = {
        'started': agent_started,
        'completed': agent_completed,
    }
    
    signal = signals.get(signal_type)
    if signal:
        signal.send(sender=agent_output.__class__, agent_output=agent_output, **kwargs)


def emit_sandbox_signal(signal_type: str, run_id: str, **kwargs):
    """Utility to emit sandbox-related signals."""
    signals = {
        'started': sandbox_started,
        'stopped': sandbox_stopped,
    }
    
    signal = signals.get(signal_type)
    if signal:
        signal.send(sender=None, run_id=run_id, **kwargs)

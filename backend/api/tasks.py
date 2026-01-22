"""
Celery tasks for distributed agent processing.
"""

import logging
import asyncio
from celery import shared_task
from django.core.cache import cache

logger = logging.getLogger(__name__)


def get_or_create_event_loop():
    """Get existing event loop or create a new one."""
    try:
        loop = asyncio.get_event_loop()
        if loop.is_closed():
            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)
        return loop
    except RuntimeError:
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        return loop


@shared_task(bind=True, max_retries=3, default_retry_delay=60)
def run_agent_task(self, run_id: str, agent_name: str, input_data: dict, model_overrides: dict = None):
    """
    Execute a single agent as a Celery task.
    
    This allows agents to run on separate workers, distributing load.
    """
    from .views import RUNS
    from .agents import product_manager, backend_dev, frontend_dev, monitor, qa_testing, database_dev
    
    logger.info(f"[Celery] Starting {agent_name} for run {run_id}")
    
    try:
        run = RUNS.get(run_id)
        if not run:
            logger.error(f"Run {run_id} not found")
            return {'status': 'error', 'message': 'Run not found'}
        
        loop = get_or_create_event_loop()
        
        # Map agent names to their functions
        agent_map = {
            'product_manager': lambda: product_manager.generate_spec(
                input_data.get('prompt', ''),
                model_overrides=model_overrides
            ),
            'backend_dev': lambda: backend_dev.generate_code(
                input_data.get('spec', {}),
                model_overrides=model_overrides
            ),
            'frontend_dev': lambda: frontend_dev.generate_code(
                input_data.get('spec', {}),
                storage_mode=input_data.get('storage_mode', 'local'),
                model_overrides=model_overrides
            ),
            'database_dev': lambda: database_dev.generate_code(
                input_data.get('spec', {}),
                model_overrides=model_overrides
            ),
            'monitor': lambda: monitor.validate_alignment(
                input_data.get('spec', {}),
                input_data.get('backend_files', {}),
                input_data.get('frontend_files', {}),
                model_overrides=model_overrides
            ),
            'qa_testing': lambda: qa_testing.run_tests(
                input_data.get('spec', {}),
                input_data.get('backend_files', {}),
                input_data.get('frontend_files', {}),
                model_overrides=model_overrides
            ),
        }
        
        agent_fn = agent_map.get(agent_name)
        if not agent_fn:
            return {'status': 'error', 'message': f'Unknown agent: {agent_name}'}
        
        # Run the async agent function
        result = loop.run_until_complete(agent_fn())
        
        logger.info(f"[Celery] Completed {agent_name} for run {run_id}")
        
        return {
            'status': 'success',
            'agent': agent_name,
            'result': result
        }
        
    except Exception as e:
        logger.exception(f"[Celery] Error in {agent_name} for run {run_id}: {e}")
        
        # Retry on certain errors
        if 'rate limit' in str(e).lower() or 'timeout' in str(e).lower():
            raise self.retry(exc=e)
        
        return {
            'status': 'error',
            'agent': agent_name,
            'message': str(e)
        }


@shared_task(bind=True)
def run_workflow_task(self, run_id: str, prompt: str, auto_approve: bool = True, 
                      model_overrides: dict = None, storage_mode: str = 'local'):
    """
    Execute the entire workflow as a Celery task.
    
    This is the main entry point for async workflow execution.
    """
    logger.info(f"[Celery] Starting workflow for run {run_id}")
    
    try:
        from .views import _run_workflow, RUNS, RunState
        import time
        
        # Create run state
        run = RunState(
            id=run_id,
            prompt=prompt,
            auto_approve=auto_approve,
            model_overrides=model_overrides or {},
            storage_mode=storage_mode
        )
        RUNS[run_id] = run
        
        # Run the workflow
        loop = get_or_create_event_loop()
        loop.run_until_complete(_run_workflow(run))
        
        logger.info(f"[Celery] Workflow completed for run {run_id}: {run.status}")
        
        return {
            'status': run.status,
            'run_id': run_id,
            'frontend_url': run.sandbox.get('frontend_url') if run.sandbox else None,
            'backend_url': run.sandbox.get('backend_url') if run.sandbox else None,
        }
        
    except Exception as e:
        logger.exception(f"[Celery] Workflow failed for run {run_id}: {e}")
        return {
            'status': 'failed',
            'run_id': run_id,
            'error': str(e)
        }


@shared_task
def process_follow_up(run_id: str, follow_up_prompt: str):
    """
    Process a follow-up request for an existing run.
    """
    logger.info(f"[Celery] Processing follow-up for run {run_id}")
    
    try:
        from .views import RUNS, handle_follow_up
        
        run = RUNS.get(run_id)
        if not run:
            return {'status': 'error', 'message': 'Run not found'}
        
        loop = get_or_create_event_loop()
        result = loop.run_until_complete(handle_follow_up(run_id, follow_up_prompt))
        
        return {
            'status': 'success',
            'run_id': run_id,
            'result': result
        }
        
    except Exception as e:
        logger.exception(f"[Celery] Follow-up failed for run {run_id}: {e}")
        return {
            'status': 'error',
            'message': str(e)
        }


@shared_task
def cleanup_old_runs(days: int = 7):
    """
    Clean up runs older than specified days.
    
    Should be scheduled periodically via Celery Beat.
    """
    from datetime import datetime, timedelta
    from .views import RUNS
    from .services.sandbox import stop_sandbox
    
    logger.info(f"[Celery] Cleaning up runs older than {days} days")
    
    cutoff = datetime.now() - timedelta(days=days)
    cutoff_timestamp = cutoff.timestamp()
    
    cleaned = 0
    for run_id, run in list(RUNS.items()):
        if run.created_at < cutoff_timestamp and run.status in ('completed', 'failed', 'cancelled'):
            # Stop sandbox if running
            if run.sandbox and run.sandbox.get('running'):
                try:
                    loop = get_or_create_event_loop()
                    loop.run_until_complete(stop_sandbox(run_id))
                except Exception as e:
                    logger.warning(f"Failed to stop sandbox for {run_id}: {e}")
            
            # Remove from memory
            del RUNS[run_id]
            cleaned += 1
    
    logger.info(f"[Celery] Cleaned up {cleaned} old runs")
    return {'cleaned': cleaned}


@shared_task
def cleanup_orphan_containers():
    """
    Clean up orphaned Docker containers.
    
    Should be scheduled periodically via Celery Beat.
    """
    from .services.sandbox import _cleanup_old_containers
    
    logger.info("[Celery] Cleaning up orphan containers")
    _cleanup_old_containers()
    return {'status': 'completed'}


@shared_task
def cleanup_expired_cache():
    """
    Clean up expired LLM cache entries.
    
    Should be scheduled periodically via Celery Beat.
    """
    from django.utils import timezone
    from .models import LLMCache
    
    logger.info("[Celery] Cleaning up expired cache entries")
    
    try:
        expired = LLMCache.objects.filter(expires_at__lt=timezone.now())
        count = expired.count()
        expired.delete()
        logger.info(f"[Celery] Deleted {count} expired cache entries")
        return {'deleted': count}
    except Exception as e:
        logger.warning(f"[Celery] Cache cleanup failed: {e}")
        return {'error': str(e)}


@shared_task
def warmup_llm_cache(prompts: list[str], model: str = 'gpt-4o-mini'):
    """
    Warmup LLM cache with common prompts.
    """
    from .services.llm.router import LLMRouter
    
    logger.info(f"[Celery] Warming up cache with {len(prompts)} prompts")
    
    router = LLMRouter()
    cached = 0
    
    loop = get_or_create_event_loop()
    
    for prompt in prompts:
        try:
            # This will cache the response
            loop.run_until_complete(router.generate(
                agent_name='cache_warmup',
                prompt=prompt,
                model_override={'model': model, 'temperature': 0.1}
            ))
            cached += 1
        except Exception as e:
            logger.warning(f"[Celery] Failed to cache prompt: {e}")
    
    logger.info(f"[Celery] Warmed up {cached} prompts")
    return {'cached': cached}


@shared_task
def collect_metrics():
    """
    Collect and cache system metrics.
    
    Should be scheduled frequently via Celery Beat.
    """
    from .views import RUNS
    from .services.sandbox import _sandboxes
    
    metrics = {
        'active_runs': len([r for r in RUNS.values() if r.status == 'running']),
        'total_runs': len(RUNS),
        'pending_runs': len([r for r in RUNS.values() if r.status == 'pending']),
        'completed_runs': len([r for r in RUNS.values() if r.status == 'completed']),
        'failed_runs': len([r for r in RUNS.values() if r.status == 'failed']),
        'active_sandboxes': len([s for s in _sandboxes.values() if s.get('running')]),
    }
    
    cache.set('system_metrics', metrics, timeout=60)
    logger.debug(f"[Celery] Collected metrics: {metrics}")
    
    return metrics

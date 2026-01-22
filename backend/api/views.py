"""
API views for AppBuilder backend.
"""

from __future__ import annotations

import asyncio
import json
import logging
import queue  # Thread-safe queue
import threading
import time
import uuid
from pathlib import Path
from typing import Any, Dict

from django.http import (
    HttpRequest,
    JsonResponse,
    FileResponse,
    StreamingHttpResponse,
)
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods

from .services import bundler as bundler_svc
from .services import sandbox as sandbox_svc
from .config.llm_config import get_available_models, get_configurable_agents

# Configure logging with more detail
logging.basicConfig(
    level=logging.DEBUG,
    format='%(asctime)s | %(levelname)-8s | %(name)s:%(funcName)s:%(lineno)d - %(message)s'
)
logger = logging.getLogger(__name__)


class RunState:
    """State container for a single run."""
    
    def __init__(self, prompt: str, auto_approve: bool = False, model_overrides: dict = None, storage_mode: str = "local") -> None:
        self.id: str = str(uuid.uuid4())
        self.prompt: str = prompt
        self.status: str = "pending"
        self.auto_approve: bool = auto_approve  # Auto-approve for one-shot execution
        self.model_overrides: dict = model_overrides or {}  # Custom model selections
        self.storage_mode: str = storage_mode  # 'local' or 'supabase'
        # Use thread-safe queue instead of asyncio.Queue
        self.queue: queue.Queue[dict[str, Any]] = queue.Queue()
        # Use threading.Event for cross-thread synchronization
        self.resume_event: threading.Event = threading.Event()
        self.bundle_key: str | None = None
        self.sandbox: dict[str, Any] | None = None
        self.created_at: float = time.time()
        # Store generated files
        self.backend_files: dict[str, str] = {}
        self.frontend_files: dict[str, str] = {}
        self.database_files: dict[str, str] = {}
        logger.info(f"Created new run: {self.id} (auto_approve={auto_approve}, model_overrides={model_overrides})")


# In-memory store for local MVP
RUNS: Dict[str, RunState] = {}


async def _emit(
    run: RunState, node: str, status: str, message: str | None = None, **extra: Any
) -> None:
    """Emit an event to the run's queue (thread-safe)."""
    payload: dict[str, Any] = {
        "time": time.time(),
        "run_id": run.id,
        "node": node,
        "status": status,
    }
    if message is not None:
        payload["message"] = message
    payload.update(extra)
    
    # Log the event for debugging
    logger.info(f"📤 EVENT [{run.id[:8]}]: {node} -> {status}" + (f" | {message}" if message else ""))
    
    # Thread-safe put (no await needed)
    run.queue.put(payload)


async def _simulate_work(seconds: float) -> None:
    """Simulate work with async sleep."""
    await asyncio.sleep(seconds)


async def _run_workflow(run: RunState) -> None:
    """Execute the app generation workflow."""
    logger.info(f"🚀 WORKFLOW STARTED [{run.id[:8]}]: {run.prompt[:50]}...")
    
    try:
        run.status = "running"
        
        # Import agents
        from .agents import product_manager, backend_dev, frontend_dev, monitor, qa_testing, database_dev
        
        # ===== PHASE 1: Product Manager =====
        logger.info(f"[{run.id[:8]}] PHASE 1: Product Manager - Generating spec")
        await _emit(
            run, "product_manager", "started", "Analyzing prompt and drafting spec with AI"
        )
        spec = await product_manager.generate_spec(
            run.prompt, 
            model_override=run.model_overrides.get("product_manager")
        )
        logger.info(f"[{run.id[:8]}] PM completed: {len(spec.get('models', []))} models, {len(spec.get('api_endpoints', []))} endpoints")
        await _emit(run, "product_manager", "completed", spec=spec)

        # ===== PHASE 1.5: Database Dev (if Supabase mode) =====
        database_files = {}
        if run.storage_mode == "supabase":
            logger.info(f"[{run.id[:8]}] Database Dev - Generating Supabase schema")
            await _emit(run, "database_dev", "started", "Generating Supabase database schema")
            database_files = await database_dev.generate_database(
                spec,
                model_override=run.model_overrides.get("database_dev")
            )
            run.database_files = database_files
            logger.info(f"[{run.id[:8]}] Database Dev completed: {len(database_files)} files")
            await _emit(run, "database_dev", "completed", file_count=len(database_files))

        # ===== PHASE 2: Monitor - Interpret Spec =====
        logger.info(f"[{run.id[:8]}] PHASE 2: Monitor - Interpreting spec")
        await _emit(run, "monitor", "started", "Interpreting specification for clarity")
        interpretation = await monitor.interpret_plan(
            spec, 
            model_override=run.model_overrides.get("monitor")
        )
        logger.info(f"[{run.id[:8]}] Monitor completed: {len(interpretation.get('clarifications', []))} clarifications")
        await _emit(
            run, 
            "monitor", 
            "completed", 
            clarifications_count=len(interpretation.get("clarifications", [])),
            interpretation=interpretation  # Include the full interpretation
        )

        # ===== PHASE 3: Backend Dev =====
        logger.info(f"[{run.id[:8]}] PHASE 3: Backend Dev - Generating FastAPI code")
        await _emit(run, "backend_dev", "started", "Generating FastAPI code with AI")
        backend_files = await backend_dev.generate_code(
            spec, 
            model_override=run.model_overrides.get("backend_dev")
        )
        run.backend_files = backend_files
        logger.info(f"[{run.id[:8]}] Backend Dev completed: {len(backend_files)} files")
        # Include code preview (first 2000 chars of main.py)
        main_py_preview = backend_files.get("backend/main.py", "")[:2000]
        await _emit(
            run, "backend_dev", "completed", 
            file_count=len(backend_files),
            code=main_py_preview,
            files=list(backend_files.keys())
        )
        
        # ===== PHASE 4: Frontend Dev =====
        logger.info(f"[{run.id[:8]}] PHASE 4: Frontend Dev - Generating React code")
        await _emit(run, "frontend_dev", "started", "Generating React code with AI")
        
        # Get database client code if using Supabase
        db_client_code = database_files.get("database/client.ts", None) if run.storage_mode == "supabase" else None
        
        frontend_files = await frontend_dev.generate_code(
            spec, 
            model_override=run.model_overrides.get("frontend_dev"),
            storage_mode=run.storage_mode,
            database_client_code=db_client_code
        )
        run.frontend_files = frontend_files
        logger.info(f"[{run.id[:8]}] Frontend Dev completed: {len(frontend_files)} files")
        # Include code preview (first 2000 chars of main.tsx)
        main_tsx_preview = frontend_files.get("frontend/src/main.tsx", "")[:2000]
        await _emit(
            run, "frontend_dev", "completed", 
            file_count=len(frontend_files),
            code=main_tsx_preview,
            files=list(frontend_files.keys())
        )

        # Monitor - Check Code Alignment
        await _emit(run, "monitor", "started", "Validating code alignment with requirements")
        backend_code = backend_files.get("backend/main.py", "")
        frontend_code = frontend_files.get("frontend/src/main.tsx", "")
        
        backend_check = await monitor.check_code_alignment(
            backend_code, interpretation, "backend",
            model_override=run.model_overrides.get("monitor")
        )
        frontend_check = await monitor.check_code_alignment(
            frontend_code, interpretation, "frontend",
            model_override=run.model_overrides.get("monitor")
        )
        
        alignment_issues = []
        if not backend_check.get("aligned", True):
            alignment_issues.append({"type": "backend", "check": backend_check})
        if not frontend_check.get("aligned", True):
            alignment_issues.append({"type": "frontend", "check": frontend_check})
        
        await _emit(
            run, 
            "monitor", 
            "completed" if not alignment_issues else "warnings",
            alignment_issues=alignment_issues
        )

        # QA - Validate API Contracts
        await _emit(run, "qa_testing", "started", "Validating API contracts and compatibility")
        
        # Quick checks for common issues
        quick_backend_issues = await qa_testing.quick_check_backend(backend_code, spec)
        package_json_code = frontend_files.get("frontend/package.json", "{}")
        quick_frontend_issues = await qa_testing.quick_check_frontend(frontend_code, package_json_code)
        
        # Full validation
        validation_result = await qa_testing.validate_code(
            backend_code, frontend_code, spec,
            model_override=run.model_overrides.get("qa_testing")
        )
        
        # Combine all issues
        all_issues = validation_result.get("issues", [])
        for issue_msg in quick_backend_issues:
            all_issues.append({
                "severity": "critical",
                "category": "backend_pattern",
                "description": issue_msg,
                "fix_suggestion": "Follow the Pydantic model patterns"
            })
        for issue_msg in quick_frontend_issues:
            all_issues.append({
                "severity": "critical", 
                "category": "missing_dependency",
                "description": issue_msg,
                "fix_suggestion": "Add missing package to package.json dependencies"
            })
        
        critical_issues = [i for i in all_issues if i.get("severity") == "critical"]
        
        # ===== AUTO-FIX QA ISSUES =====
        qa_fix_attempts = 0
        max_qa_fix_attempts = 2
        
        while critical_issues and qa_fix_attempts < max_qa_fix_attempts:
            qa_fix_attempts += 1
            logger.info(f"Run {run.id}: Fixing {len(critical_issues)} QA issues (attempt {qa_fix_attempts})")
            
            await _emit(
                run, 
                "qa_testing", 
                "fixing",
                message=f"Found {len(critical_issues)} critical issues - auto-fixing (attempt {qa_fix_attempts})",
                issues=critical_issues
            )
            
            # Use auto-fixer to address QA issues
            from .agents import auto_fixer
            
            # Convert QA issues to error format for auto-fixer
            qa_error_text = "QA Issues Found:\n" + "\n".join([
                f"- [{i.get('category', 'unknown')}] {i.get('description', '')} "
                f"(Suggestion: {i.get('fix_suggestion', 'N/A')})"
                for i in critical_issues
            ])
            
            await _emit(run, "auto_fixer", "started", f"Fixing QA issues (attempt {qa_fix_attempts})")
            
            fix_result = await auto_fixer.analyze_and_fix(
                error_logs=qa_error_text,
                backend_code=run.backend_files.get("backend/main.py", ""),
                frontend_code=run.frontend_files.get("frontend/src/main.tsx", ""),
                backend_files=run.backend_files,
                frontend_files=run.frontend_files,
                spec=spec
            )
            
            if fix_result.get("fixes"):
                logger.info(f"Run {run.id}: Applying {len(fix_result['fixes'])} QA fixes")
                
                new_backend_files, new_frontend_files = await auto_fixer.apply_fixes(
                    fix_result["fixes"],
                    run.backend_files,
                    run.frontend_files
                )
                
                run.backend_files = new_backend_files
                run.frontend_files = new_frontend_files
                
                await _emit(
                    run, 
                    "auto_fixer", 
                    "completed",
                    message=f"Applied {len(fix_result['fixes'])} fixes",
                    fixes_applied=len(fix_result['fixes'])
                )
                
                # Re-run QA validation
                await _emit(run, "qa_testing", "started", "Re-validating after fixes")
                
                backend_code = run.backend_files.get("backend/main.py", "")
                frontend_code = run.frontend_files.get("frontend/src/main.tsx", "")
                
                quick_backend_issues = await qa_testing.quick_check_backend(backend_code, spec)
                quick_frontend_issues = await qa_testing.quick_check_frontend(
                    frontend_code, 
                    run.frontend_files.get("frontend/package.json", "{}")
                )
                
                validation_result = await qa_testing.validate_code(
                    backend_code, frontend_code, spec,
                    model_override=run.model_overrides.get("qa_testing")
                )
                
                all_issues = validation_result.get("issues", [])
                for issue_msg in quick_backend_issues:
                    all_issues.append({
                        "severity": "critical",
                        "category": "backend_pattern",
                        "description": issue_msg,
                        "fix_suggestion": "Follow the Pydantic model patterns"
                    })
                for issue_msg in quick_frontend_issues:
                    all_issues.append({
                        "severity": "critical", 
                        "category": "missing_dependency",
                        "description": issue_msg,
                        "fix_suggestion": "Add missing package to package.json dependencies"
                    })
                
                critical_issues = [i for i in all_issues if i.get("severity") == "critical"]
            else:
                logger.warning(f"Run {run.id}: Auto-fixer could not generate fixes for QA issues")
                await _emit(run, "auto_fixer", "warning", message="Could not auto-fix all QA issues")
                break
        
        # Final QA status
        if critical_issues:
            await _emit(
                run, 
                "qa_testing", 
                "warnings",
                message=f"Proceeding with {len(critical_issues)} unresolved issues",
                issues=critical_issues
            )
            logger.warning(f"Run {run.id}: Proceeding with {len(critical_issues)} unresolved QA issues")
        else:
            await _emit(
                run, 
                "qa_testing", 
                "passed",
                message="All API contracts validated",
                issues=all_issues
            )

        # DevOps - Generate Dockerfiles
        await _emit(
            run, "devops", "started", "Preparing Dockerfiles and docker-compose.yml"
        )
        await _simulate_work(0.3)
        await _emit(run, "devops", "completed")

        # QA pause (HIL) - skip if auto_approve is enabled
        if run.auto_approve:
            logger.info(f"Run {run.id}: Auto-approving (one-shot mode)")
            run.status = "approved"
            await _emit(run, "qa", "auto_approved", "Auto-approved for one-shot execution")
        else:
            if run.status != "approved":
                run.status = "awaiting_review"
            
            await _emit(
                run,
                "qa",
                "awaiting_review",
                "Review generated files and approve or request changes",
            )

            # Wait for resume via review endpoint
            if run.status != "approved":
                logger.info(f"Run {run.id}: Waiting for review decision...")
                # Use asyncio to wait for threading.Event in non-blocking way
                while not run.resume_event.is_set():
                    await asyncio.sleep(0.5)
                run.resume_event.clear()
                logger.info(f"Run {run.id}: Resume signal received, status: {run.status}")

        if run.status == "changes_requested":
            await _emit(run, "backend_dev", "started", "Applying requested changes")
            await _simulate_work(0.8)
            await _emit(run, "backend_dev", "completed")
            await _emit(run, "frontend_dev", "started", "Applying requested changes")
            await _simulate_work(0.8)
            await _emit(run, "frontend_dev", "completed")
            await _emit(run, "qa", "awaiting_review", "Review updated files")
            logger.info(f"Run {run.id}: Waiting for review of updated files...")
            while not run.resume_event.is_set():
                await asyncio.sleep(0.5)
            run.resume_event.clear()
            logger.info(f"Run {run.id}: Resume signal received")

        # Only proceed if approved
        if run.status != "approved":
            logger.warning(f"Run {run.id} not approved, stopping workflow. Status: {run.status}")
            return

        # Finalize and bundle
        await _emit(run, "bundler", "started", "Assembling project bundle")
        logger.info(f"Starting bundler for run {run.id}")
        try:
            bundle_key = await bundler_svc.create_bundle(run.id, run.backend_files, run.frontend_files)
            logger.info(f"Bundler returned key: {bundle_key}")
            run.bundle_key = bundle_key
            await _emit(run, "bundler", "completed", bundle_key=bundle_key)
        except Exception as e:
            logger.exception(f"Bundler failed for run {run.id}: {e}")
            raise

        # Auto-start local sandbox with auto-fix loop
        await _emit(run, "sandbox", "started", "Launching local sandbox")
        
        max_fix_attempts = 3
        fix_attempt = 0
        sandbox_success = False
        
        while fix_attempt < max_fix_attempts and not sandbox_success:
            try:
                if fix_attempt > 0:
                    await _emit(
                        run, 
                        "auto_fixer", 
                        "started", 
                        f"Auto-fixing attempt {fix_attempt}/{max_fix_attempts}"
                    )
                
                # Extract bundle to workspace
                workspace = await bundler_svc.extract_bundle_to_workspace(
                    run.id, bundle_key
                )
                
                # Start sandbox
                try:
                    run.sandbox = await sandbox_svc.start_sandbox(
                        run_id=run.id, bundle_path=None
                    )
                    
                    # Wait for containers to start
                    await asyncio.sleep(3)
                    
                    # Check for runtime errors
                    try:
                        backend_logs = await sandbox_svc.get_container_logs(run.id, "backend", tail=50)
                        
                        if any(err in backend_logs for err in ["RuntimeError", "ImportError", "SyntaxError", "Traceback"]):
                            logger.warning(f"Run {run.id}: Detected runtime errors in backend")
                            await _emit(
                                run,
                                "runtime_check",
                                "warning",
                                message="Runtime errors detected - attempting auto-fix",
                                error_indicators=["Errors found in backend logs"]
                            )
                            raise RuntimeError(f"Runtime errors detected:\n{backend_logs}")
                        else:
                            await _emit(run, "runtime_check", "passed", message="No runtime errors detected")
                    except Exception as check_error:
                        if "Runtime errors detected" in str(check_error):
                            raise
                        logger.debug(f"Could not check runtime logs: {check_error}")
                    
                    sandbox_success = True
                    await _emit(run, "sandbox", "completed", **(run.sandbox or {}))
                    
                except Exception as sandbox_error:
                    if fix_attempt >= max_fix_attempts - 1:
                        logger.error(f"Run {run.id}: Max auto-fix attempts ({max_fix_attempts}) reached")
                        await _emit(
                            run, 
                            "auto_fixer", 
                            "failed", 
                            message=f"Could not fix errors after {max_fix_attempts} attempts",
                            error=str(sandbox_error)
                        )
                        raise
                    
                    # Auto-fix attempt
                    from .agents import auto_fixer
                    
                    error_logs = str(sandbox_error)
                    backend_code = run.backend_files.get("backend/main.py", "")
                    frontend_code = run.frontend_files.get("frontend/src/main.tsx", "")
                    
                    logger.info(f"Run {run.id}: Attempting auto-fix (attempt {fix_attempt + 1})")
                    await _emit(
                        run,
                        "auto_fixer",
                        "analyzing",
                        message="Analyzing error and generating fixes"
                    )
                    
                    fix_result = await auto_fixer.analyze_and_fix(
                        error_logs=error_logs,
                        backend_code=backend_code,
                        frontend_code=frontend_code,
                        backend_files=run.backend_files,
                        frontend_files=run.frontend_files,
                        spec=spec
                    )
                    
                    if not fix_result.get("fixes"):
                        logger.error(f"Run {run.id}: Auto-fixer could not generate fixes")
                        await _emit(
                            run,
                            "auto_fixer",
                            "failed",
                            message="Could not generate fixes",
                            root_cause=fix_result.get("root_cause", "Unknown")
                        )
                        raise
                    
                    logger.info(f"Run {run.id}: Applying {len(fix_result['fixes'])} fixes")
                    await _emit(
                        run,
                        "auto_fixer",
                        "applying",
                        message=f"Applying {len(fix_result['fixes'])} fixes",
                        root_cause=fix_result.get("root_cause")
                    )
                    
                    new_backend_files, new_frontend_files = await auto_fixer.apply_fixes(
                        fix_result["fixes"],
                        run.backend_files,
                        run.frontend_files
                    )
                    
                    run.backend_files = new_backend_files
                    run.frontend_files = new_frontend_files
                    
                    logger.info(f"Run {run.id}: Recreating bundle with fixed files")
                    bundle_key = await bundler_svc.create_bundle(
                        run.id, new_backend_files, new_frontend_files
                    )
                    run.bundle_key = bundle_key
                    
                    await _emit(
                        run,
                        "auto_fixer",
                        "completed",
                        message=f"Fixed {len(fix_result['fixes'])} issues - retrying build",
                        fixes_applied=len(fix_result['fixes'])
                    )
                    
                    fix_attempt += 1
                    
            except Exception as e:
                if fix_attempt >= max_fix_attempts - 1:
                    logger.exception("sandbox start failed after all auto-fix attempts")
                    await _emit(run, "sandbox", "error", message=str(e))
                    break

        run.status = "completed"
        await _emit(run, "run", "completed")
    except Exception as e:
        run.status = "failed"
        await _emit(run, "run", "error", message=str(e))


def _start_workflow_background(run: RunState) -> None:
    """Start the workflow in a background thread with its own event loop."""
    import threading
    
    def run_async():
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        try:
            loop.run_until_complete(_run_workflow(run))
        finally:
            loop.close()
    
    thread = threading.Thread(target=run_async, daemon=True)
    thread.start()


# Health check endpoint
@require_http_methods(["GET"])
def healthz(request: HttpRequest) -> JsonResponse:
    """Health check endpoint."""
    logger.debug("health check")
    return JsonResponse({"status": "ok"})


# Get available models for configuration
@require_http_methods(["GET"])
def get_models(request: HttpRequest) -> JsonResponse:
    """Get available models and configurable agents for frontend dropdown."""
    return JsonResponse({
        "models": get_available_models(),
        "agents": get_configurable_agents()
    })


# Generate app endpoint
@csrf_exempt
@require_http_methods(["POST"])
def generate_app(request: HttpRequest) -> JsonResponse:
    """Start app generation workflow."""
    try:
        body = json.loads(request.body)
        prompt = body.get("prompt")
        if not prompt:
            return JsonResponse({"error": "prompt is required"}, status=400)
        
        auto_approve = body.get("auto_approve", False)
        model_overrides = body.get("model_overrides", {})
        storage_mode = body.get("storage_mode", "local")
        
        run = RunState(prompt=prompt, auto_approve=auto_approve, model_overrides=model_overrides, storage_mode=storage_mode)
        RUNS[run.id] = run
        
        # Start workflow in background
        _start_workflow_background(run)
        
        return JsonResponse({"run_id": run.id, "auto_approve": auto_approve, "model_overrides": model_overrides, "storage_mode": storage_mode})
    except json.JSONDecodeError:
        return JsonResponse({"error": "Invalid JSON"}, status=400)


# Get run status
@require_http_methods(["GET"])
def get_run(request: HttpRequest, run_id: str) -> JsonResponse:
    """Get run status and details."""
    run = RUNS.get(run_id)
    if not run:
        return JsonResponse({"error": "run not found"}, status=404)
    return JsonResponse({
        "run_id": run.id,
        "status": run.status,
        "created_at": run.created_at,
        "bundle_key": run.bundle_key,
        "sandbox": run.sandbox,
    })


# SSE events endpoint
def run_events(request: HttpRequest, run_id: str) -> StreamingHttpResponse:
    """Stream Server-Sent Events for a run."""
    logger.info(f"SSE connection opened for run: {run_id}")
    
    def sse_generator():
        """Synchronous generator that reads from the thread-safe queue."""
        if run_id not in RUNS:
            logger.warning(f"SSE: Run not found: {run_id}")
            yield f"event: error\ndata: {json.dumps({'error': 'run not found'})}\n\n"
            return
        
        run = RUNS[run_id]
        
        # Send initial event
        logger.debug(f"SSE [{run_id[:8]}]: Sending initial status: {run.status}")
        yield f"event: info\ndata: {json.dumps({'run_id': run.id, 'status': run.status})}\n\n"
        
        events_sent = 0
        keepalives_sent = 0
        
        try:
            while True:
                try:
                    # Get event from thread-safe queue with timeout
                    event = run.queue.get(timeout=30)
                    events_sent += 1
                    
                    logger.debug(f"📥 SSE [{run_id[:8]}]: Sending event #{events_sent}: {event.get('node')} -> {event.get('status')}")
                    yield f"event: message\ndata: {json.dumps(event)}\n\n"
                    
                    # Check if run completed or failed
                    if event.get("node") == "run" and event.get("status") in ["completed", "error"]:
                        logger.info(f"SSE [{run_id[:8]}]: Run {event.get('status')} - closing stream after {events_sent} events")
                        yield "event: closeStream\ndata: \n\n"
                        break
                        
                except queue.Empty:
                    # Send keepalive
                    keepalives_sent += 1
                    if keepalives_sent % 4 == 1:  # Log every ~2 minutes
                        logger.debug(f"SSE [{run_id[:8]}]: Keepalive #{keepalives_sent}, events sent so far: {events_sent}")
                    yield f"event: keepalive\ndata: {json.dumps({'time': time.time(), 'events_sent': events_sent})}\n\n"
                    
        except GeneratorExit:
            logger.info(f"SSE [{run_id[:8]}]: Client disconnected after {events_sent} events")
        except Exception as e:
            logger.exception(f"SSE [{run_id[:8]}]: Error in SSE generator")
            yield f"event: error\ndata: {json.dumps({'error': str(e)})}\n\n"
    
    response = StreamingHttpResponse(
        streaming_content=sse_generator(),
        content_type="text/event-stream"
    )
    response['Cache-Control'] = 'no-cache'
    response['X-Accel-Buffering'] = 'no'
    return response


# Review run endpoint
@csrf_exempt
@require_http_methods(["POST"])
def review_run(request: HttpRequest, run_id: str) -> JsonResponse:
    """Submit review decision for a run."""
    run = RUNS.get(run_id)
    if not run:
        return JsonResponse({"error": "run not found"}, status=404)
    
    try:
        body = json.loads(request.body)
        decision = body.get("decision")
        feedback = body.get("feedback")
        
        if decision not in {"approve", "request_changes"}:
            return JsonResponse({"error": "invalid decision"}, status=400)
        
        if decision == "approve":
            run.status = "approved"
        else:
            run.status = "changes_requested"
        
        # Emit decision event and resume
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        try:
            loop.run_until_complete(_emit(run, "qa", "decision", decision=decision, feedback=feedback))
        finally:
            loop.close()
        
        run.resume_event.set()
        
        return JsonResponse({"ok": True})
    except json.JSONDecodeError:
        return JsonResponse({"error": "Invalid JSON"}, status=400)


# Download bundle endpoint
@require_http_methods(["GET"])
def download_run(request: HttpRequest, run_id: str) -> JsonResponse | FileResponse:
    """Serve the bundle file for download."""
    run = RUNS.get(run_id)
    if not run or not run.bundle_key:
        return JsonResponse({"error": "bundle not found"}, status=404)
    
    # Check if it's a local file
    if run.bundle_key.startswith("local://"):
        _, rest = run.bundle_key.split("local://", 1)
        bucket, rel_path = rest.split("/", 1)
        
        workspace_root = Path(__file__).parent.parent
        file_path = workspace_root / ".storage" / bucket / rel_path
        
        if not file_path.exists():
            return JsonResponse({"error": "bundle file not found"}, status=404)
        
        return FileResponse(
            open(file_path, 'rb'),
            filename=f"app-bundle-{run_id[:8]}.zip",
            content_type="application/zip"
        )
    else:
        # For Supabase storage, return signed URL
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        try:
            signed = loop.run_until_complete(bundler_svc.get_bundle_signed_url(run.bundle_key))
        finally:
            loop.close()
        return JsonResponse({"bundle_url": signed})


# Sandbox endpoints
@csrf_exempt
@require_http_methods(["POST"])
def sandbox_start(request: HttpRequest, run_id: str) -> JsonResponse:
    """Start sandbox for a run."""
    run = RUNS.get(run_id)
    if not run:
        return JsonResponse({"error": "run not found"}, status=404)
    
    # Check if bundle exists
    if not hasattr(run, 'bundle_key') or not run.bundle_key:
        return JsonResponse({
            "error": "No bundle available. Generate and approve the app first.",
            "status": run.status
        }, status=400)
    
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    try:
        # First extract the bundle to workspace
        logger.info(f"Extracting bundle for sandbox: {run.bundle_key}")
        workspace = loop.run_until_complete(
            bundler_svc.extract_bundle_to_workspace(run.id, run.bundle_key)
        )
        logger.info(f"Bundle extracted to: {workspace}")
        
        # Then start the sandbox
        run.sandbox = loop.run_until_complete(sandbox_svc.start_sandbox(run_id=run.id))
        loop.run_until_complete(_emit(run, "sandbox", "completed", **(run.sandbox or {})))
        
        return JsonResponse({
            **run.sandbox,
            "workspace": str(workspace)
        })
    except Exception as e:
        logger.exception(f"Failed to start sandbox for {run_id}")
        return JsonResponse({"error": str(e)}, status=500)
    finally:
        loop.close()


@csrf_exempt
@require_http_methods(["POST"])
def sandbox_stop(request: HttpRequest, run_id: str) -> JsonResponse:
    """Stop sandbox for a run."""
    run = RUNS.get(run_id)
    if not run:
        return JsonResponse({"error": "run not found"}, status=404)
    
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    try:
        loop.run_until_complete(sandbox_svc.stop_sandbox(run_id=run.id))
        loop.run_until_complete(_emit(run, "sandbox", "stopped"))
    finally:
        loop.close()
    
    return JsonResponse({"stopped": True})


@require_http_methods(["GET"])
def sandbox_status(request: HttpRequest, run_id: str) -> JsonResponse:
    """Get sandbox status for a run."""
    run = RUNS.get(run_id)
    if not run:
        return JsonResponse({"error": "run not found"}, status=404)
    
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    try:
        status = loop.run_until_complete(sandbox_svc.status_sandbox(run_id=run.id))
    finally:
        loop.close()
    
    return JsonResponse(status)


def sandbox_logs(request: HttpRequest, run_id: str) -> StreamingHttpResponse:
    """Stream sandbox logs via SSE."""
    
    def logs_generator():
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        
        try:
            async def get_logs():
                async for line in sandbox_svc.logs_sandbox_stream(run_id):
                    yield f"event: message\ndata: {json.dumps(line)}\n\n"
            
            async_gen = get_logs()
            while True:
                try:
                    item = loop.run_until_complete(async_gen.__anext__())
                    yield item
                except StopAsyncIteration:
                    break
        finally:
            loop.close()
    
    response = StreamingHttpResponse(
        streaming_content=logs_generator(),
        content_type="text/event-stream"
    )
    response['Cache-Control'] = 'no-cache'
    response['X-Accel-Buffering'] = 'no'
    return response


@require_http_methods(["GET"])
def container_logs(request: HttpRequest, run_id: str) -> JsonResponse:
    """Get container logs as JSON (both backend and frontend)."""
    run = RUNS.get(run_id)
    if not run:
        return JsonResponse({"error": "run not found"}, status=404)
    
    service = request.GET.get("service", "all")  # backend, frontend, or all
    tail = int(request.GET.get("tail", 200))
    
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    
    try:
        logs = {}
        
        if service in ["backend", "all"]:
            backend_logs = loop.run_until_complete(
                sandbox_svc.get_container_logs(run_id, "backend", tail)
            )
            logs["backend"] = backend_logs
        
        if service in ["frontend", "all"]:
            frontend_logs = loop.run_until_complete(
                sandbox_svc.get_container_logs(run_id, "frontend", tail)
            )
            logs["frontend"] = frontend_logs
        
        # Combine for easier analysis
        combined = ""
        if "backend" in logs:
            combined += f"=== BACKEND LOGS ===\n{logs['backend']}\n\n"
        if "frontend" in logs:
            combined += f"=== FRONTEND LOGS ===\n{logs['frontend']}\n"
        
        logs["combined"] = combined
        
        return JsonResponse({
            "run_id": run_id,
            "logs": logs,
            "has_errors": "error" in combined.lower() or "exception" in combined.lower()
        })
    finally:
        loop.close()


# Retry sandbox start
@csrf_exempt
@require_http_methods(["POST"])
def sandbox_retry(request: HttpRequest, run_id: str) -> JsonResponse:
    """Retry starting sandbox with fresh ports after a failure."""
    run = RUNS.get(run_id)
    if not run:
        return JsonResponse({"error": "run not found"}, status=404)
    
    if not hasattr(run, 'bundle_key') or not run.bundle_key:
        return JsonResponse({
            "error": "No bundle available. Generate the app first.",
            "status": run.status
        }, status=400)
    
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    try:
        # First stop any existing sandbox
        logger.info(f"Stopping any existing sandbox for {run_id}")
        loop.run_until_complete(sandbox_svc.stop_sandbox(run_id))
        
        # Wait a moment for ports to release
        import time
        time.sleep(2)
        
        # Re-extract the bundle
        logger.info(f"Re-extracting bundle for retry: {run.bundle_key}")
        workspace = loop.run_until_complete(
            bundler_svc.extract_bundle_to_workspace(run.id, run.bundle_key)
        )
        
        # Start with retry flag (will use different port range)
        run.sandbox = loop.run_until_complete(
            sandbox_svc.start_sandbox(run_id=run.id, retry_count=1)
        )
        loop.run_until_complete(_emit(run, "sandbox", "completed", **(run.sandbox or {})))
        
        return JsonResponse({
            **run.sandbox,
            "workspace": str(workspace),
            "retried": True
        })
    except Exception as e:
        logger.exception(f"Retry failed for sandbox {run_id}")
        return JsonResponse({"error": str(e)}, status=500)
    finally:
        loop.close()


# Stop all sandboxes
@csrf_exempt
@require_http_methods(["POST"])
def sandbox_stop_all(request: HttpRequest) -> JsonResponse:
    """Stop all running sandboxes and cleanup orphaned containers."""
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    try:
        count = loop.run_until_complete(sandbox_svc.stop_all_sandboxes())
        logger.info(f"Stopped {count} sandboxes")
        return JsonResponse({"stopped_count": count, "message": f"Stopped {count} sandboxes"})
    except Exception as e:
        logger.exception("Failed to stop all sandboxes")
        return JsonResponse({"error": str(e)}, status=500)
    finally:
        loop.close()


# List all projects/runs
@require_http_methods(["GET"])
def list_projects(request: HttpRequest) -> JsonResponse:
    """List all projects with their sandbox status, including persisted containers."""
    projects = []
    seen_run_ids = set()
    
    # First, get all sandboxes (including persisted ones from Docker)
    all_sandboxes = sandbox_svc.get_all_sandboxes()
    sandbox_by_run_id = {s["run_id"]: s for s in all_sandboxes}
    
    # Add projects from RUNS dict
    for run_id, run in RUNS.items():
        seen_run_ids.add(run_id)
        
        # Get sandbox info from registry
        sandbox_info = sandbox_by_run_id.get(run_id)
        if sandbox_info and sandbox_info.get("running"):
            sandbox_data = {
                "running": True,
                "frontend_url": sandbox_info.get("frontend_url"),
                "backend_url": sandbox_info.get("backend_url")
            }
        else:
            sandbox_data = None
        
        projects.append({
            "run_id": run.id,
            "prompt": run.prompt[:100] if hasattr(run, 'prompt') else "Unknown prompt",
            "status": run.status,
            "created_at": run.created_at,
            "sandbox": sandbox_data
        })
    
    # Add sandboxes that are running but not in RUNS (persisted from previous sessions)
    for sandbox in all_sandboxes:
        run_id = sandbox.get("run_id")
        if run_id and run_id not in seen_run_ids and sandbox.get("running"):
            projects.append({
                "run_id": run_id,
                "prompt": "Persisted app (from previous session)",
                "status": "running",
                "created_at": sandbox.get("started_at", 0),
                "sandbox": {
                    "running": True,
                    "frontend_url": sandbox.get("frontend_url"),
                    "backend_url": sandbox.get("backend_url")
                }
            })
    
    # Sort by created_at descending (most recent first)
    projects.sort(key=lambda x: x.get("created_at", 0), reverse=True)
    
    return JsonResponse({"projects": projects})


# Health check endpoint
@require_http_methods(["GET"])
def healthz(request: HttpRequest) -> JsonResponse:
    """Health check endpoint."""
    return JsonResponse({"status": "ok"})

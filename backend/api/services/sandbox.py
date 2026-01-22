"""
Sandbox service for running generated apps in Docker.
"""

from __future__ import annotations

import asyncio
import os
import random
import socket
import subprocess
import textwrap
import time
import logging
from pathlib import Path
from typing import Any, AsyncGenerator

logger = logging.getLogger(__name__)

try:
    import docker
    from docker.models.containers import Container
    DOCKER_AVAILABLE = True
except Exception:
    docker = None
    Container = object
    DOCKER_AVAILABLE = False


# In-memory registry of active sandboxes
_sandboxes: dict[str, dict[str, Any]] = {}

# Track used ports to avoid conflicts
_used_ports: set[int] = set()

# Reserved ports that should NEVER be used by generated apps
# 5173 = AppBuilder frontend, 8000 = AppBuilder backend
RESERVED_PORTS: set[int] = {5173, 8000}

# Flag to track if we've scanned for existing containers
_initialized: bool = False


def _scan_existing_containers() -> None:
    """Scan for existing appbuilder containers and populate the registry."""
    global _initialized
    
    if _initialized or not DOCKER_AVAILABLE:
        return
    
    _initialized = True
    logger.info("Scanning for existing appbuilder containers...")
    
    try:
        # Get all running containers with appbuilder prefix
        result = subprocess.run(
            ["docker", "ps", "--filter", "name=appbuilder_", "--format", "{{.Names}}\t{{.Ports}}"],
            capture_output=True,
            text=True,
            timeout=10
        )
        
        if result.returncode != 0 or not result.stdout.strip():
            logger.info("No existing appbuilder containers found")
            return
        
        # Parse container info and group by run_id
        containers_by_run: dict[str, dict] = {}
        
        for line in result.stdout.strip().split('\n'):
            if not line:
                continue
            
            parts = line.split('\t')
            name = parts[0]
            ports = parts[1] if len(parts) > 1 else ""
            
            # Extract run_id from container name (appbuilder_<run_id>-<service>-1)
            if name.startswith("appbuilder_"):
                try:
                    # Name format: appbuilder_<run_id>-<service>-1
                    rest = name[len("appbuilder_"):]
                    run_id = rest.rsplit("-", 2)[0]  # Remove -backend-1 or -frontend-1
                    
                    if run_id not in containers_by_run:
                        containers_by_run[run_id] = {"backend_port": None, "frontend_port": None}
                    
                    # Parse ports (format: 0.0.0.0:8050->8050/tcp, ...)
                    if "backend" in name:
                        for port_mapping in ports.split(','):
                            if '->8050' in port_mapping:
                                port_str = port_mapping.strip().split(':')[1].split('->')[0]
                                containers_by_run[run_id]["backend_port"] = int(port_str)
                                break
                    elif "frontend" in name:
                        for port_mapping in ports.split(','):
                            if '->5173' in port_mapping:
                                port_str = port_mapping.strip().split(':')[1].split('->')[0]
                                containers_by_run[run_id]["frontend_port"] = int(port_str)
                                break
                except Exception as e:
                    logger.warning(f"Failed to parse container name {name}: {e}")
                    continue
        
        # Register each found sandbox
        workspace_root = Path(__file__).parent.parent.parent
        
        for run_id, ports in containers_by_run.items():
            backend_port = ports.get("backend_port")
            frontend_port = ports.get("frontend_port")
            
            if backend_port and frontend_port:
                workspace = workspace_root / ".sandboxes" / run_id
                
                sandbox_info = {
                    "sandbox_id": run_id,
                    "frontend_url": f"http://localhost:{frontend_port}",
                    "backend_url": f"http://localhost:{backend_port}",
                    "ports": {"frontend": frontend_port, "backend": backend_port},
                    "running": True,
                    "started_at": time.time(),  # Approximate
                    "project_name": f"appbuilder_{run_id}",
                    "workspace": str(workspace),
                }
                _sandboxes[run_id] = sandbox_info
                _used_ports.add(backend_port)
                _used_ports.add(frontend_port)
                
                logger.info(f"Registered existing sandbox: {run_id} (backend:{backend_port}, frontend:{frontend_port})")
        
        logger.info(f"Found {len(_sandboxes)} existing sandbox(es)")
        
    except Exception as e:
        logger.exception(f"Failed to scan existing containers: {e}")


def _is_port_in_use(port: int) -> bool:
    """Check if a port is currently in use."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        try:
            s.bind(("127.0.0.1", port))
            return False
        except OSError:
            return True


def _get_free_port(preferred_start: int = 8050) -> int:
    """Find a free port, starting from preferred_start."""
    # Try preferred ports first
    for port in range(preferred_start, preferred_start + 100):
        if port not in _used_ports and port not in RESERVED_PORTS and not _is_port_in_use(port):
            _used_ports.add(port)
            return port
    
    # Fallback to random high port
    for _ in range(50):
        port = random.randint(10000, 60000)
        if port not in _used_ports and port not in RESERVED_PORTS and not _is_port_in_use(port):
            _used_ports.add(port)
            return port
    
    raise RuntimeError("Could not find a free port")


def _release_port(port: int) -> None:
    """Release a port from the used set."""
    _used_ports.discard(port)


def _cleanup_old_containers(prefix: str = "appbuilder_") -> None:
    """Stop and remove any old appbuilder containers that might be using ports."""
    if not DOCKER_AVAILABLE:
        return
    
    try:
        # Use docker compose to find and stop old projects
        result = subprocess.run(
            ["docker", "ps", "-a", "--filter", f"name={prefix}", "--format", "{{.Names}}"],
            capture_output=True,
            text=True,
            timeout=10,
        )
        
        if result.returncode == 0 and result.stdout.strip():
            containers = result.stdout.strip().split('\n')
            logger.info(f"Found {len(containers)} old appbuilder containers to check")
            
            for container in containers:
                if container and prefix in container:
                    # Extract run_id from container name
                    try:
                        subprocess.run(
                            ["docker", "rm", "-f", container],
                            capture_output=True,
                            timeout=10
                        )
                        logger.info(f"Removed old container: {container}")
                    except Exception as e:
                        logger.warning(f"Failed to remove container {container}: {e}")
    except Exception as e:
        logger.warning(f"Failed to cleanup old containers: {e}")


def _write_compose_override(workspace: Path, backend_port: int, frontend_port: int, db_url: str) -> None:
    """Write compose.override.yml for dev mode with mounted volumes and port mapping."""
    override = textwrap.dedent(
        f"""
        services:
          backend:
            ports:
              - "{backend_port}:8050"
            environment:
              DATABASE_URL: "{db_url}"
            volumes:
              - ./backend:/app
            command: ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8050", "--reload"]
          frontend:
            build:
              context: .
              dockerfile: frontend/Dockerfile
              target: build
            ports:
              - "{frontend_port}:5173"
            environment:
              VITE_API_BASE_URL: "http://localhost:{backend_port}"
            volumes:
              - ./frontend:/app
            command: ["sh", "-c", "npm i && npm run dev -- --host 0.0.0.0 --port 5173"]
        """
    ).lstrip()
    (workspace / "compose.override.yml").write_text(override)


async def start_sandbox(run_id: str, bundle_path: Path | None = None, retry_count: int = 0) -> dict[str, Any]:
    """Start local sandbox for a run using Docker Compose."""
    from django.conf import settings
    
    MAX_RETRIES = 3
    
    if not DOCKER_AVAILABLE:
        logger.warning("Docker not available; returning placeholder sandbox")
        return {
            "sandbox_id": run_id,
            "frontend_url": "http://localhost:5175",
            "backend_url": "http://localhost:8050",
            "ports": {"frontend": 5175, "backend": 8050},
            "running": False,
        }

    workspace_root = Path(__file__).parent.parent.parent
    workspace = workspace_root / ".sandboxes" / run_id
    workspace.mkdir(parents=True, exist_ok=True)

    # Only stop existing sandbox for THIS run_id (not others)
    # This allows multiple apps to run simultaneously
    if run_id in _sandboxes:
        await stop_sandbox(run_id)
    
    # Also cleanup any orphaned containers if this is a retry
    if retry_count > 0:
        logger.info(f"Retry #{retry_count}: Cleaning up old containers...")
        _cleanup_old_containers()
        await asyncio.sleep(2)  # Wait for ports to be released

    # Extract bundle if provided
    if bundle_path and bundle_path.exists():
        import zipfile
        with zipfile.ZipFile(bundle_path, "r") as zf:
            zf.extractall(workspace)

    # Allocate ports - use different ranges for retries to avoid conflicts
    # Start frontend at 5174 to avoid conflict with AppBuilder frontend (5173)
    base_backend = 8050 + (retry_count * 100)
    base_frontend = 5174 + (retry_count * 100)
    
    backend_port = _get_free_port(preferred_start=base_backend)
    frontend_port = _get_free_port(preferred_start=base_frontend)
    
    logger.info(f"Allocated ports for {run_id}: backend={backend_port}, frontend={frontend_port}")

    # Write compose override with dev mode
    db_url = getattr(settings, 'SUPABASE_DB_URL', 'postgresql://user:pass@localhost:5432/db')
    _write_compose_override(workspace, backend_port, frontend_port, db_url)

    # Start containers via docker compose
    project_name = f"appbuilder_{run_id}"
    
    try:
        # First, force down any existing project with this name
        subprocess.run(
            ["docker", "compose", "-p", project_name, "down", "-v", "--remove-orphans"],
            cwd=workspace,
            capture_output=True,
            text=True,
            timeout=30,
        )
        
        await asyncio.sleep(1)  # Brief pause to let ports release
        
        # Now bring up the new containers
        result = subprocess.run(
            ["docker", "compose", "-f", "docker-compose.yml", "-f", "compose.override.yml", "-p", project_name, "up", "-d", "--build", "--force-recreate"],
            cwd=workspace,
            capture_output=True,
            text=True,
            timeout=180,
        )
        
        if result.returncode != 0:
            error_msg = result.stderr
            
            # Check if it's a port conflict
            if "port is already allocated" in error_msg or "address already in use" in error_msg.lower():
                logger.warning(f"Port conflict detected on attempt {retry_count + 1}")
                
                # Release the ports we tried to use
                _release_port(backend_port)
                _release_port(frontend_port)
                
                if retry_count < MAX_RETRIES:
                    logger.info(f"Retrying with different ports (attempt {retry_count + 2}/{MAX_RETRIES + 1})...")
                    await asyncio.sleep(2)
                    return await start_sandbox(run_id, bundle_path, retry_count + 1)
                else:
                    raise RuntimeError(f"Port conflict after {MAX_RETRIES + 1} attempts. Please stop other running containers manually.")
            
            logger.error(f"Compose up failed: {error_msg}")
            raise RuntimeError(f"Compose up failed: {error_msg}")
        
        logger.info(f"Sandbox {run_id} started with backend:{backend_port}, frontend:{frontend_port}")
        
        sandbox_info = {
            "sandbox_id": run_id,
            "frontend_url": f"http://localhost:{frontend_port}",
            "backend_url": f"http://localhost:{backend_port}",
            "ports": {"frontend": frontend_port, "backend": backend_port},
            "running": True,
            "started_at": time.time(),
            "project_name": project_name,
            "workspace": str(workspace),
        }
        _sandboxes[run_id] = sandbox_info
        return sandbox_info
        
    except subprocess.TimeoutExpired:
        _release_port(backend_port)
        _release_port(frontend_port)
        raise RuntimeError("Docker compose timed out after 180 seconds")
    except Exception as e:
        _release_port(backend_port)
        _release_port(frontend_port)
        logger.exception(f"Failed to start sandbox {run_id}")
        raise


async def stop_sandbox(run_id: str) -> None:
    """Stop and remove sandbox containers."""
    sandbox = _sandboxes.get(run_id)
    
    # Release ports
    if sandbox:
        ports = sandbox.get("ports", {})
        _release_port(ports.get("frontend", 0))
        _release_port(ports.get("backend", 0))
    
    if not DOCKER_AVAILABLE:
        _sandboxes.pop(run_id, None)
        return
    
    # Try to stop by project name from registry
    if sandbox:
        project_name = sandbox.get("project_name")
        workspace = Path(sandbox.get("workspace", ""))
        
        if project_name and workspace.exists():
            try:
                result = subprocess.run(
                    ["docker", "compose", "-p", project_name, "down", "-v", "--remove-orphans"],
                    cwd=workspace,
                    capture_output=True,
                    text=True,
                    timeout=30,
                )
                if result.returncode != 0:
                    logger.warning(f"Compose down had issues: {result.stderr}")
                logger.info(f"Sandbox {run_id} stopped")
            except Exception as e:
                logger.exception(f"Failed to stop sandbox {run_id}")
    
    # Also try to stop by guessing the project name (for unregistered sandboxes)
    else:
        project_name = f"appbuilder_{run_id}"
        workspace_root = Path(__file__).parent.parent.parent
        workspace = workspace_root / ".sandboxes" / run_id
        
        if workspace.exists():
            try:
                subprocess.run(
                    ["docker", "compose", "-p", project_name, "down", "-v", "--remove-orphans"],
                    cwd=workspace,
                    capture_output=True,
                    text=True,
                    timeout=30,
                )
                logger.info(f"Stopped unregistered sandbox {run_id}")
            except Exception:
                pass
    
    _sandboxes.pop(run_id, None)


async def stop_all_sandboxes() -> int:
    """Stop all running sandboxes. Returns count of stopped sandboxes."""
    count = 0
    for run_id in list(_sandboxes.keys()):
        try:
            await stop_sandbox(run_id)
            count += 1
        except Exception as e:
            logger.warning(f"Failed to stop sandbox {run_id}: {e}")
    
    # Also cleanup any orphaned containers
    _cleanup_old_containers()
    
    return count


async def status_sandbox(run_id: str) -> dict[str, Any]:
    """Get sandbox status."""
    # Ensure we've scanned for existing containers
    _scan_existing_containers()
    
    sandbox = _sandboxes.get(run_id)
    if not sandbox:
        return {"running": False}
    return {
        "running": sandbox.get("running", False),
        "ports": sandbox.get("ports", {}),
        "started_at": sandbox.get("started_at"),
        "frontend_url": sandbox.get("frontend_url"),
        "backend_url": sandbox.get("backend_url"),
    }


def get_all_sandboxes() -> list[dict[str, Any]]:
    """Get all registered sandboxes."""
    # Ensure we've scanned for existing containers
    _scan_existing_containers()
    
    return [
        {
            "run_id": run_id,
            "frontend_url": info.get("frontend_url"),
            "backend_url": info.get("backend_url"),
            "ports": info.get("ports"),
            "running": info.get("running", False),
            "started_at": info.get("started_at"),
        }
        for run_id, info in _sandboxes.items()
    ]


async def get_container_logs(run_id: str, service: str = "backend", tail: int = 100) -> str:
    """Get logs from a specific container as a string."""
    sandbox = _sandboxes.get(run_id)
    if not sandbox or not DOCKER_AVAILABLE:
        return f"Sandbox {run_id} not active or Docker unavailable"
    
    project_name = sandbox["project_name"]
    workspace = Path(sandbox["workspace"])
    
    try:
        result = subprocess.run(
            ["docker", "compose", "-p", project_name, "logs", "--tail", str(tail), service],
            cwd=workspace,
            capture_output=True,
            text=True,
            timeout=5
        )
        return result.stdout + result.stderr
    except Exception as e:
        logger.exception(f"Failed to get logs for {run_id}/{service}")
        return f"Error getting logs: {str(e)}"


async def logs_sandbox_stream(run_id: str) -> AsyncGenerator[dict[str, Any], None]:
    """Stream logs from sandbox containers."""
    sandbox = _sandboxes.get(run_id)
    if not sandbox or not DOCKER_AVAILABLE:
        yield {"ts": time.time(), "service": "sandbox", "line": f"Sandbox {run_id} not active or Docker unavailable"}
        return
    
    project_name = sandbox["project_name"]
    workspace = Path(sandbox["workspace"])
    
    try:
        proc = subprocess.Popen(
            ["docker", "compose", "-p", project_name, "logs", "-f", "--tail", "20"],
            cwd=workspace,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
        )
        
        if proc.stdout:
            for line in proc.stdout:
                yield {"ts": time.time(), "service": "compose", "line": line.rstrip()}
                await asyncio.sleep(0.01)
        
        proc.wait(timeout=1)
    except Exception as e:
        logger.exception(f"Failed to stream logs for {run_id}")
        yield {"ts": time.time(), "service": "error", "line": str(e)}


def generate_devops_files(run_id: str) -> dict[str, str]:
    """Generate Dockerfile and related files for the sandbox."""
    backend_dockerfile = textwrap.dedent("""
        FROM python:3.11-slim
        WORKDIR /app
        COPY backend/requirements.txt /app/requirements.txt
        RUN pip install --no-cache-dir -r /app/requirements.txt
        COPY backend /app
        EXPOSE 8050
        CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8050"]
    """).strip()
    
    frontend_dockerfile = textwrap.dedent("""
        FROM node:20-alpine AS build
        WORKDIR /app
        COPY frontend/package*.json ./
        RUN npm install
        COPY frontend ./
        EXPOSE 5173
        CMD ["npm", "run", "dev", "--", "--host", "0.0.0.0", "--port", "5173"]
    """).strip()
    
    return {
        "backend/Dockerfile": backend_dockerfile,
        "frontend/Dockerfile": frontend_dockerfile,
    }

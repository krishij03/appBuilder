"""
Bundler service for creating and managing app bundles.
"""

from __future__ import annotations

import io
import os
import textwrap
import zipfile
import logging
from datetime import datetime
from pathlib import Path

from . import supabase as supa

logger = logging.getLogger(__name__)


def _bundle_filename(run_id: str) -> str:
    ts = datetime.utcnow().strftime("%Y%m%dT%H%M%SZ")
    return f"{run_id}/bundle_{ts}.zip"


def _sample_files() -> dict[str, str]:
    """Generate default/template files for the bundle."""
    backend_main = textwrap.dedent(
        """
         from fastapi import FastAPI

         app = FastAPI()

         @app.get("/healthz")
         def healthz():
             return {"status": "ok"}

         @app.get("/posts")
         def posts():
             return [{"id": 1, "title": "Hello from generated backend"}]
         """
    ).lstrip()

    backend_req = "fastapi==0.115.0\nuvicorn[standard]==0.30.6\n"

    frontend_index_html = textwrap.dedent(
        """
         <!doctype html>
         <html>
           <head><meta charset="UTF-8" /><meta name="viewport" content="width=device-width, initial-scale=1.0" /><title>Generated App</title></head>
           <body>
             <div id="root"></div>
             <script type="module" src="/src/main.tsx"></script>
           </body>
         </html>
         """
    ).lstrip()
    
    frontend_pkg = textwrap.dedent(
        """
         {
           "name": "generated-frontend",
           "private": true,
           "version": "0.0.1",
           "type": "module",
           "scripts": {
             "dev": "vite",
             "build": "vite build",
             "preview": "vite preview --port 5175"
           },
           "dependencies": {
             "react": "^18.3.1",
             "react-dom": "^18.3.1"
           },
           "devDependencies": {
             "vite": "^5.4.8",
             "@types/react": "^18.2.74",
             "@types/react-dom": "^18.2.24",
             "typescript": "^5.6.3"
           }
         }
         """
    ).lstrip()
    
    frontend_main = textwrap.dedent(
        """
         import React from 'react'
         import { createRoot } from 'react-dom/client'

         const API = import.meta.env.VITE_API_BASE_URL || 'http://localhost:8050'

         function App() {
           const [posts, setPosts] = React.useState([])
           React.useEffect(() => {
             fetch(`${API}/posts`).then(r => r.json()).then(setPosts)
           }, [])
           return (
             <div style={{fontFamily:'sans-serif', padding:16}}>
               <h1>Generated App</h1>
               <p>Backend: {API}</p>
               <ul>{posts.map((p:any) => <li key={p.id}>{p.title}</li>)}</ul>
             </div>
           )
         }

         const root = createRoot(document.getElementById('root')!)
         root.render(<App />)
         """
    ).lstrip()

    backend_dockerfile = textwrap.dedent(
        """
         FROM python:3.11-slim
         WORKDIR /app
         COPY backend/requirements.txt /app/requirements.txt
         RUN pip install --no-cache-dir -r /app/requirements.txt
         COPY backend /app
         EXPOSE 8050
         CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8050"]
         """
    ).lstrip()

    frontend_dockerfile = textwrap.dedent(
        """
         FROM node:18-alpine as build
         WORKDIR /app
         COPY frontend/package.json /app/package.json
         COPY frontend /app
         RUN npm i && npm run build

         FROM nginx:alpine
         COPY --from=build /app/dist /usr/share/nginx/html
         EXPOSE 5175
         CMD ["nginx", "-g", "daemon off;"]
         """
    ).lstrip()

    # Note: For production builds, the frontend code should have API_URL hardcoded
    # or use a fallback. VITE_ env vars are embedded at BUILD time, not runtime.
    # The compose.override.yml (for dev mode) sets the correct localhost URL.
    compose_yml = textwrap.dedent(
        """
         services:
           backend:
             build:
               context: .
               dockerfile: backend/Dockerfile
             ports:
               - "8050:8050"
           frontend:
             build:
               context: .
               dockerfile: frontend/Dockerfile
             ports:
               - "5175:5175"
             depends_on:
               - backend
        """
    ).lstrip()

    return {
        "backend/main.py": backend_main,
        "backend/requirements.txt": backend_req,
        "backend/Dockerfile": backend_dockerfile,
        "frontend/index.html": frontend_index_html,
        "frontend/package.json": frontend_pkg,
        "frontend/src/main.tsx": frontend_main,
        "frontend/Dockerfile": frontend_dockerfile,
        "docker-compose.yml": compose_yml,
    }


async def create_bundle(run_id: str, backend_files: dict[str, str], frontend_files: dict[str, str]) -> str:
    """Create a full-stack app bundle from generated files and upload to storage."""
    from django.conf import settings
    
    logger.info(f"Creating bundle for run {run_id}")
    
    # Merge generated files with Docker templates
    template_files = _sample_files()
    files = {}
    
    # Add generated backend files
    for path, content in backend_files.items():
        files[path] = content
        logger.debug(f"Added generated backend file: {path}")
    
    # Add generated frontend files
    for path, content in frontend_files.items():
        files[path] = content
        logger.debug(f"Added generated frontend file: {path}")
    
    # Add Docker infrastructure from templates
    files["backend/Dockerfile"] = template_files["backend/Dockerfile"]
    files["frontend/Dockerfile"] = template_files["frontend/Dockerfile"]
    files["docker-compose.yml"] = template_files["docker-compose.yml"]
    
    logger.debug(f"Total {len(files)} files for bundle")
    
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
        for rel_path, content in files.items():
            logger.debug(f"Adding file to zip: {rel_path} ({len(content)} bytes)")
            zf.writestr(rel_path, content)
    data = buf.getvalue()
    logger.info(f"Created zip bundle: {len(data)} bytes")

    bucket = getattr(settings, 'SUPABASE_BUCKET', 'artifacts')
    path = _bundle_filename(run_id)
    logger.info(f"Uploading bundle to bucket={bucket}, path={path}")
    
    try:
        key = await supa.upload_bytes(bucket=bucket, path=path, data=data, content_type="application/zip")
        logger.info(f"Bundle uploaded successfully. Key: {key}")
        return key
    except Exception as e:
        logger.exception(f"Failed to upload bundle: {e}")
        raise


async def extract_bundle_to_workspace(run_id: str, bundle_key: str) -> Path:
    """Extract the bundle into the sandbox workspace directory."""
    workspace_root = Path(__file__).parent.parent.parent
    workspace = workspace_root / ".sandboxes" / run_id
    workspace.mkdir(parents=True, exist_ok=True)
    
    logger.info(f"Workspace root: {workspace_root}")
    logger.info(f"Sandbox workspace: {workspace}")

    # Resolve bundle bytes
    if bundle_key.startswith("local://"):
        _, rest = bundle_key.split("local://", 1)
        bucket, rel_path = rest.split("/", 1)
        base = workspace_root / ".storage" / bucket
        abs_path = base / rel_path
        logger.info(f"Reading bundle from: {abs_path}")
        with open(abs_path, "rb") as f:
            data = f.read()
    else:
        bucket, rel_path = bundle_key.split("/", 1)
        client = supa.get_client()
        if client is None:
            raise RuntimeError("Supabase not configured and bundle not local; cannot download bundle")
        data = client.storage.from_(bucket).download(rel_path)

    # Extract into workspace
    with zipfile.ZipFile(io.BytesIO(data), "r") as zf:
        zf.extractall(workspace)
    return workspace


async def get_bundle_signed_url(bundle_key: str) -> str:
    """Return a signed URL (or file:// path for local storage)."""
    if bundle_key.startswith("local://"):
        _, rest = bundle_key.split("local://", 1)
        bucket, rel_path = rest.split("/", 1)
    else:
        bucket, rel_path = bundle_key.split("/", 1)
    url = await supa.create_signed_url(bucket=bucket, path=rel_path)
    return url

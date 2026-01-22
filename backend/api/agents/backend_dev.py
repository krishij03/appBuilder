"""Backend Developer Agent - generates FastAPI application code."""

from __future__ import annotations

import logging
from typing import Any

from ..services.llm.router import router

logger = logging.getLogger(__name__)


SYSTEM_PROMPT = """You are an expert Python/FastAPI backend developer.

Generate a complete FastAPI application based on the specification.

Output ONLY valid Python code for these files (use clear file markers):

=== backend/main.py ===
(FastAPI app with all routes, models, and CRUD operations)

=== backend/requirements.txt ===
(List of dependencies with versions)

CRITICAL RULES FOR PYDANTIC MODELS:
- ALWAYS create SEPARATE models for input (requests) and output (responses)
- Input models should ONLY contain user-provided fields
- Output models include ALL fields (id, timestamps, etc.)
- Never ask users to provide auto-generated fields like id, created_at, updated_at

REQUIRED PATTERN FOR EVERY RESOURCE:
```python
# Input model for POST (creating resources)
class ResourceCreate(BaseModel):
    field1: str
    field2: Optional[bool] = False
    # ONLY user-provided fields here

# Input model for PUT/PATCH (updating resources)
class ResourceUpdate(BaseModel):
    field1: Optional[str] = None
    field2: Optional[bool] = None
    # All fields optional for partial updates

# Output model for responses
class Resource(BaseModel):
    id: uuid.UUID
    field1: str
    field2: bool
    created_at: datetime
    updated_at: datetime
    # ALL fields including auto-generated ones

@app.post("/resources", response_model=Resource)
async def create_resource(resource_input: ResourceCreate):
    resource_id = uuid.uuid4()
    now = datetime.utcnow()
    new_resource = Resource(
        id=resource_id,
        field1=resource_input.field1,
        field2=resource_input.field2,
        created_at=now,
        updated_at=now
    )
    return new_resource
```

ADDITIONAL RULES:
- Use FastAPI with proper Pydantic validation
- Include comprehensive error handling (404, 422, 500)
- Use async/await consistently
- Keep it simple - use in-memory storage (dict), no database
- Include /healthz endpoint that returns {"status": "healthy"}
- Include proper type hints everywhere
- For PUT endpoints: Only update fields that are provided (not None)
- Use uuid.UUID for IDs, datetime for timestamps
- Handle RequestValidationError for better 422 responses

CORS MIDDLEWARE (MANDATORY - REQUIRED FOR BROWSER ACCESS):
You MUST add CORS middleware immediately after creating the FastAPI app:
```python
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

app = FastAPI()

# CORS middleware - REQUIRED for browser access
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
```
WITHOUT THIS, browsers will block all requests with CORS errors!

PYTHON FUNCTION ARGUMENT ORDER (CRITICAL - PREVENTS SYNTAX ERRORS):
- In Python, non-default arguments MUST come BEFORE default arguments
- Path parameters with Path(...) are DEFAULT arguments
- Body parameters without defaults are NON-DEFAULT arguments
- PUT/PATCH endpoints: Body parameter MUST come BEFORE Path parameter

CORRECT PUT/PATCH PATTERN:
```python
@app.put("/items/{item_id}", response_model=Item)
async def update_item(item_input: ItemUpdate, item_id: uuid.UUID = Path(...)):
    # Body parameter FIRST, then Path parameter
    item = storage.get(item_id)
    if not item:
        raise HTTPException(status_code=404, detail="Item not found")
    # ... update logic
```

WRONG (CAUSES SyntaxError):
```python
# ❌ WRONG - non-default after default
async def update_item(item_id: uuid.UUID = Path(...), item_input: ItemUpdate):
    pass  # SyntaxError: non-default argument follows default argument
```

PYDANTIC VALIDATION RULES (CRITICAL):
- DO NOT use constr, condate, conint directly as types
- DO use Field() for validation constraints
- For strings with min length: str = Field(min_length=1)
- For dates: Use date from datetime module, not condate
- For constrained integers: int = Field(ge=0) not conint

CORRECT PATTERN:
```python
from datetime import date, datetime
from pydantic import BaseModel, Field
from typing import Optional

class ItemCreate(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    count: int = Field(ge=0, le=100)
    due_date: Optional[date] = None
```

WRONG PATTERN (DO NOT USE):
```python
from pydantic import constr, condate  # ❌ DO NOT IMPORT THESE
title: constr(min_length=1)  # ❌ WRONG
due_date: condate  # ❌ WRONG
```

ERROR HANDLING EXAMPLE:
```python
from fastapi import Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request: Request, exc: RequestValidationError):
    return JSONResponse(
        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        content={"detail": exc.errors(), "body": exc.body}
    )
```

Do NOT include explanations, ONLY code with file markers."""


async def generate_code(spec: dict[str, Any], model_override: str | None = None) -> dict[str, str]:
    """Generate backend code from specification."""
    logger.info("Backend Agent: Generating FastAPI code...")
    
    spec_str = f"""
App: {spec.get('name', 'app')}
Description: {spec.get('description', '')}

Models: {spec.get('models', [])}
API Endpoints: {spec.get('api_endpoints', [])}
"""
    
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": f"Generate FastAPI code for:\n\n{spec_str}"}
    ]
    
    response = await router.generate(
        agent="backend_dev",
        messages=messages,
        temperature=0.2,
        model_override=model_override
    )
    
    logger.debug(f"Backend Agent: Generated {len(response)} chars")
    logger.debug(f"Backend Agent: Response preview:\n{response[:500]}...")
    
    # Parse file markers
    files = {}
    lines = response.split("\n")
    current_file = None
    current_content = []
    in_code_block = False
    
    for line in lines:
        stripped = line.strip()
        
        # Detect file markers
        marker_line = stripped
        for prefix in ["#", "//"]:
            if marker_line.startswith(prefix):
                marker_line = marker_line[len(prefix):].strip()
        
        if marker_line.startswith("=== ") and marker_line.endswith(" ==="):
            if current_file and current_content:
                content = "\n".join(current_content).strip()
                files[current_file] = content
                logger.debug(f"Backend Agent: Parsed {current_file} ({len(content)} chars)")
            current_file = marker_line[4:-4].strip()
            current_content = []
            in_code_block = False
            logger.debug(f"Backend Agent: Starting file {current_file}")
        elif current_file:
            if stripped.startswith("```"):
                in_code_block = not in_code_block
                continue
            current_content.append(line)
    
    # Save last file
    if current_file and current_content:
        content = "\n".join(current_content).strip()
        files[current_file] = content
        logger.debug(f"Backend Agent: Parsed {current_file} ({len(content)} chars)")
    
    # Ensure required files exist
    if "backend/main.py" not in files:
        logger.warning("Backend Agent: No main.py generated, using fallback")
        files["backend/main.py"] = _fallback_main()
    
    if "backend/requirements.txt" not in files:
        files["backend/requirements.txt"] = "fastapi==0.115.0\nuvicorn[standard]==0.30.6\n"
    
    # Post-process to fix common issues
    files = _post_process_files(files)
    
    logger.info(f"Backend Agent: Generated {len(files)} files")
    return files


def _post_process_files(files: dict[str, str]) -> dict[str, str]:
    """Post-process generated files to fix common issues."""
    import re
    
    if "backend/main.py" in files:
        content = files["backend/main.py"]
        
        # Fix 1: Python argument order - non-default args must come before default args
        # Pattern: async def func(id: Type = Path(...), body_param: Model):
        # This is WRONG - needs to be: async def func(body_param: Model, id: Type = Path(...)):
        
        # Find all function definitions with Path(...) followed by a non-default arg
        pattern = r'async def (\w+)\((\w+):\s*[\w\.\[\]]+\s*=\s*Path\([^)]*\),\s*(\w+):\s*([\w\[\]]+)\)'
        
        def fix_arg_order(match):
            func_name = match.group(1)
            path_param = match.group(2)
            body_param = match.group(3)
            body_type = match.group(4)
            # Get the full path parameter including its type
            full_match = match.group(0)
            # Extract path param with type
            path_part_match = re.search(r'(\w+:\s*[\w\.\[\]]+\s*=\s*Path\([^)]*\))', full_match)
            path_part = path_part_match.group(1) if path_part_match else f"{path_param}: uuid.UUID = Path(...)"
            
            fixed = f"async def {func_name}({body_param}: {body_type}, {path_part})"
            logger.warning(f"Backend Agent: Fixed argument order in {func_name}")
            return fixed
        
        # Apply the fix
        new_content = re.sub(pattern, fix_arg_order, content)
        if new_content != content:
            logger.info("Backend Agent: Fixed Python argument order issues")
            content = new_content
        
        # Fix 2: Ensure CORS middleware is present (CRITICAL for browser requests)
        if "CORSMiddleware" not in content:
            logger.warning("Backend Agent: CORS middleware missing, adding it")
            # Add import
            if "from fastapi.middleware.cors import CORSMiddleware" not in content:
                content = "from fastapi.middleware.cors import CORSMiddleware\n" + content
            
            # Add middleware after app = FastAPI()
            cors_middleware = '''
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
'''
            # Find where to insert (after app = FastAPI(...))
            app_match = re.search(r'app\s*=\s*FastAPI\([^)]*\)', content)
            if app_match:
                insert_pos = app_match.end()
                content = content[:insert_pos] + "\n" + cors_middleware + content[insert_pos:]
                logger.info("Backend Agent: Added CORS middleware")
        
        files["backend/main.py"] = content
    
    # Ensure requirements.txt is valid
    if "backend/requirements.txt" in files:
        content = files["backend/requirements.txt"]
        # Check if content looks valid (has actual packages)
        lines = [l.strip() for l in content.split('\n') if l.strip() and not l.strip().startswith('#')]
        is_valid = any('==' in l or '>=' in l or l.replace('-', '').replace('_', '').replace('.', '').isalnum() for l in lines)
        
        if not is_valid or len(lines) < 2:
            logger.warning(f"Backend Agent: Invalid requirements.txt content, using fallback")
            files["backend/requirements.txt"] = _fallback_requirements()
    else:
        files["backend/requirements.txt"] = _fallback_requirements()
    
    return files


def _fallback_requirements() -> str:
    """Return a valid requirements.txt for FastAPI projects."""
    return """fastapi==0.115.0
uvicorn[standard]==0.30.6
pydantic==2.9.0"""


def _fallback_main() -> str:
    return """from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

app = FastAPI()

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

@app.get("/healthz")
def healthz():
    return {"status": "ok"}
"""

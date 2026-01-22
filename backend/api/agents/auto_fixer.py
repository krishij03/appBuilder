"""Auto-Fixer Agent - Automatically detects and fixes build/runtime errors."""

from __future__ import annotations

import json
import logging
from typing import Any

from ..services.llm.router import router

logger = logging.getLogger(__name__)


SYSTEM_PROMPT = """You are an expert Auto-Fixer Agent for a full-stack web application builder.
Your role is to analyze build failures, runtime errors, and generated code, then provide SPECIFIC CODE FIXES.

You will receive:
1. Error logs (Docker build errors, runtime errors, npm errors)
2. Generated backend code
3. Generated frontend code
4. Original specification

Your task is to:
1. Identify the EXACT root cause of the error
2. Determine which file(s) need to be fixed
3. Generate the CORRECTED code for those files

Output a JSON object with the following structure:
{
  "error_type": "build_error|runtime_error|dependency_error|path_error",
  "root_cause": "Detailed explanation of what went wrong",
  "affected_component": "backend|frontend|both",
  "fixes": [
    {
      "file_path": "backend/main.py or frontend/src/main.tsx or frontend/package.json",
      "issue": "Description of the issue in this file",
      "action": "replace|fix_path|add_dependency",
      "corrected_content": "The COMPLETE corrected file content"
    }
  ],
  "explanation": "Why these fixes will resolve the error"
}

COMMON ERROR PATTERNS TO FIX:

1. **Double-nested paths (e.g., frontend/frontend/package.json)**
   - Fix: Move content to correct path frontend/package.json
   - Action: "fix_path"

2. **Missing dependencies in package.json**
   - Fix: Add the missing package to dependencies
   - Action: "add_dependency"

3. **Pydantic validation errors (condate, constr, conint)**
   - Fix: Replace with Field() syntax
   - Action: "replace"

4. **Missing imports**
   - Fix: Add the missing import statement
   - Action: "replace"

5. **Incorrect API calls**
   - Fix: Correct the endpoint URL or request body
   - Action: "replace"

6. **Missing root route in React Router**
   - Fix: Add <Route path="/" element={<Navigate to="/main" />} />
   - Action: "replace"

7. **QA Issue: Frontend sends full object instead of input fields**
   - Fix: Update POST/PUT requests to send only required fields (title, description) NOT id/timestamps
   - Example: Change `body: JSON.stringify(todo)` to `body: JSON.stringify({ title: todo.title })`
   - Action: "replace"

8. **QA Issue: Empty success handlers**
   - Fix: Add navigation after success (e.g., navigate('/items'))
   - Action: "replace"

9. **QA Issue: Missing Pydantic Create/Update models in backend**
   - Fix: Add separate input models (e.g., TodoCreate, TodoUpdate) for POST/PUT endpoints
   - Action: "replace"

10. **422 Unprocessable Entity errors**
   - Usually means frontend sends wrong data shape
   - Check backend expects: POST -> only required fields, PUT -> optional fields
   - Fix frontend to match backend Pydantic models
   - Action: "replace"

Be precise and thorough. Generate COMPLETE file contents, not just snippets."""


async def analyze_and_fix(
    error_logs: str,
    backend_code: str,
    frontend_code: str,
    backend_files: dict[str, str],
    frontend_files: dict[str, str],
    spec: dict[str, Any],
    model_override: str | None = None
) -> dict[str, Any]:
    """Analyze errors and generate fixes."""
    logger.info("Auto-Fixer Agent: Analyzing errors and generating fixes...")
    
    backend_file_list = ", ".join(backend_files.keys())
    frontend_file_list = ", ".join(frontend_files.keys())
    
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": f"""Analyze the following error and fix the code:

ERROR LOGS:
```
{error_logs}
```

SPECIFICATION:
{json.dumps(spec, indent=2)}

BACKEND FILES: {backend_file_list}
BACKEND CODE (main.py):
```python
{backend_code}
```

FRONTEND FILES: {frontend_file_list}
FRONTEND CODE (main.tsx):
```typescript
{frontend_code}
```

FRONTEND PACKAGE.JSON:
```json
{frontend_files.get('frontend/package.json', frontend_files.get('frontend/frontend/package.json', 'NOT FOUND'))}
```

Identify the error and provide complete corrected file contents."""}
    ]
    
    response = await router.generate(
        agent="auto_fixer",
        messages=messages,
        temperature=0.2,
        model_override=model_override
    )
    
    logger.debug(f"Auto-Fixer Agent: Generated fix analysis ({len(response)} chars)")
    
    try:
        if "```json" in response:
            start = response.find("```json") + 7
            end = response.find("```", start)
            json_str = response[start:end].strip()
        else:
            json_str = response.strip()
        
        fix_result = json.loads(json_str)
        logger.info(f"Auto-Fixer Agent: Generated {len(fix_result.get('fixes', []))} fixes")
        return fix_result
    except json.JSONDecodeError as e:
        logger.error(f"Auto-Fixer Agent: Failed to parse fix analysis: {e}")
        logger.error(f"Response was: {response}")
        return {
            "error_type": "parsing_error",
            "root_cause": f"Failed to parse fix analysis: {e}",
            "affected_component": "unknown",
            "fixes": [],
            "explanation": "Auto-fixer failed to generate fixes"
        }


async def apply_fixes(
    fixes: list[dict[str, Any]],
    backend_files: dict[str, str],
    frontend_files: dict[str, str]
) -> tuple[dict[str, str], dict[str, str]]:
    """Apply the fixes to the file dictionaries."""
    logger.info(f"Auto-Fixer: Applying {len(fixes)} fixes...")
    
    new_backend_files = backend_files.copy()
    new_frontend_files = frontend_files.copy()
    
    for fix in fixes:
        file_path = fix.get("file_path", "")
        action = fix.get("action", "replace")
        corrected_content = fix.get("corrected_content", "")
        
        if not file_path or not corrected_content:
            logger.warning(f"Auto-Fixer: Skipping invalid fix: {fix}")
            continue
        
        # CRITICAL: Validate the corrected content is actually code, not a message
        invalid_patterns = [
            "No changes needed",
            "no changes required",
            "File is correct",
            "Nothing to fix",
            "The file is fine"
        ]
        if any(pattern.lower() in corrected_content.lower() for pattern in invalid_patterns):
            logger.warning(f"Auto-Fixer: Skipping invalid content for {file_path}: looks like a message, not code")
            continue
        
        # Validate requirements.txt has actual packages
        if file_path.endswith("requirements.txt"):
            lines = [l.strip() for l in corrected_content.split('\n') if l.strip() and not l.strip().startswith('#')]
            if not lines or not any('==' in l or '>=' in l or l.replace('-', '').replace('_', '').isalnum() for l in lines):
                logger.warning(f"Auto-Fixer: Skipping invalid requirements.txt content: {corrected_content[:100]}")
                continue
        
        logger.info(f"Auto-Fixer: Applying {action} to {file_path}")
        
        if file_path.startswith("backend/"):
            if action == "fix_path" and file_path.count("/") > 1:
                parts = file_path.split("/")
                if parts[0] == parts[1]:
                    correct_path = "/".join(parts[1:])
                    logger.info(f"Auto-Fixer: Fixing path {file_path} -> {correct_path}")
                    file_path = correct_path
            
            new_backend_files[file_path] = corrected_content
        elif file_path.startswith("frontend/"):
            if action == "fix_path" and file_path.count("frontend") > 1:
                file_path = file_path.replace("frontend/frontend/", "frontend/")
                logger.info(f"Auto-Fixer: Fixing path to {file_path}")
            
            new_frontend_files[file_path] = corrected_content
        else:
            logger.warning(f"Auto-Fixer: Unknown file path: {file_path}")
    
    # Remove incorrectly nested files
    keys_to_remove = []
    for key in new_frontend_files.keys():
        if "frontend/frontend/" in key:
            keys_to_remove.append(key)
            logger.info(f"Auto-Fixer: Removing incorrectly nested file: {key}")
    
    for key in keys_to_remove:
        del new_frontend_files[key]
    
    logger.info(f"Auto-Fixer: Applied fixes. Backend files: {len(new_backend_files)}, Frontend files: {len(new_frontend_files)}")
    return new_backend_files, new_frontend_files

"""QA/Testing Agent - validates API contracts and code compatibility."""

from __future__ import annotations

import json
import re
import logging
from typing import Any

from ..services.llm.router import router

logger = logging.getLogger(__name__)


SYSTEM_PROMPT = """You are an expert QA Engineer specializing in API contract testing and validation.

Your job is to analyze generated backend and frontend code and identify compatibility issues.

WHAT TO CHECK:

1. API CONTRACT MISMATCHES:
   - Backend POST endpoints: Does the Pydantic input model match what frontend sends?
   - Backend PUT endpoints: Does the Pydantic input model match what frontend sends?
   - Frontend fetch calls: Do they send only the fields backend expects?
   - Response handling: Does frontend expect all fields backend returns?

2. PYDANTIC MODEL ISSUES:
   - Are there separate Create/Update models for POST/PUT endpoints?
   - Do POST endpoints accept full models (BAD) or Create models (GOOD)?
   - Are auto-generated fields (id, timestamps) excluded from input models?

3. TYPE MISMATCHES:
   - Do field types match between frontend TypeScript and backend Python?
   - Are UUIDs handled correctly (string in TS, uuid.UUID in Python)?
   - Are dates/timestamps handled correctly?

4. MISSING ERROR HANDLING:
   - Does backend have 404 handlers for resource not found?
   - Does backend have 422 handlers for validation errors?
   - Does frontend handle error responses?

5. INCOMPLETE FRONTEND HANDLERS (CRITICAL):
   - Check ALL form submission handlers for completeness
   - After POST/PUT/DELETE calls: Does the code navigate or update state?
   - Empty success handlers like "if (response.ok) { }" are CRITICAL issues
   - Comment-only handlers like "if (response.ok) { // Redirect }" are CRITICAL issues
   - Every mutation must have a visible result (navigation, state update, or message)

OUTPUT FORMAT:
Return a JSON object:
{
  "valid": true|false,
  "issues": [
    {
      "severity": "critical|warning|info",
      "category": "api_contract|pydantic_model|type_mismatch|error_handling|incomplete_handler",
      "description": "detailed description of the issue",
      "backend_code": "relevant backend code snippet",
      "frontend_code": "relevant frontend code snippet",
      "fix_suggestion": "how to fix this issue"
    }
  ],
  "summary": "overall assessment"
}

SEVERITY LEVELS:
- critical: Will cause 422 errors or crashes
- warning: Might cause issues in edge cases
- info: Best practice suggestions

Be thorough. Check every API endpoint and every fetch call."""


async def validate_code(backend_code: str, frontend_code: str, spec: dict[str, Any], model_override: str | None = None) -> dict[str, Any]:
    """Validate backend and frontend code compatibility."""
    logger.info("QA Agent: Validating code compatibility...")
    
    validation_prompt = f"""
Analyze this generated code for compatibility issues:

SPECIFICATION:
{json.dumps(spec, indent=2)}

BACKEND CODE:
{backend_code}

FRONTEND CODE:
{frontend_code}

Check for:
1. API contract mismatches (especially POST/PUT request bodies)
2. Pydantic model issues (missing Create/Update models)
3. Type mismatches between TypeScript and Python
4. Missing error handling

Return your analysis as valid JSON."""
    
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": validation_prompt}
    ]
    
    response = await router.generate(
        agent="qa_testing",
        messages=messages,
        temperature=0.1,
        model_override=model_override
    )
    
    logger.debug(f"QA Agent: Generated validation report ({len(response)} chars)")
    
    # Parse JSON response
    try:
        if "```json" in response:
            start = response.find("```json") + 7
            end = response.find("```", start)
            json_str = response[start:end].strip()
        elif "```" in response:
            start = response.find("```") + 3
            end = response.find("```", start)
            json_str = response[start:end].strip()
        else:
            json_str = response.strip()
        
        validation_result = json.loads(json_str)
        
        critical_issues = [i for i in validation_result.get("issues", []) if i.get("severity") == "critical"]
        logger.info(f"QA Agent: Found {len(critical_issues)} critical issues, {len(validation_result.get('issues', []))} total issues")
        
        return validation_result
    except json.JSONDecodeError as e:
        logger.error(f"QA Agent: Failed to parse validation result: {e}")
        return {
            "valid": False,
            "issues": [{
                "severity": "critical",
                "category": "internal_error",
                "description": "QA agent failed to generate valid report",
                "backend_code": "",
                "frontend_code": "",
                "fix_suggestion": "Review QA agent implementation"
            }],
            "summary": "Validation failed"
        }


async def quick_check_backend(backend_code: str, spec: dict[str, Any]) -> list[str]:
    """Quick pattern-based check for common backend issues."""
    issues = []
    
    for endpoint in spec.get("api_endpoints", []):
        if endpoint["method"] == "POST":
            resource_name = endpoint["path"].strip("/").replace("/", "")
            resource_class = "".join(word.capitalize() for word in resource_name.split("_"))
            
            create_model_pattern = f"class {resource_class}Create"
            if create_model_pattern not in backend_code:
                issues.append(
                    f"Missing {resource_class}Create model for POST {endpoint['path']}. "
                    f"Backend should have separate input model for creating resources."
                )
            
            wrong_pattern = f"async def create.*\\({resource_class.lower()}.*: {resource_class}\\)"
            if re.search(wrong_pattern, backend_code, re.IGNORECASE):
                issues.append(
                    f"POST endpoint for {endpoint['path']} accepts full {resource_class} model instead of {resource_class}Create. "
                    f"This will cause 422 errors because users cannot provide id/timestamps."
                )
    
    return issues


async def quick_check_frontend(frontend_code: str, package_json: str) -> list[str]:
    """Quick pattern-based check for common frontend issues."""
    issues = []
    
    import_pattern = r"import\s+.*?\s+from\s+['\"]([^'\"]+)['\"]"
    imports = re.findall(import_pattern, frontend_code)
    
    npm_packages = {imp.split('/')[0] for imp in imports if not imp.startswith('.') and not imp.startswith('/')}
    
    try:
        pkg_data = json.loads(package_json)
        all_deps = {
            **pkg_data.get("dependencies", {}),
            **pkg_data.get("devDependencies", {})
        }
        
        for package in npm_packages:
            if package not in all_deps and package not in ['react', 'react-dom']:
                issues.append(
                    f"Missing npm dependency: '{package}' is imported but not in package.json. "
                    f"This will cause build failures. Add it to dependencies."
                )
    except json.JSONDecodeError:
        issues.append("Invalid package.json format")
    
    if 'react-router-dom' in npm_packages:
        if '<Route path="/"' not in frontend_code and '<Route path=\'/' not in frontend_code:
            issues.append(
                "Missing root path route (path=\"/\"). When users open the frontend, "
                "they will see a blank page. Add: <Route path=\"/\" element={<Navigate to=\"/main-page\" replace />} />"
            )
    
    return issues

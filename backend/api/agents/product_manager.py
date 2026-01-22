"""Product Manager Agent - generates application specification from user prompt."""

from __future__ import annotations

import json
import logging
from typing import Any

from ..services.llm.router import router

logger = logging.getLogger(__name__)


SYSTEM_PROMPT = """You are an expert Product Manager for a full-stack web application builder.

Your job is to analyze user requirements and create a detailed technical specification.

Output a JSON object with this exact structure:
{
  "name": "app-name",
  "description": "brief description",
  "models": [
    {
      "name": "ModelName",
      "fields": [
        {"name": "id", "type": "uuid", "primary": true, "auto_generated": true},
        {"name": "created_at", "type": "timestamp", "auto_generated": true},
        {"name": "updated_at", "type": "timestamp", "auto_generated": true},
        {"name": "field_name", "type": "string|integer|boolean|text|timestamp", "required": true|false, "user_input": true}
      ]
    }
  ],
  "api_endpoints": [
    {
      "method": "GET|POST|PUT|DELETE",
      "path": "/resource",
      "description": "what it does",
      "request_body": "description of fields user provides (only user_input fields)",
      "response_body": "description of what's returned (all fields including auto_generated)",
      "validation_rules": "any special validation requirements",
      "error_cases": "possible error responses (404, 422, etc.)"
    }
  ],
  "pages": [
    {
      "name": "PageName",
      "route": "/path",
      "description": "what the page shows"
    }
  ]
}

CRITICAL RULES:
- For each model, clearly mark which fields are:
  * auto_generated: true (id, created_at, updated_at) - backend generates these
  * user_input: true - user must provide these in requests
- For POST endpoints: request_body should ONLY include user_input fields
- For PUT endpoints: request_body should have user_input fields as optional
- Always include id (uuid), created_at (timestamp), updated_at (timestamp) as auto_generated fields
- Specify validation rules (e.g., "title must be non-empty", "email must be valid format")
- Define clear error cases for each endpoint

EXAMPLE:
{
  "models": [{
    "name": "Todo",
    "fields": [
      {"name": "id", "type": "uuid", "primary": true, "auto_generated": true},
      {"name": "title", "type": "string", "required": true, "user_input": true},
      {"name": "completed", "type": "boolean", "required": false, "user_input": true, "default": false},
      {"name": "created_at", "type": "timestamp", "auto_generated": true},
      {"name": "updated_at", "type": "timestamp", "auto_generated": true}
    ]
  }],
  "api_endpoints": [{
    "method": "POST",
    "path": "/todos",
    "description": "Create a new todo item",
    "request_body": "User provides: title (string, required), completed (boolean, optional, defaults to false)",
    "response_body": "Returns full Todo object with id, title, completed, created_at, updated_at",
    "validation_rules": "title must be non-empty string",
    "error_cases": "422 if title is missing or empty"
  }]
}

Be thorough but practical. Make your response super detailed and comprehensive."""


async def generate_spec(prompt: str, model_override: str | None = None) -> dict[str, Any]:
    """Generate application specification from user prompt."""
    logger.info(f"PM Agent: Generating spec for prompt: {prompt[:100]}...")
    
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": f"Create a specification for this app:\n\n{prompt}"}
    ]
    
    response = await router.generate(
        agent="product_manager",
        messages=messages,
        model_override=model_override,
        temperature=0.3
    )
    
    logger.debug(f"PM Agent: Raw response: {response[:500]}...")
    
    # Try to parse JSON from response
    try:
        # Extract JSON if it's wrapped in markdown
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
        
        spec = json.loads(json_str)
        logger.info(f"PM Agent: Generated spec with {len(spec.get('models', []))} models, {len(spec.get('api_endpoints', []))} endpoints")
        return spec
    except json.JSONDecodeError as e:
        logger.error(f"PM Agent: Failed to parse JSON: {e}")
        logger.error(f"Response was: {response}")
        # Return a minimal fallback
        return {
            "name": "generated-app",
            "description": prompt[:100],
            "models": [],
            "api_endpoints": [],
            "pages": []
        }

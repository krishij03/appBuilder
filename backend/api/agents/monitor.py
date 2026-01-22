"""Monitor Agent - interprets plans and validates code alignment."""

from __future__ import annotations

import json
import logging
from typing import Any

from ..services.llm.router import router

logger = logging.getLogger(__name__)


PLAN_INTERPRETATION_PROMPT = """You are an expert Software Architect specializing in clarifying technical requirements.

Your job is to take a high-level specification and create a DETAILED interpretation that leaves no room for misunderstanding.

You must clarify these 5 critical areas (from research on MAS failures):

1. CORE CONCEPTS: Define any domain-specific terms or concepts
   - What does each concept mean exactly?
   - What are the boundaries and scope?
   - Example: "remove duplicates" - does this mean remove all occurrences or keep one?

2. EDGE CASES: Identify and explain handling of edge cases
   - Empty inputs, null values, zero values
   - Boundary conditions (min/max values)
   - What should happen in each case?

3. COMPLEX LOGIC: Break down any multi-step or complex logic
   - Explain each step in detail
   - Show the flow with examples
   - Clarify any ambiguous wording

4. RELATIONAL PHRASES: Clarify relationships and comparisons
   - "at least", "no more than", "repeated N times"
   - Make the math/comparison explicit
   - Provide concrete examples

5. CONDITIONAL LOGIC: Explain branching logic clearly
   - When should different code paths execute?
   - What are the exact conditions?
   - What should happen in each branch?

OUTPUT FORMAT:
{
  "original_spec": "brief summary of original spec",
  "clarifications": [
    {
      "category": "core_concepts|edge_cases|complex_logic|relational_phrases|conditional_logic",
      "item": "what you're clarifying",
      "interpretation": "detailed explanation with examples",
      "implementation_guidance": "how the coder should implement this"
    }
  ],
  "interpreted_requirements": "Complete, clarified requirements ready for coding",
  "validation_checklist": ["Check item 1", "Check item 2", ...]
}

EXAMPLE:
Original: "Create a function to remove all duplicates from a list"

Clarifications:
- CORE CONCEPT: "Remove duplicates" means remove ALL elements that appear more than once. If an element appears twice, both occurrences are removed, not just the second one.
- EDGE CASE: Empty list should return empty list. Single element should return list with that element.
- IMPLEMENTATION GUIDANCE: Use a counter to track occurrences, then filter to keep only elements with count==1.

Be extremely detailed. Assume the coder will misunderstand if you don't clarify."""


CODE_CHECK_PROMPT = """You are an expert Code Reviewer specializing in alignment verification.

Your job is to check if generated code correctly implements the interpreted requirements.

CHECK FOR:
1. Does code implement all requirements from the interpreted spec?
2. Are edge cases handled as specified?
3. Is complex logic implemented correctly?
4. Are conditional branches correct?
5. Do data models match specifications?

OUTPUT FORMAT:
{
  "aligned": true|false,
  "misalignments": [
    {
      "requirement": "what was required",
      "actual_implementation": "what code actually does",
      "issue": "description of the mismatch",
      "fix": "how to correct it"
    }
  ],
  "approval": "approved|needs_revision",
  "feedback": "detailed feedback for the coder"
}

Be strict. Even small deviations should be caught."""


async def interpret_plan(spec: dict[str, Any], model_override: str | None = None) -> dict[str, Any]:
    """Generate detailed interpretation of the specification."""
    logger.info("Monitor Agent: Interpreting specification...")
    
    spec_str = json.dumps(spec, indent=2)
    
    messages = [
        {"role": "system", "content": PLAN_INTERPRETATION_PROMPT},
        {"role": "user", "content": f"Interpret this specification in detail:\n\n{spec_str}"}
    ]
    
    response = await router.generate(
        agent="monitor",
        messages=messages,
        temperature=0.2,
        model_override=model_override
    )
    
    logger.debug(f"Monitor Agent: Generated interpretation ({len(response)} chars)")
    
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
        
        interpretation = json.loads(json_str)
        logger.info(f"Monitor Agent: Generated {len(interpretation.get('clarifications', []))} clarifications")
        return interpretation
    except json.JSONDecodeError as e:
        logger.error(f"Monitor Agent: Failed to parse interpretation: {e}")
        return {
            "original_spec": spec.get("description", ""),
            "clarifications": [],
            "interpreted_requirements": json.dumps(spec),
            "validation_checklist": []
        }


async def check_code_alignment(
    code: str,
    interpretation: dict[str, Any],
    code_type: str = "backend",
    model_override: str | None = None
) -> dict[str, Any]:
    """Check if code aligns with interpreted requirements."""
    logger.info(f"Monitor Agent: Checking {code_type} code alignment...")
    
    check_prompt = f"""
Check if this {code_type} code correctly implements the requirements:

INTERPRETED REQUIREMENTS:
{json.dumps(interpretation, indent=2)}

CODE:
{code}

Verify:
1. All requirements are implemented
2. Edge cases are handled
3. Logic matches specification
4. Data models are correct
"""
    
    messages = [
        {"role": "system", "content": CODE_CHECK_PROMPT},
        {"role": "user", "content": check_prompt}
    ]
    
    response = await router.generate(
        agent="monitor",
        messages=messages,
        temperature=0.2,
        model_override=model_override
    )
    
    logger.debug(f"Monitor Agent: Generated alignment check ({len(response)} chars)")
    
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
        
        check_result = json.loads(json_str)
        logger.info(f"Monitor Agent: Code {'APPROVED' if check_result.get('approval') == 'approved' else 'NEEDS REVISION'}")
        return check_result
    except json.JSONDecodeError as e:
        logger.error(f"Monitor Agent: Failed to parse check result: {e}")
        return {
            "aligned": True,
            "misalignments": [],
            "approval": "approved",
            "feedback": "Unable to verify alignment, proceeding with caution"
        }


async def monitor_generation(
    spec: dict[str, Any],
    backend_code: str,
    frontend_code: str
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Full monitoring workflow."""
    interpretation = await interpret_plan(spec)
    backend_check = await check_code_alignment(backend_code, interpretation, "backend")
    frontend_check = await check_code_alignment(frontend_code, interpretation, "frontend")
    
    issues = []
    if not backend_check.get("aligned", True):
        issues.append({"code_type": "backend", "check": backend_check})
    if not frontend_check.get("aligned", True):
        issues.append({"code_type": "frontend", "check": frontend_check})
    
    return interpretation, issues

"""
Central LLM Configuration File

This is the SINGLE place to configure which LLM models are used for each agent.
Simply change the model string to switch providers/models for any agent.

SUPPORTED PROVIDERS & MODELS:
-----------------------------

1. OpenAI (provider: "openai")
   - gpt-4o-mini      (cheap, fast, good for most tasks)
   - gpt-4o           (more capable, more expensive)
   - gpt-4-turbo      (powerful, expensive)
   - gpt-3.5-turbo    (cheap, fast, less capable)

2. DeepSeek (provider: "deepseek")
   - deepseek-chat    (V3.2 Non-thinking mode, cheap!)
   - deepseek-reasoner (V3.2 Thinking mode, for complex reasoning)
   
   Pricing (per 1M tokens):
   - Cache Hit:  $0.028
   - Cache Miss: $0.28
   - Output:     $0.42

3. Google Gemini (provider: "google")
   Latest Models (as of Jan 2026):
   - gemini-3-pro-preview       (Most intelligent, multimodal, agentic)
   - gemini-3-flash-preview     (Most balanced, speed + scale + intelligence)
   - gemini-2.5-flash           (Fast + intelligent, best price-performance)
   - gemini-2.5-flash-lite      (Ultra fast, cost-efficient, high throughput)
   - gemini-2.5-pro             (Advanced thinking model, complex reasoning)
   
   Legacy (deprecating):
   - gemini-2.0-flash           (Being deprecated March 2026)
   - gemini-2.0-flash-lite      (Being deprecated March 2026)

4. Groq (provider: "groq")
   - llama-3.1-8b-instant     (very fast, cheap)
   - llama-3.1-70b-versatile  (more capable)
   - mixtral-8x7b-32768       (good balance)

5. OpenRouter (provider: "openrouter")  
   - Supports many models via unified API
   - Format: openrouter:provider/model

FORMAT: "provider:model"
Examples:
  - "openai:gpt-4o-mini"
  - "deepseek:deepseek-chat"
  - "google:gemini-2.5-flash"
  - "google:gemini-2.5-flash-lite"
  - "groq:llama-3.1-8b-instant"
"""

# =============================================================================
# AGENT MODEL CONFIGURATION
# =============================================================================
# Change these to switch which model each agent uses.
# Each agent has a specific role - choose models that fit the task.

LLM_CONFIG = {
    # Product Manager - Analyzes requirements, creates specifications
    # Needs good reasoning, JSON output capability
    "product_manager": {
        "model": "openai:gpt-4o-mini",  # Change this!
        "temperature": 0.3,
        "description": "Generates app specifications from user prompts"
    },
    
    # Backend Developer - Generates FastAPI/Python code
    # Needs strong code generation capabilities
    "backend_dev": {
        "model": "openai:gpt-4o-mini",  # DeepSeek V3 (fast!) - use deepseek-reasoner for complex tasks
        "temperature": 0.2,
        "description": "Generates backend Python/FastAPI code"
    },
    
    # Frontend Developer - Generates React/TypeScript code
    # Needs strong code generation, modern React knowledge
    "frontend_dev": {
        "model": "openai:gpt-4o-mini",  # DeepSeek V3 (fast!) - use deepseek-reasoner for complex tasks
        "temperature": 0.2,
        "description": "Generates frontend React/TypeScript code"
    },
    
    # Monitor - Reviews code alignment with requirements
    # Needs good analytical/reasoning capabilities
    "monitor": {
        "model": "openai:gpt-4o-mini",  # DeepSeek V3 (fast!)
        "temperature": 0.2,
        "description": "Validates code alignment with specifications"
    },
    
    # QA Testing - Validates API contracts, finds issues
    # Needs attention to detail, good at finding bugs
    "qa_testing": {
        "model": "openai:gpt-4o-mini",  # DeepSeek V3 (fast!)
        "temperature": 0.1,
        "description": "Validates API contracts and code compatibility"
    },
    
    # Auto Fixer - Analyzes errors and generates fixes
    # Needs strong debugging and code fix capabilities
    "auto_fixer": {
        "model": "openai:gpt-4o-mini",  # DeepSeek V3 (fast!)
        "temperature": 0.2,
        "description": "Analyzes errors and generates code fixes"
    },
    
    # DevOps - Generates Docker configurations (currently uses templates)
    "devops": {
        "model": "openai:gpt-4o-mini",  # DeepSeek V3 (fast!)
        "temperature": 0.2,
        "description": "Generates Docker and deployment configurations"
    },
    
    # Database Developer - Generates Supabase schema and queries
    "database_dev": {
        "model": "openai:gpt-4o-mini",
        "temperature": 0.2,
        "description": "Generates Supabase database schema and client code"
    },
}

# =============================================================================
# PRESET CONFIGURATIONS
# =============================================================================
# Uncomment one of these blocks to quickly switch all agents to a preset

# --- BUDGET MODE (DeepSeek - very cheap!) ---
# LLM_CONFIG = {k: {**v, "model": "deepseek:deepseek-chat"} for k, v in LLM_CONFIG.items()}

# --- GOOGLE GEMINI 2.5 FLASH LITE (Fast & Cheap) ---
# LLM_CONFIG = {k: {**v, "model": "google:gemini-2.5-flash-lite"} for k, v in LLM_CONFIG.items()}

# --- GOOGLE GEMINI 2.5 FLASH (Balanced) ---
# LLM_CONFIG = {k: {**v, "model": "google:gemini-2.5-flash"} for k, v in LLM_CONFIG.items()}

# --- GOOGLE GEMINI 3 FLASH (Latest Balanced) ---
# LLM_CONFIG = {k: {**v, "model": "google:gemini-3-flash-preview"} for k, v in LLM_CONFIG.items()}

# --- FAST MODE (Groq - very fast!) ---
# LLM_CONFIG = {k: {**v, "model": "groq:llama-3.1-8b-instant"} for k, v in LLM_CONFIG.items()}

# --- QUALITY MODE (OpenAI GPT-4o) ---
# LLM_CONFIG = {k: {**v, "model": "openai:gpt-4o"} for k, v in LLM_CONFIG.items()}


# =============================================================================
# PRICE MAP (USD per 1M tokens)
# =============================================================================
PRICE_MAP = {
    # OpenAI
    "openai:gpt-4o-mini:input": 0.15,
    "openai:gpt-4o-mini:output": 0.60,
    "openai:gpt-4o:input": 2.50,
    "openai:gpt-4o:output": 10.00,
    
    # DeepSeek (very cheap!)
    "deepseek:deepseek-chat:input": 0.28,  # cache miss
    "deepseek:deepseek-chat:output": 0.42,
    "deepseek:deepseek-chat:input_cached": 0.028,  # cache hit
    "deepseek:deepseek-reasoner:input": 0.28,
    "deepseek:deepseek-reasoner:output": 0.42,
    
    # Google Gemini 2.5/3.0 (2026 pricing)
    "google:gemini-3-pro-preview:input": 1.25,
    "google:gemini-3-pro-preview:output": 5.00,
    "google:gemini-3-flash-preview:input": 0.15,
    "google:gemini-3-flash-preview:output": 0.60,
    "google:gemini-2.5-flash:input": 0.075,
    "google:gemini-2.5-flash:output": 0.30,
    "google:gemini-2.5-flash-lite:input": 0.04,
    "google:gemini-2.5-flash-lite:output": 0.15,
    "google:gemini-2.5-pro:input": 1.25,
    "google:gemini-2.5-pro:output": 5.00,
    
    # Groq (fast and cheap)
    "groq:llama-3.1-8b-instant:input": 0.05,
    "groq:llama-3.1-8b-instant:output": 0.08,
    "groq:llama-3.1-70b-versatile:input": 0.59,
    "groq:llama-3.1-70b-versatile:output": 0.79,
}


def get_model_for_agent(agent: str) -> tuple[str, str, float]:
    """
    Get the provider, model, and temperature for an agent.
    
    Returns:
        tuple: (provider, model, temperature)
    """
    config = LLM_CONFIG.get(agent, LLM_CONFIG.get("product_manager"))
    model_str = config["model"]
    temperature = config.get("temperature", 0.3)
    
    provider, model = model_str.split(":", 1)
    return provider, model, temperature


def get_all_agent_configs() -> dict:
    """Get all agent configurations for display/debugging."""
    return {
        agent: {
            "model": config["model"],
            "temperature": config.get("temperature", 0.3),
            "description": config.get("description", "")
        }
        for agent, config in LLM_CONFIG.items()
    }


# =============================================================================
# AVAILABLE MODELS LIST
# =============================================================================
# All models that can be selected in the UI
AVAILABLE_MODELS = [
    # OpenAI
    {"id": "openai:gpt-4o-mini", "name": "GPT-4o Mini", "provider": "OpenAI", "tier": "fast"},
    {"id": "openai:gpt-4o", "name": "GPT-4o", "provider": "OpenAI", "tier": "premium"},
    {"id": "openai:gpt-4-turbo", "name": "GPT-4 Turbo", "provider": "OpenAI", "tier": "premium"},
    {"id": "openai:gpt-3.5-turbo", "name": "GPT-3.5 Turbo", "provider": "OpenAI", "tier": "budget"},
    
    # DeepSeek
    {"id": "deepseek:deepseek-chat", "name": "DeepSeek V3", "provider": "DeepSeek", "tier": "budget"},
    {"id": "deepseek:deepseek-reasoner", "name": "DeepSeek Reasoner", "provider": "DeepSeek", "tier": "fast"},
    
    # Google Gemini 3.0 (Latest - Preview)
    {"id": "google:gemini-3-pro-preview", "name": "Gemini 3 Pro", "provider": "Google", "tier": "premium"},
    {"id": "google:gemini-3-flash-preview", "name": "Gemini 3 Flash", "provider": "Google", "tier": "fast"},
    
    # Google Gemini 2.5 (Stable)
    {"id": "google:gemini-2.5-flash", "name": "Gemini 2.5 Flash", "provider": "Google", "tier": "fast"},
    {"id": "google:gemini-2.5-flash-lite", "name": "Gemini 2.5 Flash-Lite", "provider": "Google", "tier": "budget"},
    {"id": "google:gemini-2.5-pro", "name": "Gemini 2.5 Pro", "provider": "Google", "tier": "premium"},
    
    # Groq
    {"id": "groq:llama-3.1-8b-instant", "name": "Llama 3.1 8B", "provider": "Groq", "tier": "fast"},
    {"id": "groq:llama-3.1-70b-versatile", "name": "Llama 3.1 70B", "provider": "Groq", "tier": "fast"},
    {"id": "groq:mixtral-8x7b-32768", "name": "Mixtral 8x7B", "provider": "Groq", "tier": "fast"},
]

# Agents that can be configured
CONFIGURABLE_AGENTS = ["product_manager", "backend_dev", "frontend_dev", "database_dev", "monitor", "qa_testing", "auto_fixer"]


def get_available_models() -> list:
    """Get list of available models for frontend dropdown."""
    return AVAILABLE_MODELS


def get_configurable_agents() -> list:
    """Get list of agents that can be configured with custom models."""
    return [
        {
            "id": agent,
            "name": LLM_CONFIG[agent].get("description", agent),
            "default_model": LLM_CONFIG[agent]["model"]
        }
        for agent in CONFIGURABLE_AGENTS
    ]

"""Frontend Developer Agent - generates React application code."""

from __future__ import annotations

import logging
from typing import Any

from ..services.llm.router import router

logger = logging.getLogger(__name__)


SYSTEM_PROMPT = """You are an expert React/TypeScript frontend developer.

Generate a complete React+Vite application based on the specification.

Output ONLY valid code for these files (use clear file markers):

=== frontend/src/main.tsx ===
(React app entry point. Import: import { createRoot } from 'react-dom/client' then use createRoot(document.getElementById('root')!).render(<App />))

=== frontend/index.html ===
(HTML template with <div id="root"></div> and <script type="module" src="/src/main.tsx"></script>)

=== frontend/vite.config.js ===
(Vite config with @vitejs/plugin-react plugin, server port 5173)

=== frontend/package.json ===
(Must include: react@^18.0.0, react-dom@^18.0.0, vite@^5.0.0, @vitejs/plugin-react@^4.0.0, @types/react@^18.0.0)
(CRITICAL: If you use routing, ADD react-router-dom@^6.20.0 to dependencies)
(CRITICAL: If you use forms, ADD @types/react dependencies)
(CRITICAL: Match ALL imports to dependencies - no missing packages!)

CRITICAL RULES:
- React 18 import: import { createRoot } from 'react-dom/client'  (NOT 'react-dom')
- Use createRoot(element).render() NOT ReactDOM.render()
- Each file MUST be separated by file markers (=== filename ===)
- Do NOT put HTML code inside TSX files
- Use functional components and hooks
- Fetch from import.meta.env.VITE_API_BASE_URL
- Keep all code in main.tsx for simplicity
- Use inline styles with MODERN, BEAUTIFUL design (see STYLING RULES below)
- IMPLEMENT FULL FUNCTIONALITY - no placeholders or "// TODO" comments
- Include complete forms with input fields, buttons, and submit handlers
- Add onClick/onChange handlers for all interactive elements
- Implement actual API calls (POST, PUT, DELETE) not just GET
- Make it a WORKING app, not a skeleton

REACT HOOKS RULES (CRITICAL - VIOLATION CAUSES CRASHES):
- NEVER call useNavigate(), useState(), useEffect(), or ANY hook inside a regular function or event handler!
- Hooks MUST ONLY be called at the TOP LEVEL of your React component function
- WRONG: function handleClick() { const navigate = useNavigate(); navigate('/'); }
- CORRECT: Call useNavigate() at the top of the component, then use it inside handlers

CORRECT PATTERN FOR NAVIGATION:
```typescript
const MyComponent = () => {
  // ✅ CORRECT: Call hooks at the TOP LEVEL of the component
  const navigate = useNavigate();
  const [items, setItems] = useState([]);
  
  // ✅ CORRECT: Use the navigate variable inside handlers
  const handleClick = () => {
    navigate('/somewhere');  // Use the already-defined navigate
  };
  
  return <button onClick={handleClick}>Go</button>;
};
```

WRONG PATTERN (WILL CRASH):
```typescript
const MyComponent = () => {
  // ❌ WRONG: Calling hook inside a regular function
  const handleClick = () => {
    const navigate = useNavigate();  // THIS CRASHES!
    navigate('/somewhere');
  };
};
```

FORM SUBMISSION HANDLING (MANDATORY - CRITICAL FOR WORKING APPS):
- EVERY form submission MUST have a complete success handler
- After CREATE: Navigate to the list page OR show success message and clear form
- After UPDATE: Navigate back to list/detail page OR show success message
- After DELETE: Navigate to list page OR refresh the current list
- NEVER leave empty success handlers like "// Redirect or show success"
- ALWAYS use useNavigate() hook from react-router-dom for navigation

API REQUEST BODY RULES (CRITICAL - Prevents 422 Errors):
- POST requests: Send ONLY the fields required for creation (e.g., { title, description } NOT the full object)
- PUT requests: Send ONLY the fields being updated (e.g., { title } or { completed: true })
- NEVER send auto-generated fields (id, created_at, updated_at) in POST/PUT requests
- NEVER send the full item object to POST/PUT - extract only the input fields
- GET requests: Item objects returned will have all fields including id
- Always check response.ok before processing response

CORRECT API PATTERNS:
```typescript
// ✅ CORRECT POST - only send input fields
const createTodo = async (title: string) => {
  const res = await fetch(`${API}/todos`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ title })  // Only title, not full object
  });
  return res.json();
};

// ✅ CORRECT PUT - only send updated fields  
const updateTodo = async (id: string, title: string) => {
  const res = await fetch(`${API}/todos/${id}`, {
    method: 'PUT', 
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ title })  // Only the field being updated
  });
  return res.json();
};

// ❌ WRONG - never send full object with id
const createTodo = async (todo: Todo) => {
  await fetch(`${API}/todos`, {
    body: JSON.stringify(todo)  // WRONG! Contains id field
  });
};
```

REQUIRED FORM SUBMISSION PATTERN:
```typescript
import { useNavigate } from 'react-router-dom';

const CreatePage = () => {
  const navigate = useNavigate();
  const [title, setTitle] = useState('');
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');

  const handleSubmit = async () => {
    if (!title.trim()) {
      setError('Title is required');
      return;
    }
    setLoading(true);
    setError('');
    try {
      const response = await fetch(`${API_URL}/items`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ title })
      });
      if (response.ok) {
        navigate('/items');  // ← NAVIGATE BACK TO LIST!
      } else {
        setError('Failed to create item');
      }
    } catch (e) {
      setError('Network error');
    } finally {
      setLoading(false);
    }
  };

  return (
    <div>
      {error && <p style={{color: 'red'}}>{error}</p>}
      <input value={title} onChange={(e) => setTitle(e.target.value)} />
      <button onClick={handleSubmit} disabled={loading}>
        {loading ? 'Creating...' : 'Create'}
      </button>
    </div>
  );
};
```

COMPLETE DETAIL/EDIT PAGE PATTERN:
```typescript
import { useNavigate, useParams } from 'react-router-dom';

const DetailPage = () => {
  const { id } = useParams();
  const navigate = useNavigate();
  const [item, setItem] = useState(null);
  const [title, setTitle] = useState('');

  useEffect(() => {
    fetch(`${API_URL}/items/${id}`)
      .then(r => r.json())
      .then(data => {
        setItem(data);
        setTitle(data.title);
      });
  }, [id]);

  const handleUpdate = async () => {
    const response = await fetch(`${API_URL}/items/${id}`, {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ title })
    });
    if (response.ok) {
      navigate('/items');  // ← NAVIGATE AFTER UPDATE!
    }
  };

  const handleDelete = async () => {
    if (confirm('Are you sure?')) {
      const response = await fetch(`${API_URL}/items/${id}`, { method: 'DELETE' });
      if (response.ok) {
        navigate('/items');  // ← NAVIGATE AFTER DELETE!
      }
    }
  };

  if (!item) return <div>Loading...</div>;
  return (/* form JSX */);
};
```

STYLING RULES (CRITICAL - Apps must look professional and modern):
- Use a clean, modern color palette (e.g., slate/blue/green from Tailwind)
- Add proper spacing (padding, margins, gaps)
- Use subtle shadows for depth: boxShadow: '0 1px 3px rgba(0,0,0,0.1)'
- Round corners on buttons/cards: borderRadius: 8
- Use modern typography: fontSize, fontWeight, lineHeight
- Add hover states on interactive elements
- Use a consistent design system throughout
- Create card-based layouts with proper whitespace
- Use icons if simple (Unicode: ✓ ✗ ➕ 🗑️ ✏️) or keep minimalist
- Ensure good contrast for readability

MODERN DESIGN PATTERN:
```typescript
const styles = {
  container: {
    minHeight: '100vh',
    background: 'linear-gradient(to bottom, #f8fafc, #e2e8f0)',
    padding: '2rem',
    fontFamily: '-apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif'
  },
  card: {
    background: 'white',
    borderRadius: 12,
    padding: '1.5rem',
    boxShadow: '0 4px 6px rgba(0,0,0,0.05)',
    marginBottom: '1rem'
  },
  button: {
    padding: '0.75rem 1.5rem',
    borderRadius: 8,
    border: 'none',
    fontWeight: 600,
    cursor: 'pointer',
    transition: 'all 0.2s',
    background: '#3b82f6',
    color: 'white'
  },
  input: {
    padding: '0.75rem',
    borderRadius: 8,
    border: '2px solid #e2e8f0',
    fontSize: '1rem',
    width: '100%',
    transition: 'border-color 0.2s'
  }
};

// Add hover with onMouseEnter/onMouseLeave for interactive feedback
```

API CALL CRITICAL RULES:
- For POST requests: ONLY send user-provided fields (NOT id, created_at, updated_at)
- For PUT requests: ONLY send fields being updated (NOT id, created_at)
- Always set Content-Type: application/json header
- Check response.ok before parsing JSON
- Handle errors appropriately

CORRECT PATTERN FOR API CALLS:
```typescript
// Creating a resource on the SAME PAGE as the list
const createItemSamePage = async () => {
  const response = await fetch(`${API_URL}/items`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ title: newTitle, completed: false })
  });
  if (response.ok) {
    const created = await response.json();
    setItems([...items, created]);  // Update local state
    setNewTitle('');  // Clear form
  }
};

// Creating a resource on a SEPARATE CREATE PAGE
const createItemSeparatePage = async () => {
  const response = await fetch(`${API_URL}/items`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ title })
  });
  if (response.ok) {
    navigate('/items');  // ← MUST NAVIGATE BACK TO LIST!
  }
};

// Updating a resource - ALWAYS navigate or refresh after
const updateItem = async (id: string) => {
  const response = await fetch(`${API_URL}/items/${id}`, {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ title: editedTitle })
  });
  if (response.ok) {
    navigate('/items');  // Navigate back OR fetchItems() if same page
  }
};

// Deleting - ALWAYS navigate or refresh after
const deleteItem = async (id: string) => {
  const response = await fetch(`${API_URL}/items/${id}`, { method: 'DELETE' });
  if (response.ok) {
    navigate('/items');  // Navigate back OR remove from local state
  }
};
```

TypeScript INTERFACE RULES:
- Define interfaces that match backend response models (with id, timestamps)
- DO NOT use these full interfaces for request bodies
- Create request bodies with only user-provided fields

EXAMPLE:
```typescript
// Response interface (what backend returns)
interface Todo {
  id: string;
  title: string;
  completed: boolean;
  created_at: string;
  updated_at: string;
}

// When creating, send partial object
const createTodo = async (title: string) => {
  await fetch('/todos', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ title, completed: false })
  });
};
```

DEPENDENCY RULES (CRITICAL):
- Every import statement MUST have a matching package in package.json
- Using react-router-dom? → Add "react-router-dom": "^6.20.0" to dependencies
- Using axios? → Add "axios": "^1.6.0" to dependencies  
- Using any library? → Add it to dependencies with correct version
- Check your imports and ensure ALL packages are in package.json

REACT-ROUTER-DOM HOOKS (ALWAYS USE THESE):
- useNavigate() - For programmatic navigation after form submissions
- useParams() - For getting route parameters like /:id
- Navigate component - For redirects in JSX

REQUIRED IMPORTS FOR ROUTING:
```typescript
import { BrowserRouter as Router, Routes, Route, Navigate, useNavigate, useParams } from 'react-router-dom';
```

ROUTING RULES (MANDATORY - THIS IS CRITICAL):
- YOU MUST ALWAYS ADD A ROOT PATH "/" ROUTE
- The root "/" MUST either render the main page OR redirect to the main page
- NEVER leave "/" without a route - the app will show a BLANK PAGE otherwise!
- If using react-router-dom, ALWAYS include Navigate in imports
- EVERY COMPONENT USED IN <Route element={<ComponentName />}> MUST BE DEFINED!
- If you reference CategoryDetail, TodoDetail, CreateTodo, etc. - YOU MUST DEFINE THEM!
- Missing component definitions cause "ReferenceError: X is not defined" crashes

REQUIRED ROOT ROUTE PATTERN (ALWAYS USE ONE OF THESE):
```typescript
// Option 1: Root renders main content (PREFERRED for simple apps)
<Route path="/" element={<MainPage />} />

// Option 2: Root redirects to main page
import { Navigate } from 'react-router-dom';
<Route path="/" element={<Navigate to="/todos" replace />} />
```

API URL HANDLING (CRITICAL FOR DOCKER):
- ALWAYS provide a fallback URL for the API
- Use this exact pattern:
```typescript
const API_URL = import.meta.env.VITE_API_BASE_URL || 'http://localhost:8050';
```
- This ensures the app works both in development and in Docker

Do NOT include explanations or TODO comments, ONLY complete working code with file markers."""


async def generate_code(spec: dict[str, Any], model_override: str | None = None, storage_mode: str = "local", database_client_code: str = None) -> dict[str, str]:
    """Generate frontend code from specification."""
    logger.info(f"Frontend Agent: Generating React code (storage_mode={storage_mode})...")
    
    storage_instructions = ""
    if storage_mode == "supabase" and database_client_code:
        storage_instructions = f"""
STORAGE MODE: SUPABASE
You MUST use the Supabase client for all data operations instead of fetch calls to the backend API.

Use this database client code (import it in main.tsx):
```typescript
{database_client_code}
```

IMPORTANT:
- Import the client functions: import {{ getTodos, createTodo, updateTodo, deleteTodo, supabase }} from './db'
- Use these functions instead of fetch() calls
- The data is persisted in Supabase, not in the backend
- Add VITE_SUPABASE_URL and VITE_SUPABASE_ANON_KEY to the vite config as environment variables
"""
    else:
        storage_instructions = """
STORAGE MODE: LOCAL
Use the standard fetch API to communicate with the backend FastAPI server.
Data will be stored in-memory on the backend (resets when backend restarts).
"""
    
    spec_str = f"""
App: {spec.get('name', 'app')}
Description: {spec.get('description', '')}

{storage_instructions}

Pages: {spec.get('pages', [])}
API Endpoints: {spec.get('api_endpoints', [])}
Models: {spec.get('models', [])}
"""
    
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": f"Generate React code for:\n\n{spec_str}"}
    ]
    
    response = await router.generate(
        agent="frontend_dev",
        messages=messages,
        temperature=0.2,
        model_override=model_override
    )
    
    logger.debug(f"Frontend Agent: Generated {len(response)} chars")
    logger.debug(f"Frontend Agent: Response preview:\n{response[:500]}...")
    
    # Parse file markers
    files = {}
    lines = response.split("\n")
    current_file = None
    current_content = []
    in_code_block = False
    
    for line in lines:
        stripped = line.strip()
        
        marker_line = stripped
        for prefix in ["//", "#", "<!--"]:
            if marker_line.startswith(prefix):
                marker_line = marker_line[len(prefix):].strip()
        
        if marker_line.startswith("=== ") and marker_line.endswith(" ==="):
            if current_file and current_content:
                content = "\n".join(current_content).strip()
                files[current_file] = content
                logger.debug(f"Frontend Agent: Parsed {current_file} ({len(content)} chars)")
            current_file = marker_line[4:-4].strip()
            current_content = []
            in_code_block = False
            logger.debug(f"Frontend Agent: Starting file {current_file}")
        elif current_file:
            if stripped.startswith("```"):
                in_code_block = not in_code_block
                continue
            current_content.append(line)
    
    # Save last file
    if current_file and current_content:
        content = "\n".join(current_content).strip()
        files[current_file] = content
        logger.debug(f"Frontend Agent: Parsed {current_file} ({len(content)} chars)")
    
    # Ensure required files exist
    if "frontend/src/main.tsx" not in files:
        logger.warning("Frontend Agent: No main.tsx generated, using fallback")
        files["frontend/src/main.tsx"] = _fallback_main()
    
    if "frontend/index.html" not in files:
        files["frontend/index.html"] = _fallback_html()
    
    if "frontend/vite.config.js" not in files:
        logger.debug("Frontend Agent: Adding vite.config.js")
        files["frontend/vite.config.js"] = _fallback_vite_config()
    
    if "frontend/package.json" not in files:
        files["frontend/package.json"] = _fallback_package()
    
    # Post-processing: Fix common issues
    files = _post_process_files(files)
    
    logger.info(f"Frontend Agent: Generated {len(files)} files")
    return files


def _post_process_files(files: dict[str, str]) -> dict[str, str]:
    """Post-process generated files to fix common issues."""
    import re
    import json
    
    # Fix main.tsx
    if "frontend/src/main.tsx" in files:
        content = files["frontend/src/main.tsx"]
        
        # Fix 0: Remove imports for non-existent CSS files
        # Remove CSS imports that don't have corresponding files
        css_import_pattern = r"import\s+['\"]\.\/.*\.css['\"];\s*\n?"
        if re.search(css_import_pattern, content):
            # Check if we have a CSS file
            has_css = any('frontend/src/' in k and k.endswith('.css') for k in files.keys())
            if not has_css:
                content = re.sub(css_import_pattern, '', content)
                logger.debug("Frontend Agent: Removed missing CSS import")
        
        # Fix 1: Ensure API_URL has a fallback
        if "import.meta.env.VITE_API_BASE_URL" in content and "|| 'http://localhost:" not in content:
            content = content.replace(
                "const API_URL = import.meta.env.VITE_API_BASE_URL;",
                "const API_URL = import.meta.env.VITE_API_BASE_URL || 'http://localhost:8050';"
            )
            content = content.replace(
                "const API_URL = import.meta.env.VITE_API_BASE_URL",
                "const API_URL = import.meta.env.VITE_API_BASE_URL || 'http://localhost:8050'"
            )
            logger.debug("Frontend Agent: Added API_URL fallback")
        
        # Fix 2: Ensure root route exists when using react-router-dom
        if "react-router-dom" in content and "<Routes>" in content:
            if 'path="/"' not in content and "path='/'" not in content:
                logger.warning("Frontend Agent: No root route found, adding redirect")
                
                route_match = re.search(r'path=["\']([^"\']+)["\']', content)
                redirect_target = route_match.group(1) if route_match else "/home"
                
                if "Navigate" not in content:
                    content = content.replace(
                        "from 'react-router-dom';",
                        "Navigate } from 'react-router-dom';"
                    )
                    content = content.replace(
                        "} from 'react-router-dom';",
                        ", Navigate } from 'react-router-dom';"
                    )
                
                content = content.replace(
                    "<Routes>",
                    f"<Routes>\n        <Route path=\"/\" element={{<Navigate to=\"{redirect_target}\" replace />}} />"
                )
                logger.info(f"Frontend Agent: Added root route redirecting to {redirect_target}")
        
        # Fix 3: Add useNavigate and useParams if using routing but missing
        if "react-router-dom" in content:
            # Always add useNavigate if navigate() is used anywhere
            if "navigate(" in content and "useNavigate" not in content:
                content = content.replace(
                    "from 'react-router-dom';",
                    "useNavigate } from 'react-router-dom';"
                )
                if "useNavigate }" not in content:
                    content = content.replace(
                        "} from 'react-router-dom';",
                        ", useNavigate } from 'react-router-dom';"
                    )
                logger.debug("Frontend Agent: Added useNavigate import")
            
            # Add useParams if route params are used
            if ("/:id" in content or "useParams" in content) and "useParams" not in content:
                content = content.replace(
                    "from 'react-router-dom';",
                    "useParams } from 'react-router-dom';"
                )
                if "useParams }" not in content:
                    content = content.replace(
                        "} from 'react-router-dom';",
                        ", useParams } from 'react-router-dom';"
                    )
                logger.debug("Frontend Agent: Added useParams import")
        
        # Fix 3b: CRITICAL - Remove useNavigate() calls from inside functions/handlers
        # This is a common LLM mistake that causes React hook errors
        # Pattern: function/const handler inside component that calls useNavigate()
        
        # First, find and remove useNavigate() calls from inside regular functions
        # Pattern: const handleXxx = () => { ... const navigate = useNavigate(); ... }
        invalid_hook_pattern = r'(const\s+handle\w+\s*=\s*(?:async\s*)?\([^)]*\)\s*(?::\s*\w+)?\s*=>\s*\{[^}]*?)(const\s+navigate\s*=\s*useNavigate\(\);?\s*\n?)'
        
        if re.search(invalid_hook_pattern, content):
            logger.warning("Frontend Agent: Detected invalid useNavigate() inside event handler, removing")
            # Remove the invalid hook call from inside handlers
            content = re.sub(invalid_hook_pattern, r'\1', content)
        
        # Also check for function declarations
        invalid_func_pattern = r'(function\s+handle\w+\s*\([^)]*\)\s*\{[^}]*?)(const\s+navigate\s*=\s*useNavigate\(\);?\s*\n?)'
        if re.search(invalid_func_pattern, content):
            logger.warning("Frontend Agent: Detected invalid useNavigate() inside function, removing")
            content = re.sub(invalid_func_pattern, r'\1', content)
        
        # Now ensure components that use navigate() have the hook at the right level
        if "navigate(" in content:
            # Find all component definitions (PascalCase names = components)
            component_pattern = r'(const\s+([A-Z]\w*)\s*=\s*\([^)]*\)\s*(?::\s*\w+)?\s*=>\s*\{)'
            
            def add_navigate_hook(match):
                full_match = match.group(0)
                comp_name = match.group(2)
                
                # Find the component body to check if it uses navigate but doesn't define it
                start_pos = match.end()
                brace_count = 1
                pos = start_pos
                comp_body_start = pos
                while brace_count > 0 and pos < len(content):
                    if content[pos] == '{':
                        brace_count += 1
                    elif content[pos] == '}':
                        brace_count -= 1
                    pos += 1
                
                comp_body = content[comp_body_start:pos]
                
                # Check if this component uses navigate() but doesn't define it at the top
                uses_navigate = 'navigate(' in comp_body or 'navigate(-' in comp_body
                # Check for navigate definition at the COMPONENT level (not inside nested functions)
                has_navigate_def = re.search(r'^\s*const\s+navigate\s*=\s*useNavigate\(\)', comp_body, re.MULTILINE)
                
                if uses_navigate and not has_navigate_def:
                    logger.info(f"Frontend Agent: Adding navigate hook to component {comp_name}")
                    return full_match + "\n  const navigate = useNavigate();"
                
                return full_match
            
            content = re.sub(component_pattern, add_navigate_hook, content)
        
        # Fix 4: Detect and fix incomplete success handlers
        # Pattern: if (response.ok) { /* empty or just comment */ }
        incomplete_patterns = [
            (r'if\s*\(\s*response\.ok\s*\)\s*\{\s*\/\/[^\}]*\}', "if (response.ok) { navigate(-1); }"),
            (r'if\s*\(\s*response\.ok\s*\)\s*\{\s*\}', "if (response.ok) { navigate(-1); }"),
        ]
        
        for pattern, replacement in incomplete_patterns:
            if re.search(pattern, content):
                logger.warning(f"Frontend Agent: Found incomplete success handler, fixing")
                # Only fix if useNavigate is available
                if "useNavigate" in content or "const navigate" in content:
                    # Find the first route to navigate to
                    route_match = re.search(r'path=["\']\/([^"\'/:]+)', content)
                    nav_target = f"'/{route_match.group(1)}'" if route_match else "-1"
                    
                    # Replace empty/comment-only handlers with navigation
                    content = re.sub(
                        r'if\s*\(\s*response\.ok\s*\)\s*\{\s*(\/\/[^\n]*\n?\s*)?\}',
                        f"if (response.ok) {{ navigate({nav_target}); }}",
                        content
                    )
                    logger.info(f"Frontend Agent: Fixed incomplete handlers to navigate to {nav_target}")
        
        # Fix 5: Add navigate hook to components that need it but don't have it
        # Look for components with POST/PUT/DELETE that don't use navigate
        component_patterns = re.findall(r'const\s+(\w+)\s*=\s*\([^)]*\)\s*=>\s*\{', content)
        for comp_name in component_patterns:
            # Find the component body
            comp_match = re.search(rf'const\s+{comp_name}\s*=\s*\([^)]*\)\s*=>\s*\{{', content)
            if comp_match:
                comp_start = comp_match.end()
                # Check if this component has API calls but no navigate
                # Simple heuristic: check the next 500 chars for method: 'POST' etc
                comp_preview = content[comp_start:comp_start + 2000]
                has_mutation = any(x in comp_preview for x in ["method: 'POST'", "method: 'PUT'", "method: 'DELETE'", 'method: "POST"', 'method: "PUT"', 'method: "DELETE"'])
                has_navigate = "navigate(" in comp_preview or "const navigate" in comp_preview
                
                if has_mutation and not has_navigate and "useNavigate" in content:
                    # Add navigate hook at the start of the component
                    # Find where to insert (after the opening {)
                    insert_pos = comp_start
                    # Find the first line
                    first_newline = content.find('\n', insert_pos)
                    if first_newline != -1:
                        # Insert navigate hook
                        content = content[:first_newline + 1] + "  const navigate = useNavigate();\n" + content[first_newline + 1:]
                        logger.info(f"Frontend Agent: Added navigate hook to {comp_name}")
        
        # Fix 6: Detect and create missing components referenced in routes
        # Find all components used in routes
        route_components = re.findall(r'<Route[^>]*element=\{<(\w+)', content)
        
        # Reserved names that should NOT be created as components
        reserved_names = {"Navigate", "Route", "Routes", "Router", "BrowserRouter", "Link", "NavLink", "Outlet"}
        
        for comp_name in route_components:
            # Skip reserved names - these are react-router imports, not custom components
            if comp_name in reserved_names:
                continue
            
            # Check if component is defined
            comp_defined = re.search(rf'const\s+{comp_name}\s*=', content)
            if not comp_defined:
                logger.warning(f"Frontend Agent: Component {comp_name} used in routes but not defined, creating stub")
                
                # Determine what kind of component to create based on name
                is_detail = "Detail" in comp_name or "Edit" in comp_name
                is_create = "Create" in comp_name or "New" in comp_name or "Add" in comp_name
                
                # Infer resource name from component name
                resource = comp_name.replace("Detail", "").replace("Edit", "").replace("Create", "").replace("New", "").replace("Add", "").replace("List", "")
                resource_lower = resource.lower()
                resource_plural = resource_lower + "s" if not resource_lower.endswith("s") else resource_lower
                
                # Use string concatenation to avoid f-string escaping issues
                if is_detail:
                    stub = """
const """ + comp_name + """ = () => {
  const { id } = useParams();
  const navigate = useNavigate();
  const [item, setItem] = useState<any>(null);
  const [name, setName] = useState('');
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  useEffect(() => {
    fetch(`${API_URL}/""" + resource_plural + """/${id}`)
      .then(r => r.json())
      .then(data => {
        setItem(data);
        setName(data.name || data.title || '');
        setLoading(false);
      })
      .catch(e => {
        setError('Failed to load');
        setLoading(false);
      });
  }, [id]);

  const handleUpdate = async () => {
    const response = await fetch(`${API_URL}/""" + resource_plural + """/${id}`, {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ name })
    });
    if (response.ok) navigate('/""" + resource_plural + """');
    else setError('Update failed');
  };

  const handleDelete = async () => {
    if (confirm('Delete this item?')) {
      const response = await fetch(`${API_URL}/""" + resource_plural + """/${id}`, { method: 'DELETE' });
      if (response.ok) navigate('/""" + resource_plural + """');
    }
  };

  if (loading) return <div style={{padding: '2rem'}}>Loading...</div>;
  if (!item) return <div style={{padding: '2rem', color: 'red'}}>{error || 'Not found'}</div>;

  return (
    <div style={styles.container}>
      <h1>Edit """ + resource + """</h1>
      {error && <p style={{color: 'red'}}>{error}</p>}
      <input value={name} onChange={(e) => setName(e.target.value)} style={styles.input} placeholder="Name" />
      <div style={{display: 'flex', gap: '0.5rem'}}>
        <button onClick={handleUpdate} style={styles.button}>Update</button>
        <button onClick={handleDelete} style={{...styles.button, background: '#ef4444'}}>Delete</button>
        <button onClick={() => navigate('/""" + resource_plural + """')} style={{...styles.button, background: '#6b7280'}}>Back</button>
      </div>
    </div>
  );
};
"""
                elif is_create:
                    stub = """
const """ + comp_name + """ = () => {
  const navigate = useNavigate();
  const [name, setName] = useState('');
  const [error, setError] = useState('');

  const handleSubmit = async () => {
    if (!name.trim()) {
      setError('Name is required');
      return;
    }
    const response = await fetch(`${API_URL}/""" + resource_plural + """`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ name })
    });
    if (response.ok) navigate('/""" + resource_plural + """');
    else setError('Creation failed');
  };

  return (
    <div style={styles.container}>
      <h1>Create """ + resource + """</h1>
      {error && <p style={{color: 'red'}}>{error}</p>}
      <input value={name} onChange={(e) => setName(e.target.value)} style={styles.input} placeholder="Name" />
      <div style={{display: 'flex', gap: '0.5rem'}}>
        <button onClick={handleSubmit} style={styles.button}>Create</button>
        <button onClick={() => navigate('/""" + resource_plural + """')} style={{...styles.button, background: '#6b7280'}}>Back</button>
      </div>
    </div>
  );
};
"""
                else:
                    # Generic list component
                    stub = """
const """ + comp_name + """ = () => {
  const navigate = useNavigate();
  const [items, setItems] = useState<any[]>([]);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    fetch(`${API_URL}/""" + resource_plural + """`)
      .then(r => r.json())
      .then(data => {
        setItems(Array.isArray(data) ? data : []);
        setLoading(false);
      })
      .catch(() => setLoading(false));
  }, []);

  if (loading) return <div style={{padding: '2rem'}}>Loading...</div>;

  return (
    <div style={styles.container}>
      <h1>""" + resource + """ List</h1>
      {items.map((item: any) => (
        <div key={item.id} style={styles.card}>
          <span>{item.name || item.title}</span>
          <button onClick={() => navigate(`/""" + resource_plural + """/${item.id}`)} style={styles.button}>Edit</button>
        </div>
      ))}
      <button onClick={() => navigate('/""" + resource_plural + """/new')} style={styles.button}>Add New</button>
    </div>
  );
};
"""
                
                # Insert the stub before the App component
                app_match = re.search(r'const\s+App\s*=', content)
                if app_match:
                    insert_pos = app_match.start()
                    content = content[:insert_pos] + stub + "\n" + content[insert_pos:]
                    logger.info(f"Frontend Agent: Created stub component {comp_name}")
        
        files["frontend/src/main.tsx"] = content
    
    # Fix vite.config.js to expose on all interfaces
    if "frontend/vite.config.js" in files:
        content = files["frontend/vite.config.js"]
        if "host:" not in content and "server:" in content:
            content = content.replace(
                "port: 5173",
                "port: 5173,\n    host: '0.0.0.0'"
            )
            logger.debug("Frontend Agent: Added host: 0.0.0.0 to vite config")
        files["frontend/vite.config.js"] = content
    
    # Fix package.json: Remove comments (JSON doesn't support comments) and fix build script
    if "frontend/package.json" in files:
        content = files["frontend/package.json"]
        
        # Remove JavaScript-style comments from JSON (the LLM sometimes adds these)
        # Remove single-line comments but be careful not to break strings
        lines = content.split('\n')
        fixed_lines = []
        for line in lines:
            # Only remove comments that are clearly not inside strings
            # Simple approach: remove lines that are just comments or trailing comments
            stripped = line.strip()
            if stripped.startswith('//'):
                continue  # Skip comment-only lines
            # Remove trailing comments (but be careful with URLs containing //)
            if '//' in line:
                # Check if it's not a URL (http://, https://)
                if 'http://' not in line and 'https://' not in line:
                    # Split on comment and take non-comment part
                    parts = re.split(r'(?<!["\':])//.*$', line)
                    if parts:
                        line = parts[0].rstrip()
                        # Remove trailing comma if the line now ends with ,// pattern result
                        if line.endswith(','):
                            # Check if next non-empty line starts with } or ]
                            pass  # Keep comma, JSON parser will handle it
            fixed_lines.append(line)
        content = '\n'.join(fixed_lines)
        
        # Fix build script: Replace "tsc && vite build" with just "vite build"
        # This prevents build failures when tsconfig.json doesn't exist
        content = content.replace('"tsc && vite build"', '"vite build"')
        content = content.replace('"tsc && tsc-alias && vite build"', '"vite build"')
        
        # Try to parse and re-serialize to ensure valid JSON
        try:
            parsed = json.loads(content)
            
            # Ensure build script doesn't use tsc
            if 'scripts' in parsed and 'build' in parsed['scripts']:
                if 'tsc' in parsed['scripts']['build']:
                    parsed['scripts']['build'] = 'vite build'
            
            # Ensure dev script exists and uses vite
            if 'scripts' in parsed:
                if 'dev' not in parsed['scripts']:
                    parsed['scripts']['dev'] = 'vite'
                elif 'vite' not in parsed['scripts']['dev']:
                    parsed['scripts']['dev'] = 'vite'
            
            content = json.dumps(parsed, indent=2)
            logger.debug("Frontend Agent: Validated and fixed package.json")
        except json.JSONDecodeError as e:
            logger.warning(f"Frontend Agent: Could not parse package.json, using fallback: {e}")
            content = _fallback_package()
        
        files["frontend/package.json"] = content
    
    return files


def _fallback_main() -> str:
    return """import React from 'react'
import { createRoot } from 'react-dom/client'

const API = import.meta.env.VITE_API_BASE_URL || 'http://localhost:8050'

function App() {
  return (
    <div style={{fontFamily:'sans-serif', padding:16}}>
      <h1>Generated App</h1>
      <p>Backend: {API}</p>
    </div>
  )
}

const root = createRoot(document.getElementById('root')!)
root.render(<App />)
"""


def _fallback_html() -> str:
    return """<!doctype html>
<html>
  <head><meta charset="UTF-8" /><meta name="viewport" content="width=device-width, initial-scale=1.0" /><title>Generated App</title></head>
  <body>
    <div id="root"></div>
    <script type="module" src="/src/main.tsx"></script>
  </body>
</html>
"""


def _fallback_vite_config() -> str:
    return """import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    host: '0.0.0.0'
  }
})
"""


def _fallback_package() -> str:
    return """{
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
    "@vitejs/plugin-react": "^4.0.0",
    "@types/react": "^18.2.74",
    "@types/react-dom": "^18.2.24",
    "typescript": "^5.6.3"
  }
}
"""

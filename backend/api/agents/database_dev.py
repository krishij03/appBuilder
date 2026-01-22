"""Database Developer Agent - generates Supabase database schema and queries."""

from __future__ import annotations

import json
import logging
from typing import Any

from ..services.llm.router import router

logger = logging.getLogger(__name__)


SYSTEM_PROMPT = """You are an expert Supabase/PostgreSQL database developer.

Generate database schema (SQL migrations) and JavaScript/TypeScript client code for Supabase.

For each model in the specification, create:
1. A CREATE TABLE statement with proper types
2. Row Level Security (RLS) policies for public access
3. JavaScript code snippets for CRUD operations using @supabase/supabase-js

Output format (use file markers):

=== database/migrations/001_initial.sql ===
(SQL CREATE TABLE statements)

=== database/rls_policies.sql ===
(SQL Row Level Security policies)

=== database/client.ts ===
(TypeScript Supabase client operations)

SQL RULES:
- Use uuid for primary keys with gen_random_uuid() default
- Use timestamptz for timestamps with now() default
- Add proper CHECK constraints
- Enable RLS on all tables
- Create permissive policies for anonymous access (for demo apps)

SUPABASE CLIENT CODE RULES:
- Use @supabase/supabase-js v2 syntax
- Include createClient initialization
- Export typed CRUD functions
- Handle errors properly
- Use environment variables for credentials

EXAMPLE OUTPUT:

=== database/migrations/001_initial.sql ===
-- Create todos table
CREATE TABLE IF NOT EXISTS todos (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    title TEXT NOT NULL CHECK (char_length(title) > 0),
    completed BOOLEAN DEFAULT false,
    created_at TIMESTAMPTZ DEFAULT now(),
    updated_at TIMESTAMPTZ DEFAULT now()
);

-- Create updated_at trigger function
CREATE OR REPLACE FUNCTION update_updated_at_column()
RETURNS TRIGGER AS $$
BEGIN
    NEW.updated_at = now();
    RETURN NEW;
END;
$$ language 'plpgsql';

-- Create trigger
CREATE TRIGGER update_todos_updated_at
    BEFORE UPDATE ON todos
    FOR EACH ROW
    EXECUTE FUNCTION update_updated_at_column();

=== database/rls_policies.sql ===
-- Enable RLS
ALTER TABLE todos ENABLE ROW LEVEL SECURITY;

-- Allow public read access
CREATE POLICY "Allow public read" ON todos
    FOR SELECT TO anon
    USING (true);

-- Allow public insert
CREATE POLICY "Allow public insert" ON todos
    FOR INSERT TO anon
    WITH CHECK (true);

-- Allow public update
CREATE POLICY "Allow public update" ON todos
    FOR UPDATE TO anon
    USING (true);

-- Allow public delete
CREATE POLICY "Allow public delete" ON todos
    FOR DELETE TO anon
    USING (true);

=== database/client.ts ===
import { createClient } from '@supabase/supabase-js'

const supabaseUrl = import.meta.env.VITE_SUPABASE_URL
const supabaseAnonKey = import.meta.env.VITE_SUPABASE_ANON_KEY

export const supabase = createClient(supabaseUrl, supabaseAnonKey)

export interface Todo {
    id: string
    title: string
    completed: boolean
    created_at: string
    updated_at: string
}

export async function getTodos(): Promise<Todo[]> {
    const { data, error } = await supabase
        .from('todos')
        .select('*')
        .order('created_at', { ascending: false })
    
    if (error) throw error
    return data || []
}

export async function createTodo(title: string): Promise<Todo> {
    const { data, error } = await supabase
        .from('todos')
        .insert({ title })
        .select()
        .single()
    
    if (error) throw error
    return data
}

export async function updateTodo(id: string, updates: Partial<Todo>): Promise<Todo> {
    const { data, error } = await supabase
        .from('todos')
        .update(updates)
        .eq('id', id)
        .select()
        .single()
    
    if (error) throw error
    return data
}

export async function deleteTodo(id: string): Promise<void> {
    const { error } = await supabase
        .from('todos')
        .delete()
        .eq('id', id)
    
    if (error) throw error
}
"""


async def generate_database(spec: dict[str, Any], model_override: str | None = None) -> dict[str, str]:
    """Generate database schema and client code from specification."""
    logger.info("Database Agent: Generating Supabase schema and client code...")
    
    spec_str = f"""
App: {spec.get('name', 'app')}
Description: {spec.get('description', '')}

Models: {json.dumps(spec.get('models', []), indent=2)}
API Endpoints: {json.dumps(spec.get('api_endpoints', []), indent=2)}
"""
    
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": f"Generate Supabase database schema and client code for:\n\n{spec_str}"}
    ]
    
    response = await router.generate(
        agent="database_dev",
        messages=messages,
        temperature=0.2,
        model_override=model_override
    )
    
    logger.debug(f"Database Agent: Generated {len(response)} chars")
    
    # Parse file markers
    files = {}
    lines = response.split("\n")
    current_file = None
    current_content = []
    
    for line in lines:
        stripped = line.strip()
        
        marker_line = stripped
        for prefix in ["#", "//"]:
            if marker_line.startswith(prefix):
                marker_line = marker_line[len(prefix):].strip()
        
        if marker_line.startswith("=== ") and marker_line.endswith(" ==="):
            if current_file and current_content:
                content = "\n".join(current_content).strip()
                files[current_file] = content
                logger.debug(f"Database Agent: Parsed {current_file} ({len(content)} chars)")
            current_file = marker_line[4:-4].strip()
            current_content = []
        elif current_file:
            if stripped.startswith("```"):
                continue
            current_content.append(line)
    
    if current_file and current_content:
        content = "\n".join(current_content).strip()
        files[current_file] = content
        logger.debug(f"Database Agent: Parsed {current_file} ({len(content)} chars)")
    
    logger.info(f"Database Agent: Generated {len(files)} files")
    return files

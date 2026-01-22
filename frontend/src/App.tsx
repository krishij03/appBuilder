import React from 'react'

const API = import.meta.env.VITE_API_BASE_URL || 'http://localhost:8000'

// ============ Types ============
type EventMsg = {
  time: number
  run_id: string
  node: string
  status: string
  message?: string
  spec?: any
  file_count?: number
  frontend_url?: string
  backend_url?: string
  content?: string
  code?: string
  interpretation?: any
  qa_report?: any
  issues?: any[]
  files?: string[]
  alignment_issues?: any[]
}

type Project = {
  run_id: string
  prompt: string
  status: string
  sandbox?: {
    running: boolean
    frontend_url?: string
    backend_url?: string
  }
  created_at: number
}

type ModelOption = {
  id: string
  name: string
  provider: string
  tier: string
}

type AgentConfig = {
  id: string
  name: string
  default_model: string
}

// ============ Agent Configuration ============
const AGENT_PHASES: Record<string, { label: string; phase: number }> = {
  run: { label: 'Starting', phase: 0 },
  product_manager: { label: 'Product Manager', phase: 1 },
  database_dev: { label: 'Database Dev', phase: 1.5 },
  monitor: { label: 'Monitor', phase: 2 },
  backend_dev: { label: 'Backend Dev', phase: 3 },
  frontend_dev: { label: 'Frontend Dev', phase: 4 },
  qa_testing: { label: 'QA Testing', phase: 5 },
  qa: { label: 'Review', phase: 5 },
  devops: { label: 'DevOps', phase: 6 },
  bundler: { label: 'Bundler', phase: 7 },
  sandbox: { label: 'Sandbox', phase: 8 },
  auto_fixer: { label: 'Auto-Fixer', phase: 7 },
  runtime_check: { label: 'Runtime Check', phase: 8 },
}

const TOTAL_PHASES = 8

// ============ SSE Hook ============
function useSSE(runId: string | null, autoApprove: boolean = true) {
  const [events, setEvents] = React.useState<EventMsg[]>([])
  const [connected, setConnected] = React.useState(false)
  const [currentAgent, setCurrentAgent] = React.useState<string | null>(null)
  const [progress, setProgress] = React.useState(0)
  const [completed, setCompleted] = React.useState(false)
  const [error, setError] = React.useState<string | null>(null)
  const hasAutoApproved = React.useRef(false)
  const maxProgressRef = React.useRef(0)
  
  React.useEffect(() => {
    if (!runId) {
      setEvents([])
      setCompleted(false)
      setProgress(0)
      setError(null)
      maxProgressRef.current = 0
      hasAutoApproved.current = false
      return
    }

    const es = new EventSource(`${API}/runs/${runId}/events`)
    
    es.onmessage = (e) => {
      const data: EventMsg = JSON.parse(e.data)
      setEvents((prev) => [...prev, data])
      setCurrentAgent(data.node)
      
      const agentPhase = AGENT_PHASES[data.node]?.phase || 0
      const newProgress = Math.min((agentPhase / TOTAL_PHASES) * 100, 100)
      
      if (newProgress > maxProgressRef.current) {
        maxProgressRef.current = newProgress
        setProgress(newProgress)
      }
      
      if (autoApprove && data.status === 'awaiting_review' && !hasAutoApproved.current) {
        hasAutoApproved.current = true
        setTimeout(() => {
          fetch(`${API}/runs/${runId}/review`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ decision: 'approve' })
          })
        }, 500)
      }
      
      // Only set error for actual failures (not QA warnings)
      if ((data.status === 'error' || data.status === 'failed') && 
          data.node !== 'qa_testing' && data.node !== 'monitor') {
        setError(data.message || 'An error occurred')
      }
      
      if (data.node === 'run' && data.status === 'completed') {
        setCompleted(true)
        setProgress(100)
        maxProgressRef.current = 100
      }
      
      if (data.status === 'closeStream') {
        es.close()
      }
    }
    
    es.onopen = () => setConnected(true)
    es.onerror = () => {
      setConnected(false)
      es.close()
    }
    
    return () => es.close()
  }, [runId, autoApprove])
  
  return { events, connected, currentAgent, progress, completed, error }
}

// ============ Progress Bar ============
function ProgressBar({ progress, currentAgent }: { progress: number; currentAgent: string | null }) {
  const config = currentAgent ? AGENT_PHASES[currentAgent] : null
  
  return (
    <div style={{ marginBottom: 32 }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: 8, fontSize: 13 }}>
        <span style={{ color: '#666', fontWeight: 500 }}>
          {config?.label || 'Initializing'}
          {progress < 100 && <span style={{ opacity: 0.5 }}> ...</span>}
        </span>
        <span style={{ fontWeight: 600, color: progress === 100 ? '#000' : '#999' }}>
          {Math.round(progress)}%
        </span>
      </div>
      <div style={{ 
        height: 3, 
        background: '#eee', 
        borderRadius: 2, 
        overflow: 'hidden'
      }}>
        <div style={{ 
          height: '100%', 
          background: '#000',
          width: `${progress}%`,
          transition: 'width 0.4s ease-out'
        }} />
      </div>
    </div>
  )
}

// ============ Agent Timeline ============
function AgentTimeline({ 
  events, 
  selectedAgent, 
  onSelectAgent 
}: { 
  events: EventMsg[]
  selectedAgent: string | null
  onSelectAgent: (agent: string | null) => void
}) {
  const agentData = React.useMemo(() => {
    const data: Record<string, { status: string; message?: string; time: number; output?: any }> = {}
    events.forEach(e => {
      if (AGENT_PHASES[e.node]) {
        let output: any = null
        if (e.spec) output = { type: 'spec', data: e.spec }
        else if (e.interpretation) output = { type: 'interpretation', data: e.interpretation }
        else if (e.code) output = { type: 'code', data: e.code, files: e.files }
        else if (e.issues) output = { type: 'issues', data: e.issues }
        else if (e.alignment_issues) output = { type: 'alignment', data: e.alignment_issues }
        
        data[e.node] = { status: e.status, message: e.message, time: e.time, output }
      }
    })
    return data
  }, [events])
  
  const sortedAgents = Object.entries(AGENT_PHASES)
    .sort(([, a], [, b]) => a.phase - b.phase)
    .filter(([key]) => key !== 'run' && key !== 'qa')
  
  const selectedOutput = selectedAgent ? agentData[selectedAgent]?.output : null
  
  return (
    <div>
      <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8, marginBottom: 24 }}>
        {sortedAgents.map(([key, config]) => {
          const status = agentData[key]
          const isActive = status?.status === 'started'
          const isCompleted = status?.status === 'completed' || status?.status === 'auto_approved'
          const hasFailed = status?.status === 'failed' || status?.status === 'error'
          const hasOutput = !!status?.output
          const isSelected = selectedAgent === key
          
          return (
            <button
              key={key}
              onClick={() => hasOutput && onSelectAgent(isSelected ? null : key)}
              disabled={!hasOutput}
              style={{
                padding: '8px 12px',
                borderRadius: 4,
                background: isSelected ? '#000' : isActive ? '#f5f5f5' : isCompleted ? '#fafafa' : hasFailed ? '#fff5f5' : '#fff',
                border: `1px solid ${isSelected ? '#000' : isActive ? '#ccc' : isCompleted ? '#ddd' : hasFailed ? '#fca5a5' : '#eee'}`,
                cursor: hasOutput ? 'pointer' : 'default',
                opacity: status ? 1 : 0.4,
                transition: 'all 0.2s',
                fontSize: 12,
                fontWeight: 500,
                color: isSelected ? '#fff' : hasFailed ? '#dc2626' : '#333',
                fontFamily: 'inherit'
              }}
            >
              {config.label}
              {isActive && <span style={{ marginLeft: 6, opacity: 0.6 }}>...</span>}
              {isCompleted && <span style={{ marginLeft: 6 }}>Done</span>}
              {hasFailed && <span style={{ marginLeft: 6 }}>Failed</span>}
            </button>
          )
        })}
      </div>
      
      {selectedAgent && selectedOutput && (
        <div style={{
          background: '#fafafa',
          borderRadius: 8,
          padding: 20,
          marginBottom: 24,
          border: '1px solid #eee',
          overflow: 'hidden',
          maxWidth: '100%'
        }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 16 }}>
            <h4 style={{ margin: 0, fontSize: 14, fontWeight: 600, color: '#333' }}>
              {AGENT_PHASES[selectedAgent]?.label} Output
            </h4>
            <button
              onClick={() => onSelectAgent(null)}
              style={{
                padding: '4px 10px',
                background: '#fff',
                color: '#666',
                border: '1px solid #ddd',
                borderRadius: 4,
                cursor: 'pointer',
                fontSize: 12,
                fontFamily: 'inherit'
              }}
            >
              Close
            </button>
          </div>
          
          {selectedOutput?.type === 'code' && (
            <div style={{ overflow: 'hidden' }}>
              {selectedOutput.files && (
                <div style={{ marginBottom: 12, color: '#666', fontSize: 11, wordBreak: 'break-word' }}>
                  Files: {selectedOutput.files.join(', ')}
                </div>
              )}
              <pre style={{
                margin: 0,
                padding: 16,
                background: '#fff',
                borderRadius: 6,
                color: '#333',
                fontSize: 11,
                fontFamily: 'ui-monospace, SFMono-Regular, Menlo, Monaco, monospace',
                maxHeight: 300,
                overflow: 'auto',
                whiteSpace: 'pre-wrap',
                wordBreak: 'break-word',
                border: '1px solid #eee'
              }}>
                {selectedOutput.data}
              </pre>
            </div>
          )}
          
          {selectedOutput?.type === 'spec' && (
            <div style={{ background: '#fff', borderRadius: 6, padding: 16, border: '1px solid #eee' }}>
              <div style={{ marginBottom: 12 }}>
                <span style={{ fontWeight: 600, color: '#333' }}>App Name: </span>
                <span style={{ color: '#666' }}>{selectedOutput.data?.name}</span>
              </div>
              <div style={{ marginBottom: 12 }}>
                <span style={{ fontWeight: 600, color: '#333' }}>Description: </span>
                <span style={{ color: '#666' }}>{selectedOutput.data?.description}</span>
              </div>
              {selectedOutput.data?.models && (
                <details style={{ marginBottom: 12 }}>
                  <summary style={{ cursor: 'pointer', fontWeight: 600, color: '#333' }}>Models</summary>
                  <pre style={{ color: '#666', fontSize: 10, marginTop: 8, fontFamily: 'ui-monospace, monospace' }}>
                    {JSON.stringify(selectedOutput.data.models, null, 2)}
                  </pre>
                </details>
              )}
              {selectedOutput.data?.api_endpoints && (
                <details>
                  <summary style={{ cursor: 'pointer', fontWeight: 600, color: '#333' }}>API Endpoints</summary>
                  <pre style={{ color: '#666', fontSize: 10, marginTop: 8, fontFamily: 'ui-monospace, monospace' }}>
                    {JSON.stringify(selectedOutput.data.api_endpoints, null, 2)}
                  </pre>
                </details>
              )}
            </div>
          )}
          
          {selectedOutput?.type === 'issues' && (
            <div style={{ background: '#fff', borderRadius: 6, padding: 16, border: '1px solid #eee' }}>
              {selectedOutput.data?.length === 0 ? (
                <div style={{ color: '#22c55e' }}>No issues found</div>
              ) : (
                selectedOutput.data?.map((issue: any, idx: number) => (
                  <div key={idx} style={{
                    padding: 12,
                    marginBottom: 8,
                    background: issue.severity === 'critical' ? '#fef2f2' : '#fffbeb',
                    borderRadius: 4,
                    borderLeft: `3px solid ${issue.severity === 'critical' ? '#dc2626' : '#f59e0b'}`
                  }}>
                    <div style={{ color: issue.severity === 'critical' ? '#dc2626' : '#b45309', fontSize: 11, fontWeight: 600 }}>
                      [{issue.severity?.toUpperCase()}] {issue.category}
                    </div>
                    <div style={{ color: '#333', fontSize: 12, marginTop: 4 }}>{issue.description}</div>
                    {issue.fix_suggestion && (
                      <div style={{ color: '#059669', fontSize: 11, marginTop: 4 }}>Suggestion: {issue.fix_suggestion}</div>
                    )}
                  </div>
                ))
              )}
            </div>
          )}
          
          {selectedOutput && !['code', 'spec', 'issues'].includes(selectedOutput.type) && (
            <pre style={{
              margin: 0,
              padding: 16,
              background: '#fff',
              borderRadius: 6,
              color: '#333',
              fontSize: 11,
              fontFamily: 'ui-monospace, monospace',
              maxHeight: 300,
              overflow: 'auto',
              whiteSpace: 'pre-wrap',
              wordBreak: 'break-word',
              border: '1px solid #eee'
            }}>
              {JSON.stringify(selectedOutput.data || selectedOutput, null, 2)}
            </pre>
          )}
        </div>
      )}
    </div>
  )
}

// ============ Event Log ============
function EventLog({ events }: { events: EventMsg[] }) {
  const logRef = React.useRef<HTMLDivElement>(null)
  
  React.useEffect(() => {
    if (logRef.current) {
      logRef.current.scrollTop = logRef.current.scrollHeight
    }
  }, [events])
  
  return (
    <div 
      ref={logRef}
      style={{ 
        maxHeight: 200, 
        overflowY: 'auto', 
        background: '#fafafa', 
        borderRadius: 6, 
        padding: 16, 
        fontSize: 11,
        fontFamily: 'ui-monospace, SFMono-Regular, Menlo, Monaco, monospace',
        border: '1px solid #eee'
      }}
    >
      {events.map((e, idx) => {
        const statusColor = e.status === 'completed' || e.status === 'auto_approved' 
          ? '#22c55e' 
          : e.status === 'started' 
            ? '#f59e0b' 
            : e.status === 'failed' || e.status === 'error'
              ? '#dc2626' 
              : '#999'
        
        return (
          <div key={idx} style={{ marginBottom: 2 }}>
            <span style={{ color: '#999' }}>{new Date(e.time * 1000).toLocaleTimeString()}</span>
            {' '}
            <span style={{ color: '#666' }}>[{e.node}]</span>
            {' '}
            <span style={{ color: statusColor }}>{e.status}</span>
            {e.message && <span style={{ color: '#999' }}> - {e.message.slice(0, 80)}</span>}
          </div>
        )
      })}
      {events.length === 0 && <div style={{ color: '#999' }}>Waiting for events...</div>}
    </div>
  )
}

// ============ Active Projects ============
function ActiveProjects({ 
  projects, 
  onStop,
  currentRunId
}: { 
  projects: Project[]
  onStop: (p: Project) => void
  currentRunId: string | null
}) {
  const runningProjects = projects.filter(p => p.sandbox?.running)
  
  if (runningProjects.length === 0) return null
  
  return (
    <div style={{ marginBottom: 24 }}>
      <h3 style={{ fontSize: 12, fontWeight: 600, color: '#666', marginBottom: 12, textTransform: 'uppercase', letterSpacing: '0.5px' }}>
        Running Apps ({runningProjects.length})
      </h3>
      <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
        {runningProjects.map(p => (
          <div 
            key={p.run_id} 
            style={{ 
              padding: 12,
              background: currentRunId === p.run_id ? '#f5f5f5' : '#fff',
              borderRadius: 6,
              border: '1px solid #eee',
              display: 'flex',
              justifyContent: 'space-between',
              alignItems: 'center'
            }}
          >
            <div style={{ flex: 1, minWidth: 0 }}>
              <div style={{ 
                fontSize: 13, 
                fontWeight: 500, 
                color: '#333',
                whiteSpace: 'nowrap',
                overflow: 'hidden',
                textOverflow: 'ellipsis'
              }}>
                {p.prompt.slice(0, 50)}{p.prompt.length > 50 ? '...' : ''}
              </div>
              <div style={{ fontSize: 11, color: '#999', marginTop: 2 }}>
                {p.run_id.slice(0, 8)}
              </div>
            </div>
            <div style={{ display: 'flex', gap: 8, marginLeft: 12 }}>
              {p.sandbox?.frontend_url ? (
                <a 
                  href={p.sandbox.frontend_url} 
                  target="_blank" 
                  rel="noopener noreferrer"
                  style={{
                    padding: '6px 12px',
                    background: '#000',
                    color: '#fff',
                    borderRadius: 4,
                    fontSize: 11,
                    fontWeight: 500,
                    textDecoration: 'none'
                  }}
                >
                  Open
                </a>
              ) : (
                <span style={{ padding: '6px 12px', color: '#999', fontSize: 11 }}>Starting...</span>
              )}
              <button
                onClick={() => onStop(p)}
                style={{
                  padding: '6px 12px',
                  background: '#fff',
                  color: '#666',
                  border: '1px solid #ddd',
                  borderRadius: 4,
                  fontSize: 11,
                  cursor: 'pointer',
                  fontFamily: 'inherit'
                }}
              >
                Stop
              </button>
            </div>
          </div>
        ))}
      </div>
    </div>
  )
}

// ============ Model Config Panel ============
function ModelConfigPanel({
  show,
  availableModels,
  configurableAgents,
  modelOverrides,
  setModelOverrides,
  storageMode,
  setStorageMode
}: {
  show: boolean
  availableModels: ModelOption[]
  configurableAgents: AgentConfig[]
  modelOverrides: Record<string, string>
  setModelOverrides: React.Dispatch<React.SetStateAction<Record<string, string>>>
  storageMode: 'local' | 'supabase'
  setStorageMode: (mode: 'local' | 'supabase') => void
}) {
  if (!show || availableModels.length === 0) return null
  
  return (
    <div style={{
      background: '#fafafa',
      borderRadius: 8,
      padding: 20,
      marginBottom: 24,
      border: '1px solid #eee'
    }}>
      <h3 style={{ margin: '0 0 16px 0', fontSize: 14, fontWeight: 600, color: '#333' }}>
        Configuration
      </h3>
      
      {/* Storage Mode */}
      <div style={{ marginBottom: 20 }}>
        <label style={{ display: 'block', fontSize: 12, fontWeight: 600, color: '#666', marginBottom: 8 }}>
          Data Storage
        </label>
        <div style={{ display: 'flex', gap: 8 }}>
          <button
            onClick={() => setStorageMode('local')}
            style={{
              padding: '8px 16px',
              background: storageMode === 'local' ? '#000' : '#fff',
              color: storageMode === 'local' ? '#fff' : '#333',
              border: '1px solid #ddd',
              borderRadius: 4,
              fontSize: 12,
              cursor: 'pointer',
              fontFamily: 'inherit',
              fontWeight: 500
            }}
          >
            Local Storage
          </button>
          <button
            onClick={() => setStorageMode('supabase')}
            style={{
              padding: '8px 16px',
              background: storageMode === 'supabase' ? '#000' : '#fff',
              color: storageMode === 'supabase' ? '#fff' : '#333',
              border: '1px solid #ddd',
              borderRadius: 4,
              fontSize: 12,
              cursor: 'pointer',
              fontFamily: 'inherit',
              fontWeight: 500
            }}
          >
            Supabase
          </button>
        </div>
        <p style={{ fontSize: 11, color: '#999', marginTop: 6, marginBottom: 0 }}>
          {storageMode === 'local' 
            ? 'Data stored in-memory (resets on restart)' 
            : 'Data persisted in Supabase database'
          }
        </p>
      </div>
      
      {/* Model Selection */}
      <div>
        <label style={{ display: 'block', fontSize: 12, fontWeight: 600, color: '#666', marginBottom: 8 }}>
          Agent Models
        </label>
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(180px, 1fr))', gap: 12 }}>
          {configurableAgents.map(agent => (
            <div key={agent.id}>
              <label style={{ display: 'block', fontSize: 11, color: '#666', marginBottom: 4 }}>
                {AGENT_PHASES[agent.id]?.label || agent.id}
              </label>
              <select
                value={modelOverrides[agent.id] || ''}
                onChange={(e) => {
                  if (e.target.value) {
                    setModelOverrides(prev => ({ ...prev, [agent.id]: e.target.value }))
                  } else {
                    setModelOverrides(prev => {
                      const next = { ...prev }
                      delete next[agent.id]
                      return next
                    })
                  }
                }}
                style={{
                  width: '100%',
                  padding: '6px 8px',
                  borderRadius: 4,
                  border: '1px solid #ddd',
                  background: '#fff',
                  color: '#333',
                  fontSize: 11,
                  fontFamily: 'inherit'
                }}
              >
                <option value="">Default</option>
                {availableModels.map(model => (
                  <option key={model.id} value={model.id}>
                    {model.name} ({model.provider})
                  </option>
                ))}
              </select>
            </div>
          ))}
        </div>
        {Object.keys(modelOverrides).length > 0 && (
          <div style={{ marginTop: 12 }}>
            <button
              onClick={() => setModelOverrides({})}
              style={{
                padding: '4px 10px',
                background: '#fff',
                color: '#666',
                border: '1px solid #ddd',
                borderRadius: 4,
                cursor: 'pointer',
                fontSize: 11,
                fontFamily: 'inherit'
              }}
            >
              Reset to defaults
            </button>
          </div>
        )}
      </div>
    </div>
  )
}

// ============ Main App ============
export default function App() {
  const [prompt, setPrompt] = React.useState('')
  const [runId, setRunId] = React.useState<string | null>(null)
  const [sandbox, setSandbox] = React.useState<any>(null)
  const [projects, setProjects] = React.useState<Project[]>([])
  const [followUp, setFollowUp] = React.useState('')
  const [isGenerating, setIsGenerating] = React.useState(false)
  const [showLog, setShowLog] = React.useState(false)
  const [containerLogs, setContainerLogs] = React.useState<string | null>(null)
  const [isLoadingLogs, setIsLoadingLogs] = React.useState(false)
  const [selectedAgent, setSelectedAgent] = React.useState<string | null>(null)
  const [showConfig, setShowConfig] = React.useState(false)
  const [availableModels, setAvailableModels] = React.useState<ModelOption[]>([])
  const [configurableAgents, setConfigurableAgents] = React.useState<AgentConfig[]>([])
  const [modelOverrides, setModelOverrides] = React.useState<Record<string, string>>({})
  const [storageMode, setStorageMode] = React.useState<'local' | 'supabase'>('local')
  
  const { events, connected, currentAgent, progress, completed, error } = useSSE(runId, true)

  // Fetch available models
  React.useEffect(() => {
    const fetchModels = async () => {
      try {
        const res = await fetch(`${API}/models`)
        if (res.ok) {
          const data = await res.json()
          setAvailableModels(data.models || [])
          setConfigurableAgents(data.agents || [])
        }
      } catch (e) {
        console.error('Failed to fetch models:', e)
      }
    }
    fetchModels()
  }, [])
  
  // Poll for active projects
  React.useEffect(() => {
    const fetchProjects = async () => {
      try {
        const res = await fetch(`${API}/projects`)
        if (res.ok) {
          const data = await res.json()
          setProjects(data.projects || [])
        }
      } catch (e) {
        console.error('Failed to fetch projects:', e)
      }
    }
    
    fetchProjects()
    const interval = setInterval(fetchProjects, 5000)
    return () => clearInterval(interval)
  }, [])

  // Update sandbox from events
  React.useEffect(() => {
    const sandboxEvent = events.find(e => e.node === 'sandbox' && e.frontend_url)
    if (sandboxEvent) {
      setSandbox({
        running: true,
        frontend_url: sandboxEvent.frontend_url,
        backend_url: sandboxEvent.backend_url
      })
    }
  }, [events])

  // Reset generating state when completed
  React.useEffect(() => {
    if (completed) {
      setIsGenerating(false)
    }
  }, [completed])

  async function generateAndRun() {
    if (!prompt.trim()) return
    
    setIsGenerating(true)
    setRunId(null)
    setSandbox(null)
    setContainerLogs(null)
    setSelectedAgent(null)
    
    try {
      const res = await fetch(`${API}/generate-app`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ 
          prompt, 
          auto_approve: true, 
          model_overrides: modelOverrides,
          storage_mode: storageMode
        })
      })
      const j = await res.json()
      setRunId(j.run_id)
    } catch (e) {
      console.error('Failed to start generation:', e)
      setIsGenerating(false)
    }
  }
  
  async function applyChanges() {
    if (!followUp.trim()) return
    
    const changePrompt = `${prompt}\n\nChanges requested:\n${followUp}`
    setPrompt(changePrompt)
    setFollowUp('')
    setIsGenerating(true)
    setSandbox(null)
    setContainerLogs(null)
    
    if (sandbox?.running) {
      await fetch(`${API}/runs/${runId}/sandbox/stop`, { method: 'POST' })
    }
    
    try {
      const res = await fetch(`${API}/generate-app`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ 
          prompt: changePrompt, 
          auto_approve: true, 
          model_overrides: modelOverrides,
          storage_mode: storageMode
        })
      })
      const j = await res.json()
      setRunId(j.run_id)
    } catch (e) {
      console.error('Failed to apply changes:', e)
      setIsGenerating(false)
    }
  }
  
  async function stopProject(p: Project) {
    try {
      await fetch(`${API}/runs/${p.run_id}/sandbox/stop`, { method: 'POST' })
      const res = await fetch(`${API}/projects`)
      if (res.ok) {
        const data = await res.json()
        setProjects(data.projects || [])
      }
      if (runId === p.run_id) {
        setSandbox(null)
      }
    } catch (e) {
      console.error('Failed to stop project:', e)
    }
  }
  
  async function fetchContainerLogs() {
    if (!runId) return
    setIsLoadingLogs(true)
    try {
      const res = await fetch(`${API}/runs/${runId}/container-logs`)
      if (res.ok) {
        const data = await res.json()
        // Handle both string and object responses
        if (typeof data.logs === 'string') {
          setContainerLogs(data.logs || 'No logs available')
        } else if (data.logs?.combined) {
          setContainerLogs(data.logs.combined)
        } else if (data.logs) {
          // Format object as readable text
          const formattedLogs = Object.entries(data.logs)
            .map(([key, val]) => `=== ${key.toUpperCase()} ===\n${val}`)
            .join('\n\n')
          setContainerLogs(formattedLogs || 'No logs available')
        } else {
          setContainerLogs('No logs available')
        }
      } else {
        const errorText = await res.text()
        setContainerLogs(`Error ${res.status}: ${errorText || 'Failed to fetch logs'}`)
      }
    } catch (e: any) {
      setContainerLogs(`Failed to fetch logs: ${e?.message || 'Unknown error'}`)
    } finally {
      setIsLoadingLogs(false)
    }
  }

  const runEvent = [...events].reverse().find(e => e.node === 'run')
  const sandboxEvent = [...events].reverse().find(e => e.node === 'sandbox')
  const runtimeCheckEvent = [...events].reverse().find(e => e.node === 'runtime_check')
  
  const hasRealError = error || 
    (runEvent?.status === 'failed' || runEvent?.status === 'error') ||
    (sandboxEvent?.status === 'failed' || sandboxEvent?.status === 'error') ||
    (runtimeCheckEvent?.status === 'failed')
  
  const hasQAWarnings = events.some(e => e.node === 'qa_testing' && e.status === 'failed')

  return (
    <div style={{ 
      minHeight: '100vh', 
      background: '#fff',
      fontFamily: '-apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif'
    }}>
      <div style={{ maxWidth: 800, margin: '0 auto', padding: '48px 24px' }}>
        {/* Header */}
        <div style={{ marginBottom: 48 }}>
          <h1 style={{ 
            fontSize: 28, 
            fontWeight: 700, 
            color: '#000',
            margin: '0 0 8px 0',
            letterSpacing: '-0.5px'
          }}>
            AppBuilder
          </h1>
          <p style={{ color: '#666', fontSize: 15, margin: 0 }}>
            Describe your app and watch it come to life
          </p>
        </div>
        
        {/* Active Projects */}
        <ActiveProjects 
          projects={projects} 
          onStop={stopProject}
          currentRunId={runId}
        />
        
        {/* Main Card */}
        <div style={{ 
          background: '#fff', 
          borderRadius: 8, 
          padding: 24,
          border: '1px solid #e5e5e5'
        }}>
          {/* Config Toggle */}
          <div style={{ marginBottom: 16 }}>
            <button
              onClick={() => setShowConfig(!showConfig)}
              style={{
                padding: '6px 12px',
                background: showConfig ? '#000' : '#fff',
                color: showConfig ? '#fff' : '#666',
                border: '1px solid #ddd',
                borderRadius: 4,
                cursor: 'pointer',
                fontSize: 12,
                fontFamily: 'inherit',
                fontWeight: 500
              }}
            >
              {showConfig ? 'Hide Configuration' : 'Configure'}
            </button>
          </div>
          
          {/* Model Configuration */}
          <ModelConfigPanel
            show={showConfig}
            availableModels={availableModels}
            configurableAgents={configurableAgents}
            modelOverrides={modelOverrides}
            setModelOverrides={setModelOverrides}
            storageMode={storageMode}
            setStorageMode={setStorageMode}
          />
          
          {/* Prompt Input */}
          <div style={{ marginBottom: 20 }}>
            <textarea
              value={prompt}
              onChange={e => setPrompt(e.target.value)}
              placeholder="Describe the app you want to build..."
              rows={3}
              disabled={isGenerating}
              style={{
                width: '100%',
                padding: 16,
                borderRadius: 6,
                border: '1px solid #ddd',
                fontSize: 14,
                resize: 'vertical',
                fontFamily: 'inherit',
                outline: 'none',
                boxSizing: 'border-box',
                transition: 'border-color 0.2s'
              }}
              onFocus={(e) => e.target.style.borderColor = '#000'}
              onBlur={(e) => e.target.style.borderColor = '#ddd'}
            />
          </div>
          
          {/* Generate Button */}
          <button
            onClick={generateAndRun}
            disabled={isGenerating || !prompt.trim()}
            style={{
              width: '100%',
              padding: '14px 24px',
              background: isGenerating || !prompt.trim() ? '#ccc' : '#000',
              color: '#fff',
              border: 'none',
              borderRadius: 6,
              fontSize: 14,
              fontWeight: 600,
              cursor: isGenerating || !prompt.trim() ? 'not-allowed' : 'pointer',
              fontFamily: 'inherit',
              marginBottom: 24
            }}
          >
            {isGenerating ? 'Building...' : 'Build App'}
          </button>
          
          {/* Progress Section */}
          {runId && (
            <div style={{ 
              background: '#fafafa', 
              borderRadius: 8, 
              padding: 20,
              border: '1px solid #eee',
              marginBottom: 20
            }}>
              <ProgressBar progress={progress} currentAgent={currentAgent} />
              <AgentTimeline 
                events={events} 
                selectedAgent={selectedAgent} 
                onSelectAgent={setSelectedAgent} 
              />
              
              <button
                onClick={() => setShowLog(!showLog)}
                style={{
                  padding: '8px 14px',
                  background: '#fff',
                  color: '#666',
                  border: '1px solid #ddd',
                  borderRadius: 4,
                  cursor: 'pointer',
                  fontSize: 12,
                  fontFamily: 'inherit'
                }}
              >
                {showLog ? 'Hide Log' : 'Show Log'}
              </button>
              
              {showLog && (
                <div style={{ marginTop: 16 }}>
                  <EventLog events={events} />
                </div>
              )}
            </div>
          )}
          
          {/* Success State */}
          {completed && !hasRealError && (
            <div style={{
              background: '#fafafa',
              borderRadius: 8,
              padding: 20,
              marginBottom: 20,
              border: '1px solid #e5e5e5'
            }}>
              <h3 style={{ margin: '0 0 16px 0', fontSize: 16, fontWeight: 600, color: '#000' }}>
                App Ready
              </h3>
              
              {hasQAWarnings && (
                <div style={{ 
                  padding: 12, 
                  background: '#fffbeb', 
                  borderRadius: 6, 
                  marginBottom: 16,
                  border: '1px solid #fbbf24',
                  fontSize: 13,
                  color: '#92400e'
                }}>
                  QA found some warnings. Check the QA Testing output above.
                </div>
              )}
              
              <div style={{ display: 'flex', gap: 12, flexWrap: 'wrap', marginBottom: 20 }}>
                {sandbox?.frontend_url && (
                  <a
                    href={sandbox.frontend_url}
                    target="_blank"
                    rel="noopener noreferrer"
                    style={{
                      padding: '10px 20px',
                      background: '#000',
                      color: '#fff',
                      borderRadius: 6,
                      fontSize: 13,
                      fontWeight: 600,
                      textDecoration: 'none'
                    }}
                  >
                    Open App
                  </a>
                )}
                {sandbox?.backend_url && (
                  <a
                    href={`${sandbox.backend_url}/docs`}
                    target="_blank"
                    rel="noopener noreferrer"
                    style={{
                      padding: '10px 20px',
                      background: '#fff',
                      color: '#333',
                      border: '1px solid #ddd',
                      borderRadius: 6,
                      fontSize: 13,
                      fontWeight: 500,
                      textDecoration: 'none'
                    }}
                  >
                    API Docs
                  </a>
                )}
                <button
                  onClick={fetchContainerLogs}
                  disabled={isLoadingLogs}
                  style={{
                    padding: '10px 20px',
                    background: '#fff',
                    color: '#333',
                    border: '1px solid #ddd',
                    borderRadius: 6,
                    fontSize: 13,
                    cursor: 'pointer',
                    fontFamily: 'inherit'
                  }}
                >
                  {isLoadingLogs ? 'Loading...' : 'View Logs'}
                </button>
              </div>
              
              {/* Follow-up */}
              <div style={{ 
                padding: 16, 
                background: '#fff', 
                borderRadius: 6,
                border: '1px solid #eee'
              }}>
                <h4 style={{ margin: '0 0 12px 0', fontSize: 13, fontWeight: 600, color: '#333' }}>
                  Make Changes
                </h4>
                <textarea
                  value={followUp}
                  onChange={e => setFollowUp(e.target.value)}
                  placeholder="Describe changes you want to make..."
                  rows={2}
                  style={{
                    width: '100%',
                    padding: 12,
                    borderRadius: 4,
                    border: '1px solid #ddd',
                    fontSize: 13,
                    resize: 'vertical',
                    fontFamily: 'inherit',
                    outline: 'none',
                    boxSizing: 'border-box',
                    marginBottom: 12
                  }}
                />
                <button
                  onClick={applyChanges}
                  disabled={!followUp.trim()}
                  style={{
                    padding: '10px 20px',
                    background: !followUp.trim() ? '#ccc' : '#000',
                    color: '#fff',
                    border: 'none',
                    borderRadius: 4,
                    fontSize: 13,
                    fontWeight: 600,
                    cursor: !followUp.trim() ? 'not-allowed' : 'pointer',
                    fontFamily: 'inherit'
                  }}
                >
                  Apply Changes
                </button>
              </div>
            </div>
          )}
          
          {/* Error State */}
          {hasRealError && (
            <div style={{
              background: '#fef2f2',
              borderRadius: 8,
              padding: 20,
              border: '1px solid #fecaca'
            }}>
              <h3 style={{ margin: '0 0 12px 0', fontSize: 16, fontWeight: 600, color: '#dc2626' }}>
                Build Failed
              </h3>
              <p style={{ margin: '0 0 16px 0', color: '#7f1d1d', fontSize: 13 }}>
                {error || 'An error occurred during the build process.'}
              </p>
              
              <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
                <button
                  onClick={() => setShowLog(!showLog)}
                  style={{
                    padding: '8px 14px',
                    background: '#fff',
                    color: '#666',
                    border: '1px solid #ddd',
                    borderRadius: 4,
                    cursor: 'pointer',
                    fontSize: 12,
                    fontFamily: 'inherit'
                  }}
                >
                  {showLog ? 'Hide Log' : 'Show Log'}
                </button>
                <button
                  onClick={fetchContainerLogs}
                  disabled={isLoadingLogs}
                  style={{
                    padding: '8px 14px',
                    background: '#fff',
                    color: '#666',
                    border: '1px solid #ddd',
                    borderRadius: 4,
                    cursor: 'pointer',
                    fontSize: 12,
                    fontFamily: 'inherit'
                  }}
                >
                  {isLoadingLogs ? 'Loading...' : 'Docker Logs'}
                </button>
              </div>
              
              {showLog && (
                <div style={{ marginTop: 16 }}>
                  <EventLog events={events} />
                </div>
              )}
            </div>
          )}
          
          {/* Container Logs */}
          {containerLogs && (
            <div style={{ marginTop: 20 }}>
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 12 }}>
                <h4 style={{ margin: 0, fontSize: 13, fontWeight: 600, color: '#333' }}>Container Logs</h4>
                <button
                  onClick={() => setContainerLogs(null)}
                  style={{
                    padding: '4px 10px',
                    background: '#fff',
                    color: '#666',
                    border: '1px solid #ddd',
                    borderRadius: 4,
                    cursor: 'pointer',
                    fontSize: 11,
                    fontFamily: 'inherit'
                  }}
                >
                  Close
                </button>
              </div>
              <pre style={{
                margin: 0,
                padding: 16,
                background: '#fafafa',
                borderRadius: 6,
                color: '#333',
                fontSize: 11,
                fontFamily: 'ui-monospace, SFMono-Regular, Menlo, Monaco, monospace',
                maxHeight: 400,
                overflow: 'auto',
                whiteSpace: 'pre-wrap',
                border: '1px solid #eee'
              }}>
                {containerLogs}
              </pre>
            </div>
          )}
        </div>
        
        {/* Footer */}
        <div style={{ 
          marginTop: 32, 
          paddingTop: 24, 
          borderTop: '1px solid #eee',
          textAlign: 'center',
          color: '#999',
          fontSize: 12
        }}>
          AppBuilder - Full-stack app generation
        </div>
      </div>
    </div>
  )
}

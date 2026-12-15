import { useState, useEffect, useRef, useCallback } from 'react'
import { motion, AnimatePresence } from 'framer-motion'
import {
  Send, Loader2, Database, Server, Monitor, Shield, Rocket,
  ClipboardList, ExternalLink, Terminal, Layers, Sparkles, Activity,
  Code, FileJson, FileCode2, Cpu, Plus, RotateCcw, Check, Wrench
} from 'lucide-react'

const AGENTS = [
  {
    id: 'req',
    name: 'Requirements',
    subtitle: 'Domain DNA & Roles',
    icon: ClipboardList,
    matches: ['[LangGraph:Requirements]', '[Step 1]', 'RequirementAgent', 'requirement_extraction'],
    color: 'rgba(59, 130, 246, 0.16)',
    accent: '#3b82f6',
    ring: 'border-blue-400',
    glow: 'shadow-[0_0_28px_rgba(59,130,246,0.55)]',
    text: 'text-blue-400',
    pill: 'bg-blue-500/15 text-blue-300 border-blue-500/30',
  },
  {
    id: 'plan',
    name: 'Architecture',
    subtitle: 'Schema & UX Blueprint',
    icon: Layers,
    matches: ['[LangGraph:Planning]', '[Step 2]', 'PlannerAgent', 'blueprint_planning'],
    color: 'rgba(139, 92, 246, 0.16)',
    accent: '#8b5cf6',
    ring: 'border-violet-400',
    glow: 'shadow-[0_0_28px_rgba(139,92,246,0.55)]',
    text: 'text-violet-400',
    pill: 'bg-violet-500/15 text-violet-300 border-violet-500/30',
  },
  {
    id: 'db',
    name: 'Database',
    subtitle: 'Prisma ORM Schema',
    icon: Database,
    matches: ['[LangGraph:Database]', '[Step 3]', 'DatabaseAgent', 'schema.prisma'],
    color: 'rgba(6, 182, 212, 0.16)',
    accent: '#06b6d4',
    ring: 'border-cyan-400',
    glow: 'shadow-[0_0_28px_rgba(6,182,212,0.55)]',
    text: 'text-cyan-400',
    pill: 'bg-cyan-500/15 text-cyan-300 border-cyan-500/30',
  },
  {
    id: 'back',
    name: 'Backend API',
    subtitle: 'Express & RBAC Auth',
    icon: Server,
    matches: ['[LangGraph:Backend]', '[Step 4]', 'BackendAgent', 'backend_controller', 'controllers/'],
    color: 'rgba(249, 115, 22, 0.16)',
    accent: '#f97316',
    ring: 'border-orange-400',
    glow: 'shadow-[0_0_28px_rgba(249,115,22,0.55)]',
    text: 'text-orange-400',
    pill: 'bg-orange-500/15 text-orange-300 border-orange-500/30',
  },
  {
    id: 'front',
    name: 'Frontend UI',
    subtitle: 'React, Tailwind & JSX',
    icon: Monitor,
    matches: ['[LangGraph:Frontend]', '[Step 5]', 'FrontendAgent', 'frontend_theme', 'pages/Home.jsx', 'components/Navbar.jsx'],
    color: 'rgba(236, 72, 153, 0.16)',
    accent: '#ec4899',
    ring: 'border-pink-400',
    glow: 'shadow-[0_0_28px_rgba(236,72,153,0.55)]',
    text: 'text-pink-400',
    pill: 'bg-pink-500/15 text-pink-300 border-pink-500/30',
  },
  {
    id: 'test',
    name: 'Integration',
    subtitle: 'QA Build & Live CRUD',
    icon: Shield,
    matches: ['[LangGraph:Testing]', '[LangGraph:Repair]', '[Phase 1]', '[Phase 2]', '[Phase 3]', '[TEST] Testing:'],
    color: 'rgba(234, 179, 8, 0.16)',
    accent: '#eab308',
    ring: 'border-amber-400',
    glow: 'shadow-[0_0_28px_rgba(234,179,8,0.55)]',
    text: 'text-amber-400',
    pill: 'bg-amber-500/15 text-amber-300 border-amber-500/30',
  },
  {
    id: 'deploy',
    name: 'Deployment',
    subtitle: 'Supabase & Edge Sync',
    icon: Rocket,
    matches: ['[LangGraph:Launch]', '[Step 6]', '[Step 7]', '[LAUNCH]', '[CLOUD DEPLOY]', '[VERCEL EDGE]'],
    color: 'rgba(16, 185, 129, 0.16)',
    accent: '#10b981',
    ring: 'border-emerald-400',
    glow: 'shadow-[0_0_28px_rgba(16,185,129,0.55)]',
    text: 'text-emerald-400',
    pill: 'bg-emerald-500/15 text-emerald-300 border-emerald-500/30',
  },
]

export default function App() {
  const [prompt, setPrompt] = useState('')
  const [promptMode, setPromptMode] = useState('generate') // 'generate' | 'refine'
  const [refinementHistory, setRefinementHistory] = useState([])
  const [isRunning, setIsRunning] = useState(false)
  const [isDone, setIsDone] = useState(false)
  const [logs, setLogs] = useState([])
  const [agentStates, setAgentStates] = useState({})
  const [artifacts, setArtifacts] = useState(null)
  const [error, setError] = useState(null)
  
  // New Creative States
  const [activeThought, setActiveThought] = useState("Initializing Swarm...")
  const [generatedFiles, setGeneratedFiles] = useState([])
  const [bgGlow, setBgGlow] = useState('rgba(79,70,229,0.07)') // Default indigo
  const [stageDetail, setStageDetail] = useState({})
  const [stageElapsed, setStageElapsed] = useState({})
  const [selectedStageId, setSelectedStageId] = useState(null)
  const [isRepairing, setIsRepairing] = useState(false)
  const [totalElapsed, setTotalElapsed] = useState(0)
  const stageStartRef = useRef({})
  const activeStageRef = useRef(null)
  
  const logsEnd = useRef(null)
  const hasStarted = isRunning || isDone
  const currentProjectName = artifacts?.blueprint?.project_name || 'Current Website'

  const [mobileMode, setMobileMode] = useState('wifi') // 'wifi' | 'public'
  const [reconnectingTunnel, setReconnectingTunnel] = useState(false)

  const handleReconnectTunnel = async () => {
    setReconnectingTunnel(true)
    try {
      const res = await fetch('/api/tunnel', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ force: true })
      })
      const data = await res.json()
      if (data?.public_url) {
        setArtifacts(prev => prev ? {
          ...prev,
          launch_status: { ...prev.launch_status, public_url: data.public_url, lan_url: data.lan_url, is_alive: true }
        } : prev)
      }
    } catch (e) {
      console.error('Tunnel reconnect error', e)
    } finally {
      setReconnectingTunnel(false)
    }
  }

  // On mount, check if a generated website already exists so user can refine it immediately
  useEffect(() => {
    fetch('/api/artifacts')
      .then(r => r.json())
      .then(data => {
        if (data?.blueprint?.project_name) {
          setArtifacts(data)
          setIsDone(true)
          setPromptMode('refine')
          setAgentStates({
            req: 'completed', plan: 'completed', db: 'completed',
            back: 'completed', front: 'completed', test: 'completed', deploy: 'completed'
          })
          setActiveThought(`${data.blueprint.project_name} is live! Type any changes in the prompt bar above to modify it.`)
          setBgGlow('rgba(16, 185, 129, 0.1)')
          setLogs([
            `[INFO] Loaded active project: ${data.blueprint.project_name}`,
            `[SUCCESS] Application deployed live on production edge.`
          ])
        }
      })
      .catch(() => {})
  }, [])

  useEffect(() => {
    if (logsEnd.current) logsEnd.current.scrollIntoView({ behavior: 'smooth' })
  }, [logs])

  // Live 1s ticker while pipeline is active so user sees elapsed seconds on active stage
  useEffect(() => {
    if (!isRunning) return
    const timer = setInterval(() => {
      setTotalElapsed(prev => prev + 1)
      const activeId = activeStageRef.current
      if (activeId && stageStartRef.current[activeId]) {
        const secs = Math.max(1, Math.round((Date.now() - stageStartRef.current[activeId]) / 1000))
        setStageElapsed(prev => ({ ...prev, [activeId]: secs }))
      }
    }, 1000)
    return () => clearInterval(timer)
  }, [isRunning])

  const handleStartNewProject = async () => {
    try {
      await fetch('/api/reset', { method: 'POST' })
    } catch (e) {}
    setPromptMode('generate')
    setIsDone(false)
    setIsRunning(false)
    setArtifacts(null)
    setLogs([])
    setAgentStates({})
    setStageDetail({})
    setStageElapsed({})
    setSelectedStageId(null)
    setIsRepairing(false)
    setTotalElapsed(0)
    stageStartRef.current = {}
    activeStageRef.current = null
    setGeneratedFiles([])
    setRefinementHistory([])
    setActiveThought("Swarm is ready! Enter your application prompt below to build.")
    setBgGlow('rgba(79,70,229,0.07)')
  }

  const startGeneration = async () => {
    const cleanPrompt = prompt.trim()
    if (!cleanPrompt || isRunning) return
    const isRefining = promptMode === 'refine' && (isDone || artifacts?.blueprint)

    setIsRunning(true)
    setIsDone(false)
    setIsRepairing(false)
    setTotalElapsed(0)
    setSelectedStageId(null)
    setLogs(prev => isRefining ? [...prev, ``, `>>> [USER REFINEMENT]: "${cleanPrompt}"`] : [])
    const initialStageId = isRefining ? 'front' : 'req'
    stageStartRef.current = { [initialStageId]: Date.now() }
    activeStageRef.current = initialStageId
    setStageElapsed({ [initialStageId]: 0 })
    setStageDetail({ [initialStageId]: isRefining ? 'Applying delta refinement...' : 'Parsing prompt & domain intent...' })
    setAgentStates(isRefining
      ? { req: 'completed', plan: 'completed', db: 'completed', back: 'completed', front: 'running' }
      : { req: 'running' }
    )
    setBgGlow(isRefining ? 'rgba(236, 72, 153, 0.16)' : 'rgba(59, 130, 246, 0.16)')
    if (!isRefining) {
      setArtifacts(null)
      setGeneratedFiles([])
      setRefinementHistory([])
    } else {
      setRefinementHistory(prev => [...prev, cleanPrompt])
    }
    setError(null)
    setPrompt('')
    setActiveThought(isRefining ? `Applying changes to ${currentProjectName}...` : "Analyzing prompt...")

    try {
      const endpoint = isRefining ? '/api/refine' : '/api/generate'
      const res = await fetch(endpoint, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ prompt: cleanPrompt, mode: isRefining ? 'refine' : 'generate' })
      })

      if (!res.ok) throw new Error((await res.json()).error || 'Failed to start')
      
      const es = new EventSource('/api/stream')
      es.onmessage = (e) => {
        const msg = JSON.parse(e.data)
        if (msg.type === 'status' && msg.data === 'COMPLETED') {
          es.close()
          setIsRunning(false)
          setIsDone(true)
          setPromptMode('refine')
          setAgentStates(prev => {
            const next = { ...prev }
            for (const k in next) if (next[k] === 'running') next[k] = 'completed'
            return next
          })
          fetch('/api/artifacts')
            .then(r => r.json())
            .then(data => {
              setArtifacts(data)
              const pName = data?.blueprint?.project_name || 'Website'
              if (data?.launch_status?.status === 'LIVE') {
                setActiveThought(`${pName} is live and ready! Prompt above anytime to make more changes.`)
                setBgGlow('rgba(16, 185, 129, 0.12)') // Emerald glow on success
              } else if (data?.launch_status?.status === 'FAILED') {
                setActiveThought("Launch failed. See error report.")
                setBgGlow('rgba(239, 68, 68, 0.15)') // Red glow on failure
                setAgentStates(prev => ({ ...prev, deploy: 'failed' }))
              } else {
                setActiveThought(`${pName} updated! Prompt above to make further changes.`)
                setBgGlow('rgba(16, 185, 129, 0.1)')
              }
            })
            .catch(() => {})
          return
        }
        if (msg.type === 'log' && msg.data.trim()) {
          const rawLine = msg.data.trim()
          let displayLine = rawLine
          // Privacy protection: Mask deployment URL from live generation log box
          displayLine = displayLine.replace(/https?:\/\/d-mac-engine\.vercel\.app[^\s)]*/g, '[Production Edge]')
          displayLine = displayLine.replace(/https?:\/\/[a-zA-Z0-9_-]+\.vercel\.app[^\s)]*/g, '[Production Edge]')

          // Filter internal API/retry logs
          const hiddenKeywords = ['invalid JSON', 'Retrying...', 'AI Exception', 'API Error']
          if (hiddenKeywords.some(kw => rawLine.includes(kw))) return
          
          setLogs(prev => [...prev, displayLine])
          updateAgentState(displayLine)
          extractFiles(displayLine)
        }
      }
      es.onerror = () => {
        fetch('/api/status')
          .then(r => r.json())
          .then(st => {
            if (!st.is_running) {
              es.close()
              setIsRunning(false)
            }
          })
          .catch(() => {
            es.close()
            setIsRunning(false)
          })
      }
    } catch (e) {
      setError(e.message)
      setIsRunning(false)
    }
  }

  const extractFiles = useCallback((line) => {
    // Look for lines like "[OK] Generated: App.jsx" or "AI: controllers/userController.js"
    const match = line.match(/(?:Generated:|AI:|AI generated) ([a-zA-Z0-9_./-]+)/)
    if (match && match[1]) {
      const filename = match[1].split('/').pop() // Get just the filename
      if (filename && filename.includes('.')) {
        setGeneratedFiles(prev => {
          if (prev.includes(filename)) return prev;
          return [...prev, filename].slice(-12) // Keep last 12 files
        })
      }
    }
  }, [])

  const updateAgentState = useCallback((line) => {
    if (line.includes('[LangGraph:Repair]') || line.includes('[SNIPPET SURGERY]') || line.includes('[TAIL SURGERY]')) {
      setIsRepairing(true)
    } else if (line.includes('[LangGraph:Launch]') || line.includes('[SUCCESS] ALL TESTS PASSED')) {
      setIsRepairing(false)
    }

    const matchedIndex = AGENTS.findIndex(a => a.matches.some(m => line.includes(m)))
    if (matchedIndex !== -1) {
      const matched = AGENTS[matchedIndex]
      setBgGlow(matched.color)
      if (!stageStartRef.current[matched.id]) {
        stageStartRef.current[matched.id] = Date.now()
      }
      const prevActive = activeStageRef.current
      if (prevActive && prevActive !== matched.id && stageStartRef.current[prevActive]) {
        const prevSecs = Math.max(1, Math.round((Date.now() - stageStartRef.current[prevActive]) / 1000))
        setStageElapsed(prev => ({ ...prev, [prevActive]: prevSecs }))
      }
      activeStageRef.current = matched.id

      setAgentStates(prev => {
        const next = { ...prev }
        // Automatically mark all prior stages as completed so none ever stay stuck unlit
        for (let i = 0; i < matchedIndex; i++) {
          if (next[AGENTS[i].id] !== 'failed') {
            next[AGENTS[i].id] = 'completed'
          }
        }
        next[matched.id] = 'running'
        return next
      })
    }

    // Track live sub-step label on whichever stage is active
    const curId = matchedIndex !== -1 ? AGENTS[matchedIndex].id : activeStageRef.current
    const setDetail = (msg) => {
      setActiveThought(msg)
      if (curId) setStageDetail(prev => ({ ...prev, [curId]: msg }))
    }

    if (line.includes('[LangGraph:Requirements]')) setDetail('Extracting domain entities, roles & UX requirements...')
    else if (line.includes('[LangGraph:Planning]')) setDetail('Architecting full-stack blueprint & layout system...')
    else if (line.includes('[LangGraph:Database]') || line.includes('Prisma') || line.includes('[DB]')) setDetail('Synthesizing relational Prisma schema & syncing DB...')
    else if (line.includes('[LangGraph:Backend]')) setDetail('Generating Express controllers, routes & RBAC auth...')
    else if (line.includes('[LangGraph:Frontend]')) setDetail('Designing React UI, theme tokens & adaptive layout...')
    else if (line.includes('[LangGraph:Repair]') || line.includes('[SNIPPET SURGERY]')) setDetail('Self-healing detected issue via surgical AI patch...')
    else if (line.includes('[Phase 1]')) setDetail('Running static AST, CommonJS & Lucide icon checks...')
    else if (line.includes('[Phase 2]') || line.includes('Building frontend')) setDetail('Validating npm dependencies, Prisma & Vite build...')
    else if (line.includes('[Phase 3]')) setDetail('Executing live HTTP CRUD tests across all entities...')
    else if (line.includes('AI generating')) {
      const m = line.match(/AI generating ([A-Za-z0-9_./-]+)/)
      setDetail(m ? `Synthesizing ${m[1]}...` : 'AI is writing application code...')
    }
    else if (line.includes('npm install')) setDetail('Installing project packages...')
    else if (line.includes('Starting backend')) setDetail('Booting Express API on port 5000...')
    else if (line.includes('Starting React frontend')) setDetail('Starting Vite frontend server...')
    else if (line.includes('[CLOUD DEPLOY]') || line.includes('[VERCEL EDGE]') || line.includes('[LAUNCH]')) setDetail('Deploying to Supabase PostgreSQL & Vercel Edge...')
    else if (line.includes('[ERROR]')) {
      setDetail('Issue detected. Inspecting pipeline logs...')
      setAgentStates(prev => {
        const next = { ...prev }
        for (const k in next) if (next[k] === 'running') next[k] = 'failed'
        return next
      })
      setBgGlow('rgba(239, 68, 68, 0.15)')
    }
    else if (line.includes('[DONE] Pipeline Complete')) {
      setIsRepairing(false)
      setAgentStates({
        req: 'completed', plan: 'completed', db: 'completed',
        back: 'completed', front: 'completed', test: 'completed', deploy: 'completed'
      })
    }
  }, [])

  // Calculate active & completed progress for the interactive pipeline track
  const activeAgentIndex = AGENTS.findIndex(a => agentStates[a.id] === 'running')
  const completedCount = AGENTS.filter(a => agentStates[a.id] === 'completed').length
  const progressPct = isDone
    ? 100
    : activeAgentIndex >= 0
    ? (activeAgentIndex / (AGENTS.length - 1)) * 100
    : completedCount > 0
    ? ((completedCount - 1) / (AGENTS.length - 1)) * 100
    : 0
  const selectedAgent = AGENTS.find(a => a.id === selectedStageId) || (activeAgentIndex >= 0 ? AGENTS[activeAgentIndex] : null)

  return (
    <div className="min-h-screen bg-[#050508] text-white flex flex-col font-['Inter'] selection:bg-indigo-500/30 overflow-x-hidden relative transition-colors duration-1000">
      
      {/* 1. Dynamic Ambient Background Glow */}
      <div className="fixed inset-0 bg-[radial-gradient(#ffffff0a_1px,transparent_1px)] [background-size:24px_24px] pointer-events-none mix-blend-overlay z-0"></div>
      <motion.div 
        animate={{ background: `radial-gradient(circle at center, ${bgGlow} 0%, transparent 60%)` }}
        transition={{ duration: 1 }}
        className="fixed -top-1/2 -left-1/2 w-[200%] h-[200%] pointer-events-none z-0"
      />

      {/* Header */}
      <header className="absolute top-0 w-full p-6 flex justify-between items-center z-50">
        <button
          onClick={handleStartNewProject}
          title="Start a fresh website generation"
          className="flex items-center gap-2 bg-white/5 hover:bg-white/10 border border-white/10 px-4 py-2 rounded-xl text-xs font-bold text-slate-300 hover:text-white transition-all backdrop-blur-md shadow-lg"
        >
          <RotateCcw size={13} className="text-indigo-400" />
          <span>New Website</span>
        </button>
        {isRunning && (
          <div className="flex items-center gap-2 bg-indigo-500/10 border border-indigo-500/20 px-4 py-1.5 rounded-full backdrop-blur-md">
            <Activity size={14} className="text-indigo-400 animate-pulse" />
            <span className="text-xs font-semibold text-indigo-300 tracking-wide uppercase">Pipeline Active</span>
          </div>
        )}
      </header>

      {/* Main Layout */}
      <main className="flex-1 flex flex-col items-center w-full max-w-6xl mx-auto px-6 pt-24 pb-12 z-10">
        
        {/* Dynamic Hero / Input Area */}
        <motion.div 
          layout
          initial={false}
          animate={{
            marginTop: hasStarted ? '0vh' : '20vh',
            scale: hasStarted ? 0.98 : 1,
            opacity: 1
          }}
          transition={{ type: 'spring', bounce: 0.2, duration: 0.8 }}
          className="w-full max-w-4xl flex flex-col items-center text-center gap-5"
        >
          {!hasStarted && (
            <motion.div initial={{ opacity: 0, y: 20 }} animate={{ opacity: 1, y: 0 }} className="space-y-4">
              <h1 className="text-5xl md:text-6xl font-black tracking-tighter bg-clip-text text-transparent bg-gradient-to-br from-white via-white to-slate-500 pb-2">
                What will we build today?
              </h1>
              <p className="text-slate-400 text-lg max-w-xl mx-auto font-light">
                Describe your application, and our swarm of AI agents will architect, code, test, and deploy it instantly.
              </p>
            </motion.div>
          )}

          {/* Post-Generation Mode Switcher: Refine Existing vs Build New */}
          {(isDone || artifacts?.blueprint) && (
            <div className="w-full flex flex-wrap items-center justify-between gap-3 px-1">
              <div className="flex items-center gap-2 bg-white/5 border border-white/10 p-1 rounded-xl backdrop-blur-md">
                <button
                  type="button"
                  onClick={() => setPromptMode('refine')}
                  className={`px-4 py-2 rounded-lg text-xs font-bold transition-all flex items-center gap-2 ${
                    promptMode === 'refine'
                      ? 'bg-emerald-500 text-black shadow-lg shadow-emerald-500/20'
                      : 'text-slate-400 hover:text-white'
                  }`}
                >
                  <Sparkles size={14} />
                  Modify / Refine {currentProjectName}
                </button>
                <button
                  type="button"
                  onClick={handleStartNewProject}
                  className="px-4 py-2 rounded-lg text-xs font-bold transition-all flex items-center gap-2 bg-indigo-500 hover:bg-indigo-400 text-white shadow-lg shadow-indigo-500/20"
                >
                  <Rocket size={14} />
                  Build Brand New Website
                </button>
              </div>

              <a
                href={`${artifacts?.launch_status?.public_url || 'https://d-mac-engine.vercel.app'}?t=${Date.now()}`}
                target="_blank"
                rel="noopener noreferrer"
                className="inline-flex items-center gap-2 text-xs font-bold text-emerald-400 hover:text-emerald-300 bg-emerald-500/10 border border-emerald-500/30 px-4 py-2 rounded-xl transition-all shadow-lg shadow-emerald-500/10"
              >
                <span className="w-2 h-2 rounded-full bg-emerald-400 animate-pulse"></span>
                Open Live Application
                <ExternalLink size={13} />
              </a>
            </div>
          )}

          <div className="w-full relative group z-20">
            <div
              className={`absolute -inset-1 rounded-3xl blur opacity-25 group-focus-within:opacity-50 transition duration-700 group-hover:opacity-40 ${
                promptMode === 'refine' && (isDone || artifacts?.blueprint)
                  ? 'bg-gradient-to-r from-emerald-500 via-teal-500 to-cyan-500'
                  : 'bg-gradient-to-r from-indigo-500 via-purple-500 to-pink-500'
              }`}
            ></div>
            <div className="relative bg-[#0d0d14]/90 backdrop-blur-xl border border-white/10 rounded-2xl p-2 flex items-center shadow-2xl">
              <div className={`pl-4 ${promptMode === 'refine' && (isDone || artifacts?.blueprint) ? 'text-emerald-400' : 'text-indigo-400'}`}>
                <Sparkles size={24} />
              </div>
              <input
                type="text"
                value={prompt}
                onChange={e => setPrompt(e.target.value)}
                onKeyDown={e => e.key === 'Enter' && startGeneration()}
                disabled={isRunning}
                placeholder={
                  promptMode === 'refine' && (isDone || artifacts?.blueprint)
                    ? `Ask for any changes to ${currentProjectName} (e.g. "Change theme to emerald, rename to Velvet & Co, add a Review page")...`
                    : "e.g. A modern event booking platform with a Stripe checkout..."
                }
                className="flex-1 bg-transparent px-4 py-4 text-base md:text-lg text-white placeholder:text-slate-500 focus:outline-none disabled:opacity-50 font-light"
              />
              <button
                onClick={startGeneration}
                disabled={isRunning || !prompt.trim()}
                className={`${
                  promptMode === 'refine' && (isDone || artifacts?.blueprint)
                    ? 'bg-emerald-400 text-black hover:bg-emerald-300'
                    : 'bg-white text-black hover:bg-slate-200'
                } disabled:bg-white/10 disabled:text-white/30 px-7 py-4 rounded-xl font-bold transition-all flex items-center gap-2 shrink-0`}
              >
                {isRunning ? <Loader2 size={20} className="animate-spin" /> : <Send size={20} />}
                {promptMode === 'refine' && (isDone || artifacts?.blueprint) ? 'Apply Changes' : 'Generate'}
              </button>
            </div>
          </div>

          {refinementHistory.length > 0 && (
            <div className="w-full flex flex-wrap items-center gap-2 text-left px-1">
              <span className="text-[11px] font-mono uppercase tracking-wider text-slate-500">Applied Changes:</span>
              {refinementHistory.map((item, idx) => (
                <span key={idx} className="text-xs bg-emerald-500/10 border border-emerald-500/20 text-emerald-300 px-3 py-1 rounded-full">
                  ✓ {item}
                </span>
              ))}
            </div>
          )}
        </motion.div>

        {/* ═══ THE PIPELINE UI ═══ */}
        <AnimatePresence>
          {hasStarted && (
            <motion.div 
              initial={{ opacity: 0, y: 40 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: 0.2, duration: 0.6 }}
              className="w-full mt-10 flex flex-col gap-10"
            >
              
              {/* 2. Active Thought Bubble + Live Progress Pill */}
              <div className="flex flex-wrap items-center justify-center gap-3">
                <motion.div 
                  key={activeThought}
                  initial={{ opacity: 0, y: 5 }} animate={{ opacity: 1, y: 0 }}
                  className="bg-white/5 border border-white/10 backdrop-blur-md px-6 py-2.5 rounded-full flex items-center gap-3 shadow-xl"
                >
                  {isRepairing ? (
                    <Wrench size={15} className="text-amber-400 animate-spin" />
                  ) : isRunning ? (
                    <Loader2 size={15} className="text-indigo-400 animate-spin" />
                  ) : (
                    <Cpu size={15} className="text-emerald-400" />
                  )}
                  <span className="text-sm font-medium text-slate-200">{activeThought}</span>
                </motion.div>
                {isRunning && (
                  <div className="bg-white/[0.04] border border-white/10 px-3.5 py-2 rounded-full text-xs font-mono text-slate-300 flex items-center gap-2">
                    <span className="w-2 h-2 rounded-full bg-emerald-400 animate-pulse" />
                    <span>Stage {Math.min(AGENTS.length, Math.max(1, activeAgentIndex + 1))}/{AGENTS.length}</span>
                    <span className="text-slate-600">·</span>
                    <span>{totalElapsed}s</span>
                  </div>
                )}
              </div>

              {/* Interactive Animated Horizontal Node Graph */}
              <div className="relative w-full px-4 sm:px-8 pt-6 pb-4 bg-white/[0.02] border border-white/[0.06] rounded-3xl backdrop-blur-md shadow-2xl">
                <div className="relative">
                  {/* Base Track */}
                  <div className="absolute top-7 left-10 right-10 h-1.5 bg-white/[0.06] rounded-full overflow-hidden">
                    {/* Smooth Filled Progress Bar */}
                    <motion.div
                      className="h-full rounded-full bg-gradient-to-r from-blue-500 via-indigo-500 via-pink-500 to-emerald-400 relative"
                      initial={{ width: '0%' }}
                      animate={{ width: `${progressPct}%` }}
                      transition={{ type: 'spring', damping: 24, stiffness: 90 }}
                    >
                      {/* Continuous Shimmering Energy Pulse */}
                      {isRunning && (
                        <motion.div
                          className="absolute inset-y-0 w-24 bg-gradient-to-r from-transparent via-white/80 to-transparent"
                          animate={{ x: ['-100%', '450%'] }}
                          transition={{ repeat: Infinity, duration: 1.4, ease: 'linear' }}
                        />
                      )}
                    </motion.div>
                  </div>

                  {/* Interactive Stage Nodes */}
                  <div className="relative flex justify-between items-start">
                    {AGENTS.map((agent, idx) => {
                      const state = agentStates[agent.id] || 'waiting'
                      const Icon = agent.icon
                      const nodeRunning = state === 'running'
                      const nodeDone = state === 'completed'
                      const nodeFailed = state === 'failed'
                      const isSelected = selectedAgent?.id === agent.id
                      const secs = stageElapsed[agent.id]

                      let nodeColor = 'bg-[#11111a] border-white/10 text-slate-500 hover:border-white/25'
                      let iconColor = 'text-slate-500'

                      if (nodeRunning) {
                        nodeColor = `bg-[#141425] ${agent.ring} text-white ${agent.glow}`
                        iconColor = agent.text
                      } else if (nodeDone) {
                        nodeColor = 'bg-emerald-500/15 border-emerald-400/60 text-emerald-100 shadow-[0_0_20px_rgba(16,185,129,0.22)]'
                        iconColor = 'text-emerald-300'
                      } else if (nodeFailed) {
                        nodeColor = 'bg-red-500/20 border-red-500 text-red-100 shadow-[0_0_28px_rgba(239,68,68,0.45)]'
                        iconColor = 'text-red-400'
                      }

                      return (
                        <button
                          key={agent.id}
                          type="button"
                          onClick={() => setSelectedStageId(agent.id)}
                          className="group flex flex-col items-center gap-2.5 z-10 w-24 sm:w-28 focus:outline-none cursor-pointer"
                        >
                          <motion.div
                            animate={{
                              scale: nodeRunning ? [1.08, 1.15, 1.08] : isSelected ? 1.06 : 1,
                              y: nodeRunning ? [0, -3, 0] : 0
                            }}
                            transition={nodeRunning ? { repeat: Infinity, duration: 2.2, ease: 'easeInOut' } : { duration: 0.25 }}
                            className="relative"
                          >
                            {/* Outer Sonar Pulse Rings on Active Stage */}
                            {nodeRunning && (
                              <>
                                <span
                                  className="absolute -inset-2 rounded-full border-2 animate-ping opacity-40"
                                  style={{ borderColor: agent.accent }}
                                />
                                <motion.span
                                  className="absolute -inset-1.5 rounded-full border-2 border-dashed opacity-70"
                                  style={{ borderColor: agent.accent }}
                                  animate={{ rotate: 360 }}
                                  transition={{ repeat: Infinity, duration: 6, ease: 'linear' }}
                                />
                              </>
                            )}

                            <div className={`w-14 h-14 rounded-full border-2 flex items-center justify-center transition-all duration-500 backdrop-blur-md ${nodeColor} ${isSelected ? 'ring-2 ring-white/25 ring-offset-2 ring-offset-[#08080f]' : ''}`}>
                              {nodeRunning ? (
                                <Icon size={22} className={`${iconColor} drop-shadow`} />
                              ) : nodeDone ? (
                                <Icon size={21} className={iconColor} />
                              ) : (
                                <Icon size={21} className={`${iconColor} group-hover:text-slate-300 transition-colors`} />
                              )}
                            </div>

                            {/* Mini Status Corner Badge */}
                            {nodeDone && (
                              <motion.span
                                initial={{ scale: 0 }} animate={{ scale: 1 }}
                                className="absolute -bottom-0.5 -right-0.5 w-5 h-5 rounded-full bg-emerald-500 border-2 border-[#08080f] flex items-center justify-center shadow"
                              >
                                <Check size={11} className="text-slate-950 stroke-[3]" />
                              </motion.span>
                            )}
                            {nodeRunning && (
                              <span
                                className="absolute -bottom-0.5 -right-0.5 w-5 h-5 rounded-full border-2 border-[#08080f] flex items-center justify-center shadow"
                                style={{ backgroundColor: agent.accent }}
                              >
                                <Loader2 size={10} className="text-slate-950 animate-spin" />
                              </span>
                            )}
                          </motion.div>

                          <div className="text-center space-y-1">
                            <span className={`block text-[11px] font-bold uppercase tracking-wider transition-colors ${
                              nodeRunning ? `${agent.text} drop-shadow` : nodeDone ? 'text-emerald-300' : nodeFailed ? 'text-red-400' : 'text-slate-500 group-hover:text-slate-300'
                            }`}>
                              {agent.name}
                            </span>
                            <span className={`inline-block text-[10px] font-mono px-2 py-0.5 rounded-full border transition-all ${
                              nodeRunning
                                ? `${agent.pill} animate-pulse`
                                : nodeDone
                                ? 'bg-emerald-500/10 text-emerald-300/90 border-emerald-500/20'
                                : nodeFailed
                                ? 'bg-red-500/15 text-red-300 border-red-500/30'
                                : 'bg-transparent text-slate-600 border-transparent'
                            }`}>
                              {nodeRunning
                                ? (isRepairing && agent.id === 'test' ? 'HEALING' : `LIVE${secs ? ` · ${secs}s` : ''}`)
                                : nodeDone
                                ? (secs ? `DONE · ${secs}s` : 'DONE')
                                : nodeFailed
                                ? 'FAILED'
                                : `0${idx + 1}`}
                            </span>
                          </div>
                        </button>
                      )
                    })}
                  </div>
                </div>

                {/* Interactive Stage Inspector Strip */}
                {selectedAgent && (
                  <motion.div
                    key={selectedAgent.id + (stageDetail[selectedAgent.id] || '')}
                    initial={{ opacity: 0, y: 4 }}
                    animate={{ opacity: 1, y: 0 }}
                    className="mt-5 pt-3.5 border-t border-white/[0.06] flex flex-wrap items-center justify-between gap-2 text-xs px-2"
                  >
                    <div className="flex items-center gap-2.5">
                      <span
                        className="w-2 h-2 rounded-full"
                        style={{ backgroundColor: agentStates[selectedAgent.id] === 'completed' ? '#10b981' : selectedAgent.accent }}
                      />
                      <span className="font-semibold text-white">{selectedAgent.name}</span>
                      <span className="text-slate-500">—</span>
                      <span className="text-slate-300">
                        {stageDetail[selectedAgent.id] || selectedAgent.subtitle}
                      </span>
                    </div>
                    <span className="text-[11px] font-mono text-slate-500">
                      Click any stage to inspect
                    </span>
                  </motion.div>
                )}
              </div>

              {/* Logs & Artifacts Split */}
              <div className="grid grid-cols-1 lg:grid-cols-3 gap-6 h-[420px]">
                
                {/* Terminal Window */}
                <div className="lg:col-span-2 bg-[#0a0a0f]/80 backdrop-blur-xl rounded-2xl border border-white/10 overflow-hidden flex flex-col shadow-2xl relative">
                  {isRunning && <div className="absolute top-0 left-0 w-full h-[1px] bg-gradient-to-r from-transparent via-indigo-500 to-transparent opacity-50"></div>}
                  <div className="px-4 py-3 border-b border-white/5 flex items-center justify-between bg-white/[0.02]">
                    <div className="flex items-center gap-2">
                      <Terminal size={14} className="text-slate-500" />
                      <span className="text-xs font-mono text-slate-500 uppercase tracking-widest">Pipeline Output</span>
                    </div>
                    {/* Matrix-style falling lines decorative element */}
                    <div className="flex gap-1">
                      {[1,2,3].map(i => <motion.div key={i} animate={{ height: [4, 12, 4] }} transition={{ repeat: Infinity, duration: 1, delay: i*0.2 }} className="w-1 bg-indigo-500/50 rounded-full" />)}
                    </div>
                  </div>
                  <div className="flex-1 p-5 overflow-y-auto font-mono text-[13px] leading-loose text-slate-400 log-box">
                    {logs.map((line, i) => (
                      <div key={i} className="mb-1">
                        <span className="text-slate-600 select-none mr-4">{(i+1).toString().padStart(3, '0')}</span>
                        <span className={
                          line.includes('[SUCCESS]') ? 'text-emerald-400' :
                          line.includes('[ERROR]') ? 'text-red-400 font-bold' :
                          line.includes('[Step') || line.includes('[Phase') ? 'text-indigo-400 font-bold' :
                          line.includes('AI generating') ? 'text-fuchsia-400' :
                          'text-slate-300'
                        }>{line}</span>
                      </div>
                    ))}
                    <div ref={logsEnd} />
                  </div>
                </div>

                {/* 4. Live Files & Artifacts Panel */}
                <div className="bg-[#0a0a0f]/80 backdrop-blur-xl rounded-2xl border border-white/10 p-6 flex flex-col gap-5 shadow-2xl overflow-y-auto log-box relative">
                  
                  {/* Files being written animation */}
                  <div className="flex-1">
                    <h3 className="text-xs font-bold text-slate-500 uppercase tracking-widest mb-4 flex items-center gap-2">
                      <FileCode2 size={14} /> Live Files Generated
                    </h3>
                    
                    {generatedFiles.length === 0 && !isDone && (
                      <div className="h-24 flex items-center justify-center text-slate-600 text-sm italic border border-dashed border-white/10 rounded-xl">
                        Waiting for AI to write code...
                      </div>
                    )}
                    
                    <div className="flex flex-col gap-2">
                      <AnimatePresence>
                        {generatedFiles.map((file, i) => (
                          <motion.div 
                            key={file + i}
                            initial={{ opacity: 0, x: 20 }} animate={{ opacity: 1, x: 0 }}
                            className="text-xs font-mono bg-white/5 border border-white/10 px-3 py-2 rounded-lg flex items-center gap-2 text-indigo-200"
                          >
                            <Code size={12} className="text-indigo-400" /> {file}
                          </motion.div>
                        ))}
                      </AnimatePresence>
                    </div>
                  </div>

                  {/* Final Artifacts (Only show when data exists) */}
                  {artifacts && (
                    <div className="pt-4 border-t border-white/10 flex flex-col gap-4">
                      <h3 className="text-xs font-bold text-slate-500 uppercase tracking-widest flex items-center gap-2">
                        <FileJson size={14} /> Final Artifacts
                      </h3>
                      
                      {/* Test Status (if available) */}
                      {artifacts.test_report && (
                        <div className={`p-4 rounded-xl border ${artifacts.test_report.status === 'PASS' ? 'bg-emerald-500/10 border-emerald-500/30' : 'bg-red-500/10 border-red-500/30'}`}>
                          <div className="text-xs mb-1 font-bold flex justify-between">
                            Test Status
                            <span className={artifacts.test_report.status === 'PASS' ? 'text-emerald-400' : 'text-red-400'}>
                              {artifacts.test_report.status}
                            </span>
                          </div>
                        </div>
                      )}

                      {/* Open Live Application Button */}
                      <a href={`${artifacts.launch_status?.public_url || 'https://d-mac-engine.vercel.app'}?t=${Date.now()}`} 
                         target="_blank" rel="noopener noreferrer" 
                         className="group bg-gradient-to-r from-emerald-500 via-teal-500 to-indigo-600 text-white hover:opacity-95 p-4 rounded-xl flex items-center justify-between font-bold transition-all shadow-[0_0_25px_rgba(16,185,129,0.35)] hover:scale-[1.01]">
                        <div className="flex items-center gap-2.5">
                          <span className="w-2.5 h-2.5 rounded-full bg-white animate-ping"></span>
                          <span>Open Live Application</span>
                        </div>
                        <ExternalLink size={18} className="group-hover:translate-x-1 group-hover:-translate-y-1 transition-transform text-white" />
                      </a>
                    </div>
                  )}
                </div>
              </div>
            </motion.div>
          )}
        </AnimatePresence>
      </main>
    </div>
  )
}

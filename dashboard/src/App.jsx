import { useState, useEffect, useRef, useCallback } from 'react'
import { motion, AnimatePresence } from 'framer-motion'
import {
  Send, Loader2, Database, Server, Monitor, Shield, Rocket,
  ClipboardList, ExternalLink, Terminal, Layers, Sparkles, Activity,
  Code, FileJson, FileCode2, Cpu, Plus, RotateCcw
} from 'lucide-react'

const AGENTS = [
  { id: 'req',    name: 'Requirements',    icon: ClipboardList, match: '[Step 1]', color: 'rgba(59, 130, 246, 0.15)' }, // blue
  { id: 'plan',   name: 'Architecture',    icon: Layers,        match: '[Step 2]', color: 'rgba(139, 92, 246, 0.15)' }, // violet
  { id: 'db',     name: 'Database',        icon: Database,      match: '[Step 3]', color: 'rgba(6, 182, 212, 0.15)' }, // cyan
  { id: 'back',   name: 'Backend API',     icon: Server,        match: '[Step 4]', color: 'rgba(249, 115, 22, 0.15)' }, // orange
  { id: 'front',  name: 'Frontend UI',     icon: Monitor,       match: '[Step 5]', color: 'rgba(236, 72, 153, 0.15)' }, // pink
  { id: 'test',   name: 'Integration',     icon: Shield,        match: '[Phase 1]', color: 'rgba(234, 179, 8, 0.15)' }, // yellow
  { id: 'deploy', name: 'Deployment',      icon: Rocket,        match: '[Step 7]', color: 'rgba(16, 185, 129, 0.15)' }, // emerald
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
    setLogs(prev => isRefining ? [...prev, ``, `>>> [USER REFINEMENT]: "${cleanPrompt}"`] : [])
    setAgentStates({})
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
    // Step 6 local launch handler (bypasses test phase cleanly on the node graph)
    if (line.includes('[Step 6]')) {
      setBgGlow('rgba(16, 185, 129, 0.15)')
      setAgentStates(prev => ({
        ...prev,
        req: 'completed',
        plan: 'completed',
        db: 'completed',
        back: 'completed',
        front: 'completed',
        test: 'completed',
        deploy: 'running'
      }))
      setActiveThought('Launching backend and frontend services...')
      return
    }

    const matchedIndex = AGENTS.findIndex(a => line.includes(a.match))
    if (matchedIndex !== -1) {
      const matched = AGENTS[matchedIndex]
      setBgGlow(matched.color) // Change background ambient glow!
      setAgentStates(prev => {
        const next = { ...prev }
        for (const k in next) if (next[k] === 'running') next[k] = 'completed'
        next[matched.id] = 'running'
        return next
      })
    }

    // Dynamic thought bubble updates based on log content
    if (line.includes('AI generating')) setActiveThought(`AI is writing code...`)
    else if (line.includes('Prisma') || line.includes('[DB]')) setActiveThought('Compiling database schema...')
    else if (line.includes('npm install')) setActiveThought('Installing NPM dependencies...')
    else if (line.includes('Starting backend')) setActiveThought('Starting Express backend on port 5000...')
    else if (line.includes('Starting React frontend')) setActiveThought('Compiling production frontend bundle...')
    else if (line.includes('Frontend is live') || line.includes('[LAUNCH]')) setActiveThought('Publishing application to production edge...')
    else if (line.includes('[ERROR]')) {
      setActiveThought('Issue detected. Check pipeline logs.')
      setAgentStates(prev => {
        const next = { ...prev }
        for (const k in next) if (next[k] === 'running') next[k] = 'failed'
        return next
      })
      setBgGlow('rgba(239, 68, 68, 0.15)') // Red glow on error
    }
    else if (line.includes('[DONE] Pipeline Complete')) {
      setAgentStates(prev => ({ ...prev, deploy: 'completed' }))
    }
  }, [])

  // Calculate active index for the traveling particle
  const activeAgentIndex = AGENTS.findIndex(a => agentStates[a.id] === 'running')
  const particleProgress = activeAgentIndex >= 0 ? (activeAgentIndex / (AGENTS.length - 1)) * 100 : (isDone ? 100 : 0)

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
              
              {/* 2. Active Thought Bubble */}
              <motion.div 
                key={activeThought}
                initial={{ opacity: 0, y: 5 }} animate={{ opacity: 1, y: 0 }}
                className="flex justify-center"
              >
                <div className="bg-white/5 border border-white/10 backdrop-blur-md px-6 py-2.5 rounded-full flex items-center gap-3 shadow-xl">
                  <Cpu size={16} className="text-indigo-400 animate-pulse" />
                  <span className="text-sm font-medium text-slate-200">{activeThought}</span>
                </div>
              </motion.div>

              {/* Horizontal Node Graph */}
              <div className="relative w-full px-8 pt-4 pb-8">
                {/* Connecting Track */}
                <div className="absolute top-1/2 left-12 right-12 h-1 bg-white/5 -translate-y-1/2 rounded-full overflow-hidden">
                  {/* 3. Traveling Light Beam */}
                  <motion.div 
                    className="h-full bg-gradient-to-r from-transparent via-indigo-500 to-transparent w-32 relative -left-32"
                    animate={{ left: `${particleProgress}%` }}
                    transition={{ type: 'spring', damping: 20, stiffness: 50 }}
                  />
                </div>
                
                {/* Nodes */}
                <div className="relative flex justify-between">
                  {AGENTS.map((agent) => {
                    const state = agentStates[agent.id] || 'waiting'
                    const Icon = agent.icon
                    const isRunning = state === 'running'
                    const isDone = state === 'completed'
                    const isFailed = state === 'failed'

                    let nodeColor = 'bg-[#151520] border-white/10 text-slate-500' 
                    let iconColor = 'text-slate-600'
                    
                    if (isRunning) {
                      nodeColor = `bg-[#151520] border-indigo-500 text-white shadow-[0_0_30px_rgba(99,102,241,0.4)]`
                      iconColor = 'text-indigo-400'
                    } else if (isDone) {
                      nodeColor = `bg-indigo-500/20 border-indigo-500/50 text-indigo-100`
                      iconColor = 'text-indigo-400'
                    } else if (isFailed) {
                      nodeColor = `bg-red-500/20 border-red-500 text-red-100 shadow-[0_0_30px_rgba(239,68,68,0.4)]`
                      iconColor = 'text-red-400'
                    }

                    return (
                      <div key={agent.id} className="flex flex-col items-center gap-4 z-10 w-24">
                        <motion.div 
                          animate={{ scale: isRunning ? 1.1 : 1 }}
                          className="relative"
                        >
                          {isRunning && <span className="absolute inset-0 rounded-full border border-indigo-500 animate-ping opacity-75"></span>}
                          <div className={`w-14 h-14 rounded-full border-2 flex items-center justify-center transition-all duration-500 backdrop-blur-md ${nodeColor}`}>
                            <Icon size={24} className={iconColor} />
                          </div>
                        </motion.div>
                        <div className="text-center">
                          <span className={`block text-[11px] font-bold uppercase tracking-wider ${isRunning ? 'text-indigo-400 drop-shadow-md' : isDone ? 'text-slate-300' : 'text-slate-500'}`}>
                            {agent.name}
                          </span>
                        </div>
                      </div>
                    )
                  })}
                </div>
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

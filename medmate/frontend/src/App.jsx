import { useEffect, useRef, useState } from 'react'

const API_BASE = (import.meta.env.VITE_API_BASE_URL || '').replace(/\/$/, '')

const QUICK_PROMPTS = [
  'I have a mild fever of 100.5 F and sore throat. What should I do?',
  'What emergency red flag symptoms require immediate care?',
  'How can I manage stress and improve sleep hygiene?',
  'Tips for staying hydrated during nausea or diarrhea',
]

export default function App() {
  const [user, setUser] = useState(null)
  const [authMode, setAuthMode] = useState('login')
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [authError, setAuthError] = useState('')

  const [health, setHealth] = useState(null)
  const [messages, setMessages] = useState([])
  const [input, setInput] = useState('')
  const [loading, setLoading] = useState(false)
  const [withVoice, setWithVoice] = useState(false)
  const [imageFile, setImageFile] = useState(null)
  const [imagePreview, setImagePreview] = useState(null)
  const [recording, setRecording] = useState(false)
  const [mediaStatus, setMediaStatus] = useState('')

  const mediaRecorderRef = useRef(null)
  const audioChunksRef = useRef([])
  const feedEndRef = useRef(null)

  useEffect(() => {
    fetch(`${API_BASE}/api/health`)
      .then((r) => r.json())
      .then(setHealth)
      .catch(() => {})

    fetch(`${API_BASE}/api/auth/me`, { credentials: 'include' })
      .then((r) => r.json())
      .then((data) => {
        if (data.authenticated) {
          setUser(data.username)
          loadHistory()
        }
      })
      .catch(() => {})
  }, [])

  useEffect(() => {
    feedEndRef.current?.scrollIntoView({ behavior: 'smooth' })
  }, [messages, loading])

  async function loadHistory() {
    try {
      const res = await fetch(`${API_BASE}/api/history`, { credentials: 'include' })
      if (!res.ok) return
      const data = await res.json()
      const hydrated = []
      for (const item of data.history || []) {
        hydrated.push({ role: 'user', text: item.user_message })
        hydrated.push({
          role: 'bot',
          text: item.bot_response,
          triage: item.triage,
          sources: item.sources,
          agent_steps: item.agent_steps,
        })
      }
      setMessages(hydrated)
    } catch {}
  }

  async function clearHistory() {
    await fetch(`${API_BASE}/api/history`, { method: 'DELETE', credentials: 'include' })
    setMessages([])
  }

  async function handleAuth(e) {
    e.preventDefault()
    setAuthError('')
    const endpoint =
      authMode === 'login' ? `${API_BASE}/api/auth/login` : `${API_BASE}/api/auth/register`
    try {
      const res = await fetch(endpoint, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        credentials: 'include',
        body: JSON.stringify({ username, password }),
      })
      const data = await res.json()
      if (!res.ok) {
        setAuthError(data.error || 'Authentication failed')
        return
      }
      setUser(data.username)
      loadHistory()
    } catch {
      setAuthError('Cannot reach backend server')
    }
  }

  async function handleLogout() {
    await fetch(`${API_BASE}/api/auth/logout`, { method: 'POST', credentials: 'include' })
    setUser(null)
    setMessages([])
  }

  async function sendMessage(textOverride) {
    const rawText = (textOverride ?? input).trim()
    if ((!rawText && !imageFile) || loading) return
    const text =
      rawText ||
      'Please provide a detailed visual and clinical analysis of this uploaded image.'

    const attachedImageUrl = imagePreview
    const attachedFile = imageFile

    setInput('')
    setImageFile(null)
    setImagePreview(null)
    setMediaStatus('')
    setMessages((prev) => [
      ...prev,
      { role: 'user', text, imageUrl: attachedImageUrl },
    ])
    setLoading(true)

    try {
      let res
      if (attachedFile) {
        const formData = new FormData()
        formData.append('message', text)
        formData.append('with_voice', String(withVoice))
        formData.append('image', attachedFile)
        res = await fetch(`${API_BASE}/api/chat`, {
          method: 'POST',
          credentials: 'include',
          body: formData,
        })
      } else {
        res = await fetch(`${API_BASE}/api/chat`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          credentials: 'include',
          body: JSON.stringify({
            message: text,
            with_voice: withVoice,
          }),
        })
      }

      const data = await res.json()
      setMessages((prev) => [
        ...prev,
        {
          role: 'bot',
          text: data.response,
          triage: data.triage,
          sources: data.sources,
          agent_steps: data.agent_steps,
          voice_url: data.voice_url,
        },
      ])
    } catch {
      setMessages((prev) => [
        ...prev,
        { role: 'bot', text: 'Network error communicating with MediMate backend.' },
      ])
    } finally {
      setLoading(false)
    }
  }

  function handleImageUpload(e) {
    const file = e.target.files?.[0]
    e.target.value = ''
    if (!file) return
    setImageFile(file)
    setImagePreview(URL.createObjectURL(file))
    setMediaStatus('')
  }

  async function toggleRecording() {
    if (recording) {
      mediaRecorderRef.current?.stop()
      setRecording(false)
      return
    }
    try {
      setMediaStatus('Requesting microphone access...')
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true })
      const mimeType = MediaRecorder.isTypeSupported('audio/webm')
        ? 'audio/webm'
        : MediaRecorder.isTypeSupported('audio/mp4')
          ? 'audio/mp4'
          : ''
      const recorder = mimeType
        ? new MediaRecorder(stream, { mimeType })
        : new MediaRecorder(stream)

      audioChunksRef.current = []
      recorder.ondataavailable = (ev) => {
        if (ev.data.size > 0) audioChunksRef.current.push(ev.data)
      }
      recorder.onstop = async () => {
        stream.getTracks().forEach((t) => t.stop())
        const ext = mimeType.includes('mp4') ? 'mp4' : 'webm'
        const blob = new Blob(audioChunksRef.current, { type: mimeType || 'audio/webm' })
        if (blob.size === 0) {
          setMediaStatus('No audio captured. Please try speaking again.')
          return
        }
        setMediaStatus('Transcribing voice with Whisper...')
        const formData = new FormData()
        formData.append('audio', blob, `recording.${ext}`)
        try {
          const res = await fetch(`${API_BASE}/api/voice`, {
            method: 'POST',
            credentials: 'include',
            body: formData,
          })
          const data = await res.json()
          if (res.ok && data.text) {
            setMediaStatus('')
            await sendMessage(data.text)
          } else {
            setMediaStatus(data.error || 'Could not transcribe audio. Please speak clearly.')
          }
        } catch {
          setMediaStatus('Voice transcription request failed.')
        }
      }
      mediaRecorderRef.current = recorder
      recorder.start()
      setRecording(true)
      setMediaStatus('Recording... speak now, then click Stop Mic.')
    } catch (err) {
      setMediaStatus(`Microphone error: ${err?.message || 'Permission denied'}`)
    }
  }

  function renderInline(line) {
    const parts = line.split(/(\*\*[^*]+\*\*)/g)
    return parts.map((part, i) =>
      part.startsWith('**') && part.endsWith('**') ? (
        <strong key={i}>{part.slice(2, -2)}</strong>
      ) : (
        <span key={i}>{part}</span>
      )
    )
  }

  function renderFormattedText(text = '') {
    return text.split('\n').map((line, idx) => {
      const trimmed = line.trim()
      if (!trimmed) return <div key={idx} style={{ height: 6 }} />
      if (trimmed.startsWith('### ')) {
        return (
          <div key={idx} className="section-heading">
            {trimmed.slice(4)}
          </div>
        )
      }
      if (trimmed.startsWith('## ')) {
        return (
          <div key={idx} className="section-heading">
            {trimmed.slice(3)}
          </div>
        )
      }
      if (trimmed.startsWith('* ') || trimmed.startsWith('- ')) {
        return (
          <div key={idx} className="bullet-item">
            • {renderInline(trimmed.slice(2))}
          </div>
        )
      }
      if (/^\d+\.\s/.test(trimmed)) {
        return (
          <div key={idx} className="numbered-item">
            {renderInline(trimmed)}
          </div>
        )
      }
      return (
        <div key={idx} style={{ marginTop: 4 }}>
          {renderInline(line)}
        </div>
      )
    })
  }

  function triageClass(urgency = '') {
    if (urgency.startsWith('HIGH')) return 'triage-badge triage-high'
    if (urgency.startsWith('MODERATE')) return 'triage-badge triage-mod'
    return 'triage-badge triage-low'
  }

  if (!user) {
    return (
      <div className="auth-wrapper">
        <div className="auth-container">
          <div className="auth-hero">
            <div>
              <div className="logo-badge">
                <div className="logo-dot">M+</div>
                <span>MediMate AI</span>
              </div>
              <h1>Evidence-Grounded Clinical & Wellness Companion</h1>
              <p>
                Powered by a multi-step Agentic AI pipeline, Transformer RAG embeddings,
                and local LLM synthesis.
              </p>
              <div className="feature-list">
                <div className="feature-item">✓ Automated Triage & Red-Flag Urgency Detection</div>
                <div className="feature-item">✓ SentenceTransformer + FAISS Clinical RAG</div>
                <div className="feature-item">✓ Local Ollama LLM Synthesis & MongoDB History</div>
                <div className="feature-item">✓ Multimodal Voice (Whisper) & Vision (OpenCV)</div>
              </div>
            </div>
            <div style={{ fontSize: '0.78rem', color: 'var(--muted)' }}>
              Informational guidance only · Not a substitute for licensed medical care
            </div>
          </div>

          <form className="auth-form-pane" onSubmit={handleAuth}>
            <h2>{authMode === 'login' ? 'Welcome back' : 'Create your account'}</h2>
            <p className="auth-sub">
              {authMode === 'login'
                ? 'Sign in to access your MediMate clinical assistant'
                : 'Register to save your health consultations securely'}
            </p>
            {authError && <div className="error-banner">{authError}</div>}
            <div className="form-group">
              <label>Username</label>
              <input
                type="text"
                placeholder="Enter username"
                value={username}
                onChange={(e) => setUsername(e.target.value)}
                required
              />
            </div>
            <div className="form-group">
              <label>Password</label>
              <input
                type="password"
                placeholder="Enter password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                required
              />
            </div>
            <button className="btn btn-primary" type="submit">
              {authMode === 'login' ? 'Sign In' : 'Create Account'}
            </button>
            <button
              type="button"
              className="link-btn"
              onClick={() => setAuthMode(authMode === 'login' ? 'register' : 'login')}
            >
              {authMode === 'login'
                ? 'Need an account? Register here'
                : 'Already have an account? Sign in'}
            </button>
          </form>
        </div>
      </div>
    )
  }

  return (
    <div className="workspace">
      <aside className="sidebar">
        <div className="logo-badge">
          <div className="logo-dot">M+</div>
          <span>MediMate AI</span>
        </div>

        <div className="sidebar-card">
          <h4>System Telemetry</h4>
          <div className="telemetry-row">
            <span>RAG Knowledge</span>
            <span className="telemetry-ok">{health?.rag_documents ?? '—'} docs</span>
          </div>
          <div className="telemetry-row">
            <span>Vector Index</span>
            <span className="telemetry-ok">{health?.faiss_enabled ? 'FAISS Ready' : 'Fallback'}</span>
          </div>
          <div className="telemetry-row">
            <span>Local LLM</span>
            <span className="telemetry-ok">{health?.llm_model ?? 'llama3.2'}</span>
          </div>
        </div>

        <div className="sidebar-card">
          <h4>Quick Scenarios</h4>
          {QUICK_PROMPTS.map((q) => (
            <button key={q} className="prompt-btn" onClick={() => sendMessage(q)}>
              {q}
            </button>
          ))}
        </div>

        <div className="sidebar-card">
          <h4>Controls</h4>
          <label className="toggle-row">
            <span>Voice Response (TTS)</span>
            <input
              type="checkbox"
              checked={withVoice}
              onChange={(e) => setWithVoice(e.target.checked)}
            />
          </label>
          <button className="btn btn-danger-ghost" onClick={clearHistory}>
            Clear Chat History
          </button>
        </div>

        <div className="disclaimer">
          <strong>Medical Disclaimer:</strong> MediMate provides evidence-grounded
          informational guidance only. Always consult a qualified healthcare
          professional for diagnosis or emergencies.
        </div>
      </aside>

      <div className="main-pane">
        <header className="topbar">
          <div>
            <div className="topbar-title">Clinical Consultation</div>
            <div className="topbar-sub">Triage Agent → Transformer RAG → Ollama Synthesis</div>
          </div>
          <div className="user-pill">
            <span>Signed in as <strong>{user}</strong></span>
            <button className="btn btn-secondary" onClick={handleLogout}>
              Logout
            </button>
          </div>
        </header>

        <main className="chat-feed">
          {messages.length === 0 && (
            <div className="empty-state">
              <h3>Hello {user}, how can MediMate help today?</h3>
              <p>
                Describe your symptoms, upload an image for visual context, or choose a
                quick scenario from the sidebar. Every response is grounded in our
                Transformer RAG clinical knowledge base.
              </p>
            </div>
          )}

          {messages.map((m, idx) => (
            <div key={idx} className={`msg ${m.role === 'user' ? 'msg-user' : 'msg-bot'}`}>
              {m.role === 'bot' && (
                <div className="msg-header">
                  <div className="bot-identity">
                    <div className="bot-avatar">M+</div>
                    <span>MediMate Clinical AI</span>
                  </div>
                  {m.triage && (
                    <span className={triageClass(m.triage.urgency)} style={{ marginBottom: 0 }}>
                      {m.triage.urgency}
                    </span>
                  )}
                </div>
              )}
              {m.imageUrl && (
                <img
                  src={m.imageUrl}
                  alt="Uploaded medical context"
                  style={{ maxWidth: 240, borderRadius: 12, marginBottom: 10, display: 'block' }}
                />
              )}
              <div>{renderFormattedText(m.text)}</div>

              {m.voice_url && (
                <audio
                  controls
                  src={m.voice_url.startsWith('http') ? m.voice_url : `${API_BASE}${m.voice_url}`}
                  style={{ marginTop: 10, width: '100%' }}
                />
              )}

              {m.sources && m.sources.length > 0 && (
                <div className="sources-row">
                  {m.sources.map((s) => (
                    <span key={s.id} className="source-tag">
                      {s.category}: {s.title} ({s.score})
                    </span>
                  ))}
                </div>
              )}

              {m.agent_steps && m.agent_steps.length > 0 && (
                <details className="agent-details">
                  <summary>Agentic Reasoning Trace ({m.agent_steps.length} steps)</summary>
                  {m.agent_steps.map((st, sIdx) => (
                    <div key={sIdx} className="agent-step">
                      ✓ <strong>{st.agent}</strong> — {st.detail}
                    </div>
                  ))}
                </details>
              )}
            </div>
          ))}

          {loading && (
            <div className="msg msg-bot">
              Running Triage Agent → Transformer RAG Retrieval → Ollama Synthesis...
            </div>
          )}
          <div ref={feedEndRef} />
        </main>

        {mediaStatus && (
          <div className="image-pill">
            <span>{mediaStatus}</span>
          </div>
        )}

        {imageFile && (
          <div className="attach-card">
            <div style={{ display: 'flex', alignItems: 'center', gap: 12 }}>
              {imagePreview && (
                <img src={imagePreview} alt="Preview" className="attach-thumb" />
              )}
              <div>
                <div style={{ fontWeight: 600, color: '#e2e8f0' }}>
                  Image attached: {imageFile.name}
                </div>
                <div style={{ fontSize: '0.78rem', color: 'var(--muted)' }}>
                  Type your symptoms or question below and click Send for a full descriptive analysis.
                </div>
              </div>
            </div>
            <button
              className="link-btn"
              style={{ marginTop: 0 }}
              onClick={() => {
                setImageFile(null)
                setImagePreview(null)
              }}
            >
              Remove
            </button>
          </div>
        )}

        <form
          className="composer"
          onSubmit={(e) => {
            e.preventDefault()
            sendMessage()
          }}
        >
          <label className="btn btn-secondary" style={{ cursor: 'pointer' }}>
            Upload Image
            <input type="file" accept="image/*" hidden onChange={handleImageUpload} />
          </label>
          <button type="button" className="btn btn-secondary" onClick={toggleRecording}>
            {recording ? 'Stop Mic' : 'Voice'}
          </button>
          <input
            type="text"
            placeholder={
              imageFile
                ? 'Describe your symptoms or question about this image, then click Send...'
                : 'Describe your symptoms or ask a health question...'
            }
            value={input}
            onChange={(e) => setInput(e.target.value)}
          />
          <button
            className="btn btn-primary"
            style={{ width: 'auto' }}
            type="submit"
            disabled={loading}
          >
            Send
          </button>
        </form>
      </div>
    </div>
  )
}

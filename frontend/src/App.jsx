/**
 * App.jsx — TaskMaster C2 Dashboard
 * 
 * Three-panel layout:
 *   Left:   Navigation sidebar with connection status
 *   Center: Live agent grid with hardware metrics
 *   Right:  Task console for submitting work and viewing execution log
 * 
 * Connects to the backend via WebSocket for real-time updates.
 * Falls back to REST polling if WebSocket is unavailable.
 */

import { useState, useEffect, useRef, useCallback } from 'react';
import './index.css';

/* ── Configuration ──────────────────────────────────────────── */
const API_BASE = import.meta.env.VITE_API_URL || '';
/* In development, connect WebSocket directly to the backend to bypass
   Vite's proxy which has stability issues with long-lived WS connections.
   In production (nginx), derive WS URL from the page origin since nginx
   handles the /ws/ proxy to the backend container. */
const WS_BASE  = import.meta.env.VITE_WS_URL
  || (typeof window !== 'undefined' && window.location.host !== 'localhost:5173'
    ? `${window.location.protocol === 'https:' ? 'wss:' : 'ws:'}//${window.location.host}`
    : 'ws://127.0.0.1:8000');
const API_KEY  = import.meta.env.VITE_API_KEY || 'changeme-taskmaster-secret';


/* ══════════════════════════════════════════════════════════════
   Agent Card Component
   Shows hardware metrics, models, and skills for a single agent.
   ══════════════════════════════════════════════════════════════ */
const AgentCard = ({ agentId, data }) => {
  const { hardware, os_info, skills, models, timestamp } = data;

  /* Determine if the agent is online (heartbeat within last 30 seconds) */
  const isOnline = timestamp && (new Date() - new Date(timestamp)) < 30000;

  /* Calculate usage percentages for progress bar styling */
  const ramPercent = hardware.ram_total_mb > 0
    ? (hardware.ram_used_mb / hardware.ram_total_mb) * 100 : 0;

  /* Determine progress bar color class based on usage threshold */
  const cpuBarClass = hardware.cpu_percent > 85 ? 'critical'
    : hardware.cpu_percent > 65 ? 'warning' : '';
  const ramBarClass = ramPercent > 85 ? 'critical'
    : ramPercent > 65 ? 'warning' : '';

  return (
    <div className={`agent-card ${isOnline ? '' : 'offline'}`}>
      {/* ── Card Header: Name + OS Badge ──────────────────── */}
      <div className="card-header">
        <div className="agent-identity">
          <div className={`status-dot ${isOnline ? 'online' : ''}`} />
          <span className="agent-name">{agentId}</span>
        </div>
        <span className="agent-os">{os_info}</span>
      </div>

      {/* ── Metrics 2x2 Grid ─────────────────────────────── */}
      <div className="metrics-grid">
        {/* CPU Usage */}
        <div className="metric-box">
          <div className="metric-label">CPU</div>
          <div className="metric-value">{hardware.cpu_percent}%</div>
          <div className="progress-bar">
            <div
              className={`progress-fill ${cpuBarClass}`}
              style={{ width: `${hardware.cpu_percent}%` }}
            />
          </div>
        </div>

        {/* RAM Usage */}
        <div className="metric-box">
          <div className="metric-label">RAM</div>
          <div className="metric-value">
            {(hardware.ram_used_mb / 1024).toFixed(1)} / {(hardware.ram_total_mb / 1024).toFixed(1)} GB
          </div>
          <div className="progress-bar">
            <div
              className={`progress-fill ${ramBarClass}`}
              style={{ width: `${ramPercent}%` }}
            />
          </div>
        </div>

        {/* Disk Free */}
        <div className="metric-box">
          <div className="metric-label">Disk Free</div>
          <div className="metric-value">
            {(hardware.disk_free_mb / 1024).toFixed(1)} GB
          </div>
          <div className="progress-bar">
            <div
              className="progress-fill"
              style={{
                width: `${hardware.disk_total_mb > 0
                  ? (hardware.disk_free_mb / hardware.disk_total_mb) * 100 : 0}%`,
                background: 'linear-gradient(90deg, #10b981, #34d399)'
              }}
            />
          </div>
        </div>

        {/* GPU Status */}
        <div className="metric-box">
          <div className="metric-label">GPU</div>
          {hardware.gpu_available ? (
            <>
              <div className="gpu-badge available">
                ✓ {hardware.gpu_details?.[0]?.name || 'Available'}
              </div>
              {hardware.gpu_details?.[0] && (
                <div style={{ fontSize: '0.65rem', color: 'var(--text-muted)', marginTop: '4px', fontFamily: "'JetBrains Mono', monospace" }}>
                  VRAM: {hardware.gpu_details[0].memoryUsed}MB / {hardware.gpu_details[0].memoryTotal}MB
                  &nbsp;| {hardware.gpu_details[0].load?.toFixed(0)}% load
                </div>
              )}
            </>
          ) : (
            <div className="gpu-badge unavailable">✗ None</div>
          )}
        </div>
      </div>

      {/* ── Skills & Models Tags ─────────────────────────── */}
      <div className="tags-row">
        {skills?.map(skill => (
          <span key={skill} className="tag">{skill}</span>
        ))}
        {models?.map(model => (
          <span key={model} className="tag model">{model}</span>
        ))}
      </div>
    </div>
  );
};


/* ══════════════════════════════════════════════════════════════
   Task Event Component — single line in the task log
   ══════════════════════════════════════════════════════════════ */
const TaskEvent = ({ event }) => {
  const time = new Date(event.timestamp).toLocaleTimeString();
  return (
    <div className="task-event">
      <div className="task-event-header">
        <span className="task-event-id">{event.task_id}</span>
        <span className={`task-event-status ${event.status}`}>{event.status}</span>
        <span className="task-event-time">{time}</span>
      </div>
      <div className="task-event-detail">
        {event.agent_id !== 'none' ? `→ ${event.agent_id}` : ''} {event.detail}
      </div>
    </div>
  );
};


/* ══════════════════════════════════════════════════════════════
   Main App Component
   ══════════════════════════════════════════════════════════════ */
function App() {
  /* ── State ─────────────────────────────────────────────── */
  const [agents, setAgents] = useState({});
  const [systemStatus, setSystemStatus] = useState(null);
  const [taskHistory, setTaskHistory] = useState([]);
  const [connected, setConnected] = useState(false);
  const [activeNav, setActiveNav] = useState('dashboard');

  /* Task form state */
  const [taskPrompt, setTaskPrompt] = useState('');
  const [taskModel, setTaskModel] = useState('');

  /* WebSocket reference to persist across renders */
  const websocketRef = useRef(null);
  const reconnectTimerRef = useRef(null);

  /* ── WebSocket Connection ──────────────────────────────── */
  const connectWebSocket = useCallback(() => {
    /* Clean up any existing connection */
    if (websocketRef.current) {
      websocketRef.current.close();
    }

    const wsUrl = `${WS_BASE}/ws/dashboard?key=${API_KEY}`;
    const socket = new WebSocket(wsUrl);

    socket.onopen = () => {
      console.log('[TaskMaster] WebSocket connected');
      setConnected(true);
    };

    socket.onmessage = (event) => {
      try {
        const message = JSON.parse(event.data);

        /* Handle different message types from the backend */
        switch (message.type) {
          case 'initial_state':
            /* Full state snapshot received on first connect */
            setAgents(message.agents || {});
            setSystemStatus(message.system_status || null);
            setTaskHistory(message.task_history || []);
            break;

          case 'agent_update':
            /* Live heartbeat update — replace entire agent list */
            setAgents(message.agents || {});
            setSystemStatus(message.system_status || null);
            break;

          case 'task_event':
            /* A task was routed, completed, or failed */
            setTaskHistory(prev => [...prev.slice(-99), message]);
            break;

          case 'pong':
            /* Heartbeat response — connection is alive */
            break;

          default:
            console.log('[TaskMaster] Unknown message type:', message.type);
        }
      } catch (error) {
        console.error('[TaskMaster] Failed to parse WebSocket message:', error);
      }
    };

    socket.onclose = () => {
      console.log('[TaskMaster] WebSocket disconnected. Reconnecting in 3s...');
      setConnected(false);
      /* Auto-reconnect after 3 seconds */
      reconnectTimerRef.current = setTimeout(connectWebSocket, 3000);
    };

    socket.onerror = (error) => {
      console.error('[TaskMaster] WebSocket error:', error);
    };

    websocketRef.current = socket;
  }, []);

  /* Connect on mount, clean up on unmount */
  useEffect(() => {
    connectWebSocket();

    /* Send periodic pings to keep the connection alive */
    const pingInterval = setInterval(() => {
      if (websocketRef.current?.readyState === WebSocket.OPEN) {
        websocketRef.current.send('ping');
      }
    }, 15000);

    return () => {
      clearInterval(pingInterval);
      clearTimeout(reconnectTimerRef.current);
      websocketRef.current?.close();
    };
  }, [connectWebSocket]);

  /* ── Task Submission Handler ───────────────────────────── */
  const handleSubmitTask = async () => {
    if (!taskPrompt.trim()) return;

    const taskId = `task-${Date.now().toString(36)}`;
    const payload = {
      task_id: taskId,
      template: 'chat',
      parameters: { prompt: taskPrompt },
      required_skills: ['basic_chat'],
      requires_gpu: false,
      preferred_model: taskModel || null,
    };

    try {
      const response = await fetch(`${API_BASE}/api/task/submit`, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          'X-API-Key': API_KEY,
        },
        body: JSON.stringify(payload),
      });
      const result = await response.json();
      console.log('[TaskMaster] Task submitted:', result);
      setTaskPrompt('');
    } catch (error) {
      console.error('[TaskMaster] Failed to submit task:', error);
    }
  };

  /* ── Computed Values ───────────────────────────────────── */
  const agentCount = Object.keys(agents).length;
  const onlineCount = Object.values(agents).filter(
    a => a.timestamp && (new Date() - new Date(a.timestamp)) < 30000
  ).length;

  /* ── Render ────────────────────────────────────────────── */
  return (
    <div className="app-layout">

      {/* ═══ Left Sidebar ═══ */}
      <nav className="sidebar">
        <div className="sidebar-logo">TaskMaster</div>

        <div className="sidebar-section-label">Monitor</div>
        <div
          className={`nav-item ${activeNav === 'dashboard' ? 'active' : ''}`}
          onClick={() => setActiveNav('dashboard')}
        >
          <span className="nav-icon">📊</span>
          <span>Dashboard</span>
        </div>
        <div
          className={`nav-item ${activeNav === 'agents' ? 'active' : ''}`}
          onClick={() => setActiveNav('agents')}
        >
          <span className="nav-icon">🖥️</span>
          <span>Agents</span>
        </div>

        <div className="sidebar-section-label">Operate</div>
        <div
          className={`nav-item ${activeNav === 'tasks' ? 'active' : ''}`}
          onClick={() => setActiveNav('tasks')}
        >
          <span className="nav-icon">⚡</span>
          <span>Tasks</span>
        </div>
        <div
          className={`nav-item ${activeNav === 'config' ? 'active' : ''}`}
          onClick={() => setActiveNav('config')}
        >
          <span className="nav-icon">⚙️</span>
          <span>Config</span>
        </div>

        <div className="sidebar-section-label">System</div>
        <div
          className={`nav-item ${activeNav === 'settings' ? 'active' : ''}`}
          onClick={() => setActiveNav('settings')}
        >
          <span className="nav-icon">🔧</span>
          <span>Settings</span>
        </div>

        {/* Connection status at the bottom of the sidebar */}
        <div className="connection-status">
          <div className={`connection-dot ${connected ? 'connected' : ''}`} />
          <span>{connected ? 'Live' : 'Reconnecting...'}</span>
        </div>
      </nav>

      {/* ═══ Top Bar ═══ */}
      <header className="top-bar">
        <h2>
          {activeNav === 'dashboard' && 'Cluster Overview'}
          {activeNav === 'agents' && 'Agent Management'}
          {activeNav === 'tasks' && 'Task Queue'}
          {activeNav === 'config' && 'Configuration'}
          {activeNav === 'settings' && 'Settings'}
        </h2>

        {/* Cluster resource summary pills */}
        <div className="cluster-stats">
          <div className="stat-pill">
            <span className="stat-icon">🖥️</span>
            <span className="stat-value">{onlineCount}</span>
            <span>/ {agentCount} agents</span>
          </div>
          {systemStatus && (
            <>
              <div className="stat-pill">
                <span className="stat-icon">🧠</span>
                <span className="stat-value">
                  {((systemStatus.total_ram_mb - systemStatus.used_ram_mb) / 1024).toFixed(1)} GB
                </span>
                <span>free RAM</span>
              </div>
              <div className="stat-pill">
                <span className="stat-icon">🎮</span>
                <span className="stat-value">{systemStatus.total_gpu_count}</span>
                <span>GPUs</span>
              </div>
              <div className="stat-pill">
                <span className="stat-icon">📋</span>
                <span className="stat-value">{systemStatus.pending_tasks}</span>
                <span>queued</span>
              </div>
            </>
          )}
        </div>
      </header>

      {/* ═══ Main Content Area — Agent Grid ═══ */}
      <main className="main-content">
        {agentCount === 0 ? (
          <div className="empty-state">
            <div className="empty-state-icon">📡</div>
            <div className="empty-state-text">
              No agents connected yet. Deploy an agent to a node and it will appear here automatically when it sends its first heartbeat.
            </div>
          </div>
        ) : (
          <div className="agent-grid">
            {Object.entries(agents).map(([id, data]) => (
              <AgentCard key={id} agentId={id} data={data} />
            ))}
          </div>
        )}
      </main>

      {/* ═══ Right Panel — Task Console ═══ */}
      <aside className="right-panel">
        <div className="panel-header">
          <span>Task Console</span>
          <span className="count-badge">{taskHistory.length} events</span>
        </div>

        {/* Task submission form */}
        <div className="task-form">
          <input
            type="text"
            className="task-input"
            placeholder="Model (e.g. llama3)"
            value={taskModel}
            onChange={(e) => setTaskModel(e.target.value)}
          />
          <textarea
            className="task-input"
            placeholder="Enter a prompt to send to the cluster..."
            value={taskPrompt}
            onChange={(e) => setTaskPrompt(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === 'Enter' && !e.shiftKey) {
                e.preventDefault();
                handleSubmitTask();
              }
            }}
          />
          <button className="submit-btn" onClick={handleSubmitTask}>
            ⚡ Submit Task
          </button>
        </div>

        {/* Scrollable task history log */}
        <div className="task-log">
          {taskHistory.length === 0 ? (
            <div className="empty-state" style={{ padding: '2rem' }}>
              <div className="empty-state-text" style={{ fontSize: '0.8rem' }}>
                No task events yet. Submit a task above or wait for agent activity.
              </div>
            </div>
          ) : (
            [...taskHistory].reverse().map((event, index) => (
              <TaskEvent key={`${event.task_id}-${index}`} event={event} />
            ))
          )}
        </div>
      </aside>
    </div>
  );
}

export default App;

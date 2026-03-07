import { useEffect, useMemo, useRef, useState } from 'react';
import axios from 'axios';
import {
  Activity,
  Bot,
  CalendarClock,
  CheckCircle2,
  Link as LinkIcon,
  Mic,
  ShieldAlert,
  StopCircle,
} from 'lucide-react';

const resolvedPort =
  (typeof window !== 'undefined' && window.process?.env?.API_PORT) ||
  (typeof window !== 'undefined' && new URLSearchParams(window.location.search).get('apiPort')) ||
  '5050';
const API_BASE = `http://127.0.0.1:${resolvedPort}/api`;

const initialTransitions = [{ at: new Date().toISOString(), state: 'idle', note: 'UI initialized' }];

function inferProvider(link) {
  if (!link) return 'manual';
  const lower = link.toLowerCase();
  if (lower.includes('meet.google.com')) return 'google';
  if (lower.includes('zoom.us')) return 'zoom';
  if (lower.includes('webex.com')) return 'webex';
  return 'manual';
}

function prettyStatus(status) {
  if (status === 'recording') return 'Connected';
  if (status === 'processing') return 'Processing';
  if (status === 'idle') return 'Idle';
  return status;
}

function extractApiError(err, fallbackMessage) {
  if (err?.response?.data?.error) return String(err.response.data.error);
  if (err?.response?.status) return `${fallbackMessage} (HTTP ${err.response.status})`;

  const message = String(err?.message || '');
  if (message.toLowerCase().includes('network error') || err?.code === 'ECONNREFUSED') {
    return `Backend service unavailable at ${API_BASE}. Check packaged backend logs and relaunch MeeTify.`;
  }
  if (message) return `${fallbackMessage} (${message})`;
  return fallbackMessage;
}

function App() {
  const [status, setStatus] = useState('idle');
  const [meetingId, setMeetingId] = useState(null);
  const [topic, setTopic] = useState('Weekly Sync');
  const [meetingLink, setMeetingLink] = useState('');
  const [error, setError] = useState('');
  const [transcript, setTranscript] = useState('');
  const [summaryText, setSummaryText] = useState('');
  const [transitions, setTransitions] = useState(initialTransitions);
  const [provider, setProvider] = useState('manual');
  const [assistantInput, setAssistantInput] = useState('');
  const [assistantReply, setAssistantReply] = useState('');
  const [assistantLanguage, setAssistantLanguage] = useState('');
  const [assistantLatency, setAssistantLatency] = useState(null);
  const [assistantBusy, setAssistantBusy] = useState(false);
  const [backendConnected, setBackendConnected] = useState(true);
  const [backendRuntimeError, setBackendRuntimeError] = useState('');
  const [startBusy, setStartBusy] = useState(false);

  const lastStatus = useRef(status);
  const pollFailureCount = useRef(0);

  const providerLabel = useMemo(() => {
    if (provider === 'google') return 'Google Meet';
    if (provider === 'zoom') return 'Zoom';
    if (provider === 'webex') return 'Webex';
    return 'Manual';
  }, [provider]);

  const addTransition = (nextState, note) => {
    setTransitions((prev) => [
      {
        at: new Date().toISOString(),
        state: nextState,
        note,
      },
      ...prev,
    ].slice(0, 15));
  };

  useEffect(() => {
    if (lastStatus.current !== status) {
      addTransition(status, `Status changed from ${lastStatus.current} to ${status}`);
      lastStatus.current = status;
    }
  }, [status]);

  useEffect(() => {
    const interval = setInterval(async () => {
      try {
        const [runState, transcriptRes, summaryRes] = await Promise.all([
          axios.get(`${API_BASE}/run-state`),
          axios.get(`${API_BASE}/transcript`),
          axios.get(`${API_BASE}/latest-summary`),
        ]);

        if (runState?.data?.state) {
          pollFailureCount.current = 0;
          setBackendConnected(true);
          setStatus(runState.data.state);
          setMeetingId(runState.data.meeting_id ?? null);
          setBackendRuntimeError(runState?.data?.recording_error || '');
          if (runState.data.meeting_link) {
            setProvider(inferProvider(runState.data.meeting_link));
          }
        }

        setTranscript(transcriptRes?.data?.transcript || '');

        const incomingSummary = summaryRes?.data?.summary?.summary_text || '';
        if (incomingSummary) setSummaryText(incomingSummary);
      } catch (_err) {
        pollFailureCount.current += 1;
        if (pollFailureCount.current >= 3) {
          setBackendConnected(false);
        }
      }
    }, 2000);

    return () => clearInterval(interval);
  }, []);

  const handleStart = async (joinMethod) => {
    setError('');
    setStartBusy(true);
    const selectedProvider = joinMethod === 'link' ? inferProvider(meetingLink) : 'manual';
    setProvider(selectedProvider);

    try {
      const finalTopic = joinMethod === 'link' && meetingLink ? `${topic} (${selectedProvider})` : topic;
      const response = await axios.post(`${API_BASE}/start`, {
        topic: finalTopic,
        join_method: joinMethod,
        meeting_link: joinMethod === 'link' ? meetingLink : null,
      });

      if (response?.data?.meeting_id) {
        setMeetingId(response.data.meeting_id);
        setStatus('recording');
        setSummaryText('');
        addTransition('recording', `${providerLabel} capture started`);
      }
    } catch (err) {
      const message = extractApiError(err, 'Failed to start meeting.');
      setError(message);
      addTransition('error', message);
    } finally {
      setStartBusy(false);
    }
  };

  const handleStop = async () => {
    setError('');
    try {
      setStatus('processing');
      addTransition('processing', 'Stop requested, waiting for backend finalization');
      await axios.post(`${API_BASE}/stop`);
    } catch (err) {
      const message = extractApiError(err, 'Failed to stop meeting.');
      setError(message);
      setStatus('recording');
      addTransition('error', message);
    }
  };

  const handleAssistantAsk = async () => {
    if (!assistantInput.trim()) return;
    setAssistantBusy(true);
    setError('');

    try {
      const payload = {
        text: assistantInput.trim(),
        meeting_context: {
          meeting_id: meetingId,
          topic,
          provider,
          status,
        },
      };
      const response = await axios.post(`${API_BASE}/assistant/query`, payload);
      const result = response?.data?.result || {};
      setAssistantReply(result.response || '');
      setAssistantLanguage(result.language || '');
      setAssistantLatency(result.latency_ms ?? null);
      addTransition('assistant', `Assistant replied in ${result.language || 'unknown'} (${result.latency_ms ?? 0}ms)`);
    } catch (err) {
      const message = extractApiError(err, 'Assistant request failed.');
      setError(message);
      addTransition('assistant_error', message);
    } finally {
      setAssistantBusy(false);
    }
  };

  return (
    <main className="meetify-shell">
      <div className="ambient-glow" />
      <div className="meetify-layout">
        <section className="hero-panel">
          <div>
            <p className="eyebrow">MeeTify Command Center</p>
            <h1 className="hero-title">Meeting Notes That Feel Boardroom Ready</h1>
            <p className="hero-subtitle">
              Capture transcripts, validate decisions, generate minutes, and dispatch summaries with deterministic
              automation.
            </p>
          </div>

          <div className="hero-metrics">
            <div className="metric-card">
              <CalendarClock size={18} />
              <div>
                <p className="metric-label">Current Session</p>
                <p className="metric-value">{meetingId ? `#${meetingId}` : 'Not Running'}</p>
              </div>
            </div>
            <div className="metric-card">
              <Activity size={18} />
              <div>
                <p className="metric-label">Status</p>
                <p className="metric-value" data-testid="status-pill">
                  {prettyStatus(status)}
                </p>
              </div>
            </div>
            <div className="metric-card">
              <Bot size={18} />
              <div>
                <p className="metric-label">Provider</p>
                <p className="metric-value">{providerLabel}</p>
              </div>
            </div>
          </div>
        </section>

        <section className="control-panel">
          <header className="panel-header">
            <h2>Manual Meeting Mode</h2>
            <span className={`status-dot status-${status}`} />
          </header>

          {error && (
            <div className="error-banner" data-testid="error-banner">
              <ShieldAlert size={16} />
              <span>{error}</span>
            </div>
          )}
          {!backendConnected && (
            <div className="error-banner" data-testid="backend-offline-banner">
              <ShieldAlert size={16} />
              <span>Backend is offline or failed to start. API base: {API_BASE}</span>
            </div>
          )}
          {backendRuntimeError && (
            <div className="error-banner" data-testid="backend-runtime-banner">
              <ShieldAlert size={16} />
              <span>{backendRuntimeError}</span>
            </div>
          )}

          <label className="field-label" htmlFor="topic-input">
            Meeting Topic
          </label>
          <input
            id="topic-input"
            data-testid="topic-input"
            className="text-input"
            type="text"
            value={topic}
            onChange={(e) => setTopic(e.target.value)}
            placeholder="Quarterly Planning Review"
          />

          <label className="field-label" htmlFor="link-input">
            Meeting Link
          </label>
          <input
            id="link-input"
            data-testid="meeting-link-input"
            className="text-input"
            type="text"
            value={meetingLink}
            onChange={(e) => setMeetingLink(e.target.value)}
            placeholder="https://meet.google.com/..."
          />

          <div className="provider-pills">
            <span data-testid="provider-chip-google">Google Meet</span>
            <span data-testid="provider-chip-zoom">Zoom</span>
            <span data-testid="provider-chip-webex">Webex</span>
          </div>

          <div className="control-actions">
            <button
              data-testid="start-auto-btn"
              className="btn btn-primary"
              type="button"
              onClick={() => handleStart('auto')}
              disabled={status !== 'idle' || startBusy}
            >
              <Mic size={16} />
              {startBusy ? 'Starting...' : 'Auto-Join'}
            </button>
            <button
              data-testid="join-link-btn"
              className="btn btn-secondary"
              type="button"
              onClick={() => handleStart('link')}
              disabled={status !== 'idle' || !meetingLink.trim() || startBusy}
            >
              <LinkIcon size={16} />
              {startBusy ? 'Starting...' : 'Join Meeting'}
            </button>
            <button
              data-testid="stop-meeting-btn"
              className="btn btn-danger"
              type="button"
              onClick={handleStop}
              disabled={status !== 'recording'}
            >
              <StopCircle size={16} />
              Stop Meeting
            </button>
          </div>
        </section>

        <section className="transcript-panel" data-testid="transcript-panel">
          <header className="panel-header">
            <h2>Live Transcript</h2>
            <span className="badge">{status === 'recording' ? 'LIVE' : 'SYNCED'}</span>
          </header>
          <div className="panel-scroll">
            {transcript ? <pre>{transcript}</pre> : <p className="placeholder">Transcript will appear here.</p>}
          </div>
        </section>

        <section className="summary-panel" data-testid="summary-panel">
          <header className="panel-header">
            <h2>Summary Snapshot</h2>
            <CheckCircle2 size={16} />
          </header>
          <div className="panel-scroll">
            {summaryText ? <p>{summaryText}</p> : <p className="placeholder">Summary is generated after stop.</p>}
          </div>
        </section>

        <section className="assistant-panel" data-testid="assistant-panel">
          <header className="panel-header">
            <h2>Live Assistant</h2>
            <span className="badge">MeetiFy</span>
          </header>
          <div className="assistant-meta">
            <span data-testid="assistant-language">{assistantLanguage ? `Language: ${assistantLanguage}` : 'Language: auto'}</span>
            <span data-testid="assistant-latency">{assistantLatency != null ? `Latency: ${assistantLatency}ms` : 'Latency: --'}</span>
          </div>
          <textarea
            data-testid="assistant-input"
            className="text-input assistant-input"
            value={assistantInput}
            onChange={(e) => setAssistantInput(e.target.value)}
            placeholder="Ask MeetiFy anything about this meeting..."
          />
          <button
            data-testid="assistant-send-btn"
            className="btn btn-primary"
            type="button"
            onClick={handleAssistantAsk}
            disabled={assistantBusy || !assistantInput.trim()}
          >
            {assistantBusy ? 'Thinking...' : 'Ask MeetiFy'}
          </button>
          <div className="panel-scroll assistant-output" data-testid="assistant-response">
            {assistantReply ? <p>{assistantReply}</p> : <p className="placeholder">Assistant reply will appear here.</p>}
          </div>
        </section>

        <section className="timeline-panel" data-testid="transition-log">
          <header className="panel-header">
            <h2>State Transitions</h2>
          </header>
          <div className="panel-scroll">
            <ul>
              {transitions.map((event, index) => (
                <li key={`${event.at}-${index}`}>
                  <span>{new Date(event.at).toLocaleTimeString()}</span>
                  <strong>{event.state}</strong>
                  <em>{event.note}</em>
                </li>
              ))}
            </ul>
          </div>
        </section>
      </div>
    </main>
  );
}

export default App;

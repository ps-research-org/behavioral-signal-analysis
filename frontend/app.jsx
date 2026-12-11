import React, { useEffect, useRef, useState } from 'react';
import { createRoot } from 'react-dom/client';
import './app.css';
import { VideoReview } from './video-review';
import { Overview, Catalog, Experiments } from './pages';

const endpoint = '/api/experiment-session';
const time = seconds => `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, '0')}`;

function Review() {
  const [session, setSession] = useState(null);
  const [selected, select] = useState(0);
  const [drafts, setDrafts] = useState({});
  const [saving, setSaving] = useState(false);
  const [status, setStatus] = useState('');
  const [error, setError] = useState('');
  const video = useRef(null);
  const response = session?.responses[selected];

  useEffect(() => {
    fetch(endpoint).then(result => {
      if (!result.ok) throw new Error();
      return result.json();
    }).then(setSession).catch(() => setError('The synthetic session could not be loaded.'));
  }, []);

  function cue(index) {
    const player = video.current;
    player.pause();
    if (player.readyState) player.currentTime = session.responses[index].start;
    select(index);
    setStatus('');
    setError('');
  }

  async function play() {
    const player = video.current;
    if (!player.readyState) {
      setError('The video is still loading.');
      return;
    }
    player.currentTime = response.start;
    setError('');
    try {
      await player.play();
    } catch (error) {
      if (error.name !== 'AbortError') setError('Playback could not start.');
    }
  }

  const transcript = response && (drafts[response.id] ?? response.correction ?? response.transcript);

  async function save(event) {
    event.preventDefault();
    const id = response.id;
    setSaving(true);
    setError('');
    setStatus('');
    try {
      const result = await fetch(endpoint, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ id, transcript }),
      });
      if (!result.ok) throw new Error();
      setSession(current => ({
        ...current,
        responses: current.responses.map(item => item.id === id
          ? { ...item, correction: transcript } : item),
      }));
      setStatus('Transcript correction saved.');
    } catch {
      setError('Could not save the transcript. Your edit is still here.');
    } finally {
      setSaving(false);
    }
  }

  return <>
    <header>
      <a href="/experiments/deception_pilot_001">← Back to experiment</a>
      <h1>Session review</h1>
      <p>Synthetic session · No participant data</p>
    </header>
    {error && <p role="alert">{error}</p>}
    {!session && !error && <p role="status">Loading session…</p>}
    {session && <div className="workspace">
      <aside aria-label="Responses">
        <h2>Responses</h2>
        {session.responses.map((item, index) => <button key={item.id} type="button"
          aria-pressed={index === selected} disabled={saving} onClick={() => cue(index)}>
          <span>{item.question}</span>
          <small>{time(item.start)}–{time(item.end)}</small>
        </button>)}
      </aside>
      <section aria-labelledby="question">
        <h2 id="question">{response.question}</h2>
        <video ref={video} src={session.video} playsInline preload="metadata" muted
          aria-label="Synthetic session video"
          onLoadedMetadata={() => { video.current.currentTime = response.start; }}
          onTimeUpdate={() => {
            if (video.current.currentTime >= response.end) video.current.pause();
          }} />
        <div className="playback">
          <button type="button" onClick={play}>Play segment</button>
          <button type="button" onClick={() => video.current.pause()}>Pause</button>
          <span>{time(response.start)}–{time(response.end)}</span>
        </div>
        <form onSubmit={save}>
          <label htmlFor="transcript">Response transcript</label>
          <textarea id="transcript" rows="4" maxLength={4000} value={transcript}
            disabled={saving} onChange={event => {
              setDrafts({ ...drafts, [response.id]: event.target.value });
              setStatus('');
            }} />
          <button disabled={saving || transcript === (response.correction ?? response.transcript)}>
            {saving ? 'Saving…' : 'Save correction'}
          </button>
          <span role="status">{status}</span>
        </form>
      </section>
    </div>}
  </>;
}

function App() {
  const path = location.pathname;
  const standalone = path === '/review' && !new URLSearchParams(location.search).has('analysis');
  const section = path === '/review' || path === '/videos' ? '/videos'
    : path.startsWith('/experiments') ? '/experiments' : '/';
  const Page = path === '/review' ? VideoReview : path === '/videos' ? Catalog
    : path === '/experiments/session-review' ? Review : section === '/experiments'
      ? Experiments : Overview;
  return <main className={path === '/review' ? 'wide' : undefined}>
    {!standalone && <nav aria-label="Main navigation">
      {[[ '/', 'Overview'], ['/videos', 'Video Analysis'], ['/experiments', 'Research Experiments']]
        .map(([href, label]) => <a key={href} href={href}
          aria-current={href === section ? 'page' : undefined}>{label}</a>)}
    </nav>}
    <Page />
  </main>;
}

createRoot(document.getElementById('root')).render(<App />);

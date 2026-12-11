import React, { useEffect, useMemo, useRef, useState } from 'react';
import { descriptions, labels, regionsFor } from './signals';
import './video-review.css';

const poseSpecs = [['shoulder_angle_deg', 'Shoulder angle', '°'], ['torso_lean_deg', 'Torso lean', '°']];
const audioSpecs = [
  ['pitch_hz', 'Pitch', ' Hz', '#87d7ca'],
  ['pitch_std_hz', 'Pitch variation', ' Hz', '#83b9ff'],
  ['rms_dbfs', 'Audio level', ' dBFS', '#ffb263'],
  ['words_per_second', 'Words / second', '', '#d6a8ff'],
];
const labelFor = key => labels[key] ?? key;
const interval = (rows, t) => rows.find(row => row.start_ms <= t && t < row.end_ms);
const formatted = (value, unit, empty = '—') => Number.isFinite(value)
  ? value.toFixed(1) + unit : empty;
const eventKey = event => `${event.signal}:${event.start_ms}`;

function upperBound(rows, time, key) {
  let low = 0;
  let high = rows.length;
  while (low < high) {
    const mid = (low + high) >>> 1;
    if (rows[mid][key] <= time) low = mid + 1;
    else high = mid;
  }
  return low;
}

function Info({ label, description }) {
  return <details className="metric-info"><summary aria-label={`About ${label}`}>i</summary>
    <span>{description}</span></details>;
}

function Metric({ label, description, value }) {
  return <div className="metric"><span>{label} <Info label={label} description={description} /></span>
    <strong>{value}</strong></div>;
}

function AudioGraph({ spec, data, t, seek }) {
  const [key, label, unit, color] = spec;
  const canvas = useRef(null);
  const strip = useRef(null);
  const rows = data.acoustic ?? [];
  const start = Math.max(0, t - 6500);
  const end = start + 8000;
  const visible = (data.words ?? []).filter(word => word.end_ms >= start && word.start_ms <= t);
  const latest = visible.at(-1)?.start_ms;
  const [min, max] = useMemo(() => {
    let min = Infinity;
    let max = -Infinity;
    for (const row of rows) {
      if (!Number.isFinite(row[key])) continue;
      min = Math.min(min, row[key]);
      max = Math.max(max, row[key]);
    }
    if (!Number.isFinite(min)) return [0, 1];
    const padding = Math.max((max - min) * 0.08, 0.1);
    return [min - padding, max + padding];
  }, [data, key]);
  useEffect(() => {
    strip.current.scrollLeft = strip.current.scrollWidth;
  }, [latest]);
  useEffect(() => {
    const element = canvas.current;
    function draw() {
      const { clientWidth: w, clientHeight: h } = element;
      if (w <= 50 || !h) return;
      const ratio = window.devicePixelRatio || 1;
      const width = Math.round(w * ratio);
      const height = Math.round(h * ratio);
      if (element.width !== width || element.height !== height) {
        element.width = width;
        element.height = height;
      }
      const ctx = element.getContext('2d');
      if (!ctx) return;
      ctx.setTransform(ratio, 0, 0, ratio, 0, 0);
      ctx.clearRect(0, 0, w, h);
      const left = 43, right = w - 7, top = 10, bottom = h - 22;
      const x = time => left + (time - start) / 8000 * (right - left);
      const y = value => bottom - (value - min) / (max - min) * (bottom - top);
      ctx.font = '10px system-ui';
      ctx.textBaseline = 'middle';
      ctx.fillStyle = '#a2a9b6';
      ctx.textAlign = 'right';
      for (const value of [min, (min + max) / 2, max]) {
        ctx.strokeStyle = '#303844';
        ctx.beginPath();
        ctx.moveTo(left, y(value));
        ctx.lineTo(right, y(value));
        ctx.stroke();
        ctx.fillText(value.toFixed(1), left - 4, y(value));
      }
      ctx.save();
      ctx.beginPath();
      ctx.rect(left, top, right - left, bottom - top);
      ctx.clip();
      ctx.strokeStyle = color;
      ctx.lineWidth = 1.7;
      ctx.beginPath();
      let previous = null;
      for (const row of rows) {
        if (row.end_ms <= start) continue;
        if (row.start_ms > t) break;
        const value = row[key];
        if (!Number.isFinite(value)) { previous = null; continue; }
        if (previous !== null && Math.abs(previous - row.start_ms) < 2) {
          ctx.lineTo(x(Math.max(start, row.start_ms)), y(value));
        } else {
          ctx.moveTo(x(Math.max(start, row.start_ms)), y(value));
        }
        ctx.lineTo(x(Math.min(t, row.end_ms)), y(value));
        previous = row.end_ms;
      }
      ctx.stroke();
      ctx.restore();
      ctx.strokeStyle = '#f4f5f7';
      ctx.lineWidth = 1;
      ctx.setLineDash([3, 3]);
      ctx.beginPath();
      ctx.moveTo(x(t), top);
      ctx.lineTo(x(t), bottom);
      ctx.stroke();
      ctx.setLineDash([]);
      ctx.textAlign = 'left';
      ctx.fillText(`${(start / 1000).toFixed(1)}s`, left, h - 7);
      ctx.textAlign = 'right';
      ctx.fillText(`${(end / 1000).toFixed(1)}s`, right, h - 7);
    }
    draw();
    const observer = new ResizeObserver(draw);
    observer.observe(element);
    return () => observer.disconnect();
  }, [key, color, min, max, rows, start, end, t]);
  return <article className="audio-card">
    <Metric label={label} description={descriptions[key]} value={formatted(interval(rows, t)?.[key], unit)} />
    <canvas ref={canvas} aria-label={`${label} over playback time`} />
    <div ref={strip} className="word-strip" aria-label={`${label} synchronized transcript`}>
      {visible.map((word, index) => <button type="button" key={`${word.start_ms}:${index}`}
        className={word.start_ms <= t && t < word.end_ms ? 'current' : undefined}
        onClick={() => seek(word.start_ms / 1000)}>{word.text.trim()}</button>)}
    </div>
  </article>;
}

function EventCard({ event, seek }) {
  const speech = event.speech_context;
  return <article className="feed-item">
    <div><button className="event-jump" onClick={() =>
      seek(speech ? speech.start_ms / 1000 : Math.max(0, event.start_ms / 1000 - 5), true)}>
      {labelFor(event.signal)}</button>{' '}
      <Info label={labelFor(event.signal)} description={descriptions[event.signal] ?? 'Candidate model interval.'} />
    </div>
    <p>{(event.start_ms / 1000).toFixed(2)} s · duration {event.duration_seconds.toFixed(2)} s</p>
    <p>Peak signal {Math.round(event.peak_score * 100)} / 100 · {event.peak_category}</p>
    <p>{speech ? `${speech.text} · ${speech.gap_seconds.toFixed(2)}s before onset` : 'No transcript available'}</p>
    {event.blink_count > 1 && <p>{event.blink_count} closures in sequence</p>}
  </article>;
}

function Player({ data, source, hosted }) {
  const video = useRef(null);
  const lastTime = useRef(null);
  const hasStarted = useRef(false);
  const timeout = useRef(null);
  const generation = useRef(0);
  const [time, setTime] = useState(null);
  const [feed, setFeed] = useState([]);
  const [highlight, setHighlight] = useState(null);
  const [mediaError, setMediaError] = useState(false);
  const [aspectRatio, setAspectRatio] = useState(null);
  const events = data.events;
  const t = (time ?? 0) * 1000;
  const eventEnd = time === null ? 0 : upperBound(events, t, 'start_ms');
  const counts = useMemo(() => {
    const result = new Map();
    for (let i = 0; i < eventEnd; i++) {
      const key = events[i].signal;
      result.set(key, (result.get(key) ?? 0) + 1);
    }
    return result;
  }, [events, eventEnd]);
  const signals = useMemo(() => [...new Set([...Object.keys(labels), ...events.map(e => e.signal)])], [events]);
  const poses = data.body_pose ?? [];
  const coverage = useMemo(() => Object.fromEntries(poseSpecs.map(([key]) => [
    key, poses.length ? Math.round(100 * poses.filter(pose => Number.isFinite(pose[key])).length / poses.length) : 0,
  ])), [data]);
  const latestPose = poses[upperBound(poses, t, 'timestamp_ms') - 1];
  const pose = time !== null && latestPose && t - latestPose.timestamp_ms < 300 ? latestPose : {};
  const frames = data.frames;
  const frameIndex = upperBound(frames, time ?? 0, 't');
  const next = frames[frameIndex], previous = frames[frameIndex - 1];
  const frame = next && previous
    ? (next.t - time < time - previous.t ? next : previous) : next ?? previous;
  const bounds = frame?.bounds;
  const segment = time !== null && interval(data.transcript ?? [], t);
  useEffect(() => () => clearTimeout(timeout.current), []);

  function update(seeking = false) {
    if (!hasStarted.current) return;
    const seconds = video.current.currentTime;
    const ms = seconds * 1000;
    const previous = lastTime.current;
    lastTime.current = seconds;
    setTime(seconds);
    const active = seeking || previous === null;
    const end = upperBound(events, ms, 'start_ms');
    const triggered = active
      ? events.slice(0, end).filter(event => event.end_ms >= ms)
      : events.slice(upperBound(events, previous * 1000, 'start_ms'), end);
    if (triggered.length) {
      const ranked = [...triggered].sort((a, b) => b.peak_score - a.peak_score);
      setFeed(current => {
        const known = new Set(current.map(eventKey));
        return [...ranked.filter(event => !known.has(eventKey(event))), ...current];
      });
      clearTimeout(timeout.current);
      generation.current += 1;
      setHighlight({ event: ranked[0], generation: generation.current });
      timeout.current = setTimeout(() => setHighlight(null), 2000);
    } else if (seeking) {
      clearTimeout(timeout.current);
      setHighlight(null);
    }
  }

  function seek(seconds, play = false) {
    video.current.currentTime = seconds;
    if (play) video.current.play().catch(() => {});
  }

  return <>
    <header>{hosted && <a href="/videos">← Video Analysis</a>}<h1>{data.video_file}</h1>
      <p>{data.subject_name}</p></header>
    <div className="video-review">
      <section className="video-panel">
        <div className="metric-grid" aria-label="Detection counts">
          <Metric label="Total detections" value={eventEnd}
            description="Number of candidate intervals whose start time has passed. Overlapping signals count separately." />
          {signals.map(key => <Metric key={key} label={labelFor(key)}
            description={descriptions[key] ?? 'Candidate interval from a model measurement.'}
            value={counts.get(key) ?? 0} />)}
        </div>
        <div className="metric-grid posture" aria-label="Posture measurements">
          {poseSpecs.map(([key, label, unit]) => <Metric key={key} label={label}
            description={`${descriptions[key]} Available in ${coverage[key]}% of sampled pose frames.`}
            value={formatted(pose[key], unit, 'Not visible')} />)}
        </div>
        <div className="video-stage" style={aspectRatio ? { aspectRatio, maxWidth: `calc((100vh - 180px) * ${aspectRatio})` } : undefined}>
          <video ref={video} controls playsInline preload="metadata" src={source}
            onLoadedMetadata={event => {
              const { videoWidth, videoHeight } = event.currentTarget;
              if (videoWidth && videoHeight) setAspectRatio(videoWidth / videoHeight);
            }}
            onError={() => setMediaError(true)}
            onTimeUpdate={() => { if (!video.current.seeking) update(); }}
            onSeeked={() => update(true)}
            onPlay={() => { hasStarted.current = true; update(); }} />
          {bounds && highlight && <div className="overlay" aria-hidden="true" key={highlight.generation}>
            {regionsFor(highlight.event.signal, bounds).map((rect, index) =>
              <div key={index} className="face-shade" style={Object.fromEntries(
                Object.entries(rect).map(([side, value]) => [side, `${value}%`]))} />)}
          </div>}
        </div>
        {mediaError && <p role="alert">The source video could not be played.</p>}
        <div className="subtitle">{segment?.text}</div>
        <h2>Audio measurements</h2>
        <div className="audio-grid">{audioSpecs.map(spec =>
          <AudioGraph key={spec[0]} spec={spec} data={data} t={t} seek={seek} />)}</div>
        <p className="muted">Click a word to seek to its timestamp. Graphs follow an eight-second
          playback window. Transcript timing is approximate.</p>
        <p className="muted">{time === null ? 'Ready to play' : !frame?.face
          ? 'No face tracked at this moment' : highlight
            ? `Showing ${labelFor(highlight.event.signal)} briefly`
            : 'Face tracked · waiting for next candidate signal'}</p>
      </section>
      <aside className="event-feed" aria-label="Signal event stream">
        <h2>Signal event stream</h2>
        {feed.map(event => <EventCard key={eventKey(event)} event={event} seek={seek} />)}
      </aside>
    </div>
  </>;
}

export function VideoReview() {
  const id = new URLSearchParams(location.search).get('analysis');
  const query = id ? `?analysis=${encodeURIComponent(id)}` : '';
  const [data, setData] = useState(null);
  const [error, setError] = useState(false);
  useEffect(() => {
    const controller = new AbortController();
    fetch(`/api/data${query}`, { signal: controller.signal }).then(response => {
      if (!response.ok) throw new Error();
      return response.json();
    }).then(setData).catch(error => {
      if (error.name !== 'AbortError') setError(true);
    });
    return () => controller.abort();
  }, [query]);
  if (error) return <p role="alert">The selected analysis or source video is unavailable.</p>;
  if (!data) return <p role="status">Loading analysis…</p>;
  return <Player data={data} source={`/video${query}`} hosted={Boolean(id)} />;
}

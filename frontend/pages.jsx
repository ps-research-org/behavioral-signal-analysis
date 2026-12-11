import React, { useEffect, useState } from 'react';

function useData(path) {
  const [value, setValue] = useState(null);
  const [error, setError] = useState(false);
  useEffect(() => {
    const controller = new AbortController();
    fetch(path, { signal: controller.signal }).then(response => {
      if (!response.ok) throw new Error();
      return response.json();
    }).then(setValue).catch(error => {
      if (error.name !== 'AbortError') setError(true);
    });
    return () => controller.abort();
  }, [path]);
  return [value, error];
}

function Loading({ error }) {
  return error ? <p role="alert">The data could not be loaded.</p> : <p role="status">Loading…</p>;
}

export function Overview() {
  return <>
    <header><h1>Behavioral Signal Review</h1>
      <p>Explore facial activity, body movement, and speech in recorded interviews.</p>
    </header>
    <div className="page-grid">
      <section><h2><a href="/videos">Video Analysis</a></h2>
        <p>Review detections, posture measurements, speech, and audio on a synchronized timeline.</p>
      </section>
      <section><h2><a href="/experiments">Research Experiments</a></h2>
        <p>Explore the protocol and methods behind the controlled behavioral pilot.</p>
      </section>
    </div>
    <section className="method"><h2>How measurements are generated</h2>
      <p>Frame-level face and pose estimates provide facial movement, gaze, and posture measurements.
        Audio analysis estimates vocal features and aligns transcript timing with playback.</p>
      <p>Recording quality, camera angle, cognitive effort, and individual habits can affect these
        estimates. A detection alone cannot establish deception.</p>
    </section>
  </>;
}

export function Catalog() {
  const [videos, error] = useData('/api/catalog');
  const groups = new Map();
  for (const video of videos ?? []) {
    if (!groups.has(video.subject)) groups.set(video.subject, []);
    groups.get(video.subject).push(video);
  }
  return <>
    <header><h1>Video Analysis</h1></header>
    {!videos && <Loading error={error} />}
    {videos?.length === 0 && <section><h2>No analyzed videos available</h2>
      <p>Add source recordings and their processed analysis files to the configured data directory.</p>
    </section>}
    <div className="page-grid">{[...groups].map(([subject, entries]) =>
      <section key={subject}><h2>{subject}</h2><ul>{entries.map(video =>
        <li key={video.id}><a href={`/review?analysis=${video.id}`}>{video.title}</a></li>)}</ul>
      </section>)}</div>
  </>;
}

export function Experiments() {
  const [pilot, error] = useData('/api/experiments');
  if (!pilot) return <Loading error={error} />;
  const path = `/experiments/${pilot.id}`;
  if (location.pathname !== path) return <>
    <header><h1>Research Experiments</h1></header>
    <section>
      <h2><a href={path}>{pilot.title}</a></h2>
      <p>A single-participant pilot comparing truthful, intentionally deceptive, and cognitively
        demanding responses.</p>
      <dl><dt>Status</dt><dd>{pilot.status}</dd><dt>Recording sessions</dt>
        <dd>0 of {pilot.sessions} planned</dd><dt>Observations</dt>
        <dd>0 of {pilot.sessions * pilot.questions_per_category * 5} planned</dd>
        <dt>Algorithm</dt><dd>{pilot.version}</dd><dt>Date initiated</dt>
        <dd>{pilot.initiated ?? 'Pending'}</dd></dl>
    </section>
  </>;
  return <>
    <header><a href="/experiments">← Research Experiments</a><h1>{pilot.title}</h1>
      <p>Single-participant exploratory pilot</p></header>
    <div className="page-grid">
      <section><h2>Experimental design</h2><p>Three externally recorded interviews in randomized
        order cover personal facts, preferences, autobiographical memory, emotionally engaging
        topics, and cognitive load. Each interview starts with a neutral baseline.</p></section>
      <section><h2>Research hypotheses</h2><ul>
        <li>H0. Scores do not reliably distinguish deliberate falsehoods from truthful responses.</li>
        <li>H1. Deliberately false responses show greater behavioral deviation.</li>
        <li>H2. Deliberately false responses have longer response latency.</li>
        <li>H3. Cognitive effort increases deviation without intentional deception.</li>
        <li>H4. Differences seen in the deceptive session also appear in the mixed session.</li>
      </ul></section>
      <section><h2>Methodology</h2><p>The truthful session establishes the calibration baseline.
        The mixed session is the primary evaluation set. The draft score averages absolute
        standardized deviations across at least {pilot.minimum_features} features. Its
        experimental threshold is {pilot.threshold}.</p><p>One participant and one recording per
        condition limit generalization and leave session effects entangled with response conditions.</p>
      </section>
      <section><h2>Recording Sessions</h2><p>No pilot recordings have been imported.</p>
        {pilot.synthetic_review && <a href="/experiments/session-review">Open synthetic session review</a>}
      </section>
      <section><h2>Results</h2><p>Pending data collection and evaluation.</p></section>
      <section><h2>Conclusions</h2><p>Pending researcher interpretation.</p></section>
    </div>
  </>;
}

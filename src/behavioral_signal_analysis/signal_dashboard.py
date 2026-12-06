"""Serve a local video with synchronized signal activity and event highlights."""

from __future__ import annotations

import argparse
from hashlib import sha256
import json
import mimetypes
import os
import sys
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

import pyarrow.parquet as pq


PROJECT_ROOT = Path(__file__).resolve().parents[2]
DATA_ROOT = Path(os.environ.get('BSA_DATA_DIR', str(PROJECT_ROOT / 'data'))).expanduser()
PROCESSED_SUBJECTS_DIR = DATA_ROOT / "processed" / "subjects"
SOURCE_VIDEO_DIR = DATA_ROOT / "source_videos"
SIGNALS = ("jaw_open", "mouth_smile", "mouth_frown", "brow_down", "eye_blink", "eye_squint", "brow_raise", "brow_asymmetry", "lip_press", "lip_pucker", "mouth_corner", "jaw_lateral", "nose_wrinkle")


PAGE = r"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Behavioral Signal Review</title>
  <style>
    :root { color-scheme: dark; --bg:#101217; --panel:#191d25; --line:#2b303a; --muted:#a2a9b6; --accent:#87d7ca; --orange:#ffb263; }
    * { box-sizing:border-box; }
    body { margin:0; background:var(--bg); color:#f4f5f7; font:14px/1.45 -apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif; }
    header { display:flex; align-items:center; justify-content:space-between; gap:20px; padding:18px 24px; border-bottom:1px solid var(--line); }
    h1 { margin:0; font-size:19px; font-weight:650; }
    .filename { color:var(--muted); margin-top:3px; overflow-wrap:anywhere; }
    .detection-stats { display:flex; gap:8px; align-items:stretch; margin-bottom:10px; }
    .stat-total { flex:0 0 112px; padding:9px 10px; border:1px solid #35514e; background:#1b2928; border-radius:10px; }
    .stat-kicker { color:var(--accent); font-size:11px; text-transform:uppercase; letter-spacing:.06em; }
    #detection-total { font-size:32px; font-weight:700; line-height:1.2; font-variant-numeric:tabular-nums; }
    #detection-types { display:grid; grid-template-columns:repeat(auto-fit,minmax(106px,1fr)); gap:5px; flex:1; min-width:0; }
    .stat-type { display:flex; align-items:center; justify-content:space-between; gap:5px; padding:5px 7px; background:#202630; border:1px solid var(--line); border-radius:8px; font-size:11px; line-height:1.2; }
    .stat-type strong { color:var(--accent); font-size:15px; font-variant-numeric:tabular-nums; }
    .stat-label { display:flex; align-items:center; gap:4px; min-width:0; }
    .info-button { border:1px solid #647184; background:transparent; color:#b7c4d3; border-radius:50%; width:16px; height:16px; flex:0 0 16px; font:600 11px/14px system-ui; padding:0; cursor:pointer; text-align:center; }
    .info-button:hover,.info-button:focus-visible { color:#fff; border-color:var(--accent); }
    #info-tooltip { position:fixed; z-index:100; max-width:min(300px,calc(100vw - 20px)); background:#242d39; color:#f3f5f9; border:1px solid #536174; border-radius:8px; padding:10px 12px; font-size:12px; box-shadow:0 8px 24px #0008; }
    .audio-section { margin:10px 0; }
    .audio-section h2 { font-size:15px; margin:0 0 8px; }
    .audio-grid { display:grid; grid-template-columns:repeat(2,minmax(0,1fr)); gap:8px; }
    .audio-card { background:#171c24; border:1px solid var(--line); border-radius:9px; padding:9px; min-width:0; }
    .audio-card-head { display:flex; justify-content:space-between; align-items:center; gap:8px; font-size:12px; font-weight:600; }
    .audio-card-head strong { font-size:16px; color:var(--accent); font-variant-numeric:tabular-nums; }
    .audio-card canvas { display:block; width:100%; height:105px; }
    .word-strip { display:flex; align-items:center; gap:6px; min-height:34px; overflow-x:auto; white-space:nowrap; padding:7px 6px; border-top:1px solid var(--line); scrollbar-width:thin; }
    .word-strip button { flex:0 0 auto; border:0; border-radius:4px; background:transparent; color:#d9dfe8; font:inherit; font-size:12px; line-height:1.4; padding:2px 3px; cursor:pointer; }
    .word-strip button.current { color:#0b2420; background:var(--accent); font-weight:650; }
    .word-strip button:hover { text-decoration:underline; }
    .word-strip:empty::after { content:'Waiting for speech'; color:var(--muted); font-size:11px; }
    main { display:grid; grid-template-columns:minmax(0,1fr) 350px; gap:18px; padding:18px; max-width:1700px; margin:auto; }
    .panel { background:var(--panel); border:1px solid var(--line); border-radius:14px; overflow:hidden; }
    .video-panel { padding:14px; }
    .video-stage { position:relative; width:100%; background:#050608; border-radius:9px; overflow:hidden; }
    video { display:block; width:100%; max-height:calc(100vh - 220px); background:#050608; }
    #overlay { position:absolute; inset:0; pointer-events:none; overflow:hidden; }
    .face-shade { position:absolute; border-radius:50%; background:rgba(28,255,86,.48); mix-blend-mode:screen; filter:blur(4px); box-shadow:0 0 18px rgba(28,255,86,.32); animation:shade-pop 2s ease-out forwards; }
    @keyframes shade-pop { 0% { opacity:0; } 12% { opacity:.95; } 58% { opacity:.72; } 100% { opacity:0; } }
    .live-status { min-height:28px; color:var(--muted); padding:9px 2px 0; }
    .note { color:var(--muted); font-size:12px; padding:10px 2px 0; }
    aside { display:flex; flex-direction:column; min-height:0; max-height:calc(100vh - 105px); }
    .aside-head { padding:15px 16px 12px; border-bottom:1px solid var(--line); }
    .aside-head h2 { margin:0; font-size:16px; }
    .aside-head p { margin:5px 0 0; color:var(--muted); font-size:12px; }
    #event-feed { overflow:auto; padding:8px; }
    .feed-item { border:1px solid #303641; border-radius:10px; padding:11px 12px; margin:6px 0; background:#1d222b; animation:feed-in .18s ease-out; }
    .feed-item:first-child { border-color:#3c6650; background:#1c2823; }
    @keyframes feed-in { from { opacity:0; transform:translateY(-5px); } to { opacity:1; transform:translateY(0); } }
    .feed-name { font-weight:650; }
    .feed-time,.feed-meta { color:var(--muted); font-size:12px; margin-top:4px; }
    .empty { padding:18px 8px; color:var(--muted); }
    .loading { padding:30px; color:var(--muted); }
    @media (max-width:900px) { main { grid-template-columns:1fr; } aside { max-height:55vh; } header { padding:14px; } }
    @media (max-width:540px) { .detection-stats { flex-direction:column; } .stat-total { flex:auto; } .audio-grid { grid-template-columns:1fr; } }
  </style>
</head>
<body>
  <header>
      <div><h1>Behavioral Signal Review</h1><div id="filename" class="filename">Loading local analysis…</div></div>
  </header>
  <main>
    <section class="panel video-panel">
      <div class="detection-stats" aria-label="Detections through current video position">
        <div class="stat-total"><div class="stat-kicker stat-label">Total detections <span id="total-info"></span></div><div id="detection-total">0</div></div>
        <div id="detection-types"></div>
      </div>
      <div class="detection-stats" aria-label="Current posture measurements">
        <div class="stat-total"><div class="stat-kicker">Posture</div></div>
        <div id="measurement-stats" style="display:grid;grid-template-columns:repeat(auto-fit,minmax(130px,1fr));gap:6px;flex:1"></div>
      </div>
      <div class="video-stage">
        <video id="video" controls playsinline preload="metadata" src="/video"></video>
      </div>
      <div id="subtitle" class="live-status" style="font-size:18px;text-align:center;min-height:56px"></div>
      <section class="audio-section" aria-label="Synchronized audio graphs">
        <h2>Audio measurements</h2>
        <div id="audio-graphs" class="audio-grid"></div>
        <div class="note">Each graph and word strip follows the same eight-second playback window. The current spoken word is highlighted; click any word to seek to its timestamp. Audio values are measured in one-second windows.</div>
      </section>
      <div id="live-status" class="live-status">Loading frame signals…</div>
      <div class="note">Counts include candidate intervals whose onset has passed. Candidate events are model observations; transcript timing is approximate.</div>
    </section>
    <aside class="panel">
      <div class="aside-head"><h2>Signal event stream</h2><p>Newest detections appear first; earlier events move down.</p></div>
      <div id="event-feed"></div>
    </aside>
  </main>
  <div id="info-tooltip" role="tooltip" hidden></div>
  <script>
    const labels = {jaw_open:'Jaw opening',mouth_smile:'Lip corners raised',mouth_frown:'Lip corners lowered',brow_down:'Brow lowering',rapid_blinks:'Rapid blink sequence',prolonged_eye_closure:'Prolonged eye closure',eye_squint:'Eye squint',brow_raise:'Brow raise',brow_asymmetry:'Asymmetric brow movement',lip_press:'Lip compression',lip_pucker:'Lip pursing',mouth_corner:'Mouth corner movement',jaw_lateral:'Lateral jaw movement',nose_wrinkle:'Nose wrinkle',gaze_left:'Estimated gaze left',gaze_right:'Estimated gaze right',gaze_up:'Estimated gaze up',gaze_down:'Estimated gaze down',rapid_gaze_shift:'Rapid eye-direction shift',head_turn_left:'Head turn (screen left)',head_turn_right:'Head turn (screen right)',head_pitch_up:'Head raised',head_pitch_down:'Head lowered',head_tilt_left:'Head tilt (screen left)',head_tilt_right:'Head tilt (screen right)'};
    Object.assign(labels,{head_nod:'Head nod',head_shake:'Head shake',camera_facing_gaze:'Camera-facing gaze',sustained_gaze:'Sustained gaze'});
    const descriptions={
      jaw_open:'Jaw opening movement inferred from the jaw-open blendshape.',mouth_smile:'Upward movement of one or both lip corners; not an emotion label.',mouth_frown:'Downward movement of one or both lip corners.',brow_down:'Brow lowering relative to the clip baseline.',rapid_blinks:'Sequence of at least three brief eye closures separated by no more than 750 ms.',prolonged_eye_closure:'Eye closure lasting at least 500 ms.',eye_squint:'Narrowing of one or both eyes estimated by the eye-squint channels.',brow_raise:'Raising of the inner or outer eyebrow region.',brow_asymmetry:'Difference between left and right outer brow scores.',lip_press:'Sustained bilateral lip compression candidate, with open-jaw frames excluded.',lip_pucker:'Sustained lip pursing or protrusion candidate.',mouth_corner:'Lateral lip-corner movement or dimpling candidate.',jaw_lateral:'Sideways jaw movement estimated by the jaw channels.',nose_wrinkle:'Nose/upper cheek wrinkling inferred from the nose-sneer channels.',gaze_left:'Estimated eye direction toward the person’s left, relative to the head.',gaze_right:'Estimated eye direction toward the person’s right, relative to the head.',gaze_up:'Estimated upward eye direction relative to the head.',gaze_down:'Estimated downward eye direction relative to the head.',rapid_gaze_shift:'A rapid change in eye-direction model scores; not a calibrated saccade measurement.',head_turn_left:'Approximate yaw change toward screen left compared with the clip median.',head_turn_right:'Approximate yaw change toward screen right compared with the clip median.',head_pitch_up:'Approximate upward head orientation change compared with the clip median.',head_pitch_down:'Approximate downward head orientation change compared with the clip median.',head_tilt_left:'Approximate side tilt toward screen left relative to the clip median.',head_tilt_right:'Approximate side tilt toward screen right relative to the clip median.',head_nod:'A substantial pitch excursion followed by a return in the opposite direction. Candidate movement, not agreement.',head_shake:'A substantial yaw excursion followed by a return in the opposite direction. Candidate movement, not disagreement.',camera_facing_gaze:'Near-frontal head orientation and low directional eye scores for at least 650 ms. This is an estimate of facing the camera, not confirmed eye contact.',sustained_gaze:'A directional gaze candidate lasting at least 1.5 seconds. Its direction is recorded in the event card.',
      shoulder_angle_deg:'Angle of the visible shoulder line relative to horizontal in the image, in degrees.',torso_lean_deg:'Angle of the shoulder-to-hip midpoint line relative to vertical in the image. Requires both shoulders and both hips visible; cropped hips make the measurement unavailable.',pitch_hz:'Mean fundamental frequency (F0) of voiced audio in a one-second window, in hertz.',pitch_std_hz:'Standard deviation of voiced fundamental frequency within the one-second audio window, in hertz.',rms_dbfs:'RMS amplitude relative to digital full scale; affected by microphone level and recording conditions.',words_per_second:'Number of timestamped transcribed words ending in the one-second audio window, divided by window duration.'
    };
    function infoButton(label,description){
      const button=document.createElement('button');button.type='button';button.className='info-button';button.textContent='i';button.setAttribute('aria-label',`About ${label}`);button.title=description;
      button.addEventListener('click',(event)=>{
        event.stopPropagation();const tip=document.getElementById('info-tooltip');
        if(!tip.hidden&&tip.dataset.label===label){tip.hidden=true;return;}
        tip.textContent=description;tip.dataset.label=label;tip.hidden=false;const rect=button.getBoundingClientRect();
        tip.style.left=`${Math.max(10,Math.min(rect.left,window.innerWidth-tip.offsetWidth-10))}px`;
        tip.style.top=`${rect.bottom+tip.offsetHeight+10<window.innerHeight?rect.bottom+6:Math.max(10,rect.top-tip.offsetHeight-6)}px`;
      });return button;
    }
    document.addEventListener('click',()=>{document.getElementById('info-tooltip').hidden=true;});
    document.addEventListener('keydown',e=>{if(e.key==='Escape')document.getElementById('info-tooltip').hidden=true;});
    const video = document.getElementById('video');
    const overlay = document.getElementById('overlay');
    const eventFeed = document.getElementById('event-feed');
    const totalEl = document.getElementById('detection-total');
    const typeStats = document.getElementById('detection-types');
    const countElements = new Map();
    const measurementElements = new Map();
    const poseSpecs = [['shoulder_angle_deg','Shoulder angle','°'],['torso_lean_deg','Torso lean','°']];
    const audioSpecs = [['pitch_hz','Pitch',' Hz','#87d7ca'],['pitch_std_hz','Pitch variation',' Hz','#83b9ff'],['rms_dbfs','Audio level',' dBFS','#ffb263'],['words_per_second','Words / second','','#d6a8ff']];
    const audioGraphs = new Map();
    function initMeasurements() {
      const container=document.getElementById('measurement-stats');
      for (const [key,label,unit] of poseSpecs) {
        const card=document.createElement('div');card.className='stat-type';
        const title=document.createElement('span');title.className='stat-label';title.textContent=label;
        const poses=data.body_pose||[],coverage=poses.length?Math.round(100*poses.filter(p=>Number.isFinite(p[key])).length/poses.length):0;
        title.append(infoButton(label,`${descriptions[key]} Available in ${coverage}% of sampled pose frames in this clip.`));
        const value=document.createElement('strong');value.textContent='—';
        card.append(title,value);container.append(card);measurementElements.set(key,{value,unit});
      }
      const graphs=document.getElementById('audio-graphs');
      for(const [key,label,unit,color] of audioSpecs){
        const card=document.createElement('article'); card.className='audio-card';
        const header=document.createElement('div');header.className='audio-card-head';
        const title=document.createElement('span');title.className='stat-label';title.textContent=label;title.append(infoButton(label,descriptions[key]));
        const value=document.createElement('strong');value.textContent='—';
        const canvas=document.createElement('canvas');canvas.setAttribute('aria-label',`${label} with spoken words over time`);
        const strip=document.createElement('div');strip.className='word-strip';strip.setAttribute('aria-label',`${label} synchronized transcript`);
        header.append(title,value);card.append(header,canvas,strip);graphs.append(card);
        const values=(data.acoustic||[]).map(r=>r[key]).filter(Number.isFinite);
        const min=values.length?Math.min(...values):0,max=values.length?Math.max(...values):1;
        const padding=Math.max((max-min)*.08,.1);
        audioGraphs.set(key,{canvas,strip,value,unit,color,min:min-padding,max:max+padding,wordSignature:'',activeWord:null});
      }
    }
    function drawAudioGraph(key,graph,t){
      const {canvas,color,min,max}=graph;
      const ratio=window.devicePixelRatio||1,w=canvas.clientWidth,h=canvas.clientHeight;
      if(!w||!h)return;
      if(canvas.width!==Math.round(w*ratio)||canvas.height!==Math.round(h*ratio)){canvas.width=Math.round(w*ratio);canvas.height=Math.round(h*ratio);}
      const ctx=canvas.getContext('2d');ctx.setTransform(ratio,0,0,ratio,0,0);ctx.clearRect(0,0,w,h);
      const left=43,right=w-7,top=10,bottom=h-22,span=8000,start=Math.max(0,t-6500),end=start+span;
      const x=ms=>left+(ms-start)/span*(right-left),y=v=>bottom-(v-min)/(max-min)*(bottom-top);
      ctx.font='10px -apple-system, BlinkMacSystemFont, sans-serif';ctx.textBaseline='middle';
      for(let i=0;i<3;i++){
        const v=min+(max-min)*i/2,py=y(v);ctx.strokeStyle='#303844';ctx.beginPath();ctx.moveTo(left,py);ctx.lineTo(right,py);ctx.stroke();
        ctx.fillStyle='#a2a9b6';ctx.textAlign='right';ctx.fillText(v.toFixed(1),left-4,py);
      }
      ctx.save();ctx.beginPath();ctx.rect(left,top,right-left,bottom-top);ctx.clip();ctx.strokeStyle=color;ctx.lineWidth=1.7;ctx.beginPath();
      let previous=null;
      for(const r of (data.acoustic||[])){
        if(r.end_ms<=start)continue;if(r.start_ms>t||r.start_ms>end)break;
        const v=r[key];if(!Number.isFinite(v)){previous=null;continue;}
        const a=x(Math.max(start,r.start_ms)),b=x(Math.min(t,end,r.end_ms)),py=y(v);
        if(previous!==null&&Math.abs(previous-r.start_ms)<2){ctx.lineTo(a,py);}else ctx.moveTo(a,py);
        ctx.lineTo(b,py);previous=r.end_ms;
      }
      ctx.stroke();ctx.restore();
      const playX=x(t);ctx.strokeStyle='#f4f5f7';ctx.setLineDash([3,3]);ctx.beginPath();ctx.moveTo(playX,top);ctx.lineTo(playX,bottom);ctx.stroke();ctx.setLineDash([]);
      ctx.fillStyle='#a2a9b6';ctx.textAlign='left';ctx.fillText(`${(start/1000).toFixed(1)}s`,left,h-7);ctx.textAlign='right';ctx.fillText(`${(end/1000).toFixed(1)}s`,right,h-7);
      updateWordStrip(graph,start,t);
    }
    function updateWordStrip(graph,start,t){
      const visible=(data.words||[]).map((word,index)=>({word,index})).filter(({word})=>word.end_ms>=start&&word.start_ms<=t);
      const signature=visible.map(({index})=>index).join(',');
      if(signature!==graph.wordSignature){
        graph.wordSignature=signature;graph.strip.replaceChildren();graph.activeWord=null;
        for(const {word,index} of visible){
          const button=document.createElement('button');button.type='button';button.textContent=word.text.trim();button.dataset.wordIndex=index;
          button.title=`${(word.start_ms/1000).toFixed(2)}s`;button.addEventListener('click',()=>{video.currentTime=word.start_ms/1000;});graph.strip.appendChild(button);
        }
        graph.strip.scrollLeft=graph.strip.scrollWidth;
      }
      const active=visible.find(({word})=>word.start_ms<=t&&t<word.end_ms)?.index ?? null;
      if(active!==graph.activeWord){
        graph.activeWord=active;
        for(const button of graph.strip.children)button.classList.toggle('current',Number(button.dataset.wordIndex)===active);
      }
    }
    function updateMeasurements(seconds) {
      const t=seconds*1000;
      const audio=(data.acoustic||[]).find(r=>r.start_ms<=t && t<r.end_ms) || {};
      const poses=data.body_pose||[];
      let lo=0,hi=poses.length;
      while(lo<hi){const mid=(lo+hi)>>1;if(poses[mid].timestamp_ms<=t)lo=mid+1;else hi=mid;}
      const pose=lo && t-poses[lo-1].timestamp_ms<300 ? poses[lo-1] : {};
      for(const [key,entry] of measurementElements){const v=audio[key] ?? pose[key];entry.value.textContent=Number.isFinite(v)?v.toFixed(1)+entry.unit:'Not visible';}
      for(const [key,graph] of audioGraphs){const v=audio[key];graph.value.textContent=Number.isFinite(v)?v.toFixed(1)+graph.unit:'—';drawAudioGraph(key,graph,t);}
    }
    const liveStatus = document.getElementById('live-status');
    let data = null;
    let playbackStarted = false;
    function initStats() {
      for (const signal of [...new Set([...Object.keys(labels), ...data.events.map(e=>e.signal)])]) {
        const card=document.createElement('div'); card.className='stat-type';
        const label=document.createElement('span'); label.className='stat-label'; label.textContent=labels[signal] || signal;
        label.append(infoButton(labels[signal]||signal,descriptions[signal]||'Candidate interval from a model measurement.'));
        const value=document.createElement('strong'); value.textContent='0';
        card.append(label,value); typeStats.appendChild(card); countElements.set(signal,value);
      }
    }
    function updateStats(seconds) {
      const counts=new Map(); let total=0;
      for (const event of data.events) {
        if (event.start_ms > seconds*1000) break;
        total++; counts.set(event.signal,(counts.get(event.signal)||0)+1);
      }
      totalEl.textContent=String(total);
      for(const [signal,value] of countElements) value.textContent=String(counts.get(signal)||0);
    }
    let frameIndex = 0;
    const seenEvents = new Set();
    let overlaySignature = '';
    let shadeElements = [];
    let popupGeneration = 0;
    let lastPlaybackTime = null;
    let currentDetection = null;
    let popupTimer = null;
    const POPUP_DURATION_MS = 2000;

    function nearestFrame(seconds) {
      const frames = data.frames;
      let low = 0, high = frames.length - 1;
      while (low < high) {
        const mid = Math.floor((low + high) / 2);
        if (frames[mid].t < seconds) low = mid + 1; else high = mid;
      }
      if (low > 0 && Math.abs(frames[low - 1].t - seconds) < Math.abs(frames[low].t - seconds)) low--;
      return low;
    }

    function regionsFor(signal, bounds) {
      const zones = {
        jaw_open:[[.38,.65,.24,.13]],
        mouth_smile:[[.25,.58,.20,.12],[.55,.58,.20,.12]],
        mouth_frown:[[.25,.58,.20,.12],[.55,.58,.20,.12]],
        brow_down:[[.27,.18,.46,.11]],
        eye_blink:[[.25,.34,.20,.11],[.55,.34,.20,.11]]
      };
      return (zones[signal] || [[.25,.25,.5,.2]]).map(([x,y,w,h]) => ({
        left:(bounds.x+x*bounds.w)*100,
        top:(bounds.y+y*bounds.h)*100,
        width:w*bounds.w*100,
        height:h*bounds.h*100
      }));
    }

    function renderOverlay(frame, event) {
      if (!overlay) return;
      const signature = event ? `${event.signal}:${event.start_ms}:${popupGeneration}` : '';
      if (signature !== overlaySignature) {
        overlay.replaceChildren();
        shadeElements = [];
        overlaySignature = signature;
      }
      if (!frame || !frame.bounds || !event) {
        overlay.replaceChildren();
        shadeElements = [];
        return;
      }
      const regions = regionsFor(event.signal, frame.bounds);
      if (shadeElements.length !== regions.length) {
        overlay.replaceChildren();
        shadeElements = regions.map(() => {
          const shade = document.createElement('div');
          shade.className = 'face-shade';
          overlay.appendChild(shade);
          return shade;
        });
      }
      regions.forEach((rect,index) => {
        const shade = shadeElements[index];
        shade.style.left = `${rect.left}%`; shade.style.top = `${rect.top}%`;
        shade.style.width = `${rect.width}%`; shade.style.height = `${rect.height}%`;
      });
    }

    function addToEventFeed(event) {
      const key = `${event.signal}:${event.start_ms}`;
      if (seenEvents.has(key)) return;
      seenEvents.add(key);
      const item = document.createElement('article'); item.className='feed-item';
      const name = document.createElement('div'); name.className='feed-name stat-label'; name.textContent=labels[event.signal] || event.signal;
      name.append(infoButton(labels[event.signal]||event.signal,descriptions[event.signal]||'Candidate interval from a model measurement.'));
      const time = document.createElement('div'); time.className='feed-time'; time.textContent=`${(event.start_ms/1000).toFixed(2)} s · duration ${event.duration_seconds.toFixed(2)} s`;
      const meta = document.createElement('div'); meta.className='feed-meta'; meta.textContent=`Peak signal ${Math.round(event.peak_score*100)} / 100 · ${event.peak_category}`;
      item.append(name,time,meta);
      const context = document.createElement('div'); context.className='feed-meta';
      const speech = event.speech_context;
      context.textContent = speech ? `${speech.text} · ${speech.gap_seconds.toFixed(2)}s before onset` : 'No transcript available';
      item.append(context);
      if (event.blink_count > 1) { const count = document.createElement('div'); count.className='feed-meta'; count.textContent=`${event.blink_count} closures in sequence`; item.append(count); }
      item.style.cursor='pointer';
      item.addEventListener('click',()=>{video.currentTime=speech ? speech.start_ms/1000 : Math.max(0,event.start_ms/1000-5); video.play();});
      const placeholder = eventFeed.querySelector('.empty');
      if (placeholder) placeholder.remove();
      eventFeed.prepend(item);
      eventFeed.scrollTop = 0;
    }

    function showDetection(event) {
      currentDetection = event;
      popupGeneration++;
      addToEventFeed(event);
      if (popupTimer) clearTimeout(popupTimer);
      popupTimer = setTimeout(()=>{
        if (currentDetection !== event) return;
        clearHighlight();
      }, POPUP_DURATION_MS);
    }

    function clearHighlight() {
      currentDetection = null;
      if (popupTimer) clearTimeout(popupTimer);
      popupTimer = null;
      renderOverlay(data.frames[frameIndex], null);
      liveStatus.textContent=data.frames[frameIndex].face
        ? 'Face tracked · waiting for next candidate signal'
        : 'No face tracked at this moment';
    }

    function updateAt(seconds, wasSeek=false) {
      if (!data || !data.frames.length) return;
      if (!playbackStarted) { liveStatus.textContent = 'Ready to play'; return; }
      frameIndex = nearestFrame(seconds);
      const frame = data.frames[frameIndex];
      updateStats(seconds);
      updateMeasurements(seconds);
      const segment = (data.transcript || []).find(s => seconds*1000 >= s.start_ms && seconds*1000 < s.end_ms);
      document.getElementById('subtitle').textContent = segment ? segment.text : '';

      const previousTime = lastPlaybackTime;
      const isSeek = wasSeek || (previousTime !== null && Math.abs(seconds - previousTime) > 0.75);
      let triggered = [];
      if (isSeek) {
        triggered = data.events.filter(e => seconds >= e.start_ms/1000 && seconds <= e.end_ms/1000);
      } else if (previousTime === null) {
        triggered = data.events.filter(e => e.start_ms/1000 <= seconds && e.end_ms/1000 >= seconds);
      } else if (seconds >= previousTime) {
        triggered = data.events.filter(e => e.start_ms/1000 > previousTime && e.start_ms/1000 <= seconds);
      }
      if (triggered.length) {
        triggered.sort((a,b)=>b.peak_score-a.peak_score);
        triggered.reverse().forEach(showDetection);
      } else if (isSeek) {
        clearHighlight();
      }
      lastPlaybackTime = seconds;

      if (!frame.face) liveStatus.textContent = 'No face tracked at this moment';
      else if (currentDetection) liveStatus.textContent = `Showing ${labels[currentDetection.signal] || currentDetection.signal} briefly`;
      else liveStatus.textContent = 'Face tracked · waiting for next candidate signal';
      renderOverlay(frame, currentDetection);
    }

    fetch('/api/data').then(response=>{ if(!response.ok) throw new Error('Could not load analysis data'); return response.json(); }).then(payload=>{
      data=payload;
      document.getElementById('total-info').append(infoButton('Total detections','Number of candidate intervals whose start time has passed. Overlapping signal types are counted separately; these are model observations.'));
      initStats();
      initMeasurements();
      document.getElementById('filename').textContent=`${data.subject_name} · ${data.video_file}`;
      video.addEventListener('timeupdate',()=>updateAt(video.currentTime));
      video.addEventListener('seeking',()=>updateAt(video.currentTime,true));
      video.addEventListener('seeked',()=>updateAt(video.currentTime,true));
      video.addEventListener('loadedmetadata',()=>updateAt(video.currentTime,true));
      video.addEventListener('play',()=>{
        playbackStarted=true;
        updateAt(video.currentTime);
        const draw=()=>{ if(video.paused || video.ended) return; updateAt(video.currentTime); requestAnimationFrame(draw); };
        requestAnimationFrame(draw);
      });
      if (!video.paused) { playbackStarted=true; updateAt(video.currentTime); }
      else liveStatus.textContent='Ready to play';
    }).catch(error=>{ eventFeed.textContent=`Unable to load the local analysis: ${error.message}`; liveStatus.textContent=''; });
  </script>
</body>
</html>"""


def _face_bounds(rows: list[dict]) -> dict[int, dict[str, float]]:
    bounds = {}
    for row in rows:
        points = row["face_landmarks"] or []
        if not points:
            continue
        xs = [min(1.0, max(0.0, float(point["x"]))) for point in points]
        ys = [min(1.0, max(0.0, float(point["y"]))) for point in points]
        left, right = min(xs), max(xs)
        top, bottom = min(ys), max(ys)
        bounds[int(row["frame_index"])] = {
            "x": left,
            "y": top,
            "w": max(0.0, right - left),
            "h": max(0.0, bottom - top),
        }
    return bounds


def _sha256_file(path: Path) -> str:
    digest = sha256()
    with path.open("rb") as file_handle:
        for chunk in iter(lambda: file_handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def load_dashboard_data(frame_signal_path: Path) -> tuple[dict, Path]:
    event_path = frame_signal_path.parent / "candidate_events.parquet"
    if not event_path.is_file():
        raise FileNotFoundError(f"Could not find matching candidate events file: {event_path}")

    signal_rows = pq.read_table(frame_signal_path).to_pylist()
    if not signal_rows:
        raise ValueError(f"The frame signal file has no rows: {frame_signal_path}")
    video_file = signal_rows[0]["video_file"]
    video_sha256 = signal_rows[0]["video_sha256"]
    subject_id = signal_rows[0].get("subject_id") or f"subject-{signal_rows[0]['subject_slug']}"
    subject_name = signal_rows[0]["subject_name"]
    subject_slug = signal_rows[0]["subject_slug"]
    video_id = signal_rows[0]["video_id"]
    if Path(video_file).name != video_file:
        raise ValueError("The analysis file contains an invalid video filename.")
    source_root = SOURCE_VIDEO_DIR.resolve(strict=True)
    video_matches = [
        path.resolve(strict=True)
        for path in SOURCE_VIDEO_DIR.rglob(video_file)
        if path.is_file()
    ]
    video_path = next(
        (
            path
            for path in video_matches
            if path.is_relative_to(source_root) and _sha256_file(path) == video_sha256
        ),
        None,
    )
    if video_path is None:
        raise FileNotFoundError(
            f"Could not find the matching source video '{video_file}' under {SOURCE_VIDEO_DIR}."
        )

    video_output_dir = frame_signal_path.parents[2]
    transcript, words = [], []
    for candidate in sorted((video_output_dir / 'audio').glob('*/manifest.json'), key=lambda p: p.stat().st_mtime, reverse=True):
        manifest = json.loads(candidate.read_text())
        if manifest.get('video_sha256') == video_sha256:
            transcript = pq.read_table(candidate.parent / 'transcript.parquet').to_pylist()
            words = pq.read_table(candidate.parent / 'words.parquet').to_pylist()
            break
    def latest_measurements(stage, filename, columns):
        for candidate in sorted((video_output_dir / stage).glob('*/manifest.json'), key=lambda p:p.stat().st_mtime, reverse=True):
            manifest=json.loads(candidate.read_text())
            if manifest.get('video_sha256')==video_sha256:
                return pq.read_table(candidate.parent / filename, columns=columns).to_pylist()
        return []
    acoustic=latest_measurements('acoustic','acoustic_features.parquet', ['start_ms','end_ms','pitch_hz','pitch_std_hz','rms_dbfs','words_per_second'])
    body_pose=latest_measurements('body_pose','pose_landmarks.parquet', ['timestamp_ms','shoulder_angle_deg','torso_lean_deg','left_wrist_speed','right_wrist_speed'])
    frames = []
    for row in signal_rows:
        frame_index = int(row["frame_index"])
        frames.append(
            {
                "t": int(row["timestamp_ms"]) / 1000,
                "face": bool(row["face_detected"]),
                "signals": {
                    signal: row.get(f"{signal}_score_smoothed")
                    for signal in SIGNALS
                },
            }
        )
    events = pq.read_table(event_path).to_pylist()
    events = [event for event in events if event['signal'] != 'eye_blink']
    events.sort(key=lambda event: (event["start_ms"], event["signal"]))
    from .speech_context import preceding_speech
    for event in events:
        event['speech_context'] = preceding_speech(words, event['start_ms'])
    data = {
        "video_file": video_file,
        "subject_id": subject_id,
        "subject_name": subject_name,
        "subject_slug": subject_slug,
        "video_id": video_id,
        "frames": frames,
        "events": events,
        "transcript": transcript,
        "words": words,
        "acoustic": acoustic,
        "body_pose": body_pose,
    }
    return data, video_path


class _DashboardHandler(BaseHTTPRequestHandler):
    page = PAGE
    payload: bytes
    video_path: Path

    def do_GET(self) -> None:
        route = urlparse(self.path).path
        if route == "/":
            body = self.page.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        elif route == "/api/data":
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(self.payload)))
            self.end_headers()
            self.wfile.write(self.payload)
        elif route == "/video":
            self._send_video(include_body=True)
        elif route == "/favicon.ico":
            self.send_response(204)
            self.end_headers()
        else:
            self.send_error(404)

    def do_HEAD(self) -> None:
        if urlparse(self.path).path == "/video":
            self._send_video(include_body=False)
        else:
            self.send_error(404)

    def _send_video(self, *, include_body: bool) -> None:
        size = self.video_path.stat().st_size
        range_header = self.headers.get("Range")
        start, end = 0, size - 1
        status = 200
        if range_header:
            try:
                unit, byte_range = range_header.split("=", 1)
                if unit != "bytes":
                    raise ValueError
                first, last = byte_range.split("-", 1)
                if first:
                    start = int(first)
                    end = min(size - 1, int(last)) if last else size - 1
                else:
                    suffix_length = int(last)
                    start = max(0, size - suffix_length)
                if start > end or start >= size:
                    raise ValueError
                status = 206
            except ValueError:
                self.send_response(416)
                self.send_header("Content-Range", f"bytes */{size}")
                self.end_headers()
                return

        length = end - start + 1
        content_type = mimetypes.guess_type(self.video_path.name)[0] or "application/octet-stream"
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Cache-Control", "private, no-store")
        self.send_header("Content-Length", str(length))
        if status == 206:
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        self.end_headers()
        if include_body:
            try:
                with self.video_path.open("rb") as video_file:
                    video_file.seek(start)
                    remaining = length
                    while remaining:
                        chunk = video_file.read(min(1024 * 1024, remaining))
                        if not chunk:
                            break
                        self.wfile.write(chunk)
                        remaining -= len(chunk)
            except (BrokenPipeError, ConnectionResetError):
                # Browsers may cancel a range request when they start seeking or preload another range.
                return

    def log_message(self, format_string: str, *args: object) -> None:
        print(f"[{self.log_date_time_string()}] {format_string % args}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Review a local video with synchronized signal overlays.")
    parser.add_argument("--port", type=int, default=8765, help="Local web server port (default: 8765).")
    parser.add_argument("--no-browser", action="store_true", help="Do not open a browser automatically.")
    parser.add_argument("--analysis", type=Path, help="Select a specific frame_signals.parquet file.")
    arguments = parser.parse_args()

    frame_files = sorted(
        PROCESSED_SUBJECTS_DIR.rglob("frame_signals.parquet"),
        key=lambda path: path.stat().st_mtime,
        reverse=True,
    )
    if not frame_files and arguments.analysis is None:
        raise FileNotFoundError(
            f"No frame signal outputs found in {PROCESSED_SUBJECTS_DIR}. Run src/notebooks/video_analysis.py first."
        )
    payload, video_path = load_dashboard_data(arguments.analysis or frame_files[0])
    _DashboardHandler.payload = json.dumps(payload, separators=(",", ":")).encode("utf-8")
    _DashboardHandler.video_path = video_path

    address = ("127.0.0.1", arguments.port)
    server = ThreadingHTTPServer(address, _DashboardHandler)
    url = f"http://127.0.0.1:{arguments.port}/"
    print(f"Reviewing: {payload['video_file']}", flush=True)
    print(f"Signal intervals: {len(payload['events'])}", flush=True)
    print(f"Open {url} in your browser. Press Ctrl+C here to stop the dashboard.", flush=True)
    if not arguments.no_browser:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopping the local signal activity dashboard.")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()

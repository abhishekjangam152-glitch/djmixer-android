"""
DJMixer — local web app.  Run:  python app.py   then open http://localhost:5050
"""
import json
import os
import sys
import time
import shutil
import threading
import uuid
import webbrowser

print("DJMixer starting...", flush=True)
print("Loading the audio engine (the first start can take up to a minute)...", flush=True)

from flask import Flask, jsonify, request, send_file, render_template_string

import engine
import brain

print("Audio engine loaded.", flush=True)

BASE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(os.environ.get("DJMIXER_HOME") or BASE, "output")
UPLOADS = os.path.join(OUT, "uploads")
os.makedirs(UPLOADS, exist_ok=True)

app = Flask(__name__)
JOBS = {}

PAGE = r"""
<!doctype html><html><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>DJMixer</title>
<link rel="manifest" href="/manifest.json"><meta name="theme-color" content="#0d0d12">
<link rel="icon" href="/icon.svg"><link rel="apple-touch-icon" href="/icon-192.png">
<style>
:root{--bg:#0d0d12;--card:#17171f;--card2:#1d1d27;--line:#2a2a36;--txt:#ececf1;--mut:#9a9aab;--acc:#ff3d7f;--acc2:#7c5cff;--blue:#3fa9ff}
*{box-sizing:border-box}body{margin:0;font-family:Segoe UI,system-ui,sans-serif;background:var(--bg);color:var(--txt)}
.wrap{max-width:1100px;margin:0 auto;padding:26px 18px 90px}
h1{margin:0 0 4px;font-size:28px}h1 span{color:var(--acc)}
.sub{color:var(--mut);margin-bottom:20px}
.card{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:18px;margin-bottom:16px}
h3{margin:0 0 12px;font-size:15px;color:var(--mut);font-weight:600;letter-spacing:.3px}
label{display:block;font-size:12.5px;color:var(--mut);margin:0 0 6px}
textarea,select,input{width:100%;background:#0f0f15;border:1px solid var(--line);color:var(--txt);border-radius:10px;padding:9px 10px;font:inherit;font-size:14px}
textarea{min-height:110px;resize:vertical}
.grid{display:grid;grid-template-columns:repeat(4,1fr);gap:12px}.g3{grid-template-columns:repeat(3,1fr)}.g2{grid-template-columns:2fr 1fr}
.tabs{display:flex;gap:8px;margin-bottom:14px;flex-wrap:wrap}.tab{padding:8px 14px;border-radius:20px;border:1px solid var(--line);cursor:pointer;color:var(--mut);user-select:none}
.tab.on{background:var(--acc2);border-color:var(--acc2);color:#fff}
.big{display:flex;gap:0;margin-bottom:0}.big .bt{flex:1;text-align:center;padding:14px;cursor:pointer;font-weight:700;font-size:16px;border:1px solid var(--line);background:var(--card);color:var(--mut)}
.big .bt:first-child{border-radius:14px 0 0 0}.big .bt:last-child{border-radius:0 14px 0 0}
.big .bt.on{background:var(--card2);color:#fff;border-bottom-color:var(--card2)}
.panel{background:var(--card2);border:1px solid var(--line);border-top:0;border-radius:0 0 14px 14px;padding:18px;margin-bottom:16px}
.chips{display:flex;flex-wrap:wrap;gap:8px}
.chip{padding:7px 12px;border-radius:18px;border:1px solid var(--line);cursor:pointer;font-size:13.5px;color:var(--mut);user-select:none;background:#121219}
.chip.on{background:#3a1f4d;border-color:var(--acc2);color:#fff}
.chip.all.on{background:#1f3a4d;border-color:var(--blue)}
.btns{display:flex;gap:10px;flex-wrap:wrap;margin-top:16px}
button{border:0;border-radius:10px;padding:11px 17px;font-weight:600;cursor:pointer;font-size:14.5px}
.go{background:var(--acc);color:#fff}.alt{background:#2a2a38;color:var(--txt)}.blue{background:#1f4d6d;color:#fff}
button:disabled{opacity:.5;cursor:wait}
.sm{padding:5px 10px;font-size:12.5px;border-radius:8px}
#log{white-space:pre-wrap;font-family:Consolas,monospace;font-size:12px;color:var(--mut);max-height:220px;overflow:auto}
table{width:100%;border-collapse:collapse;font-size:14px}th,td{text-align:left;padding:8px 6px;border-bottom:1px solid var(--line)}
th{color:var(--mut);font-weight:500;font-size:12px}
.pill{font-size:11px;padding:2px 8px;border-radius:10px;background:#262633;white-space:nowrap}
.blend{background:#1f4d3a}.echo{background:#4d3a1f}.soft,.fade{background:#4d1f33}.cut{background:#4d1f1f}.clash{color:#ff8a8a}
pre.guide{white-space:pre-wrap;font-size:13px;line-height:1.5}
audio{width:100%;margin:8px 0}a.dl{color:var(--acc)}
.hide{display:none!important}
.hint{color:var(--mut);font-size:13px;margin:2px 0 12px}
.song{background:#121219;border:1px solid var(--line);border-radius:12px;padding:12px;margin-bottom:10px}
.song.off{opacity:.4}
.shead{display:flex;align-items:center;gap:8px;flex-wrap:wrap;margin-bottom:8px}
.shead .t{font-weight:600;flex:1;min-width:180px}
.tag{font-size:11.5px;padding:2px 8px;border-radius:9px;background:#262633;color:var(--mut)}
canvas.wf{width:100%;height:78px;display:block;border-radius:8px;background:#0b0b10;cursor:crosshair}
.secs{display:flex;flex-wrap:wrap;gap:6px;margin:8px 0}
.sec{font-size:12px;padding:4px 9px;border-radius:8px;cursor:pointer;border:1px solid var(--line);user-select:none}
.sec.on{outline:2px solid #fff}
.ctl{display:grid;grid-template-columns:90px 90px 80px 1.2fr 1.6fr 1fr;gap:10px;align-items:end}
.ctl input,.ctl select{padding:7px 8px;font-size:13px}
.bar{position:fixed;left:0;right:0;bottom:0;background:#14141c;border-top:1px solid var(--line);padding:10px 18px;display:flex;gap:12px;align-items:center;justify-content:center;flex-wrap:wrap;z-index:5}
.bar b{color:#fff}
.ex{font-size:12.5px;padding:5px 10px;border-radius:14px;background:#1f1f2b;border:1px solid var(--line);cursor:pointer;color:var(--mut)}
.ex:hover{color:#fff}
#vibe{min-height:84px;font-size:15px}
.bstat{font-size:12.5px;color:var(--mut);margin-top:10px}
.bbox{background:#13131b;border:1px solid var(--line);border-radius:12px;padding:14px;margin-bottom:14px}
.why{font-size:13px;color:var(--mut);margin:2px 0 0 0}
.rate button{margin-right:6px}
.srow{display:flex;gap:8px;align-items:center;padding:8px 0;border-bottom:1px solid var(--line)}
.srow .n{width:22px;color:var(--mut)}.srow .tt{flex:1}
.heart,.ban{background:#22222e;color:var(--txt);padding:4px 9px;border-radius:8px;font-size:13px}
.heart.on{background:#7a2f55}.ban.on{background:#5a1f1f}
canvas#curve{width:100%;height:120px;display:block;background:#0b0b10;border-radius:8px;margin:8px 0}
@media(max-width:600px){#moodChips,#examples{flex-wrap:nowrap;overflow-x:auto;padding-bottom:6px;scrollbar-width:none}
  #moodChips .chip,#examples .ex{flex:0 0 auto}.wrap{padding:18px 12px 90px}.big .bt{font-size:14px;padding:12px 6px}}
@media(max-width:800px){.grid,.g3{grid-template-columns:1fr 1fr}.ctl{grid-template-columns:1fr 1fr 1fr}}
</style></head><body><div class="wrap">
<h1>DJ<span>Mixer</span></h1>
<div class="sub">Pick songs and moods, then let it mix (⚡ Quick Mix) or take every control yourself (🎛️ Studio).</div>

<!-- ============ 1. SONGS + MOODS ============ -->
<div class="card">
  <h3>1 · SONGS</h3>
  <div class="tabs" id="srcTabs"><div class="tab on" data-t="links">My links</div><div class="tab" data-t="trend">Trending songs</div><div class="tab" data-t="files">Upload files</div></div>
  <div id="p-links"><label>YouTube song links or a playlist link, one per line</label>
    <textarea id="links" placeholder="https://www.youtube.com/watch?v=...&#10;https://www.youtube.com/playlist?list=..."></textarea></div>
  <div id="p-trend" class="hide"><div class="grid g2">
    <div><label>Language / genre</label><select id="preset">
      <option value="bollywood">Bollywood / Hindi</option><option value="punjabi">Punjabi</option><option value="english">English</option>
      <option value="tamil">Tamil</option><option value="telugu">Telugu</option><option value="marathi">Marathi</option>
      <option value="gujarati">Gujarati</option><option value="bhojpuri">Bhojpuri</option><option value="haryanvi">Haryanvi</option>
      <option value="edm">EDM</option><option value="hiphop">Hip hop / R&amp;B</option><option value="kpop">K-pop</option>
      <option value="custom">Custom search…</option></select>
      <input id="custom" class="hide" style="margin-top:8px" placeholder="e.g. arijit singh"></div>
    <div><label>How many songs</label><input id="count" type="number" min="2" max="16" value="6"></div></div></div>
  <div id="p-files" class="hide"><label>Audio files (mp3, wav, m4a…)</label><input id="files" type="file" multiple accept="audio/*"></div>

  <h3 style="margin-top:18px">2 · MOOD <span style="font-weight:400">(pick one or more)</span></h3>
  <div class="chips" id="moodChips"></div>
  <input id="customMood" style="margin-top:10px" placeholder="Your own mood(s), comma separated, e.g. holi, garba, 2000s">
</div>

<!-- ============ MODE TABS ============ -->
<div class="big"><div class="bt on" data-p="brainP">🧠 DJ Brain</div><div class="bt" data-p="quick">⚡ Quick Mix</div><div class="bt" data-p="studio">🎛️ Studio (all controls)</div></div>

<div class="panel" id="brainP">
  <label>Describe your vibe, the Brain picks the songs, the order, the parts and the transitions</label>
  <textarea id="vibe" placeholder="e.g. Rainy night drive with friends, start romantic and end with Punjabi bangers, 15 min"></textarea>
  <div class="chips" style="margin:8px 0 14px" id="examples"></div>
  <div class="grid">
    <div><label>Language</label><select id="bLang"><option value="">Auto (from my words)</option></select></div>
    <div><label>Length</label><select id="bLen"><option value="">Auto (from my words)</option><option value="180">3 min</option><option value="300">5 min</option>
      <option value="600">10 min</option><option value="900">15 min</option><option value="1200">20 min</option><option value="1800">30 min</option></select></div>
    <div><label>Energy shape</label><select id="bShape"><option value="">Auto (from my words)</option></select></div>
    <div><label>Number of songs</label><select id="bCount"><option value="">Auto</option>
      <option>3</option><option>4</option><option>5</option><option>6</option><option>8</option><option>10</option><option>12</option></select></div>
  </div>
  <div style="display:flex;gap:18px;flex-wrap:wrap;margin-top:12px;font-size:13.5px">
    <label style="display:flex;gap:6px;align-items:center;margin:0;color:var(--txt)"><input type="checkbox" id="bAI" checked style="width:auto"> Use my local AI (Ollama) to understand my words <span id="aiStat" style="color:var(--mut)"></span></label>
    <label style="display:flex;gap:6px;align-items:center;margin:0;color:var(--txt)"><input type="checkbox" id="bTaste" checked style="width:auto"> Learn from my ratings</label>
  </div>
  <div class="hint" style="margin-top:10px">Songs come from the <b>1 · SONGS</b> card: <b>Trending</b> = the Brain searches YouTube for your vibe.
    <b>My links / Upload</b> = the Brain picks and orders from your songs. Mood chips are optional here; your words decide.</div>
  <div class="btns">
    <button class="go" id="bMix">🧠 Let the Brain mix</button>
    <button class="blue" id="bStudio">🧠 Plan it, then let me edit in Studio</button>
    <button class="alt" id="bGuide">📋 Guide only</button>
  </div>
  <div class="bstat" id="bStat"></div>
</div>

<div class="panel hide" id="quick">
  <div class="grid">
    <div><label>Total mix length</label><select id="qLen">
      <option value="">Auto</option><option value="180">3 min</option><option value="300">5 min</option><option value="600">10 min</option>
      <option value="900">15 min</option><option value="1200">20 min</option><option value="1800">30 min</option><option value="c">Custom…</option></select>
      <input id="qLenC" class="hide" style="margin-top:6px" placeholder="mm:ss e.g. 7:30"></div>
    <div><label>Part of each song</label><select id="seg">
      <option value="64">Short (~30s)</option><option value="128" selected>Medium (~60s)</option><option value="192">Long (~90s)</option></select></div>
    <div><label>Mood order</label><select id="qArc">
      <option value="build">Build up (calm → energetic)</option><option value="cooldown">Cool down (energetic → calm)</option><option value="listed">As I picked them</option></select></div>
    <div><label>Tempo</label><select id="qTempo">
      <option value="ride">DJ beat-match (recommended)</option><option value="lock">Lock whole mix to one BPM</option><option value="natural">Keep original speeds</option></select>
      <input id="qBpm" class="hide" style="margin-top:6px" type="number" placeholder="BPM (empty = auto)"></div>
  </div>
  <div class="btns"><button class="go" id="mix">🎧 Make my remix</button><button class="alt" id="guide">📋 Just guide me</button></div>
</div>

<div class="panel hide" id="studio">
  <div class="grid">
    <div><label>Target mix length</label><input id="sLen" placeholder="mm:ss (empty = free)"></div>
    <div><label>Default part of each song</label><select id="sPart">
      <option value="chorus">Chorus</option><option value="vc">Verse + Chorus</option><option value="best">App's best part</option>
      <option value="full">Full song</option><option value="len">Fixed length…</option></select>
      <input id="sPartLen" class="hide" style="margin-top:6px" type="number" placeholder="seconds, e.g. 45"></div>
    <div><label>Default transition</label><select id="sTr"></select></div>
    <div><label>Default overlap</label><select id="sOv"><option>4</option><option>8</option><option selected>16</option><option>32</option></select></div>
    <div><label>Tempo</label><select id="sTempo">
      <option value="ride">DJ beat-match + pitch-ride</option><option value="lock">Lock whole mix to one BPM</option><option value="natural">Keep original speeds</option></select>
      <input id="sBpm" class="hide" style="margin-top:6px" type="number" placeholder="BPM (empty = auto)"></div>
    <div><label>Mood order (auto-arrange)</label><select id="sArc">
      <option value="build">Build up</option><option value="cooldown">Cool down</option><option value="listed">As I picked them</option></select></div>
    <div><label>Fade in at start</label><select id="sFin"><option value="0">None</option><option value="4">1 bar</option><option value="8">2 bars</option><option value="16" selected>4 bars</option><option value="32">8 bars</option></select></div>
    <div><label>Fade out at end</label><select id="sFout"><option value="0">None</option><option value="2">2 s</option><option value="4">4 s</option><option value="6" selected>6 s</option><option value="10">10 s</option></select></div>
    <div><label>Even out volume</label><select id="sNorm"><option value="1">Yes</option><option value="0">No (keep original)</option></select></div>
    <div><label>Quality</label><select id="sQ"><option value="320k">MP3 320 kbps</option><option value="256k">MP3 256</option><option value="192k">MP3 192</option><option value="128k">MP3 128</option><option value="wav">WAV (lossless)</option></select></div>
    <div style="grid-column:span 2"><label>File name</label><input id="sName" placeholder="my-mix"></div>
  </div>
  <div class="btns"><button class="blue" id="load">📥 Load songs into Studio</button></div>
  <div id="stEditor" class="hide" style="margin-top:18px">
    <div class="hint">Drag on a waveform to choose any part, or click part names (click more parts to join them). ▶ plays your selection.
    Order with ↑ ↓. Starts snap to the nearest bar so beats stay in time.</div>
    <div class="btns" style="margin:0 0 12px">
      <button class="alt sm" id="applyPart">Apply default part to all</button>
      <button class="alt sm" id="applyTr">Apply default transition to all</button>
      <button class="alt sm" id="fit">Fit to target length</button>
      <button class="alt sm" id="autoar">↺ Auto-arrange</button>
    </div>
    <audio id="pv" controls class="hide"></audio>
    <div id="songs"></div>
  </div>
</div>

<div class="card hide" id="prog"><h3>PROGRESS <span id="beat" style="font-weight:400;font-size:12px"></span></h3><div id="log"></div>
  <div style="margin-top:8px;font-size:12px"><a href="#" id="dbg" style="color:var(--mut)">🐞 Copy debug info</a></div></div>

<div class="card hide" id="res">
  <div class="bbox hide" id="brainBox">
    <h3 style="margin-bottom:6px">🧠 THE BRAIN'S THINKING</h3>
    <div id="bUnder" style="font-size:14px"></div>
    <canvas id="curve"></canvas>
    <div style="font-size:12px;color:var(--mut)"><span style="color:#3fa9ff">━ energy you asked for</span> &nbsp; <span style="color:#ff3d7f">● the songs it picked</span></div>
    <div id="bReasons" style="margin-top:10px"></div>
    <div class="rate" style="margin-top:12px"><span style="font-size:13px;color:var(--mut);margin-right:8px">How was the vibe?</span>
      <button class="alt sm" data-r="2">🔥 Loved it</button><button class="alt sm" data-r="1">👍 Good</button><button class="alt sm" data-r="-1">👎 Not my vibe</button>
      <span id="rateMsg" style="font-size:13px;color:var(--mut)"></span></div>
  </div>
  <div id="player"></div>
  <table><thead><tr><th>#</th><th>Song</th><th>Part</th><th>BPM</th><th>Key</th><th>Mood</th><th>Into it</th></tr></thead><tbody id="rows"></tbody></table>
  <details style="margin-top:12px"><summary>Full step-by-step guide</summary><pre class="guide" id="gtxt"></pre></details>
</div>
</div>

<div class="bar hide" id="sbar"><span>Mix length ≈ <b id="estLen">0:00</b> <span id="tgtLen"></span></span>
  <button class="go" id="build">🎧 Build my mix</button><button class="alt" id="buildg">📋 Guide</button></div>

<script>
const MOODS=__MOODS__;
const SHAPES=__SHAPES__, LANGS=__LANGS__;
const EXAMPLES=["Sunday morning chai, soft and happy Hindi songs","Pre-party hype, Punjabi + Bollywood, start chill end with bangers, 10 min",
 "Rainy night drive, romantic then sad, 15 min","Gym session, non-stop high energy, 20 min","Gen Z reels hits, rollercoaster",
 "Wedding sangeet dance floor, 30 min","Arijit Singh style romantic songs, 8 min","Girl songs for a road trip, English + Hindi"];
const TR={auto:'Auto (app decides)',blend:'Beat-match + bass swap',soft:'Smooth beat-match',echo:'Echo out, drop in',fade:'Slow fade (no beat-match)',cut:'Hard cut on the 1'};
const SECCOL={Intro:'#3b4a6b',Verse:'#2f5d50',Chorus:'#7a2f55','Pre-chorus':'#6b5a2f',Bridge:'#4b3b6b',Outro:'#3b4a6b','Full song':'#2f5d50'};
const $=id=>document.getElementById(id);
const fmt=s=>{s=Math.max(0,s);return Math.floor(s/60)+':'+String(Math.floor(s%60)).padStart(2,'0')};
const parse=v=>{v=String(v||'').trim();if(!v)return null;if(v.includes(':')){const[a,b]=v.split(':');return (+a)*60+(+b)}return +v};
let src='links',moods=['party'],panel='brainP',ana=null,T=[],AUTO=[],S=[],lastBrainJob=null,songVotes={};

/* ---------- source tabs, moods, panels ---------- */
document.querySelectorAll('#srcTabs .tab').forEach(t=>t.onclick=()=>{document.querySelectorAll('#srcTabs .tab').forEach(x=>x.classList.remove('on'));t.classList.add('on');src=t.dataset.t;
 ['links','trend','files'].forEach(k=>$('p-'+k).classList.toggle('hide',k!==src));});
preset.onchange=()=>custom.classList.toggle('hide',preset.value!=='custom');
function drawMoods(){
  $('moodChips').innerHTML=`<div class="chip all ${moods.includes('all')?'on':''}" data-m="all">🎶 All moods</div>`+
   Object.entries(MOODS).map(([k,m])=>`<div class="chip ${moods.includes(k)?'on':''}" data-m="${k}">${m.emoji} ${m.label}</div>`).join('');
  document.querySelectorAll('#moodChips .chip').forEach(c=>c.onclick=()=>{const m=c.dataset.m;
    if(m==='all')moods=['all'];else{moods=moods.filter(x=>x!=='all');moods=moods.includes(m)?moods.filter(x=>x!==m):[...moods,m];}
    drawMoods();});
}
drawMoods();
const moodList=()=>{const extra=$('customMood').value.split(',').map(s=>s.trim().toLowerCase()).filter(Boolean);
  let m=moods.includes('all')?['all']:[...moods,...extra];return m.length?m:['party']};
document.querySelectorAll('.big .bt').forEach(b=>b.onclick=()=>{document.querySelectorAll('.big .bt').forEach(x=>x.classList.remove('on'));b.classList.add('on');panel=b.dataset.p;
  ['brainP','quick','studio'].forEach(p=>$(p).classList.toggle('hide',panel!==p));
  $('sbar').classList.toggle('hide',!(panel==='studio'&&T.length));});
qLen.onchange=()=>qLenC.classList.toggle('hide',qLen.value!=='c');
qTempo.onchange=()=>qBpm.classList.toggle('hide',qTempo.value!=='lock');
sTempo.onchange=()=>sBpm.classList.toggle('hide',sTempo.value!=='lock');
sPart.onchange=()=>sPartLen.classList.toggle('hide',sPart.value!=='len');
sTr.innerHTML=Object.entries(TR).map(([v,l])=>`<option value="${v}">${l}</option>`).join('');
const busy=b=>['mix','guide','load','build','buildg','bMix','bStudio','bGuide'].forEach(i=>$(i).disabled=b);
const PHONE=!!(window.Android&&window.Android.isPhone&&window.Android.isPhone());
/* a YouTube link shared from the YouTube app lands here */
window.djAddLink=u=>{document.querySelector('#srcTabs .tab[data-t="links"]').click();
  links.value=(links.value.trim()?links.value.trim()+'\n':'')+u;links.scrollIntoView({behavior:'smooth'});};
async function pullShared(){try{const q=await (await fetch('/queue')).json();(q.links||[]).forEach(u=>window.djAddLink(u));}catch(e){}}
pullShared();document.addEventListener('visibilitychange',()=>{if(!document.hidden)pullShared()});
if('serviceWorker' in navigator)navigator.serviceWorker.register('/sw.js').catch(()=>{});
if(PHONE){const ai=$('bAI');if(ai){ai.checked=false;ai.closest('label').style.display='none';}}
if(PHONE){document.querySelector('.sub').textContent='Everything runs on your phone. Share a YouTube link to DJMixer, or describe a vibe.';}
/* ---------- DJ BRAIN ---------- */
$('examples').innerHTML=EXAMPLES.map(e=>`<span class="ex">${e}</span>`).join('');
document.querySelectorAll('.ex').forEach(e=>e.onclick=()=>{vibe.value=e.textContent});
bLang.innerHTML+=Object.entries(LANGS).map(([k,v])=>`<option value="${k}">${v}</option>`).join('');
bShape.innerHTML+=Object.entries(SHAPES).map(([k,v])=>`<option value="${k}">${v}</option>`).join('');
async function brainStatus(){const s=await (await fetch('/brain/status')).json();
  aiStat.textContent=s.ai?`(✓ ${s.ai} found)`:(PHONE?'(on the phone the Brain uses its own rules)':'(Ollama not running: using built-in rules)');
  bStat.innerHTML=`🧠 Knows <b>${s.known_songs}</b> songs · learned from <b>${s.ratings}</b> ratings · ❤️ ${s.liked} · 🚫 ${s.banned}`+
   (s.fav_moods.length?` · loves ${s.fav_moods.join(', ')}`:'')+(s.fav_bpm?` · around ${s.fav_bpm} BPM`:'')+
   (s.ratings?` · <a href="#" id="bReset" style="color:var(--mut)">forget my taste</a>`:'');
  const r=$('bReset');if(r)r.onclick=async e=>{e.preventDefault();if(confirm('Forget everything the Brain learned about your taste?')){await fetch('/brain/reset',{method:'POST'});brainStatus();}};}
brainStatus();
function brainRun(action){
  if(!vibe.value.trim()&&src==='trend'&&moods.includes('all')){alert('Describe your vibe first (or pick mood chips).');return}
  const fd=baseForm('brain');fd.append('action',action);fd.append('vibe',vibe.value);
  fd.append('lang',bLang.value);fd.append('length',bLen.value);fd.append('shape',bShape.value);fd.append('bcount',bCount.value||'');
  fd.append('ai',bAI.checked?'1':'0');fd.append('taste',bTaste.checked?'1':'0');
  run(fd);
}
$('bMix').onclick=()=>brainRun('mix');$('bStudio').onclick=()=>brainRun('studio');$('bGuide').onclick=()=>brainRun('guide');
function drawCurve(target,actual){
  const c=$('curve'),dpr=window.devicePixelRatio||1,W=c.clientWidth,H=c.clientHeight;c.width=W*dpr;c.height=H*dpr;
  const g=c.getContext('2d');g.scale(dpr,dpr);const n=target.length,P=14;
  const X=i=>P+(n>1?i/(n-1):0.5)*(W-2*P),Y=v=>H-P-v*(H-2*P);
  g.strokeStyle='#2a2a36';for(let v=0;v<=1;v+=0.25){g.beginPath();g.moveTo(P,Y(v));g.lineTo(W-P,Y(v));g.stroke();}
  g.fillStyle='#9a9aab';g.font='10px Segoe UI';g.fillText('hype',2,Y(1)+3);g.fillText('calm',2,Y(0)+3);
  g.strokeStyle='#3fa9ff';g.lineWidth=2;g.beginPath();target.forEach((v,i)=>i?g.lineTo(X(i),Y(v)):g.moveTo(X(i),Y(v)));g.stroke();
  g.fillStyle='#ff3d7f';actual.forEach((v,i)=>{g.beginPath();g.arc(X(i),Y(v),5,0,7);g.fill();g.fillStyle='#fff';g.fillText(i+1,X(i)-3,Y(v)-8);g.fillStyle='#ff3d7f';});
}
function showBrain(id,B){
  lastBrainJob=id;songVotes={};$('brainBox').classList.remove('hide');$('rateMsg').textContent='';
  $('bUnder').innerHTML=`<b>I understood:</b> ${B.understood} <span style="color:var(--mut)">(${B.by})</span>`;
  drawCurve(B.target,B.actual);
  $('bReasons').innerHTML=B.reasons.map((r,i)=>`<div class="srow"><span class="n">${i+1}</span><div class="tt"><div>${r.title}</div>
    <div class="why">🎯 ${r.why_pick}</div><div class="why">✂️ ${r.part}: ${r.why_part}</div>${i?`<div class="why">↪ ${r.why_transition}</div>`:''}</div>
    <button class="heart" data-id="${r.id}" title="More like this">❤️</button><button class="ban" data-id="${r.id}" title="Never pick again">🚫</button></div>`).join('');
  document.querySelectorAll('.heart,.ban').forEach(b=>b.onclick=async()=>{const isBan=b.classList.contains('ban');
    songVotes[b.dataset.id]=isBan?'ban':1;b.classList.add('on');
    await fetch('/brain/rate/'+lastBrainJob,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({songs:{[b.dataset.id]:isBan?'ban':1}})});brainStatus();});
}
document.querySelectorAll('.rate [data-r]').forEach(b=>b.onclick=async()=>{if(!lastBrainJob)return;
  await fetch('/brain/rate/'+lastBrainJob,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({rating:+b.dataset.r})});
  $('rateMsg').textContent='✓ Thanks, the Brain will remember that.';brainStatus();});

/* ---------- jobs ---------- */
function baseForm(mode){
  const fd=new FormData();fd.append('mode',mode);fd.append('tab',src);fd.append('moods',moodList().join(','));
  if(src==='links')fd.append('links',links.value);
  if(src==='trend'){fd.append('trending',preset.value==='custom'?custom.value:preset.value);fd.append('count',count.value);}
  if(src==='files')for(const f of files.files)fd.append('files',f);
  return fd;
}
async function startQuick(mode){
  const fd=baseForm(mode);fd.append('seg',seg.value);
  const len=qLen.value==='c'?parse(qLenC.value):(qLen.value?+qLen.value:null);if(len)fd.append('total',len);
  fd.append('arc',qArc.value);fd.append('tempo',qTempo.value);fd.append('bpm',qBpm.value);
  run(fd);
}
async function run(fd){
  busy(true);$('prog').classList.remove('hide');$('res').classList.add('hide');$('log').textContent='Starting…';
  const j=await (await fetch('/start',{method:'POST',body:fd})).json();
  if(j.error){$('log').textContent=j.error;busy(false);return}
  poll(j.id);
}
let pollFails=0;
async function poll(id){
  let j;
  try{j=await (await fetch('/status/'+id)).json();pollFails=0;}
  catch(e){                                   /* the engine didn't answer */
    pollFails++;
    if(pollFails>=8){$('beat').innerHTML='<span style="color:#ff8a8a">⚠️ The engine stopped. Android may have closed it. Close DJMixer completely and open it again.</span>';busy(false);return}
    setTimeout(()=>poll(id),2000);return}
  $('log').textContent=j.log.join('\n');$('log').scrollTop=1e9;
  if(j.state==='running'){
    $('beat').textContent=`· ${fmt(j.elapsed)} so far`+(j.idle>45?` · working on this step for ${fmt(j.idle)}…`:'');
    setTimeout(()=>poll(id),1500);return}
  $('beat').textContent=j.elapsed?`· took ${fmt(j.elapsed)}`:'';
  busy(false);
  if(j.state==='error'){$('log').textContent+='\n\n❌ '+j.error;return}
  const R=j.result;
  if(R.tracks){openStudio(id,R);return}
  showResult(id,R);
}
function showResult(id,R){
  $('res').classList.remove('hide');
  if(R.brain)showBrain(id,R.brain);else $('brainBox').classList.add('hide');
  const ext=(R.mp3||'').split('.').pop().toUpperCase();
  player.innerHTML=R.mp3?`<audio controls src="/file/${id}/mp3"></audio><a class="dl" href="/file/${id}/mp3?dl=1">⬇ ${PHONE?'Save to phone':'Download '+ext}</a>`+
    (PHONE?` · <a class="dl" href="#" onclick="Android.share('/file/${id}/mp3?dl=1','My DJMixer mix');return false">📤 Share</a>`:'')+' · ':'';
  player.innerHTML+=`<a class="dl" href="/file/${id}/guide?dl=1">⬇ Download guide</a>`;
  if(R.skipped&&R.skipped.length)player.innerHTML+=`<div style="color:var(--mut);font-size:13px;margin-top:8px">Not used: ${R.skipped.join(' · ')}</div>`;
  rows.innerHTML=R.plan.map((p,i)=>`<tr><td>${i+1}</td><td>${p.title}</td><td>${fmt(p.seg_start)}–${fmt(p.seg_end)}</td>
   <td>${(+p.bpm).toFixed(1)}</td><td>${p.camelot} <span class="${p.key_match==='clash'?'clash':''}">${i?p.key_match:''}</span></td>
   <td>${p.want||p.mood}</td><td><span class="pill ${p.transition}">${p.transition}</span></td></tr>`).join('');
  gtxt.textContent=R.guide;$('res').scrollIntoView({behavior:'smooth'});
}
$('dbg').onclick=async e=>{e.preventDefault();const t=await (await fetch('/debug')).text();
  try{await navigator.clipboard.writeText(t);alert('Debug info copied. Paste it to Claude.')}
  catch(_){const w=document.createElement('textarea');w.value=t;document.body.appendChild(w);w.select();document.execCommand('copy');w.remove();alert('Debug info copied. Paste it to Claude.')}};
$('mix').onclick=()=>startQuick('mix');$('guide').onclick=()=>startQuick('guide');
$('load').onclick=()=>{const fd=baseForm('analyse');fd.append('seg','128');fd.append('arc',sArc.value);run(fd);};

/* ---------- STUDIO ---------- */
function partRange(t,kind){
  const sec=t.sections||[];const first=l=>sec.find(s=>s.label.startsWith(l));
  const ch=first('Chorus'),vs=first('Verse');
  if(kind==='full')return[0,t.duration];
  if(kind==='best')return[t.seg_start,t.seg_end];
  if(kind==='chorus'&&ch)return[ch.start,ch.end];
  if(kind==='vc'&&ch){const v=sec.filter(s=>s.label.startsWith('Verse')&&s.end<=ch.start+1).pop()||vs;return[v?v.start:ch.start,ch.end];}
  if(kind==='len'){const L=+sPartLen.value||45;const s0=ch?ch.start:t.hook;return[s0,Math.min(t.duration,s0+L)];}
  return[t.seg_start,t.seg_end];
}
function openStudio(id,R){
  ana=id;T=R.tracks;AUTO=R.auto.map(a=>a.idx);
  if(R.brain_edits){            /* the Brain's plan, ready to tweak */
    S=R.brain_edits.map(e=>({idx:e.idx,use:true,gain:0,transition:e.transition,xfade:e.xfade,range:[e.start,e.end]}));
    if(panel!=='studio')document.querySelector('.big .bt[data-p="studio"]').click();
    $('log').textContent+='\n🧠 The Brain\'s plan is loaded in Studio: change anything, then Build my mix.';
    $('stEditor').classList.remove('hide');$('sbar').classList.remove('hide');drawSongs();$('stEditor').scrollIntoView({behavior:'smooth'});return;
  }
  S=AUTO.map(i=>({idx:i,use:true,gain:0,transition:sTr.value,xfade:+sOv.value,range:partRange(T[i],sPart.value)}));
  T.forEach((t,i)=>{if(!S.find(r=>r.idx===i))S.push({idx:i,use:false,gain:0,transition:sTr.value,xfade:+sOv.value,range:partRange(t,sPart.value)})});
  $('stEditor').classList.remove('hide');$('sbar').classList.remove('hide');drawSongs();
  if(R.skipped&&R.skipped.length)$('log').textContent+='\nNot used: '+R.skipped.join(' · ');
  $('stEditor').scrollIntoView({behavior:'smooth'});
}
function drawSongs(){
  let first=true;
  $('songs').innerHTML=S.map((r,k)=>{const t=T[r.idx];const isFirst=r.use&&first;if(r.use)first=false;
    const secs=(t.sections||[]).map((s,j)=>{const base=s.label.replace(/ \d+$/,'');const on=r.range[0]<=s.start+0.5&&r.range[1]>=s.end-0.5;
      return `<span class="sec ${on?'on':''}" style="background:${SECCOL[base]||'#333'}" data-k="${k}" data-s="${j}">${s.label} ${fmt(s.start)}</span>`}).join('');
    return `<div class="song ${r.use?'':'off'}" id="song${k}">
    <div class="shead"><button class="alt sm" onclick="mv(${k},-1)">↑</button><button class="alt sm" onclick="mv(${k},1)">↓</button>
      <input type="checkbox" ${r.use?'checked':''} style="width:auto" onchange="S[${k}].use=this.checked;drawSongs()">
      <span class="t">${t.title}</span>
      <span class="tag">${t.bpm.toFixed(1)} BPM</span><span class="tag">${t.camelot} · ${t.key}</span>
      <span class="tag">${t.want_label}</span>${t.vocal&&t.vocal!=='unknown'&&t.vocal!=='unclear'?`<span class="tag">${t.vocal} vocal</span>`:''}<span class="tag">${fmt(t.duration)}</span></div>
    <canvas class="wf" id="wf${k}"></canvas>
    <div class="secs">${secs}</div>
    <div class="ctl">
      <div><label>Start</label><input value="${fmt(r.range[0])}" onchange="setR(${k},0,this.value)"></div>
      <div><label>End</label><input value="${fmt(r.range[1])}" onchange="setR(${k},1,this.value)"></div>
      <div><label>${fmt(r.range[1]-r.range[0])}</label><button class="alt sm" onclick="play(${k})">▶ Play</button></div>
      <div><label>Volume ${r.gain>0?'+':''}${r.gain} dB</label><input type="range" min="-12" max="6" step="1" value="${r.gain}" oninput="S[${k}].gain=+this.value;this.previousElementSibling.textContent='Volume '+(this.value>0?'+':'')+this.value+' dB'"></div>
      <div><label>Comes in with</label>${isFirst?'<span class="tag">starts the mix</span>':`<select onchange="S[${k}].transition=this.value;est()">${Object.entries(TR).map(([v,l])=>`<option value="${v}" ${v===r.transition?'selected':''}>${l}</option>`).join('')}</select>`}</div>
      <div><label>Overlap</label>${isFirst?'':`<select onchange="S[${k}].xfade=+this.value;est()">${[4,8,16,32].map(v=>`<option value="${v}" ${v==r.xfade?'selected':''}>${v} beats</option>`).join('')}</select>`}</div>
    </div></div>`}).join('');
  S.forEach((r,k)=>drawWave(k));
  document.querySelectorAll('.sec').forEach(el=>el.onclick=e=>pickSec(+el.dataset.k,+el.dataset.s,e));
  est();
}
function drawWave(k){
  const r=S[k],t=T[r.idx],c=$('wf'+k);if(!c)return;
  const dpr=window.devicePixelRatio||1,W=c.clientWidth,H=c.clientHeight;c.width=W*dpr;c.height=H*dpr;
  const g=c.getContext('2d');g.scale(dpr,dpr);const X=s=>s/t.duration*W;
  g.font='10px Segoe UI';
  (t.sections||[]).forEach(s=>{const w=X(s.end)-X(s.start);g.fillStyle=(SECCOL[s.label.replace(/ \d+$/,'')]||'#333')+'55';g.fillRect(X(s.start),0,w,H);
    if(w>g.measureText(s.label).width+8){g.fillStyle='#ffffff99';g.fillText(s.label,X(s.start)+3,11);}});
  g.fillStyle='rgba(255,61,127,.28)';g.fillRect(X(r.range[0]),0,X(r.range[1])-X(r.range[0]),H);
  const P=t.peaks,n=P.length;g.fillStyle='#c9c9d6';
  for(let i=0;i<n;i++){const h=P[i]*(H-16);g.fillRect(i/n*W,(H+12)/2-h/2,Math.max(1,W/n-.3),h);}
  g.fillStyle='#ff3d7f';g.fillRect(X(r.range[0]),0,2,H);g.fillRect(X(r.range[1])-2,0,2,H);
  c.onmousedown=c.ontouchstart=e=>{DRAG={k,from:tAt(c,t,e)};e.preventDefault()};
}
/* one drag handler for all waveforms: drag = choose any part of the song */
let DRAG=null;
const tAt=(c,t,e)=>{const b=c.getBoundingClientRect();const p=e.touches?e.touches[0]:e;return Math.max(0,Math.min(1,(p.clientX-b.left)/b.width))*t.duration};
function dragMove(e){if(!DRAG)return;const r=S[DRAG.k],t=T[r.idx],c=$('wf'+DRAG.k);const x=tAt(c,t,e);
  r.range=[Math.min(DRAG.from,x),Math.max(DRAG.from,x)];drawWave(DRAG.k);}
function dragEnd(){if(!DRAG)return;const r=S[DRAG.k],t=T[r.idx];DRAG=null;
  if(r.range[1]-r.range[0]<4)r.range[1]=Math.min(t.duration,r.range[0]+20);drawSongs();}
window.addEventListener('mousemove',dragMove);window.addEventListener('touchmove',dragMove,{passive:true});
window.addEventListener('mouseup',dragEnd);window.addEventListener('touchend',dragEnd);
function pickSec(k,j,e){
  const r=S[k],s=T[r.idx].sections[j];const inside=r.range[0]<=s.start+0.5&&r.range[1]>=s.end-0.5;
  const single=r.range[0]>=s.start-0.5&&r.range[1]<=s.end+0.5;
  if(inside&&!single){ /* click a selected part at an edge to drop it */
    if(Math.abs(r.range[0]-s.start)<1)r.range[0]=s.end;else if(Math.abs(r.range[1]-s.end)<1)r.range[1]=s.start;}
  else if(e.shiftKey||e.ctrlKey||(!single&&!inside&&r.range[1]-r.range[0]>0&&(Math.abs(s.start-r.range[1])<1||Math.abs(s.end-r.range[0])<1)))
    r.range=[Math.min(r.range[0],s.start),Math.max(r.range[1],s.end)]; /* join neighbouring part */
  else r.range=[s.start,s.end];
  drawSongs();
}
function setR(k,i,v){const x=parse(v);if(x===null)return;S[k].range[i]=Math.max(0,Math.min(T[S[k].idx].duration,x));if(S[k].range[1]<S[k].range[0]+4)S[k].range[1]=S[k].range[0]+4;drawSongs();}
function mv(k,d){const j=k+d;if(j<0||j>=S.length)return;[S[k],S[j]]=[S[j],S[k]];drawSongs();}
function play(k){const r=S[k];const a=$('pv');a.classList.remove('hide');a.src=`/preview/${ana}/${r.idx}?s=${r.range[0]}&e=${Math.min(r.range[1],r.range[0]+180)}`;a.play();}
function est(){
  const used=S.filter(r=>r.use);let tot=0;
  used.forEach((r,i)=>{const t=T[r.idx];tot+=r.range[1]-r.range[0];
    if(i){const tr=r.transition==='auto'?'blend':r.transition;
      if(tr==='blend'||tr==='soft')tot-=r.xfade*60/t.bpm;else if(tr==='fade')tot-=12;}});
  $('estLen').textContent=fmt(tot);const tg=parse(sLen.value);$('tgtLen').textContent=tg?`(target ${fmt(tg)})`:'';return tot;
}
sLen.onchange=est;
$('applyPart').onclick=()=>{S.forEach(r=>r.range=partRange(T[r.idx],sPart.value));drawSongs();};
$('applyTr').onclick=()=>{S.forEach(r=>{r.transition=sTr.value;r.xfade=+sOv.value});drawSongs();};
$('autoar').onclick=()=>{S.sort((a,b)=>{const ia=AUTO.indexOf(a.idx),ib=AUTO.indexOf(b.idx);return (ia<0?99:ia)-(ib<0?99:ib)});drawSongs();};
$('fit').onclick=()=>{const tg=parse(sLen.value);if(!tg){alert('Type a target length first (mm:ss).');return}
  for(let it=0;it<6;it++){const cur=est();const used=S.filter(r=>r.use);const parts=used.reduce((a,r)=>a+r.range[1]-r.range[0],0);
    const f=(parts+(tg-cur))/parts;
    used.forEach(r=>{const t=T[r.idx];const L=Math.max(8,(r.range[1]-r.range[0])*f);let s0=r.range[0],e0=s0+L;
      if(e0>t.duration){s0=Math.max(0,t.duration-L);e0=t.duration}r.range=[s0,e0]});}
  drawSongs();};
async function build(mode){
  const edits=S.filter(r=>r.use).map(r=>({idx:r.idx,start:r.range[0],end:r.range[1],transition:r.transition,xfade:r.xfade,gain:r.gain}));
  if(edits.length<2){alert('Tick at least 2 songs.');return}
  const body={edits,mode,tempo:sTempo.value,bpm:sBpm.value,
    opts:{fade_in_beats:+sFin.value,fade_out:+sFout.value,normalize:sNorm.value==='1',
          bitrate:sQ.value==='wav'?'320k':sQ.value,format:sQ.value==='wav'?'wav':'mp3',name:sName.value}};
  busy(true);$('prog').classList.remove('hide');$('log').textContent='Building your mix…';
  const j=await (await fetch('/build/'+ana,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)})).json();
  if(j.error){$('log').textContent=j.error;busy(false);return}
  poll(j.id);
}
$('build').onclick=()=>build('mix');$('buildg').onclick=()=>build('guide');
window.addEventListener('resize',()=>S.forEach((r,k)=>drawWave(k)));
document.querySelector('.big .bt[data-p="brainP"]').click();
</script></body></html>
"""


def _new_job():
    jid = uuid.uuid4().hex[:8]
    JOBS[jid] = {"state": "running", "log": [], "result": None, "error": None, "t": time.time(), "t0": time.time()}
    return jid


def _run(jid, fn):
    def go():
        def lg(msg):
            JOBS[jid]["log"].append(msg)
            JOBS[jid]["t"] = time.time()          # heartbeat: when did this job last make progress
            print(msg, file=sys.stderr, flush=True)
        try:
            JOBS[jid]["result"] = fn(lg)
            JOBS[jid]["state"] = "done"
            lg("✅ Done!")
        except Exception as e:
            import traceback
            traceback.print_exc()
            JOBS[jid]["error"] = str(e)
            JOBS[jid]["state"] = "error"
    threading.Thread(target=go, daemon=True).start()


def _track_info(t, i):
    w = t.get("want")
    want_label = (engine.mood_info(w)["emoji"] + " " + engine.mood_info(w)["label"]) if w and w != "all" else t["mood"]
    return {"idx": i, "title": t["title"], "bpm": t["bpm"], "camelot": t["camelot"], "key": t["key"],
            "mood": t["mood"], "want_label": want_label, "vocal": t.get("vocal", "unknown"),
            "duration": t["duration"], "seg_start": t["seg_start"], "seg_end": t["seg_end"],
            "hook": t["hook"], "sections": t.get("sections", []), "peaks": t.get("peaks", [])}


@app.route("/")
def index():
    moods = {k: {"label": v["label"], "emoji": v["emoji"]} for k, v in engine.MOODS.items()}
    langs = {k: (v.title() if k != "bollywood" else "Hindi / Bollywood") for k, v in engine.CATEGORY_WORDS.items()}
    shapes = {k: v[0] for k, v in brain.SHAPES.items()}
    page = PAGE.replace("__MOODS__", json.dumps(moods, ensure_ascii=False))
    page = page.replace("__SHAPES__", json.dumps(shapes, ensure_ascii=False)).replace("__LANGS__", json.dumps(langs))
    return app.response_class(page, mimetype="text/html")   # plain HTML, no template engine


def _num(v, default=None):
    try:
        return float(v) if v not in (None, "") else default
    except ValueError:
        return default


@app.route("/start", methods=["POST"])
def start():
    f = request.form
    mode = f.get("mode") if f.get("mode") in ("mix", "guide", "analyse", "brain") else "mix"
    moods = engine._moods(f.get("moods") or "party")
    seg = int(f.get("seg", 128))
    total = _num(f.get("total"))
    arc = f.get("arc") if f.get("arc") in ("build", "cooldown", "listed") else "build"
    tempo = f.get("tempo") if f.get("tempo") in ("ride", "lock", "natural") else "ride"
    bpm = _num(f.get("bpm"))
    items, trending, count = [], None, 6
    tab = f.get("tab")
    if tab == "links":
        items = [l.strip() for l in f.get("links", "").splitlines() if l.strip().startswith("http")]
        if not items or (len(items) < 2 and "list=" not in items[0]):
            return jsonify(error="Paste at least 2 YouTube links (or one playlist link).")
    elif tab == "trend":
        trending = (f.get("trending") or "bollywood").strip()
        count = max(2, min(16, int(f.get("count") or 6)))
    else:
        for up in request.files.getlist("files"):
            d = os.path.join(UPLOADS, uuid.uuid4().hex[:6])
            os.makedirs(d, exist_ok=True)
            p = os.path.join(d, os.path.basename(up.filename))
            up.save(p)
            items.append(p)
        if len(items) < 2:
            return jsonify(error="Upload at least 2 audio files.")

    jid = _new_job()
    work = os.path.join(OUT, f"work_{jid}")

    if mode == "brain":
        return _brain_start(jid, work, f, items if tab != "trend" else None, moods)

    def job(lg):
        if mode == "analyse":            # Studio: keep the audio, hand songs to the editor
            tracks, skipped = engine.analyse_songs(items, trending, count, seg, moods, work, lg)
            JOBS[jid].update(tracks=tracks, skipped=skipped, work=work, mood=moods)
            order = engine.auto_order(tracks, moods, arc)
            return {"tracks": [_track_info(t, i) for i, t in enumerate(tracks)],
                    "auto": [{"idx": tracks.index(t)} for t in order], "skipped": skipped}
        try:
            return engine.make_mix(items=items, trending=trending, count=count, seg_beats=seg, mode=mode,
                                   out_dir=OUT, log=lg, mood=moods, total_sec=total, arc=arc,
                                   tempo=tempo, lock_bpm=bpm)
        finally:
            shutil.rmtree(work, ignore_errors=True)

    _run(jid, job)
    return jsonify(id=jid)


def _brain_start(jid, work, f, items, chip_moods):
    action = f.get("action") if f.get("action") in ("mix", "guide", "studio") else "mix"
    text = (f.get("vibe") or "").strip()
    if not text:                                      # no words: use the chips
        text = " ".join(engine.mood_info(m)["label"] for m in chip_moods if m != "all")
    ov = {"languages": [f["lang"]] if f.get("lang") else None, "length": _num(f.get("length")),
          "shape": f.get("shape") or None, "count": int(f["bcount"]) if (f.get("bcount") or "").isdigit() else None}

    def job(lg):
        r = brain.think(text, work, lg, items=items, use_ai=f.get("ai") == "1",
                        use_taste=f.get("taste") != "0", overrides=ov)
        moods_ = r["vibe"]["moods"]
        ts = brain.taste()
        info = {"understood": brain.describe(r["vibe"]), "by": "understood by " + r["vibe"]["understood_by"],
                "target": r["target"], "actual": r["actual"],
                "reasons": [{**x, "id": t.get("id"), "why_pick": brain.why_picked(t, k, r["target"], ts)}
                            for k, (x, t) in enumerate(zip(r["reasons"], r["tracks"]))]}
        JOBS[jid]["brain_mix"] = {"tracks": [{k: t.get(k) for k in ("id", "title", "channel", "want", "bpm", "vibe_energy")}
                                             for t in r["tracks"]], "edits": r["edits"]}
        if action == "studio":
            JOBS[jid].update(tracks=r["tracks"], skipped=r["not_used"], work=work, mood=moods_)
            return {"tracks": [_track_info(t, i) for i, t in enumerate(r["tracks"])],
                    "auto": [{"idx": i} for i in range(len(r["tracks"]))], "skipped": r["not_used"],
                    "brain_edits": r["edits"], "brain": info}
        try:
            plan = engine.apply_tempo_mode(engine.plan_manual(r["tracks"], r["edits"]), "ride")
            res = engine.finish(plan, moods_, r["not_used"], OUT, work, "mix" if action == "mix" else "guide", lg)
            res["brain"] = info
            return res
        finally:
            shutil.rmtree(work, ignore_errors=True)

    _run(jid, job)
    return jsonify(id=jid)


SHARED = []
ICON_SVG = """<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 108 108'><rect width='108' height='108' rx='24' fill='#16121F'/>
<circle cx='54' cy='50' r='30' fill='#26222F'/><circle cx='54' cy='50' r='22' fill='none' stroke='#3A3446' stroke-width='1.2'/>
<circle cx='54' cy='50' r='15' fill='none' stroke='#3A3446' stroke-width='1.2'/><circle cx='54' cy='50' r='8' fill='#FF3D7F'/>
<circle cx='54' cy='50' r='2' fill='#0D0D12'/><path d='M26 86h10l5-10 6 18 6-24 5 20 4-8h20' fill='none' stroke='#7C5CFF' stroke-width='3'
stroke-linecap='round' stroke-linejoin='round'/></svg>"""


@app.route("/manifest.json")
def manifest():
    return jsonify({"name": "DJMixer", "short_name": "DJMixer", "start_url": "/", "display": "standalone",
                    "background_color": "#0d0d12", "theme_color": "#0d0d12",
                    "icons": [{"src": "/icon.svg", "sizes": "any", "type": "image/svg+xml", "purpose": "any maskable"},
                              {"src": "/icon-192.png", "sizes": "192x192", "type": "image/png"},
                              {"src": "/icon-512.png", "sizes": "512x512", "type": "image/png"}]})


@app.route("/icon.svg")
def icon_svg():
    return app.response_class(ICON_SVG, mimetype="image/svg+xml")


@app.route("/icon-<int:size>.png")
def icon_png(size):
    p = os.path.join(BASE, f"icon-{size}.png")
    return send_file(p, mimetype="image/png") if os.path.exists(p) else icon_svg()


@app.route("/sw.js")
def sw():
    # tiny service worker: lets Chrome install DJMixer as an app (nothing is cached)
    return app.response_class("self.addEventListener('fetch',()=>{});", mimetype="application/javascript")


@app.route("/queue", methods=["GET", "POST"])
def queue():
    """Links shared to DJMixer from the YouTube app (Termux url-opener) wait here for the page."""
    u = request.values.get("url")
    if u:
        SHARED.append(u)
        return jsonify(ok=True)
    out = SHARED[:]
    SHARED.clear()
    return jsonify(links=out)


@app.route("/brain/status")
def brain_status():
    return jsonify(brain.summary())


@app.route("/brain/rate/<jid>", methods=["POST"])
def brain_rate(jid):
    j = JOBS.get(jid) or {}
    mix = j.get("brain_mix")
    if not mix:
        return jsonify(error="unknown mix")
    d = request.get_json(force=True)
    return jsonify(brain.learn(mix, rating=d.get("rating"), songs=d.get("songs")))


@app.route("/brain/reset", methods=["POST"])
def brain_reset():
    return jsonify(brain.reset_taste())


@app.route("/build/<ana>", methods=["POST"])
def build(ana):
    a = JOBS.get(ana)
    if not a or "tracks" not in a:
        return jsonify(error="Songs are no longer loaded. Click 'Load songs into Studio' again.")
    data = request.get_json(force=True)
    edits = data.get("edits") or []
    mode = "guide" if data.get("mode") == "guide" else "mix"
    tempo = data.get("tempo") if data.get("tempo") in ("ride", "lock", "natural") else "ride"
    bpm = _num(data.get("bpm"))
    opts = data.get("opts") or {}
    if len(edits) < 2:
        return jsonify(error="Pick at least 2 songs.")
    jid = _new_job()

    def job(lg):
        plan = engine.apply_tempo_mode(engine.plan_manual(a["tracks"], edits), tempo, bpm)
        for i, p in enumerate(plan, 1):
            lg(f"  {i}. {p['title'][:45]}  {engine.fmt(p['seg_start'])}-{engine.fmt(p['seg_end'])}  ({p['transition']})")
        lg(f"Planned length {engine.fmt(engine.estimate_length(plan))}")
        return engine.finish(plan, a["mood"], [], OUT, a["work"], mode, lg, opts=opts)

    _run(jid, job)
    return jsonify(id=jid)


@app.route("/preview/<ana>/<int:idx>")
def prev(ana, idx):
    a = JOBS.get(ana)
    if not a or "tracks" not in a or idx >= len(a["tracks"]):
        return "not found", 404
    s = _num(request.args.get("s"), 0.0)
    e = _num(request.args.get("e"), s + 30)
    out = os.path.join(a["work"], f"pv_{idx}_{int(s * 10)}_{int(e * 10)}.mp3")
    done = a.setdefault("previews", {})
    if out not in done or not os.path.exists(done[out]):
        done[out] = engine.preview(a["tracks"][idx]["path"], s, e, out)
    p = done[out]
    return send_file(p, mimetype="audio/wav" if p.endswith(".wav") else "audio/mpeg")


@app.route("/status/<jid>")
def status(jid):
    j = JOBS.get(jid)
    if not j:
        return jsonify(state="error", error="unknown job", log=[])
    now = time.time()
    return jsonify(state=j["state"], log=j["log"][-80:], result=j["result"], error=j["error"],
                   idle=round(now - j.get("t", now)), elapsed=round(now - j.get("t0", now)))


@app.route("/debug")
def debug():
    """Last lines of the engine log, for 'Copy debug info'."""
    p = os.path.join(OUT, "engine.log")
    try:
        with open(p, encoding="utf-8", errors="replace") as f:
            lines = f.readlines()[-300:]
    except OSError:
        lines = ["(no engine log yet)"]
    import platform
    head = f"DJMixer debug | python {platform.python_version()} | numpy {__import__('numpy').__version__} | " \
           f"yt-dlp {__import__('yt_dlp').version.__version__} | android={engine.media.ON_ANDROID}\n"
    return app.response_class(head + "".join(lines), mimetype="text/plain")


@app.route("/file/<jid>/<kind>")
def file(jid, kind):
    r = (JOBS.get(jid) or {}).get("result") or {}
    path = r.get("mp3") if kind == "mp3" else r.get("guide_path")
    if not path or not os.path.exists(path):
        return "not found", 404
    return send_file(path, as_attachment=request.args.get("dl") == "1")


if __name__ == "__main__":
    print("", flush=True)
    print("=" * 56, flush=True)
    print("  DJMixer is running:  http://localhost:5050", flush=True)
    print("  Your browser should open by itself.", flush=True)
    print("  Keep this window open while you use DJMixer.", flush=True)
    print("  Tip: don't click inside this window (it pauses it).", flush=True)
    print("  If it shows 'Select' in the title, press Enter.", flush=True)
    print("=" * 56, flush=True)
    if not os.environ.get("DJMIXER_NO_BROWSER"):
        threading.Timer(1.2, lambda: webbrowser.open("http://localhost:5050")).start()
    app.run(host=os.environ.get("DJMIXER_HOST", "127.0.0.1"), port=5050, debug=False, threaded=True)

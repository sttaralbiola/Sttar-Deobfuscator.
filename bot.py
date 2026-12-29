from __future__ import annotations

import asyncio
import html
import json
import os
import re
import shutil
import signal
import tempfile
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import unquote

from aiohttp import web

from engine_quality import (
    is_partial_recovery,
    match_unstructured_jumps,
    parse_lift_summary,
    recovery_message,
    route_for_version,
    scan_output,
)

APP_DIR = Path(__file__).resolve().parent
ENGINE_ROOT = Path(os.environ.get("DEOB_ROOT", "/opt/luraph"))
ENGINE_BIN = Path(os.environ.get("DEOB_BIN", ENGINE_ROOT / "src/native/target/release/luraph-deob"))
LUAU_BIN = Path(os.environ.get("LUAU_BIN", ENGINE_ROOT / "src/bin/linux-x86_64/luau"))
LUAU_AST_BIN = Path(os.environ.get("LUAU_AST_BIN", ENGINE_ROOT / "src/bin/linux-x86_64/luau-ast"))
ENGINE_152_ROOT = Path(os.environ.get("DEOB_152_ROOT", "/opt/luraph152"))
ENGINE_152_ENTRY = Path(os.environ.get("DEOB_152_ENTRY", ENGINE_152_ROOT / "deob.js"))
LUAU_152_BIN = Path(os.environ.get("LUAU_152_BIN", ENGINE_152_ROOT / "bin/luau"))
LUAU_152_AST_BIN = Path(os.environ.get("LUAU_152_AST_BIN", ENGINE_152_ROOT / "bin/luau-ast"))
NODE_BIN = os.environ.get("NODE_BIN", "node")
PORT = int(os.environ.get("PORT", "10000"))
MAX_INPUT_MB = max(1, int(float(os.environ.get("MAX_UPLOAD_MB", "25"))))
MAX_INPUT = MAX_INPUT_MB * 1024 * 1024
MAX_OUTPUT = max(1, int(float(os.environ.get("MAX_OUTPUT_MB", "30")) * 1024 * 1024))
JOB_TIMEOUT = max(60, int(os.environ.get("JOB_TIMEOUT_SECONDS", "900")))
MAX_ACTIVE_JOBS = max(1, int(os.environ.get("MAX_ACTIVE_JOBS", "5")))
RESULT_TTL = max(300, int(os.environ.get("RESULT_TTL_SECONDS", "900")))
SYNTAX_CHECK_TIMEOUT = max(5, min(120, int(os.environ.get("SYNTAX_CHECK_TIMEOUT_SECONDS", "45"))))
POLL_LOG_LIMIT = 400

WORKERS = asyncio.Semaphore(1)
JOBS: dict[str, "Job"] = {}
TASKS: set[asyncio.Task[Any]] = set()
WATERMARK = b"-- Deobfuscated by: @sttar.dev | Discord"

@dataclass
class Job:
    job_id: str
    filename: str
    folder: Path
    input_path: Path
    output_path: Path
    version: str = "Automatic engine detection"
    engine_profile: str = "native-auto"
    status: str = "queued"
    created_at: float = field(default_factory=time.time)
    updated_at: float = field(default_factory=time.time)
    seq: int = 0
    events: list[dict[str, Any]] = field(default_factory=list)
    result: dict[str, Any] | None = None
    error: str | None = None
    process: asyncio.subprocess.Process | None = None

def add_event(job: Job, event_type: str, **data: Any) -> None:
    job.seq += 1
    job.events.append({"seq": job.seq, "type": event_type, **data})
    if len(job.events) > POLL_LOG_LIMIT:
        del job.events[: len(job.events) - POLL_LOG_LIMIT]
    job.updated_at = time.time()

INDEX_HTML = r'''<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<meta name="theme-color" content="#090a0e">
<title>Sttar Deobfuscator</title>
<style>
:root{color-scheme:dark;--bg:#090a0e;--panel:#11131a;--panel2:#0c0e14;--line:#242735;--text:#f0f1f6;--muted:#8b91a3;--accent:#8b7cff;--accent2:#6b5ce7;--green:#64d99b;--yellow:#f1c76b;--red:#ff777f}
*{box-sizing:border-box}body{margin:0;min-height:100vh;background:radial-gradient(900px 450px at 50% -170px,rgba(91,76,207,.25),transparent 70%),var(--bg);color:var(--text);font:14px/1.55 Inter,ui-sans-serif,system-ui,-apple-system,"Segoe UI",sans-serif}
main{width:min(900px,100%);margin:0 auto;padding:40px 18px 64px}.top{display:flex;align-items:center;gap:12px;margin-bottom:27px}.mark{width:42px;height:42px;border:1px solid #393354;border-radius:13px;display:grid;place-items:center;background:linear-gradient(145deg,#252044,#14131e);color:#c9c2ff;font-weight:800;font-size:20px;box-shadow:0 8px 28px #0005}.brand{font-size:12px;letter-spacing:.18em;color:#bcb5ff;font-weight:750}.subbrand{font-size:12px;color:var(--muted);margin-top:2px}.hero{margin:0 0 22px}.hero h1{font-size:clamp(29px,7vw,42px);line-height:1.1;letter-spacing:-.045em;margin:0;font-weight:780}.hero p{margin:10px 0 0;color:var(--muted);max-width:640px}.card{background:linear-gradient(180deg,rgba(20,22,31,.98),rgba(15,17,24,.98));border:1px solid var(--line);border-radius:17px;padding:19px;margin:14px 0;box-shadow:0 15px 50px #0002}.cardhead{display:flex;align-items:center;justify-content:space-between;gap:12px;margin-bottom:14px}.cardhead strong{font-size:14px}.tag{border:1px solid #343149;background:#191729;color:#bdb6ff;padding:4px 8px;border-radius:999px;font-size:11px;font-weight:650}.drop{display:block;padding:27px 15px;border:1px dashed #45435a;border-radius:13px;text-align:center;background:var(--panel2);cursor:pointer;transition:.16s}.drop.over,.drop:hover{border-color:var(--accent);background:#151425}.uploadicon{width:42px;height:42px;margin:0 auto 10px;display:grid;place-items:center;border-radius:12px;background:#201d36;color:#c4bcff;font-size:20px}.drop b{display:block;font-size:14px}.drop span{display:block;color:var(--muted);font-size:12px;margin-top:4px}.drop input{display:none}.filebar{display:flex;align-items:center;gap:10px;margin-top:13px;padding:10px 12px;border:1px solid var(--line);border-radius:11px;background:#0d0f15;min-width:0}.fileicon{width:34px;height:34px;flex:none;display:grid;place-items:center;border-radius:9px;background:#1a1d29;color:#b9b3ff;font-size:11px;font-weight:800}.fileinfo{min-width:0;flex:1}.filename{overflow:hidden;text-overflow:ellipsis;white-space:nowrap;font-weight:650;font-size:12px}.filesize{color:var(--muted);font-size:11px}.remove{border:0;background:transparent;color:var(--muted);font-size:18px;padding:4px 7px;cursor:pointer}.actions{display:flex;align-items:center;gap:10px;margin-top:15px}.hint{color:var(--muted);font-size:11px;flex:1}button{border:0;border-radius:10px;padding:11px 16px;font:700 13px/1.2 system-ui,sans-serif;cursor:pointer;transition:.15s}button:disabled{opacity:.4;cursor:not-allowed}.primary{background:linear-gradient(135deg,var(--accent),var(--accent2));color:white;box-shadow:0 8px 22px #6558d933}.primary:not(:disabled):hover{filter:brightness(1.1);transform:translateY(-1px)}.secondary{background:#1b1d27;color:#d5d7e0;border:1px solid #343746}.progresshead{display:flex;align-items:center;justify-content:space-between;gap:12px}.status{font-size:14px;font-weight:700}.elapsed{font:12px ui-monospace,monospace;color:var(--muted)}.version{display:inline-flex;align-items:center;gap:7px;margin-top:8px;color:var(--muted);font-size:12px}.dot{width:7px;height:7px;border-radius:50%;background:var(--accent)}.steps{display:grid;grid-template-columns:repeat(3,1fr);gap:8px;margin:17px 0 13px}.step{border-top:2px solid #292c38;padding-top:8px;color:#747a8b;font-size:11px}.step.active{border-color:var(--accent);color:#e3e1ff}.step.done{border-color:var(--green);color:#c5efd9}.console{background:#090b10;border:1px solid #232633;border-radius:11px;padding:12px;height:205px;overflow:auto;font:11px/1.7 ui-monospace,SFMono-Regular,Consolas,monospace;color:#aeb6ca;white-space:pre-wrap;word-break:break-word}.logline{display:block}.logline:first-child{color:#c7c1ff}.resultline{display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap}.resulttitle{font-weight:750}.resultmeta{font-size:11px;color:var(--muted);margin-top:2px}.notice{border:1px solid #51452d;background:#211d14;color:#e8cf9b;border-radius:10px;padding:10px 12px;font-size:12px;margin:13px 0}.notice.good{border-color:#28513e;background:#102018;color:#b0ebc8}.preview{margin:12px 0 0;background:#090b10;border:1px solid #232633;border-radius:11px;padding:13px;max-height:310px;overflow:auto;color:#cbd2e4;font:11px/1.65 ui-monospace,monospace;white-space:pre}.hidden{display:none!important}.footer{margin:20px 4px 0;color:#686f81;font-size:11px;display:flex;justify-content:space-between;gap:14px;flex-wrap:wrap}.footer a{color:#a29aff;text-decoration:none}.footer a:hover{text-decoration:underline}
@media(max-width:560px){main{padding:24px 13px 40px}.card{padding:14px;border-radius:14px}.actions{align-items:stretch;flex-direction:column}.actions button{width:100%}.hint{text-align:center}.steps{gap:6px}.step{font-size:10px}.console{height:180px}.resultline{align-items:flex-start}.top{margin-bottom:22px}}

/* Graphite refresh: restrained motion and a monochrome interface. */
:root{
  color-scheme:dark;
  --bg:#08090a;--panel:#121416;--panel2:#0d0f10;--line:#292d30;
  --text:#f1f3f4;--muted:#92999e;--accent:#d4d9dd;--accent2:#858d93;
  --green:#aeb8b1;--yellow:#c0b9a7;--red:#c5a6a6
}
html{scroll-behavior:smooth}
body{
  background:
    radial-gradient(850px 430px at 50% -190px,rgba(174,184,190,.13),transparent 72%),
    radial-gradient(540px 360px at 100% 20%,rgba(105,115,122,.065),transparent 72%),
    var(--bg)
}
body:before{
  content:"";position:fixed;inset:0;pointer-events:none;z-index:-1;opacity:.2;
  background-image:linear-gradient(rgba(255,255,255,.018) 1px,transparent 1px),linear-gradient(90deg,rgba(255,255,255,.018) 1px,transparent 1px);
  background-size:48px 48px;mask-image:linear-gradient(to bottom,black,transparent 76%)
}
main{isolation:isolate}
.top,.hero,.card,.footer{animation:graphite-enter .65s cubic-bezier(.2,.75,.25,1) both}
.top{animation-delay:.02s}
.hero{animation-delay:.08s}
.card:nth-of-type(1){animation-delay:.13s}
#live,#result{animation:graphite-enter .42s cubic-bezier(.2,.75,.25,1) both}
.mark{
  position:relative;overflow:hidden;border-color:#485057;
  background:linear-gradient(145deg,#3a4146,#171a1c 72%);
  color:#f4f6f7;box-shadow:0 8px 30px rgba(0,0,0,.36),inset 0 1px rgba(255,255,255,.13)
}
.mark:after{
  content:"";position:absolute;inset:-80% auto -80% -55%;width:42%;
  background:linear-gradient(90deg,transparent,rgba(255,255,255,.23),transparent);
  transform:rotate(22deg);animation:mark-sweep 6.5s ease-in-out infinite
}
.brand{color:#d2d7da}
.hero h1{
  background:linear-gradient(105deg,#fff 8%,#c5cbd0 48%,#858e94 100%);
  color:transparent;background-clip:text;-webkit-background-clip:text
}
.hero p{color:#a2a9ad}
.card{
  background:linear-gradient(160deg,rgba(21,24,26,.97),rgba(13,15,16,.98));
  border-color:#2c3134;box-shadow:0 20px 60px rgba(0,0,0,.25),inset 0 1px rgba(255,255,255,.025);
  transition:border-color .22s ease,transform .22s ease,box-shadow .22s ease
}
.card:hover{border-color:#3d4448;box-shadow:0 24px 70px rgba(0,0,0,.33),inset 0 1px rgba(255,255,255,.035)}
.tag{border-color:#3c4246;background:#1a1e20;color:#d5dadd;letter-spacing:.06em}
.drop{
  background:linear-gradient(145deg,#0e1011,#101315);border-color:#454c50;
  transition:border-color .22s ease,background .22s ease,transform .22s ease,box-shadow .22s ease
}
.drop:hover,.drop.over{
  border-color:#a2abb0;background:#15191b;box-shadow:inset 0 0 0 1px rgba(210,218,222,.06),0 12px 32px rgba(0,0,0,.16);
  transform:translateY(-2px)
}
.uploadicon,.fileicon{background:linear-gradient(145deg,#282e32,#171b1e);color:#e1e5e7;border:1px solid #353d41}
.filebar{background:#0b0d0e;border-color:#2c3235}
.remove{transition:color .15s ease,transform .15s ease}
.remove:hover{color:#fff;transform:rotate(90deg)}
button{transition:transform .16s ease,filter .18s ease,box-shadow .18s ease,background .18s ease}
button:active{transform:scale(.975)}
.primary{
  color:#111416;background:linear-gradient(135deg,#e2e6e8,#9ca5aa);
  box-shadow:0 8px 24px rgba(150,160,165,.13),inset 0 1px rgba(255,255,255,.5)
}
.primary:not(:disabled):hover{
  filter:brightness(1.08);transform:translateY(-2px);
  box-shadow:0 12px 30px rgba(170,180,185,.2),inset 0 1px rgba(255,255,255,.55)
}
.secondary{background:#202528;color:#e1e5e7;border-color:#3c4448}
.step{border-color:#30373b}
.step.active{border-color:#c1c9cd;color:#f1f3f4}
.step.done{border-color:#7f9287;color:#c3d0c8}
.console{background:#080a0b;border-color:#282e31;color:#bdc5c9;box-shadow:inset 0 1px 14px rgba(0,0,0,.24)}
.logline:first-child{color:#e1e5e7}
.dot{background:#c1c9cd;box-shadow:0 0 0 4px rgba(193,201,205,.08);animation:dot-breathe 2.4s ease-in-out infinite}
.notice{border-color:#484c4d;background:#191c1d;color:#d3d7d8}
.notice.good{border-color:#3c4841;background:#121715;color:#cad4cd}
.preview{background:#080a0b;border-color:#282e31;color:#d3d9dc}
.footer{color:#777f84}
.footer a{color:#c9d0d3}
.elapsed{color:#b0b8bc}
@keyframes graphite-enter{
  from{opacity:0;transform:translateY(12px)}
  to{opacity:1;transform:translateY(0)}
}
@keyframes mark-sweep{
  0%,64%{left:-55%;opacity:0}
  70%{opacity:1}
  88%,100%{left:130%;opacity:0}
}
@keyframes dot-breathe{
  0%,100%{box-shadow:0 0 0 4px rgba(193,201,205,.07)}
  50%{box-shadow:0 0 0 7px rgba(193,201,205,.025)}
}
@media(hover:hover){.card:hover{transform:translateY(-1px)}}
@media(prefers-reduced-motion:reduce){
  *,*:before,*:after{animation-duration:.01ms!important;animation-iteration-count:1!important;scroll-behavior:auto!important;transition-duration:.01ms!important}
}

</style>
</head>
<body>
<main>
  <div class="top"><div class="mark">S</div><div><div class="brand">STTAR TOOLS</div><div class="subbrand">Lua / Luau analysis workspace</div></div></div>
  <header class="hero"><h1>Sttar Deobfuscator</h1><p>Upload a protected Lua script. The engine detects the Luraph format, runs the recovery pipeline, and prepares a text download.</p><p style="font-size:12px">Version profiles: v14.7–v14.9 use the native v14 model; v15.0/v15.1 use the native v15 model; v15.2 uses a separate experimental Linux engine. v15.2 may return partial recovery, so check the result notice.</p></header>

  <section class="card">
    <div class="cardhead"><strong>Source file</strong><span class="tag">AUTO DETECT</span></div>
    <label class="drop" id="drop"><div class="uploadicon">↑</div><b>Drop your script here</b><span>or tap to browse · .lua, .luau, .txt · up to __MAX_UPLOAD_MB__ MB</span><input id="file" type="file" accept=".lua,.luau,.txt,text/plain"></label>
    <div id="filebar" class="filebar hidden"><div class="fileicon">LUA</div><div class="fileinfo"><div id="filename" class="filename"></div><div id="filesize" class="filesize"></div></div><button class="remove" id="remove" aria-label="Remove file">×</button></div>
    <div class="actions"><span class="hint">Use scripts you own or are authorized to analyze.</span><button id="go" class="primary" disabled>Deobfuscate <span aria-hidden="true">↗</span></button></div>
  </section>

  <section class="card hidden" id="live">
    <div class="progresshead"><div id="status" class="status" aria-live="polite">Preparing job…</div><div id="elapsed" class="elapsed">0s</div></div>
    <div class="version"><span class="dot"></span><span id="version">Waiting for version detection</span></div>
    <div class="steps"><div class="step" id="s0">01 · Detect & capture</div><div class="step" id="s1">02 · Lift VM</div><div class="step" id="s2">03 · Write output</div></div>
    <div class="console" id="console" aria-live="polite"></div>
  </section>

  <section class="card hidden" id="result">
    <div class="resultline"><div><div id="resulttitle" class="resulttitle">Deobfuscation finished</div><div id="resultmeta" class="resultmeta"></div></div><a id="download" href="#" class="primary" style="text-decoration:none;padding:10px 14px;border-radius:10px;font-size:12px">Download .txt ↓</a></div>
    <div id="notice" class="notice good"></div>
    <pre id="preview" class="preview"></pre>
  </section>
  <div class="footer"><span>Sttar Deobfuscator · Render</span><span>Results are temporary and expire automatically.</span></div>
</main>
<script>
const $=id=>document.getElementById(id);const MAX_UPLOAD_MB=__MAX_UPLOAD_MB__;let selected=null,busy=false,start=0,clock=null;
const stageIds=['s0','s1','s2'];
function fmt(n){return n<1024?`${n} B`:n<1048576?`${(n/1024).toFixed(1)} KB`:`${(n/1048576).toFixed(2)} MB`}
function updateButton(){$('go').disabled=busy||!selected}
function choose(f){
  if(!f)return;
  const ext=(f.name.split('.').pop()||'').toLowerCase();
  if(!['lua','luau','txt'].includes(ext)){$('status').textContent='Unsupported file type';$('live').classList.remove('hidden');return}
  if(f.size>MAX_UPLOAD_MB*1024*1024){$('status').textContent='File is larger than '+MAX_UPLOAD_MB+' MB';$('live').classList.remove('hidden');return}
  selected=f;$('filename').textContent=f.name;$('filesize').textContent=fmt(f.size);
  $('filebar').classList.remove('hidden');$('drop').classList.add('hidden');
  $('live').classList.add('hidden');$('result').classList.add('hidden');updateButton();
}
function resetFile(){selected=null;$('file').value='';$('filebar').classList.add('hidden');$('drop').classList.remove('hidden');updateButton()}
$('file').addEventListener('change',e=>choose(e.target.files[0]));$('remove').onclick=resetFile;
for(const name of ['dragover','dragleave','drop'])$('drop').addEventListener(name,e=>{e.preventDefault();if(name==='dragover')$('drop').classList.add('over');if(name==='dragleave')$('drop').classList.remove('over');if(name==='drop'){$('drop').classList.remove('over');choose(e.dataTransfer.files[0])}});
function appendLog(line){const node=document.createElement('span');node.className='logline';node.textContent=line;$('console').appendChild(node);while($('console').childNodes.length>350)$('console').firstChild.remove();$('console').scrollTop=$('console').scrollHeight}
function step(n){stageIds.forEach((id,i)=>$(id).className='step '+(i<n?'done':i===n?'active':''))}
function finishTimer(){busy=false;clearInterval(clock);updateButton()}
function event(e){if(e.type==='queued')$('status').textContent='Waiting for an available worker…';if(e.type==='detect'){ $('version').textContent=[e.version,e.engine].filter(Boolean).join(' · ')||'Luraph format detected'; appendLog('Version detection: '+(e.version||'automatic signature detection')+(e.engine?' · '+e.engine:''));}if(e.type==='stage'){const p=Number(e.phase)||0;step(Math.max(0,Math.min(2,p)));$('status').textContent=(e.label||['Capturing protected program','Lifting virtual machine','Writing recovered source'][p]||'Working…')+(e.round!=null?' · round '+e.round:'')}if(e.type==='log')appendLog(e.line||'');if(e.type==='beat'){$('elapsed').textContent=Math.floor((Date.now()-start)/1000)+'s'}if(e.type==='error'){$('status').textContent='Deobfuscation failed';appendLog('ERROR: '+(e.message||'Unknown error'));finishTimer()}if(e.type==='done'){step(3);finishTimer();$('status').textContent=e.partial?'Partial recovery — output is incomplete':'Finished';$('resulttitle').textContent=e.trace?'Behaviour trace only':e.partial?'Partial recovery':'Deobfuscation complete';$('resultmeta').textContent=`${fmt(e.bytes||0)} output · ${Number(e.seconds||0).toFixed(1)}s`+(e.functions!=null?` · ${e.functions} functions`:'')+(e.unlifted!=null?` · ${e.unlifted} unlifted blocks`:' · lift stats unavailable')+(e.unstructured_jumps!=null?` · ${e.unstructured_jumps} unstructured jumps`:' · CFG stats unavailable')+(e.syntax_valid?' · syntax valid':' · syntax check failed')+(e.partial?` · ${e.lift_markers||0} unresolved markers · ${e.closure_stubs||0} closure stubs · ${e.runtime_stubs||0} runtime stubs`:'');$('notice').textContent=e.message||'Output is ready.';$('notice').className='notice '+(e.partial?'':'good');$('preview').textContent=e.preview||'No text preview available.';$('download').href='/download/'+encodeURIComponent(e.job_id);$('result').classList.remove('hidden');$('result').scrollIntoView({behavior:'smooth',block:'start'})}}
const sleep=ms=>new Promise(resolve=>setTimeout(resolve,ms));
$('go').onclick=async()=>{
  if(!selected||busy)return;
  busy=true;updateButton();
  $('live').classList.remove('hidden');$('result').classList.add('hidden');
  $('console').textContent='';$('version').textContent='Detecting version…';
  $('status').textContent='Uploading file to temporary storage…';step(0);
  start=Date.now();clearInterval(clock);$('elapsed').textContent='0s';
  clock=setInterval(()=>$('elapsed').textContent=Math.floor((Date.now()-start)/1000)+'s',500);
  try{
    const r=await fetch('/api/deobfuscate',{
      method:'POST',
      headers:{'X-Filename':encodeURIComponent(selected.name)},
      body:selected
    });
    if(!r.ok){event({type:'error',message:await r.text()||'Upload failed.'});return}
    const accepted=await r.json(), id=accepted.job_id;
    if(!id){event({type:'error',message:'The server did not return a job ID.'});return}
    let cursor=0;
    while(busy){
      await new Promise(resolve=>setTimeout(resolve,850));
      const p=await fetch('/api/jobs/'+encodeURIComponent(id)+'?after='+cursor,{cache:'no-store'});
      if(!p.ok){
        event({type:'error',message:p.status===404?'The job was cleared because the service restarted. Please upload the file again.':'Could not check the job status ('+p.status+').'});
        return;
      }
      const state=await p.json();
      for(const item of state.events||[]){cursor=Math.max(cursor,item.seq||cursor);event(item)}
      if(state.status==='done'&&!(state.events||[]).some(item=>item.type==='done')&&state.result)event({type:'done',...state.result});
      if(state.status==='error'&&!(state.events||[]).some(item=>item.type==='error'))event({type:'error',message:state.error||'The engine stopped unexpectedly.'});
      if(state.status==='done'||state.status==='error')break;
    }
  }catch(err){
    event({type:'error',message:'Could not reach the server. The job may have been interrupted; submit the file again.'});
  }
};
</script>
</body>
</html>'''


def detect_version(source: bytes) -> str:
    head = source[:65536].decode("utf-8", errors="ignore")
    match = re.search(r"Luraph\s+Obfuscator\s+v(\d+(?:\.\d+)?)", head, re.IGNORECASE)
    if match:
        return f"Luraph v{match.group(1)}"
    if "Luraph" in head[:3000]:
        return "Luraph (version inferred by engine)"
    if "setmetatable({[" in head and "bit32" in head[:16000]:
        return "Luraph VM signature (headerless)"
    return "Automatic engine detection"


def safe_filename(value: str) -> str:
    value = value.split("/", 1)[0].split("\\", 1)[-1]
    value = re.sub(r"[^A-Za-z0-9._ -]", "_", value).strip(" .")
    return value[:100] or "script.lua"


def strip_ansi(value: str) -> str:
    return re.sub(r"\x1b\[[0-?]*[ -/]*[@-~]", "", value)


def stage_for(line: str) -> tuple[int, str] | None:
    value = line.lower()
    if any(word in value for word in ("trace", "captur", "detect", "instrument")):
        return 0, "Capturing and decrypting the Luraph payload"
    if any(word in value for word in ("devirt", "lift", "function", "constant round")):
        return 1, "Lifting virtual machine functions"
    if any(word in value for word in ("write", "output", "result", "finish", "done")):
        return 2, "Preparing the recovered source"
    return None


async def cleanup_jobs() -> None:
    now = time.time()
    expired = [
        key for key, job in JOBS.items()
        if job.status in {"done", "error"} and now - job.updated_at > RESULT_TTL
    ]
    for key in expired:
        job = JOBS.pop(key, None)
        if job:
            shutil.rmtree(job.folder, ignore_errors=True)


def normalize_watermark(path: Path) -> None:
    temp_path = path.with_suffix(path.suffix + ".normalized")
    with path.open("rb") as source, temp_path.open("wb") as target:
        first = source.readline(4096)
        if first.lstrip().startswith(b"-- Deobfuscated by"):
            target.write(WATERMARK + b"\n")
        else:
            target.write(first)
        shutil.copyfileobj(source, target, length=1024 * 1024)
    os.replace(temp_path, path)


async def kill_process_group(proc: asyncio.subprocess.Process) -> None:
    if proc.returncode is not None:
        return
    try:
        os.killpg(proc.pid, signal.SIGKILL)
    except ProcessLookupError:
        pass
    try:
        await asyncio.wait_for(proc.wait(), timeout=3)
    except asyncio.TimeoutError:
        proc.kill()


async def validate_luau_output(path: Path) -> tuple[bool, str]:
    """Parse the generated file with Luau's AST tool; never execute the output."""
    proc: asyncio.subprocess.Process | None = None
    try:
        proc = await asyncio.create_subprocess_exec(
            str(LUAU_AST_BIN), str(path),
            stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.PIPE,
            start_new_session=True,
            limit=64 * 1024,
        )
        _, stderr = await asyncio.wait_for(proc.communicate(), timeout=SYNTAX_CHECK_TIMEOUT)
        if proc.returncode == 0:
            return True, ""
        detail = (stderr or b"").decode("utf-8", errors="replace").strip()
        return False, (detail or f"Luau parser exited with code {proc.returncode}")[:500]
    except asyncio.TimeoutError:
        if proc:
            await kill_process_group(proc)
        return False, f"Luau syntax check exceeded {SYNTAX_CHECK_TIMEOUT} seconds"
    except Exception as exc:
        if proc:
            await kill_process_group(proc)
        return False, (str(exc).strip() or "Luau syntax validation could not run")[:500]


async def run_job(job: Job) -> None:
    engine_stats: dict[str, Any] = {"summaries": []}
    proc: asyncio.subprocess.Process | None = None
    try:
        add_event(job, "queued", message="Waiting for the available engine worker…")
        async with WORKERS:
            job.status = "running"
            add_event(job, "stage", phase=0, label="Starting isolated analysis")
            add_event(job, "log", line=f"Engine profile: {job.engine_profile} ({job.version})")
            add_event(job, "log", line="Starting the Luraph analysis engine…")
            env = os.environ.copy()
            env.update({
                "DEOB_ROOT": str(ENGINE_ROOT),
                "LUAU_BIN": str(LUAU_BIN),
                "LUAU_AST_BIN": str(LUAU_AST_BIN),
                "TMPDIR": str(job.folder),
                "HOME": str(job.folder),
                "NO_COLOR": "1",
                "DEOB_LUAU_MEM_KB": os.environ.get("DEOB_LUAU_MEM_KB", "327680"),
                "DEVIRT_MAX_FULL_LIFTS": "10",
                "DEOB_CANDIDATE_TIMEOUT_MS": "600000",
            })
            if job.engine_profile == "node-v152":
                env.update({
                    "LUAU_BIN": str(LUAU_152_BIN),
                    "LUAU_AST_BIN": str(LUAU_152_AST_BIN),
                    "PYTHON_BIN": "/usr/bin/python3",
                    "DEOB_MEMORY_MIB": "384",
                    "DEOB_FAST": "1",
                })
                command = [
                    NODE_BIN, str(ENGINE_152_ENTRY), str(job.input_path), "-o", str(job.output_path),
                    "--timeout", str(min(JOB_TIMEOUT, 60)), "--max-runs", "3", "--devirt-rounds", "30",
                ]
                engine_cwd = ENGINE_152_ROOT
            else:
                command = [
                    str(ENGINE_BIN), str(job.input_path), "-o", str(job.output_path), "--json", "--verbose",
                    "--timeout", str(min(JOB_TIMEOUT, 300)), "--budget", "120", "--max-runs", "12",
                ]
                engine_cwd = ENGINE_ROOT
            proc = await asyncio.create_subprocess_exec(
                *command, cwd=str(engine_cwd), env=env,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.STDOUT,
                start_new_session=True,
                limit=8 * 1024 * 1024,
            )
            job.process = proc
            started = time.monotonic()
            last_beat = started
            current_stage = 0
            while True:
                if time.monotonic() - started > JOB_TIMEOUT:
                    await kill_process_group(proc)
                    raise TimeoutError(f"Processing exceeded the {JOB_TIMEOUT}-second time limit.")
                try:
                    line = await asyncio.wait_for(proc.stdout.readline(), timeout=1.5)
                except asyncio.TimeoutError:
                    if proc.returncode is not None:
                        break
                    if time.monotonic() - last_beat >= 5:
                        add_event(job, "beat")
                        last_beat = time.monotonic()
                    continue
                if not line:
                    break
                text = strip_ansi(line.decode("utf-8", errors="replace")).rstrip()
                if not text:
                    continue
                try:
                    obj = json.loads(text)
                except json.JSONDecodeError:
                    obj = None
                if isinstance(obj, dict) and obj.get("event") == "start":
                    detected = str(obj.get("version") or obj.get("format") or "").strip()
                    if detected and detected.lower() not in {"unknown", "generic"}:
                        version_label = detected if detected.lower().startswith("luraph") else f"Luraph {detected}"
                        add_event(job, "detect", version=version_label, engine=job.engine_profile)
                        add_event(job, "log", line=f"Engine detected {detected} ({obj.get('format', 'Luraph')}).")
                    continue
                if isinstance(obj, dict) and obj.get("event") == "stage":
                    stage_name = str(obj.get("stage") or "").lower()
                    phase = {"capture": 0, "lift": 1, "write": 2}.get(stage_name, current_stage)
                    current_stage = max(current_stage, phase)
                    labels = {
                        0: "Capturing and decrypting the Luraph payload",
                        1: "Lifting virtual machine functions",
                        2: "Preparing the recovered source",
                    }
                    add_event(job, "stage", phase=current_stage, label=labels[current_stage], round=obj.get("round"))
                    continue
                if isinstance(obj, dict) and obj.get("event") == "done":
                    engine_stats.update({
                        "trace": bool(obj.get("trace")),
                        "functions": obj.get("functions"),
                        "unlifted": obj.get("unlifted"),
                    })
                    add_event(job, "log", line="Engine finished its recovery pass.")
                    continue
                line_text = str(obj.get("message") or obj.get("step") or obj.get("line") or obj.get("status") or text) if isinstance(obj, dict) else text
                line_text = html.unescape(line_text)
                summary = parse_lift_summary(line_text)
                if summary:
                    engine_stats.setdefault("summaries", []).append(summary)
                if "Deobfuscated Successfully! :3" in line_text:
                    line_text = line_text.replace(
                        "Deobfuscated Successfully! :3",
                        "Engine finished its pass; recovery completeness checked separately."
                    )
                if "[*] done:" in line_text:
                    line_text = re.sub(
                        r"\[\*\] done:.*",
                        "Process finished; output produced. Recovery completeness is checked separately.",
                        line_text
                    )
                classified = stage_for(line_text)
                if classified and classified[0] > current_stage:
                    current_stage = classified[0]
                    add_event(job, "stage", phase=current_stage, label=classified[1])
                add_event(job, "log", line=line_text[:1200])

            return_code = await asyncio.wait_for(proc.wait(), timeout=5)
            job.process = None
            if return_code != 0 or not job.output_path.is_file():
                raise RuntimeError("The engine could not produce a recovered source file. The process may have reached its memory limit or encountered an unsupported sample.")
            output_size = job.output_path.stat().st_size
            if output_size <= 0 or output_size > MAX_OUTPUT:
                raise RuntimeError(f"The generated output is empty or exceeds the {MAX_OUTPUT // (1024 * 1024)} MB output limit.")
            normalize_watermark(job.output_path)
            output_size = job.output_path.stat().st_size
            with job.output_path.open("rb") as result_file:
                preview = result_file.read(12000).decode("utf-8", errors="replace")
            counts = scan_output(job.output_path)
            syntax_valid, syntax_error = await validate_luau_output(job.output_path)
            if job.engine_profile == "node-v152":
                with job.output_path.open("rb") as detected_output:
                    if b"ENVLOG TRACE:" in detected_output.read(4096):
                        engine_stats["trace"] = True
                summaries = engine_stats.get("summaries", [])
                if summaries:
                    final_summary = summaries[-1]
                    engine_stats["functions"] = final_summary["functions"]
                    engine_stats["unlifted"] = final_summary["unlifted"]
            functions_value = engine_stats.get("functions")
            unlifted_value = engine_stats.get("unlifted")
            functions = int(functions_value) if functions_value is not None else None
            engine_unlifted = int(unlifted_value) if unlifted_value is not None else None
            unstructured_jumps = match_unstructured_jumps(
                engine_stats.get("summaries", []), functions, engine_unlifted
            )
            trace = bool(engine_stats.get("trace"))
            partial = is_partial_recovery(
                trace=trace,
                unlifted=engine_unlifted,
                unstructured_jumps=unstructured_jumps,
                counts=counts,
                syntax_valid=syntax_valid,
            )
            elapsed = time.monotonic() - started
            message = recovery_message(
                trace=trace,
                unlifted=engine_unlifted,
                unstructured_jumps=unstructured_jumps,
                counts=counts,
                syntax_valid=syntax_valid,
                syntax_error=syntax_error,
            )
            job.result = {
                "job_id": job.job_id, "file": "Sttar-Deobfuscated.txt",
                "bytes": output_size, "seconds": elapsed, "partial": partial,
                "unlifted": engine_unlifted, "unstructured_jumps": unstructured_jumps,
                "lift_markers": counts["lift_markers"],
                "runtime_stubs": counts["runtime_stubs"],
                "closure_stubs": counts["closure_stubs"],
                "runtime_errors": counts["runtime_errors"],
                "functions": functions, "syntax_valid": syntax_valid,
                "syntax_error": syntax_error, "engine_profile": job.engine_profile,
                "version": job.version, "trace": trace,
                "message": message, "preview": preview,
            }
            job.status = "done"
            add_event(job, "done", **job.result)
            print(f"[job] {job.filename} | {output_size} output bytes | {elapsed:.1f}s | partial={partial} | engine_unlifted={engine_unlifted} | lift_markers={counts['lift_markers']} | runtime_stubs={counts['runtime_stubs']}", flush=True)
    except asyncio.CancelledError:
        if proc:
            await kill_process_group(proc)
        job.status = "error"
        job.error = "The service restarted or the job was cancelled before finishing."
        add_event(job, "error", message=job.error)
        raise
    except Exception as exc:
        if proc:
            await kill_process_group(proc)
        job.process = None
        job.status = "error"
        job.error = (str(exc).strip() or "Unknown engine error.")[:700]
        add_event(job, "error", message=job.error)
        print(f"[job] {job.filename} failed: {type(exc).__name__}: {job.error}", flush=True)


async def index(_: web.Request) -> web.Response:
    return web.Response(
        text=INDEX_HTML.replace("__MAX_UPLOAD_MB__", str(MAX_INPUT_MB)),
        content_type="text/html", charset="utf-8"
    )


async def health(_: web.Request) -> web.Response:
    engine_ok = (
        ENGINE_BIN.is_file() and LUAU_BIN.is_file() and LUAU_AST_BIN.is_file()
        and ENGINE_152_ENTRY.is_file() and LUAU_152_BIN.is_file() and LUAU_152_AST_BIN.is_file()
    )
    return web.json_response({"status": "ok" if engine_ok else "degraded", "engine": engine_ok}, status=200 if engine_ok else 503)


async def create_job(request: web.Request) -> web.Response:
    await cleanup_jobs()
    filename = safe_filename(unquote(request.headers.get("X-Filename", "script.lua")))
    if Path(filename).suffix.lower() not in {".lua", ".luau", ".txt"}:
        raise web.HTTPUnsupportedMediaType(text="Only .lua, .luau and .txt files are accepted.")
    if not ENGINE_BIN.is_file():
        raise web.HTTPServiceUnavailable(text="The native deobfuscation engine is not installed on this server.")
    if route["profile"] == "node-v152" and not (
        ENGINE_152_ENTRY.is_file() and LUAU_152_BIN.is_file() and LUAU_152_AST_BIN.is_file()
    ):
        raise web.HTTPServiceUnavailable(text="The experimental v15.2 engine is not installed on this server.")

    job_id = uuid.uuid4().hex
    folder = Path(tempfile.mkdtemp(prefix=f"sttar-{job_id[:8]}-"))
    input_path = folder / "input.lua"
    output_path = folder / "Sttar-Deobfuscated.lua"
    total = 0
    head = bytearray()
    try:
        with input_path.open("wb") as target:
            async for chunk in request.content.iter_chunked(1024 * 1024):
                total += len(chunk)
                if total > MAX_INPUT:
                    raise web.HTTPRequestEntityTooLarge(max_size=MAX_INPUT, actual_size=total)
                if b"\x00" in chunk:
                    raise web.HTTPUnsupportedMediaType(text="Binary files are not supported. Upload a text Lua/Luau file.")
                if len(head) < 65536:
                    head.extend(chunk[:65536 - len(head)])
                target.write(chunk)
        if total == 0:
            raise web.HTTPBadRequest(text="The uploaded file is empty.")
    except Exception:
        shutil.rmtree(folder, ignore_errors=True)
        raise

    detected_version = detect_version(bytes(head))
    route = route_for_version(detected_version)
    if route["supported"] is False:
        shutil.rmtree(folder, ignore_errors=True)
        raise web.HTTPUnprocessableEntity(text=route["reason"] or "This Luraph version is not supported.")

    active = sum(job.status in {"queued", "running"} for job in JOBS.values())
    if active >= MAX_ACTIVE_JOBS:
        shutil.rmtree(folder, ignore_errors=True)
        raise web.HTTPTooManyRequests(text="The job queue is full. Wait for a current job to finish.")

    job = Job(
        job_id, filename, folder, input_path, output_path,
        version=detected_version,
        engine_profile=route["profile"] or "native-auto",
    )
    JOBS[job_id] = job
    add_event(job, "queued", filename=filename, size=total, message="Upload complete. Waiting for the engine worker…")
    add_event(job, "detect", version=detected_version, engine=route["engine"])
    task = asyncio.create_task(run_job(job), name=f"deobfuscate-{job_id}")
    TASKS.add(task)
    task.add_done_callback(TASKS.discard)
    return web.json_response({"job_id": job_id, "status": job.status, "size": total}, status=202)


async def job_status(request: web.Request) -> web.Response:
    await cleanup_jobs()
    job = JOBS.get(request.match_info["job_id"])
    if not job:
        raise web.HTTPNotFound(text="This job is no longer available. The server may have restarted; please submit the file again.")
    try:
        after = max(0, int(request.query.get("after", "0")))
    except ValueError:
        after = 0
    return web.json_response({
        "job_id": job.job_id,
        "status": job.status,
        "events": [event for event in job.events if event["seq"] > after],
        "next_seq": job.seq,
        "error": job.error,
        "result": job.result,
    }, headers={"Cache-Control": "no-store"})


async def download(request: web.Request) -> web.StreamResponse:
    await cleanup_jobs()
    job = JOBS.get(request.match_info["job_id"])
    if not job or job.status != "done" or not job.output_path.is_file():
        raise web.HTTPNotFound(text="This download is not ready or has expired. Run the deobfuscator again.")
    return web.FileResponse(
        job.output_path,
        headers={
            "Content-Type": "text/plain; charset=utf-8",
            "Content-Disposition": 'attachment; filename="Sttar-Deobfuscated.txt"',
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )


def create_app() -> web.Application:
    app = web.Application(client_max_size=MAX_INPUT)
    app.router.add_get("/", index)
    app.router.add_get("/health", health)
    app.router.add_post("/api/deobfuscate", create_job)
    app.router.add_get("/api/jobs/{job_id}", job_status)
    app.router.add_get("/download/{job_id}", download)
    return app


if __name__ == "__main__":
    print(f"[+] Sttar Deobfuscator listening on :{PORT}", flush=True)
    print(f"[+] Engine binary: {ENGINE_BIN}", flush=True)
    web.run_app(create_app(), host="0.0.0.0", port=PORT, access_log=None)

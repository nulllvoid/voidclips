'use strict';
const $ = (s, ctx=document) => ctx.querySelector(s);
const $$ = (s, ctx=document) => [...ctx.querySelectorAll(s)];
const main = $('#main'), modal = $('#modal');
const esc = v => String(v ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;', '<':'&lt;', '>':'&gt;', '"':'&quot;', "'":'&#39;'}[c]));
const dur = n => Math.floor(Math.round(n)/60) + ':' + String(Math.round(n)%60).padStart(2,'0');
const paths = {
  studio:'<path d="M4 4h16v16H4zM4 9h16M9 4 6 9m9-5-3 5m9-5-3 5"/><path d="m11 12 4 2.5-4 2.5z" fill="currentColor" stroke="none"/>',
  clipstudio:'<path d="M3 8V4h5m8 0h5v4M3 16v4h5m8 0h5v-4M5 11v2m3-4v6m4-9v12m4-9v6m3-4v2" stroke-linecap="round"/>',
  library:'<rect x="3" y="3" width="7" height="7" rx="1.6"/><rect x="14" y="3" width="7" height="7" rx="1.6"/><rect x="3" y="14" width="7" height="7" rx="1.6"/><rect x="14" y="14" width="7" height="7" rx="1.6"/>',
  styles:'<path d="m12 2 10 5-10 5L2 7zM2 12l10 5 10-5M2 17l10 5 10-5"/>',
  approved:'<circle cx="12" cy="12" r="9"/><path d="m8 12 3 3 5-6"/>',
  published:'<path d="M20 3 3 10l7 3 4 8 6-18zM10 13 20 3"/>',
  results:'<path d="M4 20V10m8 10V4m8 16v-7"/>',
  themeLight:'<circle cx="12" cy="12" r="4"/><path d="M12 2v2m0 16v2M2 12h2m16 0h2M5 5l1.5 1.5m11 11L19 19M5 19l1.5-1.5m11-11L19 5"/>',
  themeDark:'<path d="M20.8 13A9 9 0 0 1 11 3.2 9 9 0 1 0 20.8 13z"/>',
  gear:'<circle cx="12" cy="12" r="3"/><path d="M10 2h4l.7 2.4 2.2 1.2 2.4-.5 2 3.5-1.7 1.9v3l1.7 1.9-2 3.5-2.4-.5-2.2 1.2L14 22h-4l-.7-2.4-2.2-1.2-2.4.5-2-3.5 1.7-1.9v-3L2.7 8.6l2-3.5 2.4.5 2.2-1.2z"/>',
  search:'<circle cx="10" cy="10" r="7"/><path d="m15 15 6 6"/>',
  list:'<path d="M8 5h13M8 12h13M8 19h13M3 5h.1M3 12h.1M3 19h.1"/>',
  plus:'<path d="M12 4v16M4 12h16"/>',
  down:'<path d="m6 9 6 6 6-6"/>',
  info:'<circle cx="12" cy="12" r="9"/><path d="M12 11v5m0-9v.4"/>',
  lock:'<rect x="5" y="10" width="14" height="11" rx="2"/><path d="M8 10V7a4 4 0 0 1 8 0v3m-4 4v3"/>',
  link:'<path d="M10 13a5 5 0 0 0 7.5.5l3-3a5 5 0 0 0-7-7l-1.8 1.8M14 11a5 5 0 0 0-7.5-.5l-3 3a5 5 0 0 0 7 7l1.8-1.8"/>',
  arrow:'<path d="M4 12h16m-7-7 7 7-7 7"/>',
  left:'<path d="M20 12H4m7 7-7-7 7-7"/>',
  yt:'<rect x="1" y="4" width="22" height="16" rx="5" stroke="none" fill="#f43b36"/><path d="M10 8v8l6-4z" stroke="none" fill="white"/>',
  upload:'<path d="M3 15v4a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2v-4m-9 0V3m-5 5 5-5 5 5"/>',
  film:'<rect x="3" y="3" width="18" height="18" rx="3"/><path d="M7 3v18m10-18v18M3 8h4m-4 8h4m10-8h4m-4 8h4m-14-4h10"/>',
  settings:'<path d="M3 7h5m4 0h9M3 17h9m4 0h5"/><circle cx="10" cy="7" r="2"/><circle cx="14" cy="17" r="2"/>',
  play:'<path d="m7 4 12 8-12 8z" fill="currentColor"/>',
  cut:'<path d="m8.5 8.5 12 12m-4.5-12L20.5 4M8.5 16 12 12"/><circle cx="6" cy="6" r="3.5"/><circle cx="6" cy="18" r="3.5"/>',
  close:'<path d="m5 5 14 14M19 5 5 19"/>',
  external:'<path d="M5 19 19 5M6 5h13v13"/>'
};
const icon = (n,w=18) => `<svg width="${w}" height="${w}" viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round">${paths[n]}</svg>`;
const go = (to,body,cls='') => `<button type="button" data-go="${to}" class="${cls}">${body}</button>`;
const btn = (id,body,cls='') => `<button type="button" data-do="${id}" class="${cls}">${body}</button>`;
const out = (url,body,cls='link') => `<a href="${esc(url)}" target="_blank" rel="noopener noreferrer" class="${cls}">${body}</a>`;
const label = x => x[0].toUpperCase()+x.slice(1);
let data, ready, poll, timer, sourceKind='youtube', dirty=false, current, words=[], locked=false;
function instagramName(){
  const name=data?.instagram?.username;
  return typeof name==='string' && /^[a-z0-9_][a-z0-9_.]{0,29}$/i.test(name)?name:'';
}
const instagramHandle = () => instagramName()?'@'+esc(instagramName()):'Instagram';
const canPublish = () => !!instagramName() && data.instagram.configured===true;
const page = () => (location.hash.slice(1) || 'studio').split('/');
const all = () => [...data.projects.flatMap(p=>p.reels.map(r=>({p,r}))), ...data.archive.map(r=>({r}))];
const find = id => all().find(x=>x.r.id===id);
const stage = (r,p) => r.state==='planned'?'Ready to frame':p?.kind==='practice' && r.state==='review'?'Practice':r.state==='review'?'For review':label(r.state);
function notify(s) {
  const el=$('#toast'); el.textContent=s; el.hidden=false; clearTimeout(timer);
  timer=setTimeout(()=>el.hidden=true,4300);
}
function error(e){
  const el=modal.open?$('#dialog-error'):$('#error');
  if(el){el.textContent=e.message;el.hidden=false;el.scrollIntoView({block:'nearest'});}
  else notify(e.message);
}
async function api(path, body, signal) {
  const cfg=body ? {method:'POST',headers:{'X-Studio':'1','Content-Type':body instanceof File?'application/octet-stream':'application/json'},body:body instanceof File?body:JSON.stringify(body)}:{};
  const res=await fetch('/api/'+path,{...cfg,signal});
  const obj=await res.json();
  if (!res.ok) throw Error(obj.error||'Studio could not finish that action.');
  return obj;
}
async function health() {
  try{ready=(await api('health')).chatgpt;}catch{ready=false;}
  showConnection();
  if(page()[0]==='setup' && data) setup();
}
function showConnection(){
  const button=$('#health');
  if(!button||ready===undefined)return;
  const status=ready?'ChatGPT connected':page()[0]==='clipstudio'?'ChatGPT optional':'Check ChatGPT sign-in';
  button.setAttribute('aria-label',status);
  button.innerHTML=`<span class="dot ${ready?'':'off'}"></span>${status}`;
}
function setTheme(next){
  const dark=next==='dark';
  document.documentElement.dataset.theme=next;
  const toggle=$('#theme');
  toggle.innerHTML=icon(dark?'themeLight':'themeDark',19);
  toggle.title=dark?'Use light theme':'Use dark theme';
  toggle.setAttribute('aria-label',toggle.title);
  toggle.hidden=false;
}
function initShell(){
  let theme='dark';
  try{if(localStorage.getItem('voidclips-theme')==='light')theme='light';}catch{}
  setTheme(theme);
  $('#settings').innerHTML=icon('gear',20);
  $('.skip').addEventListener('click',e=>{e.preventDefault();main.focus();});
}
function wave(){
  // A static, layered waveform. One paint per visit, no idle animation loop.
  const cv=$('.hero canvas');
  const c=cv?.getContext('2d');
  if(!c)return;
  cv.width=1480;cv.height=436;
  const color=c.createLinearGradient(0,0,1480,0);
  for(const [at,col] of [[0,'#c1ff4c00'],[.31,'#bcf35c9c'],[.62,'#dbff85'],[.97,'#b9f94e']])
    color.addColorStop(at,col);
  c.strokeStyle=color;
  // The near and far edges of the ribbon cross at different frequencies.
  for(let i=0;i<73;i++){
    const a=i/72;
    c.lineWidth=i%6===0?2.2:1.25;
    c.globalAlpha=.14+.7*Math.pow(Math.abs(2*a-1),2);
    c.beginPath();
    for(let x=0;x<=1480;x+=3){
      const t=x/1480;
      const y=201-54*t+Math.sin(9*t+1.9*a)*101+Math.cos(14*t+3.6*a)*71
        +Math.sin(4*t-5*a)*33+72*a;
      c.lineTo(x,y);
    }
    c.stroke();
  }
}
function clipControls(){
  return `<div class="clipControls" role="group" aria-label="ClipStudio selection">
    <label>Highlight mode<select id="clipMode" aria-describedby="clipHint">
      <option value="auto">Auto · speech + motion</option>
      <option value="speech">Speech · sentences</option>
      <option value="visual">Visual · movement</option>
    </select></label>
    <label>Min (sec)<input id="clipMin" type="number" min="8" max="54" required value="15"></label>
    <label>Max (sec)<input id="clipMax" type="number" min="8" max="54" required value="45"></label>
    <div class="clipPlanner">
      <label class="tick"><input id="useChatGPT" type="checkbox" checked>Use ChatGPT</label>
      <p class="small" id="clipHint" aria-live="polite"></p>
    </div>
  </div>`;
}
function clipOptions(){
  const mode=$('#clipMode')?.value;
  if(!mode)return null;
  return {pipeline:'clipstudio',clip_mode:mode,min_seconds:Number($('#clipMin').value),
    max_seconds:Number($('#clipMax').value),use_chatgpt:mode!=='visual'&&$('#useChatGPT').checked};
}
function studio(clip=false){
  main.innerHTML=`<form id="new" class="hero">
    <canvas aria-hidden="true"></canvas>
    <h1>${clip?'Create with <em>ClipStudio</em>&nbsp;<span class="badge">7.2</span>':'Turn a video into <em>Reels</em>'}</h1>
    <div class="switch" role="group" aria-label="Video source">${[['youtube','yt','YouTube'],['local','upload','Local files'],['practice','film','Practice']].map(([k,i,t])=>btn(k,icon(i)+t)).join('')}</div>
    <div class="sourcebar">
      <div class="field" data-source="youtube">${icon('link',21)}<input id="url" type="url" inputmode="url" placeholder="Paste a YouTube link" required aria-label="YouTube link"></div>
      <div class="field file" data-source="local"><label>Video<input type="file" id="video" accept="video/*" required></label><label>Audio (optional)<input type="file" id="audio" accept="audio/*"></label></div>
      <div class="field" data-source="practice">${icon('film')} Local video · .studio/practice.mp4</div>
      <div class="count"><select id="count" aria-label="Number of reels">${[1,2,3,4,5].map(i=>`<option value="${i}" ${i===3?'selected':''}>${i} Reel${i>1?'s':''}</option>`).join('')}</select></div>
      <button type="submit" class="btn primary">${icon('cut',19)}Generate Reels</button>
    </div>
    <div class="under">
      <label class="tick" data-source="youtube"><input type="checkbox" required id="rights">I have permission to download and reuse this video. It contains no protected music.</label>
      <span data-source="local">Use an authorized copy. Up to 4 GB per file.</span>
      <span data-source="practice">Optional separate audio in .studio/practice.m4a. Publishing is disabled.</span>
    </div>
    <div class="tuning">
      <button type="button" data-do="brief" aria-controls="brief" aria-expanded="false">${icon('settings',17)}Editing brief${icon('down',14)}</button>
      <button type="button" data-do="appearance" aria-controls="appearance" aria-expanded="false">${icon('styles',17)}Style & layout${icon('down',14)}</button>
    </div>
    ${clip?clipControls():''}
    <div class="fields" id="brief" hidden>
      <label>Speech language<select id="language"><option value="auto">Detect automatically</option><option value="en">English</option><option value="hi">Hindi or Hinglish</option></select></label>
      ${captionControls()}
      <p class="small" style="grid-column:1/-1">Stories are planned in English. Hindi captions keep English words as heard. Roman Hinglish uses local transliteration.</p>
      ${clip?'':'<label class="tick" style="grid-column:1/-1"><input type="checkbox" id="actionMode">Action highlights · Find movement, scene changes or sound peaks locally. Skip speech recognition and automatic subtitles.</label>'}
      <label>Story focus<input id="focus" maxlength="350" placeholder="What should viewers learn?"></label>
      <label>Source credit<input id="credit" maxlength="70" placeholder="Creator or channel"></label>
      <label class="tick" style="grid-column:1/-1"><input type="checkbox" id="previewFirst">Shortlist stories first. Listen, trim and preview shots in Library before rendering the reels you choose.</label>
      <label class="tick" id="frameChoice"><input type="checkbox" id="shareFrames">Share up to 24 sample frames with ChatGPT to guide visual selection.</label>
    </div>
    <div id="appearance" hidden>${styleControls()}${cameraControls({})}</div>
    <div class="privacy">${icon('lock',14)}<span><span id="planningPolicy">ChatGPT receives the transcript, brief, style and scene timings.</span> <span id="imagePolicy">Images stay local.</span> ${btn('privacy','Plan & privacy')}</span>
      <span class="format">9:16 <i></i> 1080 × 1920</span>
    </div>
    <div class="fail" id="error" role="alert" hidden></div>
  </form>
  <div id="jobs" aria-live="polite"></div>
  <div class="row recentHead"><h2>Recent reels</h2>${go('library','View library '+icon('arrow',17),'link')}</div>
  <div id="tiles"></div>`;
  wave();choose(sourceKind);chooseStyle();list();
}
function cameraControls(plan){
  return `<div class="fields">
    <label class="tick"><input type="checkbox" id="followSpeaker" ${plan.follow_speaker?'checked':''}>Follow active speaker</label>
    <label class="tick"><input type="checkbox" id="smartZoom" ${plan.smart_zoom?'checked':''}>Smart zoom on speech</label>
    <p class="small" style="grid-column:1/-1">Uses face movement and sound on this PC for automatic crops. Smart zoom eases in up to 6.5% on speech. Stacked views and manual crops stay fixed.</p>
  </div>`;
}
function cameraOptions(){
  return {follow_speaker:$('#followSpeaker')?.checked===true,smart_zoom:$('#smartZoom')?.checked===true};
}
function describeOptions(){
  const form=$('#new');
  if(!form)return;
  const clip=clipOptions();
  const actionMode=clip?clip.clip_mode==='visual':$('#actionMode')?.checked===true;
  const local=clip?!clip.use_chatgpt:actionMode;
  if(clip){
    $('#useChatGPT').disabled=actionMode;
    const hint=actionMode?'Visual mode skips transcription and subtitles.':
      clip.use_chatgpt?'ClipStudio ranks clips locally if ChatGPT is unavailable.':'ClipStudio ranks clips on this PC.';
    if($('#clipHint').textContent!==hint)$('#clipHint').textContent=hint;
  }
  if($('#planningPolicy'))$('#planningPolicy').textContent=local?
    (clip?'Selection stays on this PC.':'Action mode uses local picture and sound measurements.'):
    clip?'ChatGPT receives shortlisted passages, the title, brief, style and scene timings.':
    'ChatGPT receives the transcript, brief, style and scene timings.';
  if(local)$('#shareFrames').checked=false;
  $('#shareFrames').disabled=local;
  $('#language').disabled=actionMode;
  for(const key of ['#captionLanguage','#captionGlossary','#followSpeaker','#smartZoom']){
    const input=$(key);
    if(input)input.disabled=actionMode;
  }
  $('#focus').placeholder=actionMode?'Try fast movement, crowd reaction, reveal or score change':'What should viewers learn?';
  const edited=Boolean(actionMode||$('#focus').value.trim()||$('#language').value!=='auto'||$('#shareFrames').checked||$('#previewFirst')?.checked||
    ($('#captionLanguage')?.value||'en')!=='en'||$('#captionGlossary')?.value.trim()||
    (sourceKind!=='practice'&&$('#credit').value.trim()));
  const styled=Boolean($('#styleReference').value||!$('#usePreferences').checked||Object.values(cameraOptions()).some(Boolean)||
    ['#topic','#styleKind','#layout'].some(k=>$(k).value!=='auto'));
  $('[data-do=brief]').classList.toggle('custom',edited);
  $('[data-do=appearance]').classList.toggle('custom',styled);
  $('#imagePolicy').textContent=clip&&local?'':$('#shareFrames').checked?'Includes up to 24 sample frames.':'Images stay local.';
}
function choose(kind){
  if(kind!==sourceKind)$('#shareFrames').checked=false;
  sourceKind=kind;
  $$('[data-source]').forEach(el=>{
    el.hidden=el.dataset.source!==kind;
    $$('input',el).forEach(input=>input.disabled=el.hidden);
  });
  $$('.switch button').forEach(b=>{b.classList.toggle('active',kind===b.dataset.do);b.setAttribute('aria-pressed',kind===b.dataset.do);});
  $('#credit').parentElement.hidden=kind==='practice';
  $('#rights').checked=false;
  $('#error').hidden=true;
  describeOptions();
}
const shelf={query:'',state:'all',order:'recent',layout:'grid'};
const filters={all:'All statuses',planned:'Ready to frame',review:'For review',approved:'Approved',published:'Published',
  busy:'In progress',attention:'Needs attention',practice:'Practice',skipped:'Skipped'};
function reelStatus(r,p){
  if(r.state==='review'&&p?.kind==='practice')return 'practice';
  if(['rendering','posting','queued'].includes(r.state))return 'busy';
  if(['failed','uncertain'].includes(r.state))return 'attention';
  return r.state;
}
const creatorView=view=>view==='studio'||view==='clipstudio';
function visibleReels(rows,view,settings){
  if(creatorView(view))return rows.slice(0,5);
  const query=settings.query.trim().toLowerCase();
  const items=rows.filter(({r,p})=>{
    const matches=view==='library'?settings.state==='all'||settings.state===reelStatus(r,p):
      r.state===view||view==='approved'&&['queued','uncertain','posting'].includes(r.state);
    return matches&&(!query||[r.plan?.title,r.title,p?.credit,p?.title,r.plan?.hook,p?.pipeline]
      .some(s=>s?.toLowerCase().includes(query)));
  });
  if(settings.order==='oldest')items.reverse();
  if(settings.order==='shortest')items.sort((a,b)=>(a.r.duration??Infinity)-(b.r.duration??Infinity));
  if(settings.order==='longest')items.sort((a,b)=>(b.r.duration??0)-(a.r.duration??0));
  return items;
}
const clipLabel=p=>p?.pipeline==='clipstudio'?'<span class="clipLabel">ClipStudio</span> · ':'';
function card({p,r}){
  const title=r.plan?.title||r.title||p?.title||'Untitled reel';
  const status=stage(r,p);
  const source=p?.credit||p?.title||instagramHandle();
  return `<button class="tile" type="button" ${p?'data-go="reel/'+esc(r.id)+'"':'data-archive="'+esc(r.id)+'"'} aria-label="${esc(title)} · ${esc(status)}${p?.pipeline==='clipstudio'?' · ClipStudio':''}">
    <span class="thumb">
      ${r.poster?`<img src="${esc(r.poster)}" alt="" loading="lazy" decoding="async">`:`<span class="noPoster">${icon('film',34)}</span>`}
      ${r.video?`<span class="play">${icon('play',16)}</span><span class="dur">${dur(r.duration||0)}</span>`:''}
    </span>
    <span class="tileText"><strong title="${esc(title)}">${esc(title)}</strong><span class="muted">${clipLabel(p)}${esc(source)}</span></span>
    <span class="flag ${esc(reelStatus(r,p))}">${esc(status)}</span>
    ${r.video?`<span class="rowDuration">${dur(r.duration||0)}</span>`:''}
  </button>`;
}
function library(view){
  if(shelf.view!==view)Object.assign(shelf,{view,query:'',state:'all',order:'recent'});
  main.innerHTML=`<div class="row pageTitle">
      <h1>${view==='library'?'Reel library':label(view)} <span id="total"></span></h1>
      <div class="tools">${view==='published'?go('results',icon('results')+'24h results','btn light'):''}
      ${go('studio',icon('plus')+'New Reels','btn primary')}</div></div>
    ${view==='library'?'<div id="jobs" aria-live="polite"></div><div id="storyTools"></div>':''}
    <div class="toolbar">
      <label class="search">${icon('search',18)}<input type="search" id="reelSearch" placeholder="Search reels or sources" aria-label="Search reels or sources" value="${esc(shelf.query)}"></label>
      ${view==='library'?`<select id="reelFilter" aria-label="Filter by status">${options(filters,shelf.state)}</select>`:''}
      <select id="reelOrder" aria-label="Sort reels">${options({recent:'Newest first',oldest:'Oldest first',shortest:'Shortest first',longest:'Longest first'},shelf.order)}</select>
      <div class="layoutSwitch" role="group" aria-label="Display reels">
        ${['grid','list'].map(k=>`<button type="button" data-do="layout/${k}" aria-pressed="${shelf.layout===k}" aria-label="${label(k)} view" title="${label(k)} view">${icon(k==='grid'?'library':'list',17)}</button>`).join('')}
      </div>
    </div>
    <div id="tiles"></div>`;
  list();
}
function job(p){
  const a=p.activity;
  if(!a && !p.error)return '';
  return `<div class="job"><div class="row"><h3>${clipLabel(p)}${esc(p.title)}</h3>${a?`<span class="badge">${a.progress}%</span>`:btn('resume/'+p.id,'Resume','btn light')}</div>
  ${a?`<p>${esc(a.stage)}</p><progress value="${a.progress}" max="100"></progress>`:`<p class="fail">${esc(p.error)}</p>`}</div>`;
}
function list(){
  const view=page()[0];
  const tiles=$('#tiles');
  if(!tiles)return;
  const jobs=$('#jobs');
  if(jobs){
    const content=data.projects.map(job).join('');
    if(jobs.dataset.prev!==content){jobs.innerHTML=content;jobs.dataset.prev=content;}
  }
  const rows=visibleReels(all(),view,shelf);
  if(view==='library'&&$('#storyTools'))storyLibrary(rows);
  const count=$('#total');
  if(count)count.textContent=rows.length;
  const creator=creatorView(view);
  const layout=creator?'grid':shelf.layout;
  const filtered=!creator&&(shelf.query.trim()||shelf.state!=='all');
  const message=filtered?'Try a different search or clear your filters.':({
    approved:'Approve a reviewed draft to save its export here.',
    published:'Your published reels and their Instagram links will appear here.',
    studio:'Add a YouTube link or local file to create your first draft.',
    library:'Generate your first reel in Studio to start your library.'
  })[creator?'studio':view];
  const html=rows.length?`<div class="tiles ${layout}">${rows.map(card).join('')}</div>`:
    `<div class="empty">${icon(filtered?'search':'film',30)}<h3>${filtered?'No matching reels':'No reels yet'}</h3>
    <p>${message}</p>${filtered?btn('clearSearch','Clear filters','btn light'):
      creator?'':go(view==='library'?'studio':'library',view==='library'?'Open Studio':'Browse library','btn light')}</div>`;
  if(tiles.dataset.prev!==html){tiles.innerHTML=html;tiles.dataset.prev=html;}
}
function setup(){
  const name=instagramName();
  main.innerHTML=`<div class="stack setup">${go('studio',icon('left')+'Studio','back')}<h2>Connections</h2>
    <section class="panel"><div class="row"><h3>ChatGPT via Codex</h3>${btn('check','Check again','btn light')}</div>
    <div class="${ready?'hint':'fail'}">${ready?'Signed in with ChatGPT. Story selection uses your current plan.':'Sign in with ChatGPT in Codex or run codex login, then check again.'}</div>
    <p>${go('clipstudio','ClipStudio','link')} can rank clips locally without signing in. Clear <b>Use ChatGPT</b> to keep selection on this PC.</p>
    <p>Studio transcribes, measures scenes, checks cuts and renders on this PC. It sends the source title, transcript, brief, selected style guidance and shot timings to ChatGPT through Codex. Enable sample images in the editing brief to include a temporary sheet of low-resolution source frames. The video and audio files stay local during editing.</p>
    <p>Requests count toward your ${out('https://help.openai.com/en/articles/11369540-using-codex-with-your-chatgpt-plan','Codex usage limits')}. Studio does not use an API key or switch to another provider. If usage runs out, resume after your limit resets.</p>
    <p>Files stay in <code>.studio</code> and <code>Exports</code> in this project. Leave the launcher window open until rendering is complete.</p>
    </section><section class="panel"><h3>Instagram${name?' · '+instagramHandle():''}</h3>
    <p>One approval saves the exact MP4, caption and cover. With Meta connected, the same approval queues the Reel for public sharing. Studio verifies the account, checks for duplicates, and saves the post link.</p>
    <p class="${canPublish()?'hint':'fail'}">${esc(data.instagram.detail)}${canPublish()?'':' Live posting is disabled. Previously approved exports stay on hold.'}</p>
    <p class="small">${out('/instagram.txt','How delivery works')}</p>
    ${name?`<div class="tools">${out('https://www.instagram.com/'+encodeURIComponent(name)+'/','View profile '+icon('external'),'btn light')}</div>`:''}</section></div>`;
}

function showDialog(title,content){
  modal.innerHTML=`<div class="stack"><div class="row"><h2 id="dialog-title">${esc(title)}</h2><button data-do="close" aria-label="Close">${icon('close',24)}</button></div>${content}<div id="dialog-error" role="alert" class="fail" hidden></div></div>`;
  if(!modal.open)modal.showModal();
  modal.scrollTop=0;
}
modal.addEventListener('close',()=>{modal.innerHTML='';});
const cropChoices={
  '':'Use default',auto:'Auto',stack:'Left above right',stack_reverse:'Right above left',
  portrait:'Full-height solo',left:'Left',center:'Center',right:'Right',fit:'Fit full picture',panel:'2 × 2 panel'
};
const stackedCrop = mode => mode==='stack'||mode==='stack_reverse';
function cut(c,i){
  const stacked=stackedCrop(c.framing);
  const percent=Number.isFinite(c.split_fraction)?+(100*c.split_fraction).toFixed(5):'';
  return `<div class="clip"><div class="flex"><span class="badge">${i+1}</span>
    <label>In<input aria-label="Cut ${i+1} start" name="start" type="number" min="0" step="any" value="${c.start}" required></label>
    <label>Out<input aria-label="Cut ${i+1} end" name="end" type="number" min="0" step="any" value="${c.end}" required></label>
    <label>Crop<select aria-label="Cut ${i+1} framing" name="crop">${options(cropChoices,c.framing||'')}</select></label>
    <label ${stacked?'':'hidden'}>Left width (%)<input aria-label="Cut ${i+1} left width (%)" data-split type="number" min="25" max="75" step="any" placeholder="Auto" value="${percent}" ${stacked?'':'disabled'}></label>
    ${btn('play/'+i,icon('play',13)+'Source','btn light')}
    ${i?btn('up/'+i,'Move up'):''}${btn('remove/'+i,'Remove')}</div><p></p></div>`;
}
function segments(){
  return $$('.clip').map(el=>{
    const cut={start:$('[name=start]',el).valueAsNumber,end:$('[name=end]',el).valueAsNumber};
    const crop=$('[name=crop]',el).value;
    if(crop)cut.framing=crop;
    if(stackedCrop(crop)){
      const percent=$('[data-split]',el).valueAsNumber;
      if(Number.isFinite(percent))cut.split_fraction=percent/100;
    }
    return cut;
  });
}
function replacement(e){
  return `<div class="replacement stack">
    <div class="fields">
      <label>From (source seconds)<input data-time="start" type="number" required min="0" step="any" value="${esc(e.start)}"></label>
      <label>To<input data-time="end" type="number" required min="0" step="any" value="${esc(e.end)}"></label>
    </div>
    <label>Replacement subtitle<input required maxlength="300" data-text value="${esc(e.text)}"></label>
    <div class="tools">${btn('listen',icon('play',13)+'Check source','btn light')}${btn('discard','Remove correction')}</div>
  </div>`;
}
function changes(){
  return $$('.replacement').map(el=>({
    start:$('[data-time=start]',el).valueAsNumber,end:$('[data-time=end]',el).valueAsNumber,
    text:$('[data-text]',el).value.trim()
  }));
}
function cues(track,cuts){
  const seen=new Set(),rows=[];
  for(const cut of cuts){
    const within=track.filter(w=>cut.start<=(w.start+w.end)/2 && (w.start+w.end)/2<cut.end);
    let row;
    for(const w of within){
      if(seen.has(w))continue;
      seen.add(w);
      if(!row||w.start-row.start>2.2||w.start-row.end>.45||row.tokens.length>=9||
        row.edited||w.edited||w.phrase_start||/[.?!।॥]$/.test(row.tokens.at(-1))){
        row={start:w.start,end:w.end,tokens:[],edited:w.edited,issues:new Set()};
        rows.push(row);
      }
      row.tokens.push(w.text);
      row.end=w.end;
      if(w.needs_review||w.probability!=null && w.probability<.55)row.issues.add('Uncertain wording');
      if(w.corrected)row.issues.add('Check name');
      if(w.review_reason)row.issues.add(w.review_reason);
      if(w.language_change)row.issues.add('Check language switch');
      if(!w.edited&&/[0-9०-९]/.test(w.text))row.issues.add('Check number');
      if(!w.edited&&/^(?:not|never|no|without|nahi|nahin|नहीं|नही|बिना|मत)[.,!?।॥]?$/i.test(w.text))row.issues.add('Check negative');
      if(!w.edited&&(w.estimated_time||w.end-w.start>1.15||w.end-w.start<.025))row.issues.add('Check timing');
    }
    const line=within.map(w=>w.text).join(' ').toLowerCase().replace(/[.,!?]/g,'');
    if(/\b(\w+ to \w+)\s+(?:and|or)\s+\1\b/.test(line)){
      rows.filter(r=>r.start>=cut.start&&r.end<=cut.end&&r.tokens.some(t=>/^what$/i.test(t))).forEach(r=>r.issues.add('Repeated phrase · check for a missing word'));
    }
  }
  return rows;
}
let cueRows=[],phrasePositions=[];
const intersects=(a,b)=>a.start<b.end&&b.start<a.end;
function positionControl(c,i){
  const value=phrasePositions.find(row=>intersects(c,row))?.band;
  return `<label class="small">Position<select data-position="${i}" aria-label="Position of phrase at ${c.start.toFixed(2)} seconds">
    <option value="">Auto</option><option value="raise" ${value==='raise'?'selected':''}>Higher</option>
    <option value="lower" ${value==='lower'?'selected':''}>Lower</option></select></label>`;
}
function markerList(q){
  const changes=q.transitions||[],issues=q.highlight_issues||[];
  const group=(title,rows,buttons)=>rows.length?`<details class="reviewMarkers"><summary>${title} · ${rows.length}</summary>
    <div>${rows.map((x,i)=>`<div class="tools small">${buttons(x,i)}</div>`).join('')}</div></details>`:'';
  return group('Check framing changes',changes,(c,i)=>
    btn('loopLayout/'+i,icon('play',13)+'Loop '+c.time.toFixed(2)+'s','btn light')+
    esc((c.manual?'Manual':'Auto')+' · '+c.layout+(c.uncertain?' · Check split':'')))+
    group('Check word highlights',issues,(x,i)=>
      btn('loopWord/'+i,icon('play',13)+'Loop '+x.time.toFixed(2)+'s','btn light')+
      `<span>${esc(x.word)} · ${esc(x.reason)}${x.delay==null?'':' · '+esc(x.delay)+' ms late'}</span>`+
      btn('jumpWord/'+i,'Check phrase','link'));
}
function loopPreview(r,x){
  $('.watch video')?.pause();
  const start=Math.max(0,x.time-1),end=Math.min(r.duration,x.time+1.25);
  showDialog('Render at '+x.time.toFixed(2)+'s',`<video class="renderLoop" controls playsinline preload="auto"
    src="${esc(r.video)}#t=${start}"></video>
    <p class="small">Looping ${start.toFixed(2)}–${end.toFixed(2)}s of the last render. ${esc(x.reason||x.layout)}</p>`);
  const video=$('video',modal);
  const repeat=()=>{
    if(!video.isConnected)return;
    video.currentTime=start;
    video.play().catch(()=>{});
  };
  video.onloadedmetadata=repeat;
  video.ontimeupdate=()=>{if(!video.paused&&video.currentTime>=end)repeat();};
  video.onended=repeat;
  modal.addEventListener('close',()=>{video.pause();video.removeAttribute('src');video.load();},{once:true});
}
function snippets(){
  if(!$('#cuts'))return;
  const cuts=segments();
  const n=cuts.reduce((n,c)=>n+c.end-c.start,0);
  $('#length').textContent=Number.isFinite(n)?n.toFixed(2)+' / 54 sec':'Check times';
  $('#length').className=n>54.001||n<=0?'fail':'badge';
  const edits=changes().filter(e=>e.end>e.start&&e.text).map(e=>({...e,edited:true}));
  const track=words.filter(w=>!edits.some(e=>e.start<=(w.start+w.end)/2&&(w.start+w.end)/2<e.end))
    .concat(edits).sort((a,b)=>a.start-b.start);
  cueRows=cues(track,cuts);
  const warnings=cueRows.filter(c=>c.issues.size).length;
  const subtitles=$('#tab-subtitles');
  if(subtitles){
    subtitles.textContent=warnings?'Subtitles ('+warnings+')':'Subtitles';
    subtitles.title=warnings?warnings+' phrases to check':'Review timed phrases';
  }
  $('#flags').textContent=warnings?' · '+warnings+' to check':'';
  $('#phrases').innerHTML=cueRows.map((c,i)=>`<div class="phrase">
    <span class="small">${c.start.toFixed(2)}–${c.end.toFixed(2)}s</span>
    <span>${esc(c.tokens.join(' '))}</span>
    ${c.issues.size?`<span class="small warning">${esc([...c.issues].join(' · '))}</span>`:''}
    <div class="tools">${btn('hear/'+i,'Listen')}${c.edited?'Corrected':btn('fix/'+i,'Correct')}${positionControl(c,i)}</div></div>`).join('');
  $$('.clip').forEach((el,i)=>{
    const c=cuts[i];
    $('p',el).textContent=track.filter(w=>c.start<=(w.start+w.end)/2 && (w.start+w.end)/2<c.end).map(w=>w.text.trim()).join(' ').replace(/ ([.,!?])/g,'$1')||'No words in this range.';
  });
}
function refreshCuts(cuts){
  $('#cuts').innerHTML=cuts.map(cut).join('');
  snippets();markDirty();
}
function cutChecks(p,r){
  const q=r.checks;
  if(!q||!r.strip)return '';
  const corrected=q.added+q.removed;
  return `<section class="panel checks">
    <div class="row"><h3>Jump to a moment</h3><span class="badge">${esc(q.shots)} shots</span></div>
    <div class="filmstrip" role="group" aria-label="Seek to a moment in the Reel">
      ${q.keyframes.map((k,i)=>btn('moment/'+i,`<span style="background-image:url('${esc(r.strip)}');background-position:${i*25}% center"></span>${k.time.toFixed(1)}s`,'moment')).join('')}
    </div>
    ${markerList(q)}
    ${q.warnings.map(w=>`<p class="small warning">${esc(w)}</p>`).join('')}
    <details><summary>Render checks · Cover at ${q.cover.toFixed(2)}s</summary>
    ${p.source_story?`<p class="small"><strong>Source story</strong> · ${esc(p.source_story)}</p>`:''}
    <div class="checkFacts small">
      ${Number.isInteger(q.stacked_shots)&&q.stacked_shots>0?`<span>${q.stacked_shots} shot${q.stacked_shots===1?'':'s'} stacked vertically</span>`:''}
      <span>Audio checked against the cut</span>
      ${q.framing_version===2?'<span>Framing v2</span>':''}
      <span>${q.shown} of ${q.words} words highlighted</span>
      ${q.retimed?`<span>${q.retimed} word timings adjusted</span>`:''}
      ${corrected?`<span>${corrected} caption words added or removed</span>`:''}
      ${q.adjustments?`<span>Cut boundaries adjusted</span>`:''}
      ${q.held_picture?`<span>Closing frame held for ${q.held_picture.toFixed(2)}s</span>`:''}
    </div></details>
  </section>`;
}
function editBar(p,r){
  const reviewable=r.state==='review'&&p.kind!=='practice';
  const live=canPublish();
  const sections={overview:'Overview',cuts:'Cuts',subtitles:'Subtitles',picture:'Picture & caption'};
  return `<div class="editBar">
    <div class="editActions">
      <div class="tools">
        <button class="btn ${r.state==='planned'?'primary':'dark'}" type="submit" id="save" ${['failed','planned'].includes(r.state)?'':'disabled'}>${r.state==='planned'?'Render this reel':r.state==='failed'?'Retry render':'Save changes'}</button>
        ${r.state==='review'?'<button class="btn light" type="submit" id="rerender" title="Re-render with latest mix">Re-render</button>':''}
        ${reviewable?btn('export','Export only','btn primary'):''}
        ${reviewable&&live?btn('approve','Approve & publish','btn light'):''}
        <span id="changes" class="small muted" role="status"></span>
      </div>
      ${reviewable?`<p class="small">${live?'Export only saves files locally. Approve & publish posts publicly to @'+esc(data.instagram.username)+'.':'Export only saves local files. Live posting is disabled.'}</p>`:''}
    </div>
    <div class="editSections" role="tablist" aria-label="Reel editor">
      ${Object.entries(sections).map(([key,title],i)=>`<button type="button" id="tab-${key}" role="tab"
        aria-controls="pane-${key}" aria-selected="${i===0}" tabindex="${i?-1:0}">${title}</button>`).join('')}
    </div>
  </div>`;
}
function bindEditSections(form){
  const tabs=$$('[role="tab"]',form);
  function selectTab(tab){
    for(const item of tabs){
      const selected=item===tab;
      item.setAttribute('aria-selected',String(selected));
      item.tabIndex=selected?0:-1;
      $('#'+item.getAttribute('aria-controls'),form).hidden=!selected;
    }
    if(form.getBoundingClientRect().top<0)form.scrollIntoView({block:'start'});
  }
  tabs.forEach((tab,i)=>{
    tab.addEventListener('click',()=>selectTab(tab));
    tab.addEventListener('keydown',e=>{
      const next={Home:0,End:tabs.length-1,ArrowLeft:(i+tabs.length-1)%tabs.length,ArrowRight:(i+1)%tabs.length}[e.key];
      if(next==null||e.altKey||e.ctrlKey||e.metaKey)return;
      e.preventDefault();
      selectTab(tabs[next]);tabs[next].focus();
    });
  });
  // Reveal the first invalid field before native validation attempts to focus it.
  // Keep the remaining panes mounted so their fields stay in FormData.
  form.addEventListener('invalid',e=>{
    const pane=e.target.closest('[role="tabpanel"]');
    if(!pane)return;
    if(e.target!==form.querySelector(':invalid')){e.preventDefault();return;}
    if(pane.hidden)selectTab($('#'+pane.getAttribute('aria-labelledby'),form));
    e.target.scrollIntoView({block:'center'});
  },true);
}
function editor(p,r){
  const f=r.plan;
  const attr=k=>`name="${k}" value="${esc(f[k])}"`;
  return `<form id="edit" class="stack">
    ${editBar(p,r)}
    ${storyControls(p,r)}
    <div class="editPane stack" id="pane-overview" role="tabpanel" aria-labelledby="tab-overview">
    ${r.state==='planned'?`<section class="panel stack"><h3>Check your framing</h3>
      <p>Play the source and adjust individual shots before creating the MP4. Only this reel will render.</p>
      <div class="tools">${btn('framing',icon('film',16)+'Preview shots','btn light')}</div></section>`:''}
    ${cutChecks(p,r)}
    <section class="panel"><div class="row"><h3>Story</h3>${Number.isFinite(f.score)?`<span class="badge">Story score ${f.score}/100</span>`:''}</div>
      ${f.reason?`<p class="small">${esc(f.reason)}</p>`:''}
      ${f.topic?`<p class="small hint">${esc(data.styles.topics[f.topic])} · ${esc(data.styles.layouts[f.layout])}${f.topic_requested&&f.topic!==f.topic_requested?' · The selected speech did not support the requested topic.':''}</p>`:''}
      <label>Library title<input ${attr('title')} maxlength="120" required></label>
      <label>Opening question<input ${attr('hook')} maxlength="100" required></label>
      <label>Opening style<select name="opening">${Object.entries({classic:'Classic headline',ticket:'Train ticket above the speaker',none:'No opening title'}).map(([k,v])=>`<option value="${k}" ${(f.opening||'classic')===k?'selected':''}>${v}</option>`).join('')}</select></label>
      <label>Closing takeaway (optional)<textarea name="takeaway" maxlength="150" placeholder="Leave blank to end on the footage">${esc(f.takeaway)}</textarea></label>
    </section></div>
    <div class="editPane stack" id="pane-cuts" role="tabpanel" aria-labelledby="tab-cuts" hidden>
    <section class="panel">
      <div class="row"><h3>Source cuts</h3><span id="length" class="badge"></span></div>
      <div class="tools">${btn('framing',icon('film',16)+'Preview shots','btn light')}<span class="small muted">Compare the source and 9:16 crop before rendering.</span></div>
      <p class="small">Start and end times in seconds. Up to 54 seconds of footage plus an optional closing card. Source length ${p.duration.toFixed(2)}s.</p>
      <p class="small">Set Crop to <strong>Auto</strong> to stack detected side-by-side views. Choose which side goes on top or select <strong>Full-height solo</strong> to center one speaker.</p>
      ${p.action_mode?`<details><summary>Find another moment</summary>
        <label>Look for movement, a reveal, a score change or a loud reaction
        <input id="momentFocus" maxlength="350" value="${esc(p.focus)}"></label>
        <p class="small">Matches use local picture and sound cues. Check the source before changing your edit.</p>
        ${btn('findAction','Find moments','btn light')}</details>`:''}
      ${p.action_mode?'':cameraControls(f)}
      <div id="cuts">${f.segments.map(cut).join('')}</div>
      <div class="tools">${btn('add','+ Add cut','btn light')}${out(r.track||'/media/'+p.id+'/words.json','Timed transcript '+icon('external',14))}</div>
    </section></div>
    <div class="editPane stack" id="pane-subtitles" role="tabpanel" aria-labelledby="tab-subtitles" hidden>
    <section class="panel"><h3>Subtitles</h3>
      ${f.action_mode?'':captionControls(f)}
      <label>Text already in video<select name="subtitleMode">
      <option value="auto">Auto · protect embedded subtitles</option>
      <option value="source" ${f.embedded_ranges?.length===1&&f.embedded_ranges[0].start===0&&f.embedded_ranges[0].end===p.duration?'selected':''}>Keep source text only</option>
      <option value="generated" ${!f.cover_subtitles&&f.embedded_ranges?.length===0?'selected':''}>Always add generated subtitles</option>
      <option value="cover" ${f.cover_subtitles?'selected':''}>Cover low source subtitles and add selected captions</option>
      ${f.embedded_ranges?.length&&!(f.embedded_ranges.length===1&&f.embedded_ranges[0].start===0&&f.embedded_ranges[0].end===p.duration)?'<option value="custom" selected>Keep reviewed source intervals</option>':''}
      </select></label>
      <p class="small">Check names, numbers, negatives and language switches against the audio. Translations, spellings and timings are estimates.</p>
      <div class="stack" id="languageEdits">
      <p class="small">Move individual phrases higher or lower. Positions follow source times across cuts.</p>
      <details><summary>Review timed phrases<span id="flags"></span></summary><div id="phrases"></div></details>
      <div class="stack" id="corrections">${(f.subtitle_edits||[]).map(replacement).join('')}</div>
      <div class="tools">${btn('correct','+ Timed correction','btn light')}</div>
      <p class="small">Corrections apply to this caption language and reel only. Times refer to the source recording.</p>
      </div>
    </section></div>
    <div class="editPane stack" id="pane-picture" role="tabpanel" aria-labelledby="tab-picture" hidden>
    <section class="panel"><h3>Picture & caption</h3>
      <label>Layout<select name="layout">${options(concreteChoices(data.styles?.layouts),f.layout||'standard')}</select></label>
      <p class="small">Automatic framing follows shot changes and keeps wide action or text in view. A crop selected for an individual cut takes priority.</p>
      <div class="fields"><label>Framing<select name="framing">${Object.entries({auto:'Automatic',fit:'Fit full picture',center:'Center crop',left:'Left crop',right:'Right crop'}).map(([k,v])=>`<option value="${k}" ${f.framing===k?'selected':''}>${v}</option>`).join('')}</select></label>
      <label>Accent color<input type="color" ${attr('accent')}></label></div>
      <label>On-screen credit (optional)<input ${attr('credit')} maxlength="80" placeholder="Leave blank to hide the name and progress bar"></label>
      <label>Instagram caption<textarea name="caption" required rows="6" maxlength="2200">${esc(f.caption)}</textarea></label>
    </section></div></form>`;
}
function approved(p,r){
  const url=r.permalink, held=r.state==='approved';
  const connected=canPublish();
  return `<section class="panel"><h3>Instagram caption</h3><p class="caption">${esc(r.plan.caption)}</p>
    <div class="tools">${btn('copy','Copy caption','btn light')}${url?out(url,'View on Instagram '+icon('external',16),'btn dark'):''}</div>
    ${held?`<h3>On hold · ${instagramHandle()}</h3>
      <p>Saved to <code>Exports/${esc(r.export)}</code>. ${!connected?'Live posting is blocked until Meta is connected. This export will stay on hold.':r.approval?'Confirm this saved export to publish it.':'Return to editing for a fresh approval of this older export.'}</p>
      <div class="tools">${connected&&r.approval?btn('publish','Publish this export','btn primary'):''}
      ${btn('revoke','Return to editing','btn light')}</div>`:''}
    ${r.state==='uncertain'?`<p class="fail">Check ${instagramHandle()} for this Reel. Sharing is locked to prevent a duplicate.</p>`:''}
    ${r.state==='published'&&!url?`<p class="hint">Instagram confirmed this post. Only its link is pending.</p>
      ${connected&&r.media_id?btn('refresh_link','Look up post link','btn light'):''}`:''}
    ${!url?`<form id="link" class="stack"><label>Already posted? Save the verified Instagram link<input type="url" required name="url" placeholder="https://www.instagram.com/reel/…"></label><div class="tools"><button class="btn light">Save post link</button></div></form>`:''}
    </section>`;
}
function review(id){
  current=find(id); words=[];
  if(!current?.p){location.hash='library';return;}
  const {r,p}=current;
  phrasePositions=[...(r.plan?.caption_positions||[])];
  const waiting=p.activity||['rendering','queued','posting'].includes(r.state);
  if(!waiting&&r.state==='skipped')return skippedStory(p,r);
  const editing=['planned','failed','review'].includes(r.state);
  const title=waiting?(['posting','queued'].includes(r.state)?'Publishing Reel':'Preparing Reel'):r.plan?.title||'Untitled Reel';
  const feedback=!waiting&&r.video&&['review','approved','published'].includes(r.state);
  const styleName=feedback&&data.styles?.profiles?.[r.plan?.style_kind||p.style?.kind]?.label;
  main.innerHTML=`<div class="reviewHead">
    <div class="row">
      ${go('library',icon('left')+'All Reels','back')}
      ${feedback?`<div class="tools feedbackRow">${styleName?`<span class="small muted">${esc(styleName)}</span>`:''}
        ${btn('reviewStyle','Style feedback','btn light')}</div>`:''}
    </div>
    <h1>${esc(title)}</h1>
    <div class="reviewMeta tools small muted">
      <span class="badge">${esc(stage(r,p))} · v${esc(r.rev)}</span>
      <span>${esc(p.title)}</span>
      ${p.url?out(p.url,'View source '+icon('external',13)):'<span>Local file</span>'}
      ${p.engine?`<span>${esc(p.engine)}</span>`:''}
      ${data.build?`<span>Studio ${esc(data.build)} · Renderer v${esc(data.renderer)}</span>`:''}
      ${r.video?`<span class="${r.build===data.build?'':'warning'}">${r.build?
        'Rendered on '+esc(r.build)+' · v'+esc(r.renderer):'Older render · build unknown'}</span>`:''}
    </div>
    </div>
    <div class="split reviewSplit"><aside class="watch" aria-label="Reel preview">
    ${r.video&&r.state!=='rendering'?`<video controls playsinline preload="metadata" aria-label="Reel preview" poster="${esc(r.poster)}" src="${esc(r.video)}"></video>
     <div class="row"><span class="small">1080 × 1920 · ${dur(r.duration)}</span>
     <a class="btn light" href="${esc(r.video)}?download" download>Download MP4</a></div>`:r.state==='planned'&&!waiting?
      `<p>Source footage</p><video class="source" controls playsinline preload="metadata" aria-label="First source cut"
        src="/media/${esc(p.id)}/source.mp4#t=${Number(r.plan.segments[0].start)},${Number(r.plan.segments[0].end)}"></video>
      <span class="small">First proposed cut. Preview shots to check the entire selection.</span>`:'<p>Preview available after rendering</p>'}
    </aside><div class="stack reviewBody">
      <p id="error" role="alert" class="fail" ${r.error?'':'hidden'}>${esc(r.error)}</p>
      ${waiting?job(p)||'<p class="hint">Progress will update automatically.</p>':editing?(p.kind==='practice'?'<div class="hint">Practice edit · You can adjust and download this Reel. Publishing is disabled.</div>':'')+editor(p,r):approved(p,r)}
    </div></div>`;
  if(!waiting&&editing){
    bindEditSections($('#edit'));
    const trackUrl=r.track||(r.normalized_subtitles?'/api/transcript/'+p.id:'/media/'+p.id+'/words.json');
    fetch(trackUrl).then(res=>{
      if(!res.ok)throw Error('Cannot load the timed transcript. Check the project media.');
      return res.json();
    }).then(w=>{
      if(current?.r===r&&!current.captionLanguage){words=r.plan.subtitle_words||w;snippets();}
    }).catch(e=>{if(current?.r===r)error(e);});
    snippets();
  }
}
function markDirty(){
  if(dirty)return;
  dirty=true; $('#save').disabled=false; $('#changes').textContent='Unsaved changes';
  for(const op of ['approve','export']){
    const b=$('[data-do='+op+']');if(b)b.disabled=true;
  }
  const skip=$('[data-do^="storySkip/"]');if(skip)skip.disabled=true;
  if($('#rerender'))$('#rerender').disabled=true;
}
function draw(){
  dirty=false;current=null;
  if(modal.open)modal.close();
  const [view,id]=page();
  const section=['reel','shortlist'].includes(view)?'library':view;
  showConnection();
  const names={studio:'Studio',clipstudio:'ClipStudio',library:'Library',styles:'Styles',approved:'Approved',published:'Published',results:'24h results'};
  document.title=`${view==='reel'?'Review reel':view==='shortlist'?'Story shortlist':view==='setup'?'Connections':names[view]||'Studio'} · VOIDCLIPS`;
  $('#sections').innerHTML=Object.entries(names).map(([k,v])=>
    `<button type="button" data-go="${k}" ${section===k?'aria-current="page"':''}>${icon(k,17)}${v}</button>`).join('');
  const active=$('#sections [aria-current]');
  if(active&&$('#sections').scrollWidth>$('#sections').clientWidth)
    $('#sections').scrollLeft=active.offsetLeft-10;
  if(creatorView(view))studio(view==='clipstudio');
  else if(view==='shortlist')showShortlist(id);
  else if(view==='reel')review(id);
  else if(view==='styles')styleLibrary();
  else if(view==='results')showResults().catch(error);
  else if(view==='setup')setup();
  else if(['library','approved','published'].includes(view)){
    library(view);
  }else location.hash='studio';
}
let refreshSequence=0;
async function refresh(full=false){
  const request=++refreshSequence;
  clearTimeout(poll);
  try{
    const next=await api('state');
    if(request!==refreshSequence)return;
    const oldName=instagramName(), wasConnected=canPublish();
    data=next;
    const accountChanged=oldName!==instagramName()||wasConnected!==canPublish();
    const found=current&&find(current.r.id);
    const changed=current&&(current.awaitingState||!found||found.r.state!==current.r.state||found.r.rev!==current.r.rev||
      found.r.permalink!==current.r.permalink||found.r.error!==current.r.error||
      !!found.p.activity!==!!current.p.activity||accountChanged);
    if((full&&!dirty)||((changed||accountChanged&&page()[0]==='setup')&&!dirty&&!modal.open&&!locked))draw();
    else if(found?.p?.activity&&!changed){
      const progress=$('.reviewBody .job');
      if(progress)progress.outerHTML=job(found.p);
    }else if(page()[0]==='shortlist'&&!modal.open&&!locked)showShortlist(page()[1]);
    else list();
    const busy=data.projects.some(p=>p.activity||p.state==='working'||p.reels.some(r=>['queued','posting','rendering'].includes(r.state)));
    poll=setTimeout(()=>refresh(),busy?1900:15000);
  }catch(e){
    if(request!==refreshSequence)return;
    if(!data)main.innerHTML='<div class="fail" role="alert">Waiting for Studio. Keep the launcher window open.</div>';
    else notify('Studio disconnected. Trying again…');
    poll=setTimeout(()=>refresh(!data),4500);
  }
}
async function update(op, extra={}){
  const review=current, {r,p}=review;
  await api('action',{id:p.id,rid:r.id,op,rev:r.rev,...extra});
  if(current!==review){await refresh();return;}
  if(op==='approve'||op==='publish'){
    // The action succeeded. A failed state read should retry only the read.
    if(modal.open)modal.close();
    review.awaitingState=true;
    main.innerHTML='<div class="skeleton" role="status">Request accepted. Updating reel status…</div>';
  }
  dirty=false;await refresh(true);
  if(op==='edit'||op==='approve')scrollTo(0,0);
}
async function clipboard(value){
  try{await navigator.clipboard.writeText(value);notify('Copied to clipboard');}
  catch{showDialog('Copy this text',`<textarea readonly rows="9">${esc(value)}</textarea>`);$('textarea',modal).select();}
}
async function create(form){
  const b=$('[type=submit]',form);
  const old=b.innerHTML;
  $('#error').hidden=true;
  const fields={kind:sourceKind,language:$('#language').value,count:Number($('#count').value),
    credit:sourceKind==='practice'?'':$('#credit').value.trim(),focus:$('#focus').value.trim()};
  if(sourceKind==='youtube'){
    fields.url=$('#url').value.trim();
    fields.authorized=$('#rights').checked;
  }
  fields.style_kind=$('#styleKind').value;
  fields.topic=$('#topic').value;
  fields.layout=$('#layout').value;
  fields.style_reference=$('#styleReference').value;
  fields.use_preferences=$('#usePreferences').checked;
  const clip=clipOptions();
  if(clip){
    if(![clip.min_seconds,clip.max_seconds].every(t=>Number.isInteger(t)&&t>=8&&t<=54)||
       clip.min_seconds>clip.max_seconds)throw Error('Choose a clip range from 8 to 54 seconds. The minimum cannot exceed the maximum.');
    Object.assign(fields,clip);
  }else fields.action_mode=$('#actionMode')?.checked===true;
  fields.share_frames=(clip?clip.use_chatgpt:!fields.action_mode)&&$('#shareFrames').checked;
  fields.preview_first=$('#previewFirst')?.checked===true;
  Object.assign(fields,cameraOptions());
  fields.caption_language=$('#captionLanguage')?.value||'en';
  fields.glossary=$('#captionGlossary')?.value||'';
  if(fields.action_mode||clip?.clip_mode==='visual')Object.assign(fields,{caption_language:'en',glossary:'',follow_speaker:false,smart_zoom:false});
  try{
    b.disabled=true;
    form.inert=true;
    form.setAttribute('aria-busy','true');
    if(fields.kind==='local'){
      const video=$('#video').files[0], audio=$('#audio').files[0];
      b.textContent='Importing…';
      fields.title=video.name;
      fields.video=(await api('file',video)).file;
      if(audio)fields.audio=(await api('file',audio)).file;
    }
    b.textContent='Starting…';
    await api('create',fields);
    if(form.isConnected){
      form.reset();
      if(clip){
        $('#clipMode').value=clip.clip_mode;
        $('#clipMin').value=clip.min_seconds;
        $('#clipMax').value=clip.max_seconds;
        $('#useChatGPT').checked=clip.use_chatgpt;
      }
      if($('#captionGlossary'))try{$('#captionGlossary').value=localStorage.getItem('voidclips-glossary')||'';}catch{}
      $('#styleReference',form).value='';
      choose(sourceKind);chooseStyle();
    }
    await refresh();
    notify(fields.preview_first?'Project added. Open the shortlist in Library after planning.':'Project added to the queue');
  }finally{
    form.inert=false;form.removeAttribute('aria-busy');
    b.disabled=false;b.innerHTML=old;
  }
}
function confirmDialog(held,localOnly=false){
  const {p,r}=current, live=!localOnly&&canPublish(), name=live?instagramName():'';
  if(dirty||p.kind==='practice'||(held&&!live))return;
  const verb=live?(held?'Publish this export':'Approve & publish'):'Export only';
  showDialog(live?`Publish to @${name}?`:'Save this export?',`<form class="stack" id="${held?'publish':'approve'}" data-live="${live}" data-target="${esc(name)}">
    <h3>${esc(r.plan.title)} · v${r.rev}</h3><pre>${esc(r.plan.caption)}</pre>
    ${live&&data.instagram.requires_video_url?'<label>Public HTTPS link to this exact MP4<input type="url" name="url" required></label>':''}
    <label class="tick"><input type="checkbox" required>I reviewed this video, its subtitles and caption and have permission to share it.${live?' Publish it publicly on '+instagramHandle()+' now.':''}</label>
    <p class="small">${live?'Studio checks the account and recent posts, uploads once and saves the Instagram link.':'This saves an MP4, cover and caption locally. Posting requires a separate confirmation.'}</p>
    <button class="btn primary">${verb}</button></form>`);
}
async function act(action,button){
  const [op,j]=action.split('/'),i=Number(j);
  if(op.startsWith('story'))return storyAction(op,j,button);
  if(['youtube','local','practice'].includes(op)){
    if(sourceKind!==op)choose(op);
    return;
  }
  if(op==='close'){modal.close();return;}
  if(op==='rememberNames')return rememberNames();
  if(op==='privacy'){
    const clip=clipOptions();
    if(clip){
      showDialog('ClipStudio selection',`<p>${clip.clip_mode==='visual'?'Visual mode finds activity on this PC without transcribing speech.':
        clip.clip_mode==='speech'?'Speech mode ranks complete passages from the transcript.':
        'Auto combines speech with motion and can use visual highlights if speech is missing.'}</p>
        <p>${clip.use_chatgpt?'Selection uses your ChatGPT plan through Codex. Usage limits apply. ChatGPT receives shortlisted transcript passages, the title, brief, style guidance and scene timings. You can share up to 24 sample frames in the editing brief. ClipStudio ranks clips locally if the connection is unavailable.':
        'Selection runs locally. ClipStudio sends no transcript or images to ChatGPT.'}</p>
        <p>The time limits apply to each initial clip. ClipStudio skips the closing card and may produce fewer clips if the source is short.</p>
        <p>Video and audio stay on this PC during editing. Drafts go to Library for review.</p>`);
      return;
    }
    if($('#actionMode')?.checked){
      showDialog('Local action highlights','<p>Studio finds motion, sound peaks and changes near the edges of the screen. The focus field weights those cues. It cannot read scores or identify specific game events. Review each result before exporting.</p>');
      return;
    }
    showDialog('Plan & privacy',`<p>Planning uses your current ChatGPT plan through Codex. Usage limits apply.</p>
      <p>Studio sends the title, transcript, brief, selected style guidance and scene timings to ChatGPT. You can include up to 24 sample images in the editing brief.</p>
      <p>Editing keeps the source video, audio and drafts on this device. Generating a reel does not approve or publish it.</p>
      <div class="tools">${btn('close','Back to Studio','btn primary')}</div>`);
    return;
  }
  if(op==='theme'){
    const next=document.documentElement.dataset.theme==='dark'?'light':'dark';
    setTheme(next);
    try{localStorage.setItem('voidclips-theme',next);}catch{}
    return;
  }
  if(op==='brief'||op==='appearance'){
    const panel=$('#'+op);
    panel.hidden=!panel.hidden;
    button.setAttribute('aria-expanded',String(!panel.hidden));
    return;
  }
  if(op==='layout'){
    shelf.layout=j;
    $$('.layoutSwitch button').forEach(b=>b.setAttribute('aria-pressed',String(b===button)));
    list();return;
  }
  if(op==='clearSearch'){
    shelf.query=$('#reelSearch').value='';
    shelf.state='all';
    if($('#reelFilter'))$('#reelFilter').value='all';
    list();$('#reelSearch').focus();return;
  }
  if(op==='check'){await health();return;}
  if(['recordResult','clearResult','reloadResults'].includes(op))return resultAction(op,j);
  if(['addStyle','retryStyle','forgetStyle','rememberStyle','reviewStyle'].includes(op))return styleAction(op,j);
  if(op==='resume'){
    const p=data.projects.find(p=>p.id===j);
    showDialog('Resume project',`<form id="resume" data-id="${p.id}" class="stack"><label>Story focus<textarea name="focus" maxlength="350">${esc(p.focus)}</textarea></label>
      ${!p.reels.length?`<label>Style reference<select name="style_reference">${examples(p.style_request?.reference)}</select></label>`:''}
      <button class="btn primary">Continue</button></form>`);
    return;
  }
  const {r,p}=current;
  if(op==='findAction'){
    const target=current;
    const {matches}=await api('moments',{id:p.id,rid:r.id,rev:r.rev,focus:$('#momentFocus').value});
    if(current!==target)return;
    $('.watch video')?.pause();
    if(!matches.length)throw Error('No other distinct moments were found. Adjust the cut times manually.');
    showDialog('Source moments',matches.map((m,k)=>{
      const {start,end}=m.segments[0];
      return `<section><h3>${esc(m.title)}</h3><p class="small">${esc(m.reason)}</p>
        <video class="source" controls playsinline preload="none" src="/media/${esc(p.id)}/source.mp4#t=${start},${end}"></video>
        <button type="button" class="btn light" data-alternative="${k}">Replace cuts with ${start}–${end}s</button></section>`;
    }).join(''));
    $$('[data-alternative]',modal).forEach(b=>b.onclick=()=>{
      if(target!==current||!confirm('Replace the current cuts? Review the title and Instagram caption before saving.'))return;
      refreshCuts(matches[Number(b.dataset.alternative)].segments);
      modal.close();
    });
    return;
  }
  if(op==='framing')return reviewFraming();
  if(op==='loopLayout'||op==='loopWord'){
    return loopPreview(r,op==='loopLayout'?r.checks.transitions[i]:r.checks.highlight_issues[i]);
  }
  if(op==='jumpWord'){
    const target=r.checks.highlight_issues[i].source;
    const idx=cueRows.findIndex(c=>target>=c.start-.001&&target<c.end);
    if(idx<0)throw Error('This word is outside the current transcript. Check your edits or reload.');
    $('#tab-subtitles').click();
    $('#phrases').closest('details').open=true;
    const row=$$('.phrase',$('#phrases'))[idx];
    row.scrollIntoView({block:'center'});
    $('button',row).focus({preventScroll:true});
    return;
  }
  if(op==='previewNames')return previewLanguage();
  if(op==='moment'){
    const player=$('.watch video');
    player.currentTime=r.checks.keyframes[i].time;
    if(window.innerWidth<=820)player.scrollIntoView({block:'center'});
    return;
  }
  if(['export','approve','publish'].includes(op)){confirmDialog(op==='publish',op==='export');return;}
  if(op==='revoke'){await update('revoke');return;}
  if(op==='copy'){await clipboard(r.plan.caption);return;}
  if(op==='refresh_link'){await update('refresh_link');return;}
  const cuts=segments();
  if(op==='discard'){
    button.closest('.replacement').remove();markDirty();snippets();return;
  }
  if(op==='fix'||op==='correct'){
    const row=op==='fix'?cueRows[i]:null;
    $('#corrections').insertAdjacentHTML('beforeend',replacement(row?{start:row.start,end:row.end,text:row.tokens.join(' ')}:{start:'',end:'',text:''}));
    const input=$$('.replacement [data-text]').at(-1);
    input.focus();input.select();markDirty();snippets();return;
  }
  if(['play','listen','hear'].includes(op)){
    const c=op==='play'?cuts[i]:op==='hear'?cueRows[i]:changes()[$$('.replacement').indexOf(button.closest('.replacement'))];
    $('.watch video')?.pause();
    if(!(c.start>=0&&c.end>c.start))throw Error('Check both times first.');
    if(op!=='play'){
      showDialog('Source · '+c.start.toFixed(2)+'–'+c.end.toFixed(2)+'s',`<video class="source" controls autoplay playsinline src="/media/${p.id}/source.mp4#t=${Math.max(0,c.start-.25)},${c.end+.25}"></video>`);
      return;
    }
    showDialog('Source · cut '+(i+1),`<video class="source" controls autoplay playsinline src="/media/${p.id}/source.mp4#t=${c.start},${c.end}"></video>
    <div class="row">${btn('in/'+i,'Set start','btn light')}<span class="badge" id="clock"></span>${btn('out/'+i,'Set end','btn light')}</div><p class="small">Scrub to a frame to adjust a cut, then close this window.</p>`);
    const video=$('video',modal);
    video.ontimeupdate=()=>{if($('#clock'))$('#clock').textContent=video.currentTime.toFixed(2)+'s';};
    return;
  }
  if(op==='in'||op==='out')cuts[i][op==='in'?'start':'end']=+($('video',modal).currentTime.toFixed(3));
  else if(op==='up'&&i>0)[cuts[i-1],cuts[i]]=[cuts[i],cuts[i-1]];
  else if(op==='remove'){
    if(cuts.length===1)throw Error('Keep at least one cut.');
    cuts.splice(i,1);
  }else if(op==='add'){
    const a=cuts.at(-1).end;
    cuts.push(a+1<=p.duration?{start:a,end:+Math.min(p.duration,a+3).toFixed(3)}:{start:0,end:3});
  }else return;
  refreshCuts(cuts);
}

document.addEventListener('input',e=>{
  if(e.target.closest('#new')){
    if(['url','video','audio'].includes(e.target.id)){
      $('#rights').checked=false;
      $('#shareFrames').checked=false;
    }
    describeOptions();
  }
  if(e.target.id==='reelSearch'){shelf.query=e.target.value;list();}
  if(e.target.dataset?.position!=null){
    const c=cueRows[Number(e.target.dataset.position)];
    phrasePositions=phrasePositions.filter(row=>!intersects(c,row));
    if(e.target.value)phrasePositions.push({start:c.start,end:c.end,band:e.target.value});
    phrasePositions.sort((a,b)=>a.start-b.start);
  }
  if(e.target.name==='crop'){
    const width=$('[data-split]',e.target.closest('.clip'));
    width.parentElement.hidden=width.disabled=!stackedCrop(e.target.value);
  }
  if(e.target.closest('#edit')){markDirty();if(e.target.closest('#cuts,#corrections'))snippets();}
});
document.addEventListener('change',e=>{
  if(e.target.closest('#new'))describeOptions();
  if(e.target.id==='reelOrder'){shelf.order=e.target.value;list();}
  if(e.target.id==='reelFilter'){shelf.state=e.target.value;list();}
});
document.addEventListener('click',async e=>{
  const b=e.target.closest('button,a.logo');
  if(!b)return;
  const to=b.dataset.go|| (b.matches('a.logo')?'studio':null);
  if(to){
    e.preventDefault();
    if(to===page().join('/')){main.focus();scrollTo(0,0);return;}
    if(dirty&&!confirm('Discard your unsaved edits?'))return;
    dirty=false;
    location.hash=to;
    return;
  }
  if(b.dataset.archive){
    const r=find(b.dataset.archive)?.r;
    if(!r?.video){notify('This recording is unavailable.');return;}
    showDialog(r.title,`<video controls playsinline src="${esc(r.video)}" poster="${esc(r.poster)}"></video>${out(r.permalink,'View on Instagram '+icon('external',16),'btn dark')}`);
    return;
  }
  if(b.dataset.do && !locked){
    try{await act(b.dataset.do,b);}catch(e){error(e);}
  }
});
document.addEventListener('submit',async e=>{
  e.preventDefault();
  if(locked)return;
  const form=e.target, body=Object.fromEntries(new FormData(form));
  locked=true;
  try{
    switch(form.id){
      case 'new': await create(form);break;
      case 'saveStyle':await saveStyle(form,body);break;
      case 'recordResult':await saveResult(form,body);break;
      case 'edit':
        if(current.loadingCaptions)throw Error('Wait for the caption preview to finish.');
        if(current.captionVersions)body.subtitle_versions=current.captionVersions;
        delete body.start;delete body.end;delete body.crop;
        Object.assign(body,cameraOptions());
        body.subtitle_edits=changes();
        body.caption_positions=phrasePositions;
        body.cover_subtitles=body.subtitleMode==='cover';
        body.embedded_ranges=({auto:null,source:[{start:0,end:current.p.duration}],generated:[],cover:[],custom:current.r.plan.embedded_ranges})[body.subtitleMode];
        delete body.subtitleMode;
        body.accent=body.accent.toUpperCase();body.segments=segments();
        if(e.submitter?.id==='saveStory'){
          const project=current.p.id;
          await update('save_story',{plan:body});
          if(current?.p.id===project)location.hash='shortlist/'+project;
          notify('Draft saved without rendering.');
        }else{
          await update('edit',{plan:body,rerender:e.submitter?.id==='rerender'});notify('Changes saved');
        }
        break;
      case 'approve':
      case 'publish': {
        const live=form.dataset.live==='true', target=form.dataset.target||'';
        if(current.p.kind==='practice')throw Error('Publishing is disabled for practice projects.');
        if(!live&&form.id==='publish')throw Error('Check the Meta connection.');
        if(live&&(!canPublish()||target!==instagramName()))throw Error('Check the Instagram account and confirm again.');
        await update(form.id,{rights:true,publish:live,target,digest:current.r.digest,url:body.url||''});
        if(!live)notify('Export ready · Posting on hold');
        break;
      }
      case 'link':await update('link',{url:body.url.trim().split(/[?#]/)[0]});break;
      case 'resume':
        await api('action',{op:'resume',id:form.dataset.id,focus:body.focus,style_reference:body.style_reference});
        modal.close();await refresh();break;
    }
  }catch(e){error(e);}finally{locked=false;}
});
window.addEventListener('beforeunload',e=>{if(dirty){e.preventDefault();e.returnValue=true;}});
let lastHash=location.hash;
window.addEventListener('hashchange',()=>{
  if(dirty && location.hash!==lastHash && !confirm('Discard your unsaved edits?')){
    history.replaceState(null,'',lastHash||'#studio');return;
  }
  lastHash=location.hash;
  if(data){draw();main.focus({preventScroll:true});}
  scrollTo(0,0);
});
if(typeof document.documentElement!=='undefined')initShell();
refresh(true);health();

'use strict';
const $ = (s, ctx=document) => ctx.querySelector(s);
const $$ = (s, ctx=document) => [...ctx.querySelectorAll(s)];
const main = $('#main'), modal = $('#modal');
const esc = v => String(v ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;', '<':'&lt;', '>':'&gt;', '"':'&quot;', "'":'&#39;'}[c]));
const dur = n => Math.floor(Math.round(n)/60) + ':' + String(Math.round(n)%60).padStart(2,'0');
const paths = {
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
const icon = (n,w=18) => `<svg width="${w}" height="${w}" viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round">${paths[n]}</svg>`;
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
const stage = (r,p) => p?.kind==='practice' && r.state==='review'?'Practice':r.state==='review'?'For review':label(r.state);
function notify(s) {
  const el=$('#toast'); el.textContent=s; el.hidden=false; clearTimeout(timer);
  timer=setTimeout(()=>el.hidden=true,4300);
}
function error(e){
  const el=modal.open?$('#dialog-error'):$('#error');
  if(el){el.textContent=e.message;el.hidden=false;el.scrollIntoView({block:'nearest'});}
  else notify(e.message);
}
async function api(path, body) {
  const cfg=body ? {method:'POST',headers:{'X-Studio':'1','Content-Type':body instanceof File?'application/octet-stream':'application/json'},body:body instanceof File?body:JSON.stringify(body)}:{};
  const res=await fetch('/api/'+path,cfg);
  const obj=await res.json();
  if (!res.ok) throw Error(obj.error||'Studio could not finish that action.');
  return obj;
}
async function health() {
  try{ready=(await api('health')).chatgpt;}catch{ready=false;}
  $('#health').innerHTML=`<span class="dot ${ready?'':'off'}"></span>${ready?'ChatGPT connected':'Check ChatGPT sign-in'}`;
  if(page()[0]==='setup' && data) setup();
}
function wave(){
  const cv=$('canvas');
  cv.width=1430;cv.height=380;
  const c=cv.getContext('2d');
  const g=c.createLinearGradient(0,0,1430,0);
  g.addColorStop(0,'#c5fa5500');g.addColorStop(.44,'#c5fa55aa');g.addColorStop(.9,'#c5fa55');
  c.strokeStyle=g;c.lineWidth=1.6;
  for(let j=0;j<36;j++){
    const s=j/36;
    c.beginPath();
    for(let x=0;x<1430;x+=3){
      const t=x/1430;
      const y=197-40*t+(1-s)*33+Math.sin(t*12+2.4*s)*90*Math.sin(3*t)+Math.cos(t*19-3*s)*50*t+Math.cos(t*9+s)*53;
      c.lineTo(x,y);
    }
    c.globalAlpha=.35+.45*Math.pow(Math.cos(s*3.1),2);
    c.stroke();
  }
}
function studio(){
  main.innerHTML=`<form id="new" class="hero">
    <canvas aria-hidden="true"></canvas>
    <div class="kicker"><i></i>Reel creator</div>
    <h1>Turn a video into Reels</h1>
    <div class="switch">${[['youtube','yt','YouTube'],['local','upload','Local files'],['practice','film','Practice']].map(([k,i,t])=>btn(k,icon(i)+t)).join('')}</div>
    <div class="sourcebar">
      <div class="field" data-source="youtube">${icon('link',21)}<input id="url" type="url" placeholder="Paste a YouTube link" required aria-label="YouTube link"></div>
      <div class="field file" data-source="local"><label>Video<input type="file" id="video" accept="video/*" required></label><label>Separate audio (optional)<input type="file" id="audio" accept="audio/*"></label></div>
      <div class="field" data-source="practice">${icon('film')} Local video · .studio/practice.mp4</div>
      <div class="count"><select id="count" aria-label="Number of reels">${[1,2,3,4,5].map(i=>`<option value="${i}" ${i===3?'selected':''}>${i} Reel${i>1?'s':''}</option>`).join('')}</select></div>
      <button type="submit" class="btn primary">${icon('cut')}Generate Reels</button>
    </div>
    <div class="row under">
      <label class="tick" data-source="youtube"><input type="checkbox" required id="rights">I have permission to download and reuse this video. It contains no protected music.</label>
      <span data-source="local">Use an authorized copy. Up to 4 GB per file.</span>
      <span data-source="practice">Optional separate audio in .studio/practice.m4a. Publishing is disabled.</span>
      ${btn('brief',icon('settings')+'Editing brief')}
    </div>
    <div class="fields" id="brief" hidden><label>Speech language<select id="language"><option value="auto">Detect and translate to English</option><option value="en">English</option><option value="hi">Hindi or Hinglish to English</option></select></label><label>Story focus<input id="focus" maxlength="350" placeholder="What should viewers learn?"></label><label>Source credit<input id="credit" maxlength="70" placeholder="Creator or channel"></label></div>
    ${styleControls()}
    <label class="tick small" id="frameChoice" hidden><input type="checkbox" id="shareFrames">Include a sheet of up to 24 sample images with this request so ChatGPT can see the action.</label>
    <div class="small privacy">ChatGPT receives your transcript, editing brief, style guidance and scene timings through Codex. Images are optional. ${go('setup','Plan & privacy')}</div>
    <div class="fail" id="error" hidden></div>
  </form>
  <div id="jobs"></div><div class="row gap"><h2>Recent Reels</h2><div class="tools">${go('results','24h results','link')}${go('library','View library '+icon('arrow'),'link')}</div></div><div id="tiles"></div>`;
  wave();choose(sourceKind);chooseStyle();list();
}
function choose(kind){
  sourceKind=kind;
  $$('[data-source]').forEach(el=>{
    el.hidden=el.dataset.source!==kind;
    $$('input',el).forEach(input=>input.disabled=el.hidden);
  });
  $$('.switch button').forEach(b=>{b.classList.toggle('active',kind===b.dataset.do);b.setAttribute('aria-pressed',kind===b.dataset.do);});
  $('#credit').parentElement.hidden=kind==='practice';
  $('#rights').checked=false;
}
function card({p,r}){
  return `<button class="tile" type="button" ${p?'data-go="reel/'+r.id+'"':'data-archive="'+r.id+'"'}>
    <span class="thumb">${r.poster?`<img src="${esc(r.poster)}" alt="" loading="lazy">`:''}
      <span class="flag ${r.state}">${stage(r,p)}</span>
      ${r.video?`<span class="play">${icon('play',15)}</span><span class="dur">${dur(r.duration)}</span>`:''}
    </span>
    <strong>${esc(r.plan?.title||r.title)}</strong>
    <span class="muted">${p?esc(p.credit||p.title):instagramHandle()} · ${p?(r.state==='published'?'Instagram':'9:16'):'Archive'}</span></button>`;
}
function job(p){
  const a=p.activity;
  if(!a && !p.error)return '';
  return `<div class="job"><div class="row"><h3>${esc(p.title)}</h3>${a?`<span class="badge">${a.progress}%</span>`:btn('resume/'+p.id,'Resume','btn light')}</div>
  ${a?`<p>${esc(a.stage)}</p><progress value="${a.progress}" max="100"></progress>`:`<p class="fail">${esc(p.error)}</p>`}</div>`;
}
function list(){
  const view=page()[0];
  let rows=all();
  if(view==='studio') rows=rows.slice(0,5);
  else if(view!=='library')rows=rows.filter(({r})=>r.state===view||view==='approved'&&['queued','uncertain','posting'].includes(r.state));
  const jobs=$('#jobs');
  if(jobs)jobs.innerHTML=data.projects.map(job).join('');
  const tiles=$('#tiles');
  if(!tiles)return;
  let html=rows.length?`<div class="tiles">${rows.map(card).join('')}</div>`:`<div class="panel empty stack"><p>${view==='approved'?'Approved exports will appear here. Open a draft to review it.':view==='published'?'Shared Reels with Instagram links will appear here.':'Your first Reels will appear here.'}</p></div>`;
  if(tiles.dataset.prev!==html){tiles.innerHTML=html;tiles.dataset.prev=html;}
}
function setup(){
  const name=instagramName();
  main.innerHTML=`<div class="stack setup">${go('studio',icon('left')+'Studio','back')}<h2>Connections</h2>
    <section class="panel"><div class="row"><h3>ChatGPT via Codex</h3>${btn('check','Check again','btn light')}</div>
    <div class="${ready?'hint':'fail'}">${ready?'Signed in with ChatGPT. Story selection uses your current plan.':'Sign in with ChatGPT in Codex or run codex login, then check again.'}</div>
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
  modal.innerHTML=`<div class="stack"><div class="row"><h2>${esc(title)}</h2><button data-do="close" aria-label="Close">${icon('close',24)}</button></div>${content}<div id="dialog-error" class="fail" hidden></div></div>`;
  if(!modal.open)modal.showModal();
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
        row.edited||w.edited||w.phrase_start||/[.?!]$/.test(row.tokens.at(-1))){
        row={start:w.start,end:w.end,tokens:[],edited:w.edited,issues:new Set()};
        rows.push(row);
      }
      row.tokens.push(w.text);
      row.end=w.end;
      if(w.needs_review||w.probability!=null && w.probability<.55)row.issues.add('Uncertain wording');
      if(w.corrected)row.issues.add('Check name');
      if(!w.edited&&(w.estimated_time||w.end-w.start>1.15||w.end-w.start<.025))row.issues.add('Check timing');
    }
    const line=within.map(w=>w.text).join(' ').toLowerCase().replace(/[.,!?]/g,'');
    if(/\b(\w+ to \w+)\s+(?:and|or)\s+\1\b/.test(line)){
      rows.filter(r=>r.start>=cut.start&&r.end<=cut.end&&r.tokens.some(t=>/^what$/i.test(t))).forEach(r=>r.issues.add('Repeated phrase · check for a missing word'));
    }
  }
  return rows;
}
let cueRows=[];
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
  $('#flags').textContent=warnings?' · '+warnings+' to check':'';
  $('#phrases').innerHTML=cueRows.map((c,i)=>`<div class="phrase">
    <span class="small">${c.start.toFixed(2)}–${c.end.toFixed(2)}s</span>
    <span>${esc(c.tokens.join(' '))}</span>
    ${c.issues.size?`<span class="small warning">${esc([...c.issues].join(' · '))}</span>`:''}
    <div class="tools">${btn('hear/'+i,'Listen')}${c.edited?'Corrected':btn('fix/'+i,'Correct')}</div></div>`).join('');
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
    <div class="row"><h3>Inside this cut</h3><span class="badge">${esc(q.shots)} shots</span></div>
    ${p.source_story?`<p class="small"><strong>Source story</strong> · ${esc(p.source_story)}</p>`:''}
    <div class="filmstrip" aria-label="Seek to a moment in the Reel">
      ${q.keyframes.map((k,i)=>btn('moment/'+i,`<span style="background-image:url('${esc(r.strip)}');background-position:${i*25}% center"></span>${k.time.toFixed(1)}s`,'moment')).join('')}
    </div>
    <p class="small muted">Select a frame to jump to that moment. The cover comes from ${q.cover.toFixed(2)}s.</p>
    <div class="checkFacts small">
      ${Number.isInteger(q.stacked_shots)&&q.stacked_shots>0?`<span>${q.stacked_shots} shot${q.stacked_shots===1?'':'s'} stacked vertically</span>`:''}
      <span>Audio checked against the cut</span>
      <span>${q.shown} of ${q.words} words highlighted</span>
      ${q.retimed?`<span>${q.retimed} word timings adjusted</span>`:''}
      ${corrected?`<span>${corrected} caption words added or removed</span>`:''}
      ${q.adjustments?`<span>Cut boundaries adjusted</span>`:''}
      ${q.held_picture?`<span>Closing frame held for ${q.held_picture.toFixed(2)}s</span>`:''}
    </div>
    ${q.warnings.map(w=>`<p class="small warning">${esc(w)}</p>`).join('')}
  </section>`;
}
function editor(p,r){
  const f=r.plan;
  const attr=k=>`name="${k}" value="${esc(f[k])}"`;
  return `<form id="edit" class="stack">
    ${cutChecks(p,r)}
    <section class="panel"><div class="row"><h3>Story</h3><span class="badge">Story score ${f.score}/100</span></div>
      <p class="small">${esc(f.reason)}</p>
      ${f.topic?`<p class="small hint">${esc(data.styles.topics[f.topic])} · ${esc(data.styles.layouts[f.layout])}${f.topic_requested&&f.topic!==f.topic_requested?' · The selected speech did not support the requested topic.':''}</p>`:''}
      <label>Library title<input ${attr('title')} maxlength="120" required></label>
      <label>Opening question<input ${attr('hook')} maxlength="100" required></label>
      <label>Opening style<select name="opening">${Object.entries({classic:'Classic headline',ticket:'Train ticket above the speaker',none:'No opening title'}).map(([k,v])=>`<option value="${k}" ${(f.opening||'classic')===k?'selected':''}>${v}</option>`).join('')}</select></label>
      <label>Closing takeaway (optional)<textarea name="takeaway" maxlength="150" placeholder="Leave blank to end on the footage">${esc(f.takeaway)}</textarea></label>
    </section>
    <section class="panel">
      <div class="row"><h3>Source cuts</h3><span id="length" class="badge"></span></div>
      <p class="small">Start and end times in seconds. Up to 54 seconds of footage plus an optional closing card. Source length ${p.duration.toFixed(2)}s.</p>
      <p class="small">Set Crop to <strong>Auto</strong> to stack detected side-by-side views. Choose which side goes on top or select <strong>Full-height solo</strong> to center one speaker.</p>
      <div id="cuts">${f.segments.map(cut).join('')}</div>
      <div class="tools">${btn('add','+ Add cut','btn light')}${out(r.track||'/media/'+p.id+'/words.json','Timed transcript '+icon('external',14))}</div>
    </section>
    <section class="panel"><h3>Subtitles</h3>
      <label>Text already in video<select name="subtitleMode">
      <option value="auto">Auto · protect embedded subtitles</option>
      <option value="source" ${f.embedded_ranges?.length===1&&f.embedded_ranges[0].start===0&&f.embedded_ranges[0].end===p.duration?'selected':''}>Keep source text only</option>
      <option value="generated" ${!f.cover_subtitles&&f.embedded_ranges?.length===0?'selected':''}>Always add generated subtitles</option>
      <option value="cover" ${f.cover_subtitles?'selected':''}>Cover low source subtitles and add English</option>
      ${f.embedded_ranges?.length&&!(f.embedded_ranges.length===1&&f.embedded_ranges[0].start===0&&f.embedded_ranges[0].end===p.duration)?'<option value="custom" selected>Keep reviewed source intervals</option>':''}
      </select></label>
      <p class="small">Check names, numbers, negatives and language switches against the audio. English translations and word timings are estimates.</p>
      <details><summary>Review timed phrases<span id="flags"></span></summary><div id="phrases"></div></details>
      <div class="stack" id="corrections">${(f.subtitle_edits||[]).map(replacement).join('')}</div>
      <div class="tools">${btn('correct','+ Timed correction','btn light')}</div>
      <p class="small">Corrections replace words inside the chosen source times for this Reel only. Save changes to render and review.</p>
    </section>
    <section class="panel"><h3>Picture & caption</h3>
      <label>Layout<select name="layout">${options(concreteChoices(data.styles?.layouts),f.layout||'standard')}</select></label>
      <p class="small">Automatic framing follows shot changes and keeps wide action or text in view. A crop selected for an individual cut takes priority.</p>
      <div class="fields"><label>Framing<select name="framing">${Object.entries({auto:'Automatic',fit:'Fit full picture',center:'Center crop',left:'Left crop',right:'Right crop'}).map(([k,v])=>`<option value="${k}" ${f.framing===k?'selected':''}>${v}</option>`).join('')}</select></label>
      <label>Accent color<input type="color" ${attr('accent')}></label></div>
      <label>On-screen credit (optional)<input ${attr('credit')} maxlength="80" placeholder="Leave blank to hide the name and progress bar"></label>
      <label>Instagram caption<textarea name="caption" required rows="6" maxlength="2200">${esc(f.caption)}</textarea></label>
      <div class="tools"><button class="btn dark" type="submit" id="save" ${r.state!=='failed'?'disabled':''}>${r.state==='failed'?'Retry render':'Save changes'}</button>
      ${r.state==='review'?'<button class="btn light" type="submit" id="rerender">Re-render with latest mix</button>':''}
      ${p.kind!=='practice'&&r.state==='review'?btn('approve',canPublish()?'Approve & publish':'Approve & export','btn primary'):''}
      ${p.kind!=='practice'&&r.state==='review'?`<p class="small">${canPublish()?'Approval queues a public Reel for '+instagramHandle()+'.':'Live posting is disabled. Approval only saves local files.'}</p>`:''}
      <span id="changes" class="small muted"></span></div>
    </section></form>`;
}
function approved(p,r){
  const url=r.permalink, held=r.state==='approved';
  const connected=canPublish();
  return `<section class="panel"><h3>${esc(r.plan.title)}</h3><p class="caption">${esc(r.plan.caption)}</p>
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
  const waiting=p.activity||['rendering','queued','posting'].includes(r.state);
  const editing=['failed','review'].includes(r.state);
  main.innerHTML=`${go('library',icon('left')+'All Reels','back')}
    <div class="split"><aside class="watch">
    ${r.video?`<video controls playsinline preload="metadata" poster="${r.poster}" src="${r.video}"></video>
     <div class="row"><span class="small">1080 × 1920 · ${dur(r.duration)}</span>
     <a class="btn light" href="${r.video}?download" download>Download MP4</a></div>`:'<p>Preview available after rendering</p>'}
    </aside><div class="stack">
      <div class="row"><h2>${editing?'Review Reel':stage(r,p)}</h2><span class="badge">v${r.rev} · ${esc(p.engine)}</span></div>
      <div class="small muted">${esc(p.title)} · ${p.url?out(p.url,'View source '+icon('external',13)):'Local file'}</div>
      <p id="error" class="fail" ${r.error?'':'hidden'}>${esc(r.error)}</p>
      ${!waiting&&r.video&&['review','approved','published'].includes(r.state)?`<div class="row feedbackRow">
        ${btn('reviewStyle','Style feedback','btn light')}
        <span class="small muted">${p.style?esc(data.styles.profiles[r.plan.style_kind||p.style.kind].label):'Analyze this edit and teach Studio'}</span></div>`:''}
      ${waiting?job(p):editing?(p.kind==='practice'?'<div class="hint">Practice edit · You can adjust and download this Reel. Publishing is disabled.</div>':'')+editor(p,r):approved(p,r)}
    </div></div>`;
  if($('#cuts')){
    const trackUrl=r.track||(r.normalized_subtitles?'/api/transcript/'+p.id:'/media/'+p.id+'/words.json');
    fetch(trackUrl).then(res=>{
      if(!res.ok)throw Error('Cannot load the timed transcript. Check the project media.');
      return res.json();
    }).then(w=>{
      if(current?.r===r){words=r.plan.subtitle_words||w;snippets();}
    }).catch(error);
    snippets();
  }
}
function markDirty(){
  dirty=true; $('#save').disabled=false; $('#changes').textContent='Unsaved changes';
  const b=$('[data-do=approve]');if(b)b.disabled=true;
  if($('#rerender'))$('#rerender').disabled=true;
}
function draw(){
  dirty=false;current=null;
  if(modal.open)modal.close();
  const [view,id]=page();
  $('#sections').innerHTML=['studio','library','styles','approved','published'].map(v=>go(v,label(v),v===(view==='reel'?'library':view==='results'?'published':view)?'active':'')).join('');
  if(view==='studio')studio();
  else if(view==='reel')review(id);
  else if(view==='styles')styleLibrary();
  else if(view==='results')showResults().catch(error);
  else if(view==='setup')setup();
  else if(['library','approved','published'].includes(view)){
    main.innerHTML=`<div class="row"><h2>${view==='library'?'Reel library':label(view)}</h2><div class="tools">${view==='published'?go('results','24h results','btn light'):''}${go('studio','+ New Reels','btn dark')}</div></div>
      ${view==='library'?'<div id="jobs"></div>':''}<div id="tiles"></div>`;
    list();
  }else location.hash='studio';
}
async function refresh(full=false){
  clearTimeout(poll);
  try{
    const next=await api('state');
    const oldName=instagramName(), wasConnected=canPublish();
    data=next;
    const accountChanged=oldName!==instagramName()||wasConnected!==canPublish();
    const found=current&&find(current.r.id);
    const changed=current&&(!found||found.r.state!==current.r.state||found.r.rev!==current.r.rev||
      found.r.permalink!==current.r.permalink||found.r.error!==current.r.error||
      found.p.activity||current.p.activity||accountChanged);
    if(full || (changed||accountChanged&&page()[0]==='setup')&&!dirty&&!modal.open&&!locked)draw();
    else list();
    const busy=data.projects.some(p=>p.activity||p.state==='working'||p.reels.some(r=>['queued','posting','rendering'].includes(r.state)));
    poll=setTimeout(()=>refresh(),busy?1900:15000);
  }catch(e){
    if(!data)main.innerHTML='<div class="fail">Waiting for Studio. Keep the launcher window open.</div>';
    else notify('Studio disconnected. Trying again…');
    poll=setTimeout(()=>refresh(full),4500);
  }
}
async function update(op, extra={}){
  const {r,p}=current;
  await api('action',{id:p.id,rid:r.id,op,rev:r.rev,...extra});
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
  const fields={kind:sourceKind,language:$('#language').value,url:$('#url').value,authorized:$('#rights').checked,count:Number($('#count').value),credit:$('#credit').value.trim(),focus:$('#focus').value.trim()};
  fields.style_kind=$('#styleKind').value;
  fields.topic=$('#topic').value;
  fields.layout=$('#layout').value;
  fields.style_reference=$('#styleReference').value;
  fields.use_preferences=$('#usePreferences').checked;
  fields.share_frames=$('#shareFrames').checked;
  try{
    b.disabled=true;
    if(sourceKind==='local'){
      const video=$('#video').files[0], audio=$('#audio').files[0];
      b.textContent='Importing…';
      fields.title=video.name;
      fields.video=(await api('file',video)).file;
      if(audio)fields.audio=(await api('file',audio)).file;
    }
    b.textContent='Starting…';
    await api('create',fields);
    form.reset();
    $('#styleReference').value='';
    chooseStyle();
    await refresh();
    notify('Project added to the queue');
  }finally{b.disabled=false;b.innerHTML=old;}
}
function confirmDialog(held){
  const {p,r}=current, live=canPublish(), name=instagramName();
  if(dirty||p.kind==='practice'||(held&&!live))return;
  const verb=live?(held?'Publish this export':'Approve & publish'):'Approve & export';
  showDialog(live?`Publish to @${name}?`:'Save this export?',`<form class="stack" id="${held?'publish':'approve'}" data-live="${live}" data-target="${esc(name)}">
    <h3>${esc(r.plan.title)} · v${r.rev}</h3><pre>${esc(r.plan.caption)}</pre>
    ${live&&data.instagram.requires_video_url?'<label>Public HTTPS link to this exact MP4<input type="url" name="url" required></label>':''}
    <label class="tick"><input type="checkbox" required>I reviewed this video, its subtitles and caption and have permission to share it.${live?' Publish it publicly on '+instagramHandle()+' now.':''}</label>
    <p class="small">${live?'Studio checks the account and recent posts, uploads once and saves the Instagram link.':'Meta is disconnected. This saves an MP4, cover and caption locally. Connecting later will not post this export.'}</p>
    <button class="btn primary">${verb}</button></form>`);
}
async function act(action,button){
  const [op,j]=action.split('/'),i=Number(j);
  if(['youtube','local','practice'].includes(op)){choose(op);return;}
  if(op==='close'){modal.close();return;}
  if(op==='brief'){$('#brief').hidden=!$('#brief').hidden;$('#frameChoice').hidden=!$('#shareFrames').checked&&$('#brief').hidden;return;}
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
  if(op==='moment'){
    const player=$('.watch video');
    player.currentTime=r.checks.keyframes[i].time;
    if(window.innerWidth<=820)player.scrollIntoView({block:'center'});
    return;
  }
  if(['approve','publish'].includes(op)){confirmDialog(op==='publish');return;}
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
  if(e.target.name==='crop'){
    const width=$('[data-split]',e.target.closest('.clip'));
    width.parentElement.hidden=width.disabled=!stackedCrop(e.target.value);
  }
  if(e.target.closest('#edit')){markDirty();if(e.target.closest('#cuts,#corrections'))snippets();}
});
document.addEventListener('click',async e=>{
  const b=e.target.closest('button,a.logo');
  if(!b)return;
  const to=b.dataset.go|| (b.matches('a.logo')?'studio':null);
  if(to){
    e.preventDefault();
    if(dirty&&!confirm('Discard your unsaved edits?'))return;
    dirty=false;
    location.hash=to;
    return;
  }
  if(b.dataset.archive){
    const r=find(b.dataset.archive).r;
    showDialog(r.title,`<video controls playsinline src="${r.video}" poster="${r.poster}"></video>${out(r.permalink,'View on Instagram '+icon('external',16),'btn dark')}`);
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
        delete body.start;delete body.end;delete body.crop;
        body.subtitle_edits=changes();
        body.cover_subtitles=body.subtitleMode==='cover';
        body.embedded_ranges=({auto:null,source:[{start:0,end:current.p.duration}],generated:[],cover:[],custom:current.r.plan.embedded_ranges})[body.subtitleMode];
        delete body.subtitleMode;
        body.accent=body.accent.toUpperCase();body.segments=segments();
        await update('edit',{plan:body,rerender:e.submitter?.id==='rerender'});notify('Changes saved');break;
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
  if(data)draw();
  scrollTo(0,0);
});
refresh(true);health();

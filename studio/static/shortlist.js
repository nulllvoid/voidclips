'use strict';
// Source-time decisions only. A shortlist can queue renders, never approvals.
const skipReasons={opening:'Weak opening',payoff:'Weak ending',context:'Missing context',
  framing:'Framing',captions:'Captions',other:'Other'};
function storyLibrary(rows){
  const host=$('#storyTools');
  const projects=[...new Set(rows.filter(({p,r})=>p?.preview_first&&p.state==='ready'&&
    ['planned','skipped'].includes(r.state)).map(({p})=>p))];
  const links=projects.map(p=>{
    const count=p.reels.filter(r=>r.state==='planned').length;
    return go('shortlist/'+p.id,`<span>${esc(p.title)}</span>${count} ready ${icon('arrow',16)}`,'storyLink');
  });
  const html=`<div class="storyNav">${links.length?`<strong>Story shortlists</strong>${links.slice(0,3).join('')}
      ${links.length>3?`<details><summary>More shortlists (${links.length-3})</summary>${links.slice(3).join('')}</details>`:''}`:''}
      ${btn('storyStats','Compare workflows','btn light')}</div>`;
  if(host.dataset.last!==html){host.innerHTML=html;host.dataset.last=html;}
}

function storyControls(p,r){
  const planned=r.state==='planned'&&p.preview_first;
  if(!planned&&r.state!=='review')return '';
  return `<div class="tools storyControls">
    ${planned?go('shortlist/'+p.id,icon('left',15)+'Shortlist','back'):''}
    ${planned&&!p.action_mode?btn('storyTrim','Trim by words','btn light'):''}
    ${planned?'<button type="submit" class="btn light" id="saveStory">Save draft</button>':''}
    ${btn('storySkip/'+r.id+'/'+r.rev,'Skip story','link')}
    ${r.workflow?.renders?`<span class="small muted">${r.workflow.renders} completed render${r.workflow.renders===1?'':'s'}</span>`:''}
  </div>`;
}

function skippedStory(p,r){
  main.innerHTML=`<div class="stack"><div class="tools">${go('library','All Reels','back')}
    ${p.preview_first?go('shortlist/'+p.id,'Story shortlist','back'):''}</div>
    <div class="panel"><h2>${esc(r.plan.title)}</h2><p>Skipped · ${esc(skipReasons[r.workflow?.rejection_reason])}</p>
    <div>${btn('storyRestore/'+r.id+'/'+r.rev,'Restore story','btn primary')}</div></div></div>`;
}

function storyCard(p,r,i){
  const planned=r.state==='planned', skipped=r.state==='skipped', s=r.story;
  const ref=r.id+'/'+r.rev;
  const snippet=(key,label)=>{
    const piece=s?.[key];
    if(!piece)return '';
    return `<div class="storyQuote"><div class="row"><strong>${label}</strong>
      ${btn('storyListen/'+ref+'/'+key,icon('play',13)+'Listen','link')}</div>
      <p>${esc(piece.text)}</p></div>`;
  };
  return `<article class="panel storyCard">
    <div class="row">
      ${planned?`<label class="tick"><input type="checkbox" data-pick="${r.id}" data-rev="${r.rev}">
        Select story ${i+1}</label>`:`<span class="badge">${esc(stage(r,p))}</span>`}
      <span class="small muted">${(r.duration??s?.seconds??r.plan.segments.reduce((n,c)=>n+c.end-c.start,0)).toFixed(1)}s · ${r.duration?'rendered':'source'}</span>
    </div>
    <h3>${esc(r.plan.title)}</h3>
    ${skipped?`<p>${esc(skipReasons[r.workflow.rejection_reason])}</p>
      <div>${btn('storyRestore/'+ref,'Restore story','btn light')}</div>`:
      `<p class="storyHook">${esc(r.plan.hook)}</p>
      ${planned?`<div class="tools">${r.plan.segments.map((c,j)=>btn('storyPlay/'+ref+'/'+j,icon('play',14)+'Play cut '+(j+1),'btn light')).join('')}</div>
        ${snippet('opening','Spoken opening')}${snippet('payoff','Payoff')}
        ${s?.before||s?.after?`<details><summary>Surrounding dialogue</summary>
          ${snippet('before','Before the opening')}${snippet('after','After the ending')}</details>`:''}
        ${r.plan.reason?`<p class="small">${esc(r.plan.reason)}</p>`:''}`:''}
      <div class="tools">${go('reel/'+r.id,planned?'Edit & frame':'Open reel','btn light')}
        ${planned?btn('storySkip/'+ref,'Skip story','link'):''}</div>`}
    </article>`;
}

function showShortlist(id){
  const p=data.projects.find(x=>x.id===id&&x.preview_first);
  if(!p){location.hash='library';return;}
  const waiting=p.state!=='ready'||p.activity||p.reels.some(r=>['rendering','queued','posting'].includes(r.state));
  const version=JSON.stringify([id,p.state,!!waiting,p.error,p.reels.map(r=>[r.id,r.rev,r.state])]);
  const last=$('#storyBoard');
  if(last?.dataset.version===version){
    if(waiting)$('#storyProgress').innerHTML=job(p);
    return;
  }
  const checked=new Set($$('[data-pick]:checked').map(el=>el.dataset.pick+'/'+el.dataset.rev));
  main.innerHTML=`<div id="storyBoard" class="stack">
    <div class="row">${go('library',icon('left')+'Library','back')}${btn('storyStats','Compare workflows','btn light')}</div>
    <div><h1>Story shortlist</h1><p>${esc(p.title)}</p></div>
    <p id="error" class="fail" role="alert" hidden></p>
    ${waiting?`<div id="storyProgress">${job(p)||'Preparing your stories.'}</div>`:`
    <div class="row storyToolbar"><p>${p.action_mode?'Review the action and sound in the source clips.':'Quotes use the source transcript. Check wording against the audio.'}
      <br>Unchecked stories stay in the shortlist. Rendering sends the selected reels for your review.</p>
      <button type="button" data-do="storyRender/${id}" class="btn primary" disabled>Render selected</button>
    </div>
    <div class="storyGrid stack">${p.reels.map((r,i)=>storyCard(p,r,i)).join('')}</div>`}
  </div>`;
  $('#storyBoard').dataset.version=version;
  if(waiting)return;
  const render=$('[data-do^="storyRender/"]');
  const sync=()=>{
    const n=$$('[data-pick]:checked').length;
    render.disabled=!n;
    render.textContent=n?`Render selected (${n})`:'Render selected';
  };
  for(const box of $$('[data-pick]')){
    box.checked=checked.has(box.dataset.pick+'/'+box.dataset.rev);
    box.onchange=sync;
  }
  sync();
}

async function storyRequest(body){
  if(locked)return;
  locked=true;
  try{
    await api('action',body);
    if(modal.open)modal.close();
    await refresh(!dirty);
  }finally{locked=false;}
}

async function storyAction(op,id,button){
  if(op==='storyStats')return showWorkflow();
  if(op==='storyCSV')return downloadWorkflow();
  if(op==='storyTrim')return trimStory();
  if(op==='storyRender'){
    const selected=$$('[data-pick]:checked').map(el=>({rid:el.dataset.pick,rev:Number(el.dataset.rev)}));
    if(!selected.length)throw Error('Select at least one story.');
    return storyRequest({op:'render_selected',id,selected});
  }
  const source=find(id), [,,rev,key]=button.dataset.do.split('/');
  if(!source?.p||source.r.rev!==Number(rev))throw Error('This draft changed. Refresh before continuing.');
  const {p,r}=source;
  const target={id:p.id,rid:r.id,rev:r.rev};
  if(op==='storyPlay'){
    const cut=r.plan.segments[Number(key)];
    if(!cut)throw Error('This cut is no longer available.');
    showDialog('Source cut '+(Number(key)+1),`<video class="source" controls playsinline autoplay
      src="/media/${p.id}/source.mp4#t=${cut.start},${cut.end}"></video>`);
  }
  if(op==='storyListen'){
    const piece=r.story?.[key];
    if(!piece)throw Error('This quote is no longer available.');
    showDialog('Source audio',`<video class="source" controls playsinline autoplay
      src="/media/${p.id}/source.mp4#t=${Math.max(0,piece.start-.1)},${piece.end+.1}"></video><p>${esc(piece.text)}</p>`);
  }
  if(op==='storyRestore')return storyRequest({...target,op:'restore'});
  if(op==='storySkip'){
    if(dirty)throw Error('Save your changes before skipping.');
    $('.watch video')?.pause();
    showDialog('Skip this story?',`<p>You can restore this draft from the Skipped filter in Library.</p>
      <label>Reason<select id="skipReason">${options({'':'Choose a reason',...skipReasons},'')}</select></label>
      <div class="tools"><button id="skipStory" class="btn primary" type="button">Skip story</button>
      ${btn('close','Cancel','btn light')}</div>`);
    $('#skipStory').onclick=async()=>{
      const reason=$('#skipReason').value;
      if(!reason)return error(Error('Select a reason first.'));
      try{await storyRequest({...target,op:'skip',reason});}catch(e){error(e);}
    };
  }
}

function storySlice(cuts,index,range,action,duration){
  const selected=cuts[index];
  const next=cuts.map(c=>({...c}));
  if(action==='start'||action==='keep')next[index].start=range.start;
  if(action==='end'||action==='keep')next[index].end=range.end;
  if(action==='remove'){
    if(range.end<=selected.start||range.start>=selected.end)throw Error('Choose words inside this cut.');
    const pieces=[];
    // Discard tiny lead-in or tail handles rather than leaving unusable cuts.
    if(range.start-selected.start>=.2-1e-8)pieces.push({...selected,end:range.start});
    if(selected.end-range.end>=.2-1e-8)pieces.push({...selected,start:range.end});
    next.splice(index,1,...pieces);
  }
  if(!next.length||next.length>60)throw Error('Keep between 1 and 60 cuts.');
  if(next.some(c=>!(0<=c.start&&c.end<=duration+.05&&c.end-c.start>=.2-1e-8)))
    throw Error('Each cut needs at least 0.2 seconds inside the source.');
  if(next.reduce((n,c)=>n+c.end-c.start,0)>54.001)throw Error('Keep the selection within 54 seconds.');
  if(next.some((c,i)=>next.slice(0,i).some(other=>other.start<c.end&&c.start<other.end)))
    throw Error('These words overlap another cut.');
  return next;
}

function trimStory(){
  if(current.loadingCaptions)throw Error('Wait for the language preview to finish before trimming.');
  if(!words.length)throw Error('Wait for the timed transcript to load.');
  const {p}=current, cuts=segments();
  $('.watch video')?.pause();
  if(!cuts.length||cuts.some(c=>!(c.start>=0&&c.end>c.start)))throw Error('Check cut times before trimming.');
  showDialog('Trim video by words',`<div class="wordTrim stack">
    <label>Source cut<select id="trimCut">${cuts.map((c,i)=>`<option value="${i}">${i+1} · ${c.start.toFixed(2)}–${c.end.toFixed(2)}s</option>`).join('')}</select></label>
    <p class="small">Choose a word, then another to select a range. Dim words are outside the cut.
      This changes picture and sound. Use Subtitles for spelling corrections.</p>
    <div id="trimWords"></div>
    <div class="row"><span id="trimStatus" class="small" role="status"></span>
      <button id="trimListen" class="link" type="button">${icon('play',14)} Listen</button></div>
    <audio id="trimAudio" controls preload="metadata" src="/media/${p.id}/source.mp4"></audio>
    <div class="tools">${Object.entries({start:'Start here',end:'End here',keep:'Keep range',remove:'Cut range'})
      .map(([k,v])=>`<button type="button" class="btn light" data-trim="${k}">${v}</button>`).join('')}</div>
    <p class="small">Keep complete thoughts and corrections. Save the draft to check edits against the other stories.</p>
    </div>`);
  const picker=$('#trimCut'), player=$('#trimAudio'), host=$('#trimWords');
  let first=null,last=null,selection=null;
  player.ontimeupdate=()=>{if(selection&&player.currentTime>=selection.end)player.pause();};
  $('#trimListen').onclick=async()=>{
    if(!selection)return;
    player.currentTime=selection.start;
    try{await player.play();}catch{if(player.isConnected)error(Error('Check that the source audio is available.'));}
  };
  function updateRange(){
    player.pause();
    $('#dialog-error').hidden=true;
    let status='Select words to trim';
    const a=Math.min(first,last??first), b=Math.max(first,last??first);
    selection=first==null?null:{start:words[a].start,end:words[b].end};
    if(selection)status=`${b-a+1} word${a===b?'':'s'} · ${selection.start.toFixed(2)}–${selection.end.toFixed(2)}s`;
    $('#trimStatus').textContent=status;
    $('#trimListen').disabled=!selection;
    for(const button of $$('[data-trim]'))button.disabled=!selection;
    for(const button of $$('[data-word]',host)){
      const j=Number(button.dataset.word);
      button.setAttribute('aria-pressed',String(!!selection&&a<=j&&j<=b));
    }
  }
  function populate(){
    const cut=cuts[Number(picker.value)];
    const mid=w=>(w.start+w.end)/2;
    const boundary=t=>{const i=words.findIndex(w=>mid(w)>=t);return i===-1?words.length:i;};
    const low=boundary(cut.start),high=boundary(cut.end),start=Math.max(0,low-12);
    host.innerHTML=words.slice(start,high+12).map((w,i)=>`<button type="button" data-word="${start+i}"
      class="${start+i<low||start+i>=high?'contextWord':''}">${esc(w.text)}</button>`).join(' ');
    for(const button of $$('[data-word]',host))button.onclick=()=>{
      const j=Number(button.dataset.word);
      if(first===null||last!==null){first=j;last=null;}else last=j;
      updateRange();
    };
    first=last=null;
    updateRange();
  }
  for(const button of $$('[data-trim]'))button.onclick=()=>{
    try{
      const next=storySlice(cuts,Number(picker.value),selection,button.dataset.trim,p.duration);
      refreshCuts(next);
      modal.close();
      $('#tab-cuts').click();
      notify('Video cuts changed. Check playback before saving.');
    }catch(e){error(e);}
  };
  picker.onchange=populate;
  populate();
}

function workflowRows(projects){
  return projects.filter(p=>p.workflow_version===1&&p.kind!=='practice').flatMap(p=>p.reels.map(r=>{
    const w=r.workflow||{};
    const seconds=Number.isFinite(w.first_approved)&&w.first_approved>=p.time?
      +(w.first_approved-p.time).toFixed(2):null;
    return {project:p.id,draft:r.id,mode:p.preview_first?'Shortlist':'Automatic',
      renders:w.renders??0,skips:w.rejections??0,reason:w.rejection_reason||'',skipped:Number(r.state==='skipped'),
      approved:Number(Number.isFinite(w.first_approved)),seconds};
  }));
}
function workflowTotals(rows){
  const sum=key=>rows.reduce((n,row)=>n+row[key],0);
  const approved=sum('approved'),renders=sum('renders');
  return {drafts:rows.length,approved,renders,skips:sum('skips'),ratio:approved?renders/approved:null,
    minutes:median(rows.map(row=>row.seconds==null?null:row.seconds/60))};
}
function showWorkflow(){
  const rows=workflowRows(data.projects);
  const columns=['Automatic','Shortlist'].map(mode=>{
    const t=workflowTotals(rows.filter(row=>row.mode===mode));
    return `<div><h3>${mode}</h3>
      <div class="row"><span>Drafts</span><strong>${t.drafts}</strong></div>
      <div class="row"><span>Skip decisions</span><strong>${t.skips}</strong></div>
      <div class="row"><span>Completed renders</span><strong>${t.renders}</strong></div>
      <div class="row"><span>Approved drafts</span><strong>${t.approved}</strong></div>
      <div class="row"><span>Renders per approval</span><strong>${metricNumber(t.ratio)}</strong></div>
      <div class="row"><span>Median minutes to approval</span><strong>${metricNumber(t.minutes)}</strong></div></div>`;
  }).join('');
  showDialog('Compare workflows',`<div class="workflowStats">${columns}</div>
    <p class="small">Includes projects created with tracking, excluding practice. Counts every skip, even after restore.
     Completed renders across all drafts are divided by distinct drafts ever approved, including later revocations.
     Time runs from project creation to each draft's first approval and includes waits. A dash means no measurement yet.</p>
    ${rows.length?`<div>${btn('storyCSV','Download draft data (CSV)','btn light')}</div>`:''}`);
}
function workflowCSV(rows){
  const fields=['project','draft','mode','renders','skips','reason','skipped','approved','seconds'];
  const cell=value=>value==null?'':String(value).replace(/[^a-zA-Z0-9.]/g,'');
  return ['project_id,draft_id,workflow,completed_renders,skip_count,last_skip_reason,currently_skipped,ever_approved,seconds_to_first_approval',
    ...rows.map(row=>fields.map(key=>cell(row[key])).join(','))].join('\r\n')+'\r\n';
}
function downloadWorkflow(){
  const csv=workflowCSV(workflowRows(data.projects));
  const link=document.createElement('a');
  link.href=URL.createObjectURL(new Blob([csv],{type:'text/csv;charset=utf-8'}));
  link.download='VoidClips-workflows.csv';
  link.click();
  setTimeout(()=>URL.revokeObjectURL(link.href),30000);
}

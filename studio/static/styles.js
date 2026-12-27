'use strict';
// The library holds measurements and explicit preferences. Style actions never approve edits.
function options(map,selected){
  return Object.entries(map).map(([v,title])=>`<option value="${esc(v)}" ${String(selected)===v?'selected':''}>${esc(title)}</option>`).join('');
}
function kinds(selected,auto=false){
  const map=auto?{auto:'Auto · use transcript'}:{};
  for(const [kind,style] of Object.entries(data.styles.profiles))map[kind]=style.label;
  return options(map,selected);
}
function examples(selected=''){
  const map={'':'No specific reference'};
  for(const e of data.styles.entries)if(e.usable)map[e.id]=e.name+' · '+data.styles.profiles[e.kind].label;
  return options(map,selected);
}
function styleControls(){
  return `<div class="stylePicker">
    <label>Topic<select id="topic">${options(data.styles.topics||{},'auto')}</select></label>
    <label>Video type<select id="styleKind">${kinds('auto',true)}</select></label>
    <label>Style reference<select id="styleReference">${examples()}</select></label>
    <label>Layout<select id="layout">${options(data.styles.layouts||{},'auto')}</select></label>
    <div class="styleActions"><label class="tick"><input id="usePreferences" type="checkbox" checked>Use saved feedback</label>
      <span class="small" id="styleSummary"></span>
      ${btn('addStyle','+ Reference Reel','btn light')}</div>
  </div>`;
}
function concreteChoices(map,unknown=false){
  const choices=unknown?{unclassified:'Unclassified'}:{};
  for(const [key,value] of Object.entries(map||{}))if(key!=='auto')choices[key]=value;
  return choices;
}
function describeStyle(p){
  const opening={classic:'question',ticket:'ticket',none:'no intro'}[p.opening];
  return [label(p.pace),opening,p.caption_words+' words per caption max',p.ending==='natural'?'natural ending':'closing card'].join(' · ');
}
function chooseStyle(){
  const el=$('#styleSummary');
  if(!el)return;
  const entry=data.styles.entries.find(e=>e.id===$('#styleReference').value);
  const kind=$('#styleKind').value,profile=data.styles.profiles[kind==='auto'?entry?.kind:kind];
  const topic=$('#topic').value, layout=$('#layout').value;
  const advice={relatable:'Ask a relatable question and let the reaction finish.',fitness:'Look for a practical question, a clear answer and its limits.',
    mindset:'Lead with a specific lesson in the speaker’s own words.',source:'Follow the source without a preferred topic.',
    auto:'Select a topic from the speech in each cut.'};
  const treatment=layout!=='auto'?layout:entry?.suggested_layout;
  const details=treatment?data.styles.layouts[treatment]:entry?'Reference · '+entry.name:
    profile&&$('#usePreferences').checked?label(profile.pace)+' pace':'';
  el.textContent=[advice[topic],details].filter(Boolean).join('  ');
}
function stats(m){
  if(!m)return '';
  return `<div class="observations"><b>${label(m.pace)} pace</b> · ${m.duration.toFixed(1)}s · ≈${m.cuts} cuts · ${m.median_shot.toFixed(1)}s median shot<br>
    ${m.caption_band==='unknown'?'No consistent caption area detected.':'Likely caption area · '+esc(m.caption_band)}</div>`;
}
function styleCard(e){
  return `<article class="panel styleCard"><div class="row"><span class="badge">${esc(data.styles.profiles[e.kind].label)}</span>
    <span class="small muted">${e.remember?'Used by default':e.usable?'Available on request':'Needs input'}</span></div>
    <h3>${esc(e.name)}</h3><span class="small muted">${({edit:'Studio edit · v'+e.revision,public:'Public visual track',link:'Link only · video unavailable',upload:'Local reference',local:'Local copy of published Reel'})[e.origin]}</span>
    ${stats(e.metrics)}
    ${e.suggested_layout?`<p class="small">Layout · ${esc(data.styles.layouts[e.suggested_layout])}</p>`:''}
    ${Object.keys(e.settings).length?`<div class="tags">${Object.entries(e.settings).map(([k,v])=>`<span>${esc(k.replaceAll('_',' '))} · ${esc(v)}</span>`).join('')}</div>`:''}
    ${e.note?`<p class="caption">${esc(e.note)}</p>`:''}
    ${e.warning?`<p class="warning small">${esc(e.warning)}</p>`:''}
    <div class="tools">${e.url?out(e.url,'Reel '+icon('external',14)):''}
    ${e.origin==='edit'?go('reel/'+e.reel,'View edit','link'):''}
    ${e.usable?btn('rememberStyle/'+e.id,e.remember?'Stop using by default':'Use by default','link'):''}
    ${e.url?btn('retryStyle/'+e.id,'Update reference','link'):''}
    ${btn('forgetStyle/'+e.id,'Forget','link muted')}</div></article>`;
}
function styleLibrary(){
  main.innerHTML=`<div class="stack">
    <div class="row pageTitle"><h1>Editing styles</h1>${btn('addStyle',icon('plus')+'Reference Reel','btn primary')}</div>
    <p>Choose a starting style when you create a reel. Studio keeps your feedback separate for each video type.</p>
    <div class="styleGrid">${Object.values(data.styles.profiles).map(p=>`<article class="panel styleCard">
      <div class="row"><h3>${esc(p.label)}</h3><span class="badge">${p.example_count?p.example_count+' active':'Preset'}</span></div>
      <p>${esc(p.advice)}</p><div class="small muted">${describeStyle(p)}</div>
      </article>`).join('')}</div>
    <div class="row"><h2>Feedback & references</h2>${go('library','Review an edit '+icon('arrow'),'link')}</div>
    <p class="small">Newer choices take priority. Studio uses up to four recent notes per type. A specific reference takes priority over the defaults. Forgetting an example removes it from future editing decisions.</p>
    ${data.styles.entries.length?`<div class="styleGrid">${data.styles.entries.map(styleCard).join('')}</div>`:
     `<section class="panel empty"><h3>No saved examples yet</h3><p>Open a Reel and choose <b>Style feedback</b>, or add a reference from Instagram.</p></section>`}
    <div id="error" role="alert" class="fail" hidden></div>
  </div>`;
}
function preferenceInputs(settings={}){
  const choices={
    layout:['Layout',concreteChoices(data.styles.layouts)],
    pace:['Pacing',{fast:'Fast',balanced:'Balanced',relaxed:'Relaxed'}],
    opening:['Opening',{classic:'Question',none:'Start on footage',ticket:'Train ticket'}],
    ending:['Ending',{natural:'End on footage',takeaway:'Closing card'}],
    caption_words:['Words per caption',{3:'Up to 3',4:'Up to 4',6:'Up to 6'}],
    caption_band:['Caption area',{auto:'Automatic',middle:'Middle',lower:'Lower'}]
  };
  return `<div class="fields">${Object.entries(choices).map(([k,[name,values]])=>`<label>${name}<select name="${k}">${options({'':'No override',...values},settings[k]??'')}</select></label>`).join('')}</div>`;
}
function styleForm(report=null,prior=null){
  const feedback=!!report;
  const kind=report?.kind||prior?.kind||$('#styleKind')?.value;
  return `<form id="saveStyle" class="stack" data-feedback="${feedback}">
    ${feedback?`<h3>${esc(report.name)}</h3>${stats(report.metrics)}<p id="editAdvice" class="hint">${esc(advice(report,kind))}</p>`:
      `<label>Instagram Reel link<input type="url" name="url" placeholder="https://www.instagram.com/reel/…" value="${esc(prior?.url)}"></label>
       <label>Or attach an authorized video<input id="exampleFile" type="file" accept=".mp4,.webm,.mov"></label>
       <label class="tick" id="exampleRights" hidden><input type="checkbox" name="authorized">I have permission to analyze this video.</label>
       <p class="small">Up to 3 minutes and 256 MB. Studio checks its own posts first, then looks for a public, silent video stream. If unavailable, your note can still guide editing. Reference files are discarded after measurement.</p>
       <label>Reference name<input name="name" maxlength="120" placeholder="Quick cuts with a reaction at the end" value="${esc(prior?.name)}"></label>`}
    <label>Video type<select name="kind" required>${!kind||kind==='auto'?'<option value="">Choose a type</option>':''}${kinds(kind)}</select></label>
    <label>What should Studio keep or change?<textarea name="note" maxlength="420" placeholder="Keep the pause before the punchline. Let us see the reaction.">${esc(prior?.note)}</textarea></label>
    <label class="tick"><input name="match" type="checkbox" ${prior?.match===false?'':'checked'}>${feedback?'Learn the pacing, intro, ending and caption settings from this cut.':'Use the measured pacing and subtitle placement when available.'}</label>
    <details ${feedback?'open':''}><summary>Override editing choices</summary>${preferenceInputs(prior?.overrides)}</details>
    <label class="tick"><input type="checkbox" name="remember" ${(prior?.remember??feedback)?'checked':''}>Use by default for future videos of this type</label>
    <p class="small">Preferences stay on this PC. Relevant notes and style measurements go to ChatGPT when planning a new project. This action leaves drafts and publishing unchanged.</p>
    <button type="submit" class="btn primary">${feedback?'Save feedback':'Analyze & save reference'}</button>
    </form>`;
}
function advice(report,kind){
  const s=data.styles.profiles[kind],m=report.metrics;
  const ideas=[];
  if(s.ending!==report.settings.ending)ideas.push(s.ending==='natural'?'Try ending on the speaker or reaction instead of a closing card.':'A short closing card could make the answer clearer.');
  if(s.pace!==m.pace)ideas.push('This cut feels '+m.pace+' by shot length. Your '+s.label+' style uses '+s.pace+' pacing.');
  if(report.settings.caption_words>s.caption_words)ideas.push('Try '+s.caption_words+' words per caption to match your usual pacing.');
  if(m.caption_band==='unknown')ideas.push('Check subtitle visibility against the footage.');
  return [s.advice,...ideas.slice(0,2)].join(' ');
}
let activeReport=null;
async function styleAction(op,id){
  const entry=data.styles.entries.find(e=>e.id===id);
  if(op==='addStyle'||op==='retryStyle'){
    activeReport=null;
    showDialog('Reference Reel',styleForm(null,entry));return;
  }
  if(op==='reviewStyle'){
    if(dirty)throw Error('Save your changes and review the rendered cut first.');
    const {p,r}=current;
    $('.watch video')?.pause();
    showDialog('Style feedback','<p id="measuring">Measuring this edit locally…</p>');
    const indicator=$('#measuring');
    const target={id:p.id,rid:r.id,rev:r.rev};
    const report=await api('style',{op:'inspect',...target});
    if(!indicator.isConnected)return;
    activeReport={...report,target};
    const prior=data.styles.entries.find(e=>e.reel===r.id&&e.revision===r.rev);
    if(prior)report.kind=prior.kind;
    showDialog('Style feedback',styleForm(report,prior));
    return;
  }
  if(!entry)throw Error('This example changed. Refresh to continue.');
  if(op==='forgetStyle'&&!confirm('Forget this example for future edits? Existing Reels stay unchanged.'))return;
  data.styles=await api('style',{op:op==='forgetStyle'?'forget':'remember',entry:id,remember:!entry.remember});
  if(page()[0]==='styles')styleLibrary();
}
async function saveStyle(form,body){
  const button=$('[type=submit]',form),was=button.textContent;
  const feedback=form.dataset.feedback==='true';
  const args={op:feedback?'feedback':'reference',kind:body.kind,note:body.note,
    match:!!body.match,remember:!!body.remember,settings:{}};
  for(const k of ['layout','pace','opening','ending','caption_words','caption_band']){
    if(body[k])args.settings[k]=k==='caption_words'?Number(body[k]):body[k];
  }
  button.disabled=true;
  try{
    if(feedback)Object.assign(args,activeReport.target);
    else{
      const file=$('#exampleFile').files[0];
      args.url=body.url.trim();args.name=body.name;
      if(!args.url&&!file)throw Error('Paste a Reel link or attach an authorized example.');
      if(file){
        if(!body.authorized)throw Error('Confirm you have permission to analyze the file.');
        if(file.size>256*1024**2)throw Error('Choose a reference smaller than 256 MB.');
        button.textContent='Reading local video…';
        args.file=(await api('file',file)).file;
        args.authorized=true;
      }
    }
    button.textContent='Analyzing…';
    data.styles=await api('style',args);
    const saved=data.styles.entries[0];
    if(page()[0]==='styles')styleLibrary();
    if($('#styleReference')){
      $('#styleReference').innerHTML=examples(saved.usable?saved.id:$('#styleReference').value);
      chooseStyle();describeOptions();
    }
    if(!form.isConnected)return;
    const summary=saved.warning?saved.warning+' '+(saved.usable?'Your preferences were saved.':'The link was bookmarked only.'):
      (saved.remember?'Saved to your '+data.styles.profiles[saved.kind].label+' defaults.':'Choose this example from Style reference for your next project.');
    showDialog(saved.warning?'Reference saved with limits':feedback?'Feedback saved':'Reference ready',
      `${stats(saved.metrics)}<p>${esc(summary)}</p><div class="tools">${btn('close','Done','btn primary')}${saved.warning?btn('retryStyle/'+saved.id,'Add video or notes','btn light'):''}</div>`);
  }finally{button.disabled=false;button.textContent=was;}
}
document.addEventListener('change',event=>{
  const field=event.target;
  if(['styleKind','styleReference','usePreferences','topic','layout'].includes(field.id))chooseStyle();
  if(field.id==='exampleFile'){
    const consent=$('#exampleRights');
    consent.hidden=!field.files.length;
    $('input',consent).checked=false;
  }
  if(field.name==='kind'&&activeReport&&$('#editAdvice'))$('#editAdvice').textContent=advice(activeReport,field.value);
});

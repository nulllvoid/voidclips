'use strict';

function captionControls(plan){
  let glossary=plan?.glossary||'';
  if(!plan){
    try{glossary=localStorage.getItem('voidclips-glossary')||'';}catch{}
  }
  const choices={en:'English',roman:'Roman Hinglish',hi:'Hindi (Devanagari) + English'};
  return `<label>Caption language
      <select name="caption_language" id="captionLanguage">${options(choices,plan?.caption_language||'en')}</select>
    </label>
    <details style="grid-column:1/-1"><summary>Name glossary</summary>
      <div class="stack">
        <label>Heard name = preferred spelling, one per line
          <textarea id="captionGlossary" name="glossary" maxlength="2000" rows="3" placeholder="Shivum = Shivam">${esc(glossary)}</textarea>
        </label>
        <p class="small">Matches whole names on this PC. Check numbers and negatives against the recording. Timed corrections take priority.</p>
        <div class="tools">${plan?btn('previewNames','Preview spellings','btn light'):''}
          ${btn('rememberNames','Remember for new videos','link')}</div>
      </div>
    </details>
    ${plan?'<p class="small" id="languageStatus" role="status"></p>':''}`;
}

function rememberNames(){
  const value=$('#captionGlossary').value.trim();
  try{localStorage.setItem('voidclips-glossary',value);}
  catch{throw Error('This browser could not save a default name glossary.');}
  notify(value?'Default names saved in this browser':'Default name glossary cleared');
}

async function previewLanguage(){
  const target=current,{p,r}=target,plan=r.plan;
  const language=$('#captionLanguage'),names=$('#captionGlossary'),status=$('#languageStatus');
  const previous=target.captionLanguage||plan.caption_language||'en',next=language.value;
  if(target.loadingCaptions)return;
  const corrections=changes();
  if(previous!==next&&corrections.some(c=>!c.text||!(c.end>c.start))){
    language.value=previous;
    throw Error('Finish the current timed correction before changing caption languages.');
  }
  target.loadingCaptions=language.disabled=names.disabled=true;
  $('#languageEdits').inert=true;
  status.textContent='Preparing the caption track on this PC. Older videos may need a local transcription pass.';
  try{
    const result=await api('captions',{id:p.id,rid:r.id,rev:r.rev,caption_language:next,glossary:names.value});
    if(current!==target)return;
    if(previous!==next){
      const stored=target.captionVersions??={...plan.subtitle_versions};
      stored[previous]=corrections;
      $('#corrections').innerHTML=(stored[next]||[]).map(replacement).join('');
      delete stored[next];
    }
    target.captionLanguage=next;
    words=result.words;
    snippets();
    markDirty();
    status.textContent='Review the timed phrases below. The spoken audio stays unchanged.';
  }catch(e){
    if(current!==target)return;
    language.value=previous;
    status.textContent='Preview unchanged. Check the language and names, then try again.';
    throw e;
  }finally{
    target.loadingCaptions=language.disabled=names.disabled=false;
    if(current===target)$('#languageEdits').inert=false;
  }
}

document.addEventListener('change',event=>{
  if(event.target.id==='captionLanguage'&&event.target.closest('#edit'))previewLanguage().catch(error);
});

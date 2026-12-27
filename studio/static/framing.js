'use strict';

// Indices belong to the edit, not to the source. Two cuts can replay the same frames.
function framingCuts(cuts,shots,edits){
  const result=[];
  cuts.forEach((cut,index)=>{
    const {start,end,...original}=cut;
    let cursor=start;
    const first=result.length;
    function append(to,settings){
      if(to<=cursor)return;
      const prev=result.at(-1);
      if(result.length>first&&prev.framing===settings.framing&&prev.split_fraction===settings.split_fraction){
        prev.end=to;
      }else result.push({start:cursor,end:to,...settings});
      cursor=to;
    }
    shots.forEach((shot,i)=>{
      if(shot.cut!==index||!edits.has(i))return;
      if(shot.start<cursor||shot.end>end||shot.end<=shot.start)throw Error('Reopen framing to refresh the shot timings.');
      append(shot.start,original);
      append(shot.end,edits.get(i));
    });
    append(end,original);
    if(result.slice(first).some(c=>c.end-c.start<.2-1e-8)){
      throw Error('A cut would be shorter than 0.2 seconds. Match the adjacent shot or undo the change.');
    }
  });
  if(result.length>60)throw Error('Keep up to 60 cuts. Match adjacent shots or undo the change.');
  return result;
}

function framingView(shot,settings,fallback,layout){
  let mode=settings.framing||fallback;
  const auto=mode==='auto';
  if(mode==='panel'&&layout==='fitness')mode='fit';
  if(auto){
    if(shot.split!=null)mode=shot.split>.52?'stack_reverse':'stack';
    else mode=['fitness','reaction'].includes(layout)?'fit':shot.framing;
  }
  const split=stackedCrop(mode)?settings.split_fraction??shot.split??.5:null;
  const focus=mode==='fit'?null:auto?shot.focus:({left:.255,right:.745}[mode]??.5);
  const camera=auto&&split==null&&['standard','speaker','podcast'].includes(layout)?shot.camera:null;
  return {mode,auto,split,focus,camera,wideZoom:!!shot.wide_zoom};
}

// Interpolate source-clock boxes exactly as studio.camera.box_at. A confirmed
// speaker change cuts directly across the frame without panning through empty space.
function cameraBox(frames,time){
  const i=frames.findIndex(f=>f[0]>time);
  if(i===0)return frames[0].slice(1,5);
  if(i<0)return frames.at(-1).slice(1,5);
  const a=frames[i-1],b=frames[i];
  if(b[5])return a.slice(1,5);
  const u=(time-a[0])/(b[0]-a[0]);
  return a.slice(1,5).map((value,j)=>value+(b[j+1]-value)*u);
}

function framingMatches(shots,cuts,edits,index,fallback){
  const from=shots[index];
  if(from.split_reason!=='confirmed'||from.split==null)return [];
  return shots.flatMap((s,i)=>i!==index&&!edits.has(i)&&(cuts[s.cut].framing||fallback)==='auto'&&
    s.split_reason==='confirmed'&&Math.abs(s.split-from.split)<=.020001&&
    (s.split>.52)===(from.split>.52)?[i]:[]);
}

// Match vertical.compose, Camera.project and Layout.pane in output pixel coordinates.
// The review intentionally omits text, shadows, background blur and closing holds.
function drawFraming(ctx,video,view,layout,cinema,cover){
  const w=video.videoWidth,h=video.videoHeight;
  if(video.readyState<2||!w||!h||video.seeking)return;
  const {mode,split,focus,auto}=view;
  ctx.setTransform(ctx.canvas.width/1080,0,0,ctx.canvas.height/1920,0,0);
  ctx.fillStyle='#090b0d';
  ctx.fillRect(0,0,1080,1920);
  const draw=(...args)=>ctx.drawImage(video,...args);
  function tile(left,right,y,height){
    const available=h*(cover ? .805 : 1), sw=Math.min(right-left,available*1080/height), sh=sw*height/1080;
    draw((left+right-sw)/2,Math.min((available-sh)/2,h*.025),sw,sh,0,y,1080,height);
  }
  if(split!=null){
    const panes=[[0,(split-.007)*w],[(split+.007)*w,w]];
    if(mode==='stack_reverse')panes.reverse();
    tile(...panes[0],0,980);
    tile(...panes[1],980,940);
    return;
  }
  if(mode==='portrait')return tile(0,w,0,1920);
  const bounds={speaker:[1080,910,386],podcast:[1080,1340,372],fitness:[1080,876,398],reaction:[1008,852,414]}[layout];
  const inset=!bounds&&cinema&&auto&&w>h;
  const [width,height,top]=bounds||[1080,inset?938:1920,0];
  if(view.camera?.length&&!cinema){
    const [x,y,bw,bh]=cameraBox(view.camera,video.currentTime);
    const dh=view.wideZoom?Math.round(width*h/w):height;
    const dy=top+Math.floor((height-dh)*(bounds ? .5 : .45));
    draw(x*w,y*h,Math.min(1-x,bw)*w,Math.min(1-y,bh)*h,(1080-width)/2,dy,width,dh);
    return;
  }
  if(mode==='panel'&&layout!=='fitness'){
    const tw=width/2,th=bounds?height/2:570, sw=Math.min(w/2,h/2*tw/th),sh=bounds?h/2:sw*th/tw;
    const dw=bounds?sw*th/sh:tw;
    for(let i=0;i<4;i++){
      const col=i%2,row=Math.floor(i/2);
      draw(col*w/2+(w/2-sw)/2,row*h/2,sw,sh,(1080-width+tw-dw)/2+col*tw,(bounds?top:210)+row*th,dw,th);
    }
    return;
  }
  if(!bounds&&!inset&&(focus!=null||w/h<=.66)){
    const sw=Math.min(w,h*1080/1920),sh=sw*1920/1080;
    draw(Math.max(0,Math.min(w-sw,(focus||.5)*w-sw/2)),(h-sh)/2,sw,sh,0,0,1080,1920);
    return;
  }
  const sw=focus==null?w:Math.min(w,h*width/height);
  const scale=focus==null?Math.min(width/w,height/h):height/h;
  const y=bounds?top+(height-h*scale)/2:(1920-h*scale)*.45;
  draw(Math.max(0,Math.min(w-sw,focus*w-sw/2)),0,sw,h,(1080-sw*scale)/2,y,sw*scale,h*scale);
}

async function reviewFraming(){
  const target=current,{p,r}=target,cuts=segments();
  const fallback=$('#edit [name=framing]')?.value||r.plan.framing||'auto';
  const layout=$('#edit [name=layout]')?.value||r.plan.layout||'standard';
  const cover=$('#edit [name=subtitleMode]')?.value==='cover';
  const action=r.state==='planned'?'Render this reel':r.state==='failed'?'Retry render':'Save changes';
  $('.watch video')?.pause();
  showDialog('Review framing','<p id="frameLoading" role="status">Checking the selected shots on this PC…</p>');
  const loading=$('#frameLoading'),controller=new AbortController();
  modal.addEventListener('close',()=>controller.abort(),{once:true});
  const pending=()=>modal.open&&loading.isConnected&&!controller.signal.aborted;
  const follow=$('#followSpeaker')?.checked===true, zoom=$('#smartZoom')?.checked===true;
  const camera=follow||zoom||r.plan.follow_speaker||r.plan.smart_zoom?
    {follow_speaker:follow,smart_zoom:zoom,layout}:{};
  let shots,camera_warning;
  try{
    ({shots,camera_warning}=await api('framing',{id:p.id,rid:r.id,rev:r.rev,segments:cuts,...camera},controller.signal));
    if(!pending())return;
    if(!shots?.length)throw Error('No shots found. Check the cut times and try again.');
  }catch(e){
    if(pending()){loading.hidden=true;error(e);}
    return;
  }

  showDialog('Review framing',`<div class="frameReview stack">
    <div class="frameShots" role="group" aria-label="Shots in reel order"></div>
    <div class="frameGrid">
      <div class="frameSource">
        <div class="row small"><strong id="frameLabel"></strong><span id="frameClock"></span></div>
        <div class="frameMat"><div class="frameMedia">
          <video playsinline preload="auto" aria-label="Source shot"></video><span id="frameLine" hidden></span>
        </div></div>
        <div class="frameSeek"><button type="button" class="btn light" id="framePlay" disabled>Play</button>
          <input id="frameSeek" type="range" aria-label="Seek within shot" step="0.001" disabled>
        </div>
      </div>
      <div class="framePreview">
        <strong class="small">9:16 crop</strong>
        <canvas width="432" height="768" aria-label="Portrait crop preview"></canvas>
        <p class="small" id="frameMode"></p>
      </div>
      <div class="frameEdit stack">
        <div class="tools" role="group" aria-label="Shot crop">
          ${[['auto','Auto'],['fit','Fit'],['portrait','Solo'],['stack','Stack'],['swap','Swap top & bottom']]
            .map(([key,name])=>`<button type="button" class="btn light" data-frame="${key}">${esc(name)}</button>`).join('')}
        </div>
        <label id="frameWidth">Left panel width
          <span><input type="range" id="frameSplit" min="25" max="75" step="0.01"><output for="frameSplit"></output></span>
        </label>
        <p id="frameHint" class="small"></p>
        <button type="button" class="link" id="frameReuse" hidden></button>
      </div>
    </div>
    <div class="row frameFooter">
      <p class="small" role="status" id="frameStatus"></p>
      <div class="tools"><button type="button" class="link" id="frameUndo">Undo</button>
        <button type="button" class="btn light" data-do="close">Cancel</button>
        <button type="button" class="btn primary" id="frameApply">Apply to cuts</button>
      </div>
    </div>
  </div>`);
  const video=$('.frameMedia video'),context=$('.framePreview canvas').getContext('2d');
  const seek=$('#frameSeek'),play=$('#framePlay'),slider=$('#frameSplit'),line=$('#frameLine');
  const status=$('#frameStatus'),reuse=$('#frameReuse'),apply=$('#frameApply'),undo=$('#frameUndo');
  const history=[],buttons=$$('[data-frame]');
  let index=0,edits=new Map(),animation,dragging=false,view,proposed;
  const shot=()=>shots[index];
  const original=i=>cuts[shots[i].cut];
  const resolve=i=>framingView(shots[i],edits.get(i)||original(i),fallback,layout);
  const draw=()=>drawFraming(context,video,view,layout,r.plan.style_kind==='highlights',cover);
  const cards=shots.map((s,i)=>{
    const item=document.createElement('button');
    item.type='button';
    item.innerHTML=`<strong>${i+1} · ${esc(s.start.toFixed(2))}–${esc(s.end.toFixed(2))}s</strong><span></span>`;
    item.onclick=()=>select(i);
    $('.frameShots').append(item);
    return item;
  });

  function updateControls(){
    const s=shot();
    view=resolve(index);
    const stacked=view.split!=null, uncertain=s.split_reason==='uncertain';
    const describe=v=>v.camera?.length?(follow?(zoom?'Speaker + zoom':'Speaker tracking'):'Smart zoom'):cropChoices[v.mode];
    cards.forEach((card,i)=>{
      const v=resolve(i);
      card.setAttribute('aria-pressed',i===index);
      const caution=shots[i].split_reason==='uncertain'&&v.auto;
      card.classList.toggle('warning',caution);
      $('span',card).textContent=(edits.has(i)?'Edited':v.auto?'Auto':'Manual')+' · '+
        (caution?'Check split':v.split!=null?'Stacked':describe(v));
    });
    $('#frameLabel').textContent=`Source · Cut ${s.cut+1} · Shot ${index+1} of ${shots.length}`;
    $('#frameMode').textContent=(view.auto?'Auto':'Manual')+' · '+describe(view);
    buttons.forEach(b=>{
      const key=b.dataset.frame;
      if(key==='swap')b.disabled=!stacked;
      else b.setAttribute('aria-pressed',view.auto?key==='auto':stacked?key==='stack':key===view.mode);
    });
    $('#frameWidth').hidden=line.hidden=!stacked;
    if(stacked){
      slider.value=String(+(view.split*100).toFixed(2));
      $('#frameWidth output').textContent=slider.value+'%';
      line.style.left=(view.split*100)+'%';
    }
    const hint=$('#frameHint');
    hint.classList.toggle('warning',uncertain||!!camera_warning);
    hint.textContent=camera_warning||(uncertain?'Possible split. Compare both views and check the divider.':
      s.split!=null?'Two views detected. Check that the speaker and graphics fit.':
      view.camera?.length?'Play to check the crop as the speaker moves. Choose Fit to keep this shot wide.':
      view.auto&&(follow||zoom)?'No confident close-up here. The camera stays still.':
      'Check the subject stays visible. Use Stack for side-by-side feeds.');
    const matches=stacked?framingMatches(shots,cuts,edits,index,fallback):[];
    reuse.hidden=!matches.length;
    reuse.textContent=`Copy order and width to ${matches.length} similar auto shot${matches.length===1?'':'s'}`;
    undo.disabled=!history.length;
    status.classList.remove('warning');
    try{
      proposed=framingCuts(cuts,shots,edits);
      status.textContent=edits.size?`${edits.size} edited · ${proposed.length}/60 cuts. After applying, choose “${action}” in the editor.`:
        'Crop preview only. Review text and effects after rendering.';
    }catch(e){
      proposed=null;
      status.textContent=e.message;
      status.classList.add('warning');
    }
    apply.disabled=!edits.size||!proposed;
    draw();
  }

  function edit(settings,ids=[index],continueDrag=false){
    if(!continueDrag)history.push({edits,index});
    edits=new Map(edits);
    for(const i of ids){
      const old=original(i);
      if(settings.framing===(old.framing||fallback)&&settings.split_fraction===old.split_fraction)edits.delete(i);
      else edits.set(i,settings);
    }
    updateControls();
  }
  buttons.forEach(b=>b.onclick=()=>{
    const framing=b.dataset.frame;
    const settings={framing};
    if(framing==='swap'){
      settings.framing=view.mode==='stack'?'stack_reverse':'stack';
      settings.split_fraction=view.split;
    }else if(framing==='stack'){
      if(view.split!=null&&!view.auto)return;
      settings.framing=shot().split>.52?'stack_reverse':'stack';
    }
    edit(settings);
  });
  slider.oninput=()=>{
    edit({framing:view.mode,split_fraction:slider.valueAsNumber/100},[index],dragging);
    dragging=true;
  };
  slider.onchange=()=>{dragging=false;};
  reuse.onclick=()=>edit({framing:view.mode,split_fraction:view.split},framingMatches(shots,cuts,edits,index,fallback));
  undo.onclick=()=>{
    const snapshot=history.pop();
    edits=snapshot.edits;
    select(snapshot.index);
  };
  apply.onclick=()=>{
    if(!proposed||!edits.size)return;
    if(current!==target||JSON.stringify(segments())!==JSON.stringify(cuts)){
      error(Error('The draft changed. Close this window and reopen framing.'));
      return;
    }
    refreshCuts(proposed);
    modal.close();
  };

  function select(i){
    video.pause();
    index=i;
    dragging=false;
    seek.min=shot().start;
    seek.max=Math.max(shot().start,shot().end-.001);
    seek.value=shot().start;
    if(!video.readyState||video.currentTime!==shot().start)video.style.visibility='hidden';
    if(video.readyState)video.currentTime=shot().start;
    context.clearRect(0,0,1080,1920);
    updateControls();
    clock();
    cards[i].scrollIntoView({block:'nearest',inline:'nearest'});
  }
  function clock(){
    if(!video.isConnected)return;
    if(video.readyState>=2&&!video.seeking)video.style.visibility='visible';
    const time=video.readyState?video.currentTime:shot().start;
    seek.value=time;
    $('#frameClock').textContent=time.toFixed(2)+'s';
    draw();
  }
  function tick(){
    if(!video.isConnected||video.paused)return;
    if(video.currentTime>=shot().end){
      video.pause();
      video.currentTime=Math.max(shot().start,shot().end-1/24);
      return;
    }
    clock();
    animation=requestAnimationFrame(tick);
  }
  video.onloadedmetadata=()=>{
    if(!video.isConnected)return;
    $('.frameMedia').style.setProperty('--ratio',video.videoWidth/video.videoHeight);
    seek.disabled=play.disabled=false;
    select(index);
  };
  video.onloadeddata=video.onseeked=clock;
  video.ontimeupdate=()=>{if(!video.paused&&video.currentTime>=shot().end)tick();};
  video.onplay=()=>{play.textContent='Pause';tick();};
  video.onpause=()=>{play.textContent='Play';cancelAnimationFrame(animation);};
  video.onerror=()=>{if(video.isConnected)error(Error('Could not load the local source video.'));};
  play.onclick=()=>{
    if(!video.paused){video.pause();return;}
    if(video.currentTime>=shot().end-.05)video.currentTime=shot().start;
    video.play().catch(e=>{if(video.isConnected&&e.name!=='AbortError')error(e);});
  };
  seek.oninput=()=>{video.pause();video.currentTime=seek.valueAsNumber;};
  modal.addEventListener('close',()=>{
    cancelAnimationFrame(animation);
    video.pause();
    video.removeAttribute('src');
    video.load();
  },{once:true});
  select(0);
  video.src='/media/'+encodeURIComponent(p.id)+'/source.mp4';
}

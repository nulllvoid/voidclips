'use strict';
// Node-only unit tests. This sandbox has no network, browser account or local server.
const {readFileSync}=require('node:fs');
const vm = require('node:vm');
const assert = require('node:assert/strict');
const submitted=[];
// The three scripts delegate events on the same document. Keep every listener.
function events(){
  const handlers={};
  return {
    addEventListener(name,fn){(handlers[name]??=[]).push(fn);},
    async fire(name,event){await Promise.all((handlers[name]||[]).map(fn=>fn(event)));}
  };
}
function record(fields={}){
  return {
    ...events(),dataset:{},closest(){return null;},matches(){return false;},
    focus(){this.focused=true;},setAttribute(k,v){this[k]=String(v);},...fields
  };
}
const modal={addEventListener(){},showModal(){this.open=true;},close(){this.open=false;}};
const nodes={'#main':record(),'#modal':modal,'#theme':record(),'#settings':record(),'.skip':record()};
const groups={};
const win={...events(),innerWidth:390};
const doc={
  ...events(),documentElement:record(),
  querySelector(s){return nodes[s]??null;},
  querySelectorAll(s){return groups[s]??[];}
};
const ctx=vm.createContext({
  document:doc,window:win,location:{hash:'#library'},scrollTo(){},
  submitted,FormData:class{constructor(f){return Object.entries(f.fields||{});}},
  setTimeout(){},clearTimeout(){},assert
});
const code=readFileSync('studio/static/app.js','utf8').replace('refresh(true);health();','');
vm.runInContext(readFileSync('studio/static/styles.js','utf8'),ctx);
vm.runInContext(readFileSync('studio/static/results.js','utf8'),ctx);
vm.runInContext(readFileSync('studio/static/shortlist.js','utf8'),ctx);
vm.runInContext(readFileSync('studio/static/languages.js','utf8'),ctx);
vm.runInContext(code,ctx);
const run=s=>vm.runInContext(s,ctx);
const field=(id,value='')=>nodes['#'+id]=record({id,value});
const click=button=>doc.fire('click',{
  target:{closest:selector=>selector.includes('button')?button:null},preventDefault(){}
});
const realUpdate=run('update');
// An accepted action must never leave a reusable dialog during a connection loss.
async function recoveryChecks(){
  for(const op of ['approve','publish']){
    const requests=[];
    let failedRead=false;
    ctx.actionFixture=async path=>{
      requests.push(path);
      if(path==='action')return {};
      if(!failedRead){failedRead=true;throw Error('State temporarily unavailable');}
      return {instagram:{configured:false},projects:[{id:'p',reels:[{id:'test',rev:1}]}],archive:[]};
    };
    ctx.redrawn=false;
    run(`api=actionFixture;draw=()=>{redrawn=true;};
      current={p:{id:'p'},r:{id:'test',rev:1}};dirty=false;
      modal.showModal();`);
    await realUpdate(op);
    assert.equal(modal.open,false,'The accepted confirmation closes even when state is unavailable.');
    assert.match(nodes['#main'].innerHTML,/role="status"/);
    await run('refresh()');
    assert.ok(ctx.redrawn,'The next successful poll recovers the review.');
    assert.deepEqual(requests,['action','state','state']);
  }
  run("api=async()=>{throw Error('Action rejected');};modal.showModal()");
  await assert.rejects(realUpdate('approve'),/Action rejected/);
  assert.equal(modal.open,true,'A rejected action keeps its error dialog.');
}

async function editorChecks(){
  const keys=['overview','cuts','subtitles','picture'];
  const tabs=keys.map(key=>record({id:'tab-'+key,getAttribute:()=> 'pane-'+key}));
  const panes=keys.map((key,i)=>record({hidden:i!==0,getAttribute:()=> 'tab-'+key}));
  const invalid=record({closest:()=>panes[3],scrollIntoView(){this.revealed=true;}});
  const form=record({
    querySelectorAll:()=>tabs,
    querySelector(s){
      if(s===':invalid')return invalid;
      if(s.startsWith('#tab-'))return tabs[keys.indexOf(s.slice(5))];
      return panes[keys.indexOf(s.slice(6))];
    },
    getBoundingClientRect:()=>({top:10})
  });
  run('bindEditSections')(form);
  await tabs[0].fire('keydown',{key:'ArrowRight',preventDefault(){}});
  assert.equal(tabs[1].focused,true);
  assert.deepEqual(panes.map(p=>p.hidden),[true,false,true,true]);
  await tabs[1].fire('keydown',{key:'Home',preventDefault(){}});
  assert.equal(tabs[0]['aria-selected'],'true');
  await form.fire('invalid',{target:invalid});
  assert.ok(invalid.revealed);
  assert.deepEqual(panes.map(p=>p.hidden),[true,true,true,false]);
  assert.equal(tabs[3].tabIndex,0);
  assert.equal(tabs[0].tabIndex,-1);
}

async function creatorChecks(){
  const submit=record({innerHTML:'Generate Reels'});
  const form=field('new');
  Object.assign(form,{isConnected:true,querySelector:()=>submit,removeAttribute(name){delete this[name];},
    reset(){throw Error('A detached form must not reset a newer one');}});
  const url=field('url','https://youtu.be/abcdefghijk');
  url.closest=s=>s==='#new'?form:null;
  const rights=field('rights'),frames=field('shareFrames'),policy=field('imagePolicy');
  field('previewFirst').checked=true;
  field('followSpeaker').checked=true;
  field('smartZoom').checked=false;
  const video=field('video'),audio=field('audio');
  field('focus');field('language','auto');field('count','3');field('error');
  field('credit').parentElement={};
  field('styleReference');field('styleKind','auto');field('topic','auto');
  field('layout','auto');field('usePreferences').checked=true;
  const sourceFields=groups['[data-source]']=[['youtube',[url,rights]],['local',[video,audio]],['practice',[]]]
    .map(([source,inputs])=>record({dataset:{source},querySelectorAll:()=>inputs}));
  for(const name of ['brief','appearance']){
    field(name).hidden=true;
    const b=nodes['[data-do='+name+']']=record({classList:{toggle(){}},dataset:{do:name}});
    await click(b);
    assert.equal(b['aria-expanded'],'true');
    assert.equal(nodes['#'+name].hidden,false);
    await click(b);
    assert.equal(nodes['#'+name].hidden,true);
  }
  run("choose('youtube')");
  assert.deepEqual(sourceFields.map(el=>el.hidden),[false,true,true]);
  assert.ok(!url.disabled&&video.disabled);
  rights.checked=frames.checked=true;
  run('describeOptions()');
  assert.match(policy.textContent,/24/);
  await doc.fire('input',{target:url});
  assert.ok(!frames.checked&&!rights.checked);
  assert.doesNotMatch(policy.textContent,/24/);
  frames.checked=true;
  run("choose('local')");
  assert.ok(url.disabled&&rights.disabled&&!video.disabled&&!audio.disabled&&!frames.checked);
  const exampleRights=record({checked:true});
  field('exampleRights').querySelector=()=>exampleRights;
  await doc.fire('change',{target:record({id:'exampleFile',files:[{}]})});
  assert.equal(exampleRights.checked,false);
  video.files=[{name:'fixture.mp4'}];audio.files=[];
  const requests=[];
  const original=run('({api,refresh})');
  ctx.fakeImport=async(path,body)=>{
    requests.push([path,body]);
    if(path==='file'){form.isConnected=false;return {file:'file-key'};}
    return {};
  };
  ctx.restore=original;
  run('api=fakeImport;refresh=async()=>{};');
  try{
    await run('create')(form);
    assert.deepEqual(requests.map(([k])=>k),['file','create']);
    assert.equal(requests[1][1].kind,'local');
    assert.equal(requests[1][1].preview_first,true);
    assert.equal(requests[1][1].follow_speaker,true);
    assert.equal(requests[1][1].smart_zoom,false);
    assert.equal(requests[1][1].video,'file-key');
    assert.ok(!('pipeline' in requests[1][1])&&!('clip_mode' in requests[1][1]));
    assert.ok(!('url' in requests[1][1])&&!('authorized' in requests[1][1]));
    assert.equal(form.inert,false);
    assert.equal(submit.disabled,false);
    await clipStudioChecks(form,requests);
  }finally{run('api=restore.api;refresh=restore.refresh;');}
}

async function clipStudioChecks(form,requests){
  const mode=field('clipMode','auto'),min=field('clipMin','15'),max=field('clipMax','45');
  const ai=field('useChatGPT'),hint=field('clipHint'),policy=field('planningPolicy'),health=field('health');
  const frames=nodes['#shareFrames'],rights=nodes['#rights'];
  ai.checked=true;
  mode.closest=ai.closest=s=>s==='#new'?form:null;
  run("location.hash='#clipstudio';ready=false;draw()");
  assert.match(nodes['#sections'].innerHTML,/data-go="studio".*data-go="clipstudio" aria-current="page"/);
  assert.match(health.innerHTML,/ChatGPT optional/);
  const html=nodes['#main'].innerHTML;
  for(const id of ['url','rights','video','audio','previewFirst','styleReference','followSpeaker','captionLanguage','count','shareFrames'])
    assert.ok(html.includes('id="'+id+'"'),id);
  assert.match(html,/data-do="practice"/);
  assert.match(html,/id="clipMin"[^>]*value="15"/);
  assert.match(html,/id="clipMax"[^>]*value="45"/);
  assert.match(html,/id="useChatGPT"[^>]*checked/);
  assert.doesNotMatch(html,/id="actionMode"/);
  assert.match(hint.textContent,/locally if ChatGPT is unavailable/);
  assert.equal(run("visibleReels(all(),'clipstudio',shelf).length"),5);
  assert.match(run("card({p:{pipeline:'clipstudio'},r:{id:'clip',state:'review'}})"),/ClipStudio/);
  requests.length=0;
  for(const invalid of ['46','7','15.2']){
    min.value=invalid;
    await assert.rejects(run('create')(form),/range/);
  }
  assert.equal(requests.length,0,'Validate duration before uploading media.');
  min.value='16'; max.value='32';
  frames.checked=true;
  await run('create')(form);
  assert.deepEqual(requests.map(([path])=>path),['file','create']);
  const fields=requests.at(-1)[1];
  assert.equal(fields.pipeline,'clipstudio');
  assert.equal(fields.clip_mode,'auto');
  assert.equal(fields.min_seconds,16);
  assert.equal(fields.max_seconds,32);
  assert.ok(fields.use_chatgpt&&fields.share_frames&&fields.follow_speaker&&fields.preview_first);
  assert.ok(!('action_mode' in fields));
  run("choose('youtube')");
  rights.checked=frames.checked=true;
  ai.checked=false;
  mode.value='speech';
  await doc.fire('change',{target:ai});
  assert.ok(frames.disabled&&!frames.checked&&!nodes['#language'].disabled);
  assert.match(policy.textContent,/this PC/);
  await run("act('privacy')");
  assert.match(modal.innerHTML,/no transcript or images/);
  modal.close();
  form.isConnected=true;
  form.reset=()=>{mode.value='auto';ai.checked=true;};
  await run('create')(form);
  const speech=requests.at(-1)[1];
  assert.ok(speech.authorized&&!speech.use_chatgpt&&!speech.share_frames);
  assert.equal(speech.clip_mode,'speech');
  assert.equal(mode.value,'speech');
  assert.ok(!ai.checked&&!rights.checked);
  assert.equal(ctx.location.hash,'#clipstudio');
  run("choose('practice')");
  mode.value='visual';ai.checked=frames.checked=true;
  await doc.fire('change',{target:mode});
  assert.ok(ai.disabled&&frames.disabled&&!frames.checked&&nodes['#language'].disabled);
  await run('create')(form);
  const visual=requests.at(-1)[1];
  assert.equal(visual.kind,'practice');
  assert.equal(visual.clip_mode,'visual');
  assert.ok(!visual.use_chatgpt&&!visual.share_frames&&!visual.follow_speaker&&!visual.smart_zoom);
  assert.deepEqual(requests.map(([path])=>path),['file','create','create','create']);
  delete nodes['#clipMode'];
  run("location.hash='#studio';draw()");
  assert.match(nodes['#main'].innerHTML,/id="actionMode"/);
  assert.doesNotMatch(nodes['#main'].innerHTML,/id="clipMode"/);
  assert.match(health.innerHTML,/Check ChatGPT sign-in/);
}

async function changeChecks(){
  const summary=field('styleSummary');
  field('styleReference');field('styleKind','auto');field('topic','auto');
  field('usePreferences').checked=true;
  const layout=field('layout','reaction');
  await doc.fire('change',{target:layout});
  assert.ok(summary.textContent.includes(run('data.styles.layouts.reaction')));
  const previous=summary.textContent;
  const results=field('resultList'), topic=field('topicFilter','relatable'), selection=field('layoutFilter');
  await doc.fire('change',{target:topic});
  assert.match(results.innerHTML,/data-do="recordResult\/m"/);
  assert.doesNotMatch(results.innerHTML,/data-do="recordResult\/n"/);
  selection.value='speaker';
  await doc.fire('change',{target:selection});
  assert.doesNotMatch(results.innerHTML,/data-do="recordResult\//);
  assert.equal(summary.textContent,previous);
}
async function libraryChecks(){
  const initial=submitted.length;
  run(`data.projects=[{kind:'local',credit:'<Channel>',title:'Origin',reels:[
    {id:'cut',state:'review',duration:20,video:'/v',poster:'/x?a=1&b=2',plan:{title:'<Edit>',hook:'One more rep?'}},
    {id:'ok',state:'approved',duration:7},{id:'queue',state:'queued'},{id:'fail',state:'failed'}]},
    {kind:'practice',title:'Lesson',reels:[{id:'try',state:'review',duration:13}]}];
    data.archive=[{id:'old',state:'published',title:'<Past>',duration:8,video:'/old',poster:'/poster',permalink:'/post'}]`);
  const ids=run("(view,settings={})=>visibleReels(all(),view,{...shelf,...settings}).map(({r})=>r.id).join(',')");
  assert.equal(ids('library',{state:'review'}),'cut');
  assert.equal(ids('library',{state:'practice'}),'try');
  assert.equal(ids('library',{state:'busy'}),'queue');
  assert.equal(ids('library',{state:'attention'}),'fail');
  const status=run('reelStatus');
  assert.equal(status({state:'uncertain'}),'attention');
  for(const state of ['posting','rendering'])assert.equal(status({state}),'busy');
  assert.equal(ids('approved'),'ok,queue');
  assert.equal(ids('published'),'old');
  assert.equal(ids('library',{query:'  MORE REP '}),'cut');
  assert.equal(ids('library',{query:'channel',state:'approved'}),'ok');
  assert.equal(ids('library',{query:'lesson'}),'try');
  assert.equal(ids('library',{query:'past'}),'old');
  assert.equal(ids('library',{order:'shortest'}),'ok,old,try,cut,queue,fail');
  assert.equal(ids('library',{order:'longest'}),'cut,try,old,ok,queue,fail');
  assert.equal(ids('library',{order:'oldest'}),'old,try,fail,queue,ok,cut');
  assert.equal(ids('library'),'cut,ok,queue,fail,try,old','Sorting must leave the source order intact.');
  const tile=run("card(find('cut'))");
  assert.match(tile,/data-go="reel\/cut"/);
  assert.match(tile,/aria-label="[^"]*&lt;Edit&gt;/);
  assert.match(tile,/&lt;Channel&gt;/);
  assert.match(tile,/src="\/x\?a=1&amp;b=2"/);
  assert.match(tile,/0:20/);
  assert.doesNotMatch(tile,/<Edit>|<Channel>|data-archive|undefined|NaN/);
  assert.doesNotMatch(run("card(find('fail'))"),/<img|undefined|NaN/);
  assert.match(run("card(find('old'))"),/data-archive="old"/);
  const nav=field('sections'), tiles=field('tiles'), total=field('total');
  const search=field('reelSearch'), filter=field('reelFilter','all'), order=field('reelOrder','recent');
  Object.assign(nav,{scrollWidth:800,clientWidth:330,offsetLeft:0});
  nodes['#sections [aria-current]']={offsetLeft:450};
  const [grid,list]=groups['.layoutSwitch button']=['grid','list'].map(k=>record({dataset:{do:'layout/'+k}}));
  run('draw()');
  assert.match(nav.innerHTML,/data-go="library"[^>]*aria-current="page"/);
  assert.ok(nav.scrollLeft>0,'Keep the active section in view when navigation overflows.');
  assert.match(nodes['#main'].innerHTML,/data-do="layout\/grid"[^>]*aria-pressed="true"/);
  assert.match(tiles.innerHTML,/class="tiles grid"/);
  assert.equal(Number(total.textContent),6);
  await click(list);
  assert.equal(grid['aria-pressed'],'false');
  assert.equal(list['aria-pressed'],'true');
  assert.match(tiles.innerHTML,/class="tiles list"/);
  order.value='oldest';
  await doc.fire('change',{target:order});
  assert.match(tiles.innerHTML,/data-archive="old"/);
  assert.ok(tiles.innerHTML.indexOf('data-archive="old"')<tiles.innerHTML.indexOf('data-go="reel/cut"'));
  filter.value='review';
  await doc.fire('change',{target:filter});
  assert.equal(Number(total.textContent),1);
  assert.match(tiles.innerHTML,/data-go="reel\/cut"/);
  search.value='missing "<tag>';
  await doc.fire('input',{target:search});
  assert.equal(Number(total.textContent),0);
  assert.match(tiles.innerHTML,/data-do="clearSearch"/);
  run("library('library')");
  assert.match(nodes['#main'].innerHTML,/missing &quot;&lt;tag&gt;/);
  assert.doesNotMatch(nodes['#main'].innerHTML,/<tag>/);
  await click(record({dataset:{do:'clearSearch'}}));
  assert.equal(search.value,'');
  assert.equal(search.focused,true);
  assert.equal(filter.value,'all');
  assert.equal(Number(total.textContent),6);
  assert.match(tiles.innerHTML,/class="tiles list"/);
  await click(record({dataset:{go:'published'}}));
  assert.equal(ctx.location.hash.replace(/^#/,''),'published');
  ctx.location.hash='#published'; // Browser location.hash normalizes this assignment.
  delete nodes['#reelFilter'];
  await win.fire('hashchange');
  assert.match(nav.innerHTML,/data-go="published"[^>]*aria-current="page"/);
  assert.doesNotMatch(nodes['#main'].innerHTML,/id="reelFilter"/);
  assert.equal(Number(total.textContent),1);
  await click(record({dataset:{archive:'old'}}));
  assert.equal(modal.open,true);
  assert.match(modal.innerHTML,/&lt;Past&gt;/);
  assert.match(modal.innerHTML,/<video[^>]*playsinline/);
  await click(record({dataset:{do:'close'}}));
  assert.equal(modal.open,false);
  run('data.archive=[];list()');
  assert.equal(Number(total.textContent),0);
  assert.doesNotMatch(tiles.innerHTML,/data-do="clearSearch"/);
  assert.match(tiles.innerHTML,/data-go="library"/);
  assert.equal(submitted.length,initial,'Browsing and filtering must not trigger any API actions.');
}
const submit=(id,live,fields={})=>doc.fire('submit',{target:{id,dataset:{live:String(live),target:modal.innerHTML.match(/data-target="([^"]*)"/)?.[1]},fields},preventDefault(){}});
(async()=>{
  run("data={instagram:{configured:false}};current={p:{kind:'local',duration:80},r:{state:'review',digest:'reviewed',rev:2,plan:{title:'Sample',caption:'<text>',segments:[]}}};update=async(op,args)=>submitted.push({op,args});notify=()=>{};error=e=>{throw e;};");
  run("confirmDialog(false)");
  assert.match(modal.innerHTML,/data-live="false"/);
  assert.match(modal.innerHTML,/&lt;text&gt;/);
  assert.doesNotMatch(modal.innerHTML,/Publish it publicly/);
  run("data.instagram.configured=true;setup()");
  assert.doesNotMatch(run('main.innerHTML'),/View profile|@undefined/);
  run("confirmDialog(false)");
  assert.match(modal.innerHTML,/data-live="false" data-target=""/);
  await assert.rejects(submit('approve',true),/Check the Instagram account/);
  run("data.instagram.username='example_creator';setup()");
  assert.match(run('main.innerHTML'),/Instagram · @example_creator/);
  assert.match(run('main.innerHTML'),/href="https:\/\/www\.instagram\.com\/example_creator\/"/);
  await submit('approve',false);
  assert.equal(submitted[0].args.publish,false,'A connection appearing after review cannot cause a publication.');
  assert.equal(submitted[0].args.target,'');
  assert.match(run('editBar(current.p,current.r)'),/Export only/);
  run("confirmDialog(false,true)");
  assert.match(modal.innerHTML,/data-live="false" data-target=""/);
  assert.doesNotMatch(modal.innerHTML,/Publish it publicly|Meta is disconnected/);
  await submit('approve',false);
  assert.equal(submitted.pop().args.publish,false);
  run("confirmDialog(false)");
  assert.match(modal.innerHTML,/Approve & publish/);
  assert.match(modal.innerHTML,/Publish to @example_creator\?/);
  assert.match(modal.innerHTML,/publicly on @example_creator/);
  assert.doesNotMatch(modal.innerHTML,/name="url"/);
  await submit('approve',true);
  assert.deepEqual(JSON.parse(JSON.stringify(submitted[1])),
    {op:'approve',args:{rights:true,publish:true,target:'example_creator',digest:'reviewed',url:''}});
  run("data.instagram.requires_video_url=true;confirmDialog(true)");
  assert.match(modal.innerHTML,/name="url"/);
  assert.match(modal.innerHTML,/id="publish"/);
  run("data.instagram.username='another_creator'");
  await assert.rejects(submit('publish',true),/Check the Instagram account/);
  run("data.instagram.username='<img src=x>';setup();confirmDialog(false)");
  assert.doesNotMatch(run('main.innerHTML'),/View profile|<img/);
  assert.match(modal.innerHTML,/data-live="false" data-target=""/);
  assert.doesNotMatch(run("approved({}, {plan:{},state:'approved',approval:{}})"),/data-do="publish"/);
  run("data.instagram.username='example_creator'");
  assert.match(run("approved({}, {plan:{},state:'published',media_id:'1'})"),/Look up post link/);
  assert.doesNotMatch(run("approved({}, {plan:{},state:'uncertain'})"),/data-do="publish"/);
  assert.doesNotMatch(run("approved({}, {plan:{},state:'approved'})"),/data-do="publish"/);
  assert.match(run("approved({}, {plan:{},state:'approved',approval:{}})"),/data-do="publish"/);
  assert.doesNotMatch(run("editor({duration:10,kind:'practice'},current.r)"),/data-do="approve"/);
  assert.match(run("editor(current.p,current.r)"),/Review timed phrases/);
  const planned=run("editor(current.p,{...current.r,state:'planned'})");
  assert.match(planned,/data-do="framing"/);
  assert.match(planned,/id="save"\s*>Render this reel/);
  assert.doesNotMatch(planned,/data-do="approve"|id="rerender"/);
  assert.match(run("editor(current.p,current.r)"),/Preview shots/);
  // New and legacy crops round-trip without changing other cuts or any timings.
  for(const mode of ['', 'auto','stack','stack_reverse','portrait','fit','panel','center','left','right']){
    const html=run(`cut({start:1,end:3,framing:'${mode}'},0)`);
    assert.equal(html.match(/ selected/g).length,1);
    assert.ok(html.includes(`value="${mode}" selected`));
    assert.match(html,/Left above right/);
    assert.match(html,/Right above left/);
    assert.match(html,/Full-height solo/);
    assert.match(html,/data-split type="number" min="25" max="75".*placeholder="Auto"/);
    const manual=mode==='stack'||mode==='stack_reverse';
    assert.equal(html.includes('hidden>Left width'),!manual);
    assert.equal(html.includes('disabled>'),!manual);
  }
  assert.match(run("cut({start:1,end:3,framing:'stack_reverse',split_fraction:.35},0)"),/placeholder="Auto" value="35"/);
  const widthField={parentElement:{},valueAsNumber:35};
  const row={querySelector:key=>key==='[data-split]'?widthField:null};
  for(const value of ['stack','portrait','stack_reverse']){
    await doc.fire('input',{target:{name:'crop',value,closest:key=>key==='.clip'?row:null}});
    assert.equal(widthField.disabled,value==='portrait');
    assert.equal(widthField.parentElement.hidden,value==='portrait');
    assert.equal(widthField.valueAsNumber,35);
  }
  const queryAll=doc.querySelectorAll;
  doc.querySelectorAll=s=>s==='.clip'?['stack_reverse','portrait','','stack','stack'].map((value,i)=>({
    querySelector:key=>({
      '[name=crop]':{value},'[name=start]':{valueAsNumber:i},'[name=end]':{valueAsNumber:i+1},
      '[data-split]':{valueAsNumber:[35,75,60,NaN,51.5][i]}
    })[key]
  })):queryAll(s);
  assert.deepEqual(JSON.parse(run('JSON.stringify(segments())')),[
    {start:0,end:1,framing:'stack_reverse',split_fraction:.35},{start:1,end:2,framing:'portrait'},{start:2,end:3},
    {start:3,end:4,framing:'stack'},{start:4,end:5,framing:'stack',split_fraction:.515}
  ]);
  doc.querySelectorAll=queryAll;
  assert.equal(run('cutChecks(current.p,current.r)'), '');
  const checks=run(`cutChecks({source_story:"<untrusted>"},{strip:"/media/frame.jpg",
    checks:{keyframes:[0,1,2,3,4].map(time=>({time})),shots:7,cover:.5,held_picture:.389,
    added:3,removed:2,words:15,shown:15,retimed:6,warnings:["<check>"]}})`);
  const markers=run(`markerList({transitions:[{time:2.5,manual:true,layout:'Stack'}],
    highlight_issues:[{word:'<word>',time:1,reason:'Source text protected',delay:null}]})`);
  assert.match(markers,/Manual · Stack/);
  assert.match(markers,/&lt;word&gt; · Source text protected/);
  assert.match(markers,/data-do="jumpWord\/0"/);
  assert.match(checks,/15 of 15 words highlighted/);
  assert.doesNotMatch(checks,/stacked/i);
  const stackReport=count=>run(`cutChecks({},{strip:'/media/frame.jpg',
    checks:{shots:3,stacked_shots:${count},keyframes:[],cover:.2,words:6,shown:6,warnings:[]}})`);
  assert.doesNotMatch(stackReport(0),/stacked/i);
  assert.match(stackReport(1),/1 shot stacked vertically/);
  assert.match(stackReport(2),/2 shots stacked vertically/);
  assert.match(checks,/Closing frame held for 0.39s/);
  assert.match(checks,/&lt;untrusted&gt;/);
  assert.match(checks,/&lt;check&gt;/);
  assert.equal(checks.match(/data-do="moment\//g).length,5);
  assert.doesNotMatch(checks,/NaN|undefined|approve|publish/);
  // The moment action changes only the mock player's media time.
  const player=nodes['.watch video']={currentTime:0,scrollIntoView(){this.scrolled=true;}};
  run('current.r.checks={keyframes:[{time:0.2},{time:3.75}]}');
  await run("act('moment/1')");
  assert.equal(player.currentTime,3.75);
  assert.equal(player.scrolled,true,'On a small screen the chosen frame should come into view.');
  assert.equal(submitted.length,2);
  delete nodes['.watch video'];
  const cue=(text)=>run("cues("+JSON.stringify(text.split(' ').map((text,i)=>({text,start:i*.2,end:(i+1)*.2})))+",[{start:0,end:10}]).some(c=>[...c.issues].some(i=>i.startsWith('Repeated phrase')))");
  assert.equal(cue("decides what to show and what to show."),true);
  assert.equal(cue("decides what to show and what NOT to show."),false);
  assert.ok(run("cues([{text:'नहीं',start:0,end:1}],[{start:0,end:1}])[0].issues.has('Check negative')"));
  assert.ok(run("cues([{text:'₹२०',start:0,end:1}],[{start:0,end:1}])[0].issues.has('Check number')"));
  assert.match(run("captionControls({caption_language:'roman',glossary:'<bad>'})"),/value="roman" selected/);
  assert.match(run("captionControls({glossary:'<bad>'})"),/&lt;bad&gt;/);
  assert.match(run("captionControls()"),/Devanagari/);
  assert.equal(run("cues([{text:'feeling',start:0,end:1.8,probability:.2}],[{start:0,end:2}])[0].issues.size"),2);
  run(`data.styles={profiles:{meme:{label:"Meme",pace:'fast',opening:'none',ending:'natural',caption_words:3,advice:'Keep the joke.'}},
    topics:{auto:'Automatic',relatable:'Relatable',fitness:'Workout',mindset:'Personal habits'},
    layouts:{auto:'Auto',reaction:'Reaction',speaker:'Speaker',standard:'Original'},
    entries:[{id:"a",kind:"meme",origin:"link",name:"Blocked",usable:false,settings:{}},
             {id:"b",kind:"meme",origin:"edit",name:"<cut>",usable:true,settings:{caption_words:3}}]}`);
  assert.match(run('styleControls()'),/Auto · use transcript/);
  assert.match(run('styleControls()'),/value="mindset"/);
  assert.match(run('styleControls()'),/value="speaker"/);
  assert.match(run('editor(current.p,current.r)'),/name="layout"/);
  assert.match(run('styleControls()'),/&lt;cut&gt;/);
  assert.doesNotMatch(run('examples()'),/Blocked/);
  assert.match(run('styleForm()'),/Instagram Reel link/);
  assert.doesNotMatch(run('styleForm()'),/name="remember" checked/);
  run(`activeReport={kind:'meme',name:'Before <test>',settings:{ending:'takeaway',caption_words:6},
    metrics:{cuts:4,median_shot:3,duration:14,pace:'balanced',caption_band:'lower'},
    target:{id:'p',rid:'r',rev:1}}`);
  const feedback=run("styleForm(activeReport)");
  assert.match(feedback,/Before &lt;test&gt;/);
  assert.match(feedback,/Keep the joke/);
  assert.match(feedback,/ending on the speaker/);
  assert.match(feedback,/name="remember" checked/);
  assert.doesNotMatch(feedback,/publish publicly/i);
  run("styleLibrary()");
  assert.match(run('main.innerHTML'),/Needs input/);
  run("api=async(path,body)=>{submitted.push({path,body});return data.styles;}");
  await doc.fire('submit',{preventDefault(){},target:{id:'saveStyle',dataset:{feedback:'true'},
    querySelector(){return {textContent:'Save feedback'};},
    fields:{kind:'meme',match:'on',remember:'on',caption_words:'3',note:'Wait for the smile.'}}});
  assert.deepEqual(JSON.parse(JSON.stringify(submitted.at(-1))),{path:'style',body:{
    op:'feedback',kind:'meme',match:true,remember:true,settings:{caption_words:3},
    note:'Wait for the smile.',id:'p',rid:'r',rev:1
  }});
  assert.equal(run("metricRate(2,100)"),20);
  assert.equal(run("metricRate(2,0)"),null);
  assert.equal(run("metricRate(null,100)"),null);
  assert.equal(run("median([null,30,0,20,10])"),15);
  assert.equal(run("median([null,undefined])"),null);
  const results=run(`resultList(resultRows=[
    {id:'m',title:'<clip>',topic:'relatable',layout:'reaction',metrics:{views:100,retention:0,shares:1,saves:null}},
    {id:'n',title:'Next',topic:'unclassified',layout:'unclassified',metrics:null}])`);
  assert.match(results,/&lt;clip&gt;/);
  assert.match(results,/10 \/ 1k/);
  assert.match(results,/0%/);
  assert.match(results,/No 24h reading/);
  assert.match(results,/1 \/ 2/);
  assert.doesNotMatch(results,/NaN|Infinity|undefined/);
  await changeChecks();
  await libraryChecks();
  run("api=async(path,body)=>{submitted.push({path,body});return {rows:[]};};");
  const report={target:{id:'recordResult',dataset:{id:'m'},fields:{views:'0',retention:'',shares:'0',saves:'',topic:'relatable',layout:'reaction'}},preventDefault(){}};
  await assert.rejects(doc.fire('submit',report),/Confirm the first 24 hours/);
  report.target.fields.confirmed='on';
  await doc.fire('submit',report);
  assert.deepEqual(JSON.parse(JSON.stringify(submitted.at(-1))),{path:'outcomes',body:{
    op:'save',id:'m',age_hours:24,topic:'relatable',layout:'reaction',views:0,retention:null,shares:0,saves:null
  }});
  await editorChecks();
  await shortlistChecks();
  await creatorChecks();
  await recoveryChecks();
  await framingChecks();
  await captionChecks();
  console.log('Offline Studio UI checks passed');
})().catch(e=>{console.error(e);process.exitCode=1;});

async function shortlistChecks(){
  const plain=value=>JSON.parse(JSON.stringify(value));
  const {storySlice,storyCard,storyControls,workflowRows,workflowTotals,workflowCSV,storyAction}=run(
    '({storySlice,storyCard,storyControls,workflowRows,workflowTotals,workflowCSV,storyAction})');
  const cut={start:2,end:12,framing:'stack',split_fraction:.42},range={start:3,end:8};
  for(const [op,result] of [
    ['start',[{...cut,start:3}]],['end',[{...cut,end:8}]],['keep',[{...cut,...range}]],
    ['remove',[{...cut,end:3},{...cut,start:8}]]
  ])assert.deepEqual(plain(storySlice([cut],0,range,op,30)),result);
  assert.deepEqual(plain(storySlice([cut],0,{start:2.1,end:5},'remove',30)),[{...cut,start:5}]);
  assert.equal(cut.start,2);
  assert.throws(()=>storySlice([cut],0,{start:13,end:16},'start',30),/0.2/);
  assert.throws(()=>storySlice([cut,{start:13,end:16}],0,{start:6,end:14},'end',30),/overlap/);
  assert.throws(()=>storySlice([cut],0,{start:3,end:59},'end',90),/54/);
  const piece={text:'<untrusted>',start:3,end:8};
  const r={id:'aaa',state:'planned',rev:2,plan:{title:'<title>',hook:'<hook>',segments:[cut]},
    story:{opening:piece,payoff:piece,before:piece,after:piece,seconds:10},
    workflow:{renders:0,rejections:1,rejection_reason:'opening'}};
  const p={id:'bbb',workflow_version:1,preview_first:true,time:100,reels:[r,
    {id:'ccc',state:'review',workflow:{renders:3,rejections:0,first_approved:130}}]};
  const html=storyCard(p,r,0);
  assert.match(html,/storyListen\/aaa\/2\/opening/);
  assert.match(html,/storyListen\/aaa\/2\/payoff/);
  assert.match(html,/Surrounding dialogue/);
  assert.match(html,/storyPlay\/aaa\/2\/0/);
  assert.match(html,/&lt;untrusted&gt;/);
  assert.doesNotMatch(html,/<untrusted>|<title>|<hook>|approve|publish|NaN|undefined/);
  assert.match(storyControls(p,r),/Trim by words/);
  assert.doesNotMatch(storyControls({...p,action_mode:true},r),/Trim by words/);
  const rows=workflowRows([p,{...p,kind:'practice'},{...p,workflow_version:undefined}]);
  assert.equal(rows.length,2);
  assert.deepEqual(plain(workflowTotals(rows)),{drafts:2,approved:1,renders:3,skips:1,ratio:3,minutes:.5});
  assert.equal(workflowTotals([rows[0]]).ratio,null);
  assert.match(workflowCSV(rows),/bbb,aaa,Shortlist,0,1,opening,0,0,\r\n/);
  assert.doesNotMatch(workflowCSV(rows),/title|hook|untrusted/);
  const requests=[];
  const before=run('storyRequest');
  ctx.enqueueStory=async d=>requests.push(d);
  run('storyRequest=enqueueStory');
  groups['[data-pick]:checked']=[record({dataset:{pick:'aaa',rev:'2'}})];
  try{
    await storyAction('storyRender','bbb');
    assert.deepEqual(plain(requests),[{op:'render_selected',id:'bbb',selected:[{rid:'aaa',rev:2}]}]);
    groups['[data-pick]:checked']=[];
    await assert.rejects(storyAction('storyRender','bbb'),/Select at least/);
    assert.equal(requests.length,1);
  }finally{
    ctx.enqueueStory=before;
    run('storyRequest=enqueueStory');
    delete groups['[data-pick]:checked'];
  }
}

async function captionChecks(){
  const language=field('captionLanguage','hi');
  field('captionGlossary','Shivum = Shivam');
  field('languageStatus');field('languageEdits');
  const edits=field('corrections');
  run(`current={p:{id:'project'},r:{id:'reel',rev:7,plan:{caption_language:'en'}}};
    changes=()=>[{start:0,end:1,text:'English correction'}];
    api=async(path,body)=>{submitted.push({path,body});return {words:[{text:'नहीं'}]};};
    snippets=()=>{};markDirty=()=>{dirty=true;};dirty=false;`);
  await run('previewLanguage()');
  assert.deepEqual(JSON.parse(JSON.stringify(submitted.at(-1))),{path:'captions',body:{
    id:'project',rid:'reel',rev:7,caption_language:'hi',glossary:'Shivum = Shivam'
  }});
  assert.equal(edits.innerHTML,'');
  assert.equal(run('words[0].text'),'नहीं');
  assert.equal(run('current.captionVersions.en[0].text'),'English correction');
  assert.ok(run('dirty'));
  language.value='en';
  run("changes=()=>[]");
  await run('previewLanguage()');
  assert.match(edits.innerHTML,/English correction/);
  language.value='roman';
  run("api=async()=>{throw Error('Preview failed');}");
  await assert.rejects(run('previewLanguage()'),/Preview failed/);
  assert.equal(language.value,'en');
  assert.equal(language.disabled,false);
  assert.match(edits.innerHTML,/English correction/);
}

// Independent playback and dialog fakes keep framing tests offline, including planned drafts.
async function framingChecks(){
  const source=readFileSync('studio/static/framing.js','utf8');
  const shots=[
    {cut:0,start:9,end:10,framing:'center',focus:.5,split:.35,split_reason:'confirmed'},
    {cut:0,start:10,end:11,framing:'fit',focus:null,split_reason:'uncertain'},
    {cut:0,start:11,end:12,framing:'fit',focus:null,split:.36,split_reason:'confirmed'},
    {cut:1,start:9,end:10,framing:'fit',focus:null,split:.35,split_reason:'confirmed'}
  ];
  const manual={start:9,end:10,framing:'stack_reverse',split_fraction:.42};
  const cuts=[{start:9,end:12},manual],swap={framing:'stack_reverse',split_fraction:.35};
  const elements={},cards=[],frames=[],requests=[],applied=[];
  const el=()=>record({classList:{toggle(){},remove(){}},style:{setProperty(){}},scrollIntoView(){}});
  const select=k=>k==='.watch video'?null:(elements[k]??=el());
  const controls=['auto','fit','portrait','stack','swap'].map(frame=>record({dataset:{frame}}));
  const context={canvas:{width:432,height:768},setTransform(){},clearRect(){},fillRect(){},
    drawImage(video,...args){frames.push(args);}};
  const video=elements['.frameMedia video']={videoWidth:1920,videoHeight:1080,readyState:0,style:{},isConnected:true,
    currentTime:0,pause(){},load(){},removeAttribute(){}};
  select('.frameShots').append=item=>cards.push(item);
  select('.framePreview canvas').getContext=()=>context;
  select('#frameLoading').isConnected=true;
  const dialog={...events(),open:true,close(){this.open=false;}};
  const fixture=vm.createContext({
    AbortController,cancelAnimationFrame(){},document:{createElement:el},modal:dialog,
    current:{p:{id:'project'},r:{id:'draft',rev:3,state:'planned',plan:{layout:'standard'}}},
    esc:run('esc'),stackedCrop:run('stackedCrop'),cropChoices:run('cropChoices'),
    $:select,$$:()=>controls,segments:()=>cuts,refreshCuts:v=>applied.push(v),
    showDialog(){dialog.open=true;},api:async(path,body,signal)=>{requests.push({path,body,signal});return {shots};}
  });
  vm.runInContext(source,fixture);
  const {framingCuts,framingMatches,framingView,reviewFraming}=fixture;
  const plain=v=>JSON.parse(JSON.stringify(v));
  const fit={framing:'fit'};
  assert.deepEqual(plain(framingCuts(cuts,shots,new Map())),cuts);
  assert.deepEqual(plain(framingCuts(cuts,shots,new Map([[0,swap],[1,swap]]))),[
    {start:9,end:11,...swap},{start:11,end:12},manual
  ]);
  assert.deepEqual(plain(framingCuts([{...manual,end:12}],shots,new Map([[1,fit]]))),[
    manual,{start:10,end:11,...fit},{...manual,start:11,end:12}
  ]);
  assert.throws(()=>framingCuts(cuts,[{cut:0,start:9.1,end:11}],new Map([[0,fit]])),/0\.2 seconds/);
  assert.equal(framingCuts(cuts,[{cut:0,start:9.2,end:11}],new Map([[0,fit]])).length,4);
  assert.throws(()=>framingCuts(Array(60).fill({start:9,end:12}),shots,new Map([[0,fit]])),/60 cuts/);
  assert.deepEqual([...framingMatches(shots,cuts,new Map(),0,'auto')],[2]);
  assert.deepEqual([...framingMatches(shots,cuts,new Map([[2,fit]]),0,'auto')],[]);
  assert.deepEqual([...framingMatches(shots,cuts,new Map(),0,'center')],[]);
  assert.equal(framingView(shots[0],{},'fit').mode,'fit');
  assert.equal(framingView(shots[0],manual,'auto').split,.42);
  assert.equal(framingView({...shots[0],split:.65},{framing:'auto'},'fit').mode,'stack_reverse');
  assert.equal(framingView(shots[1],{},'auto').mode,'fit');
  assert.equal(framingView({framing:'left',focus:.3},{},'auto','fitness').mode,'fit');
  const motion=[[9,.1,0,.3,1,false],[10,.2,0,.3,1,false],[11,.6,0,.3,1,true]];
  assert.ok(Math.abs(fixture.cameraBox(motion,9.5)[0]-.15)<1e-7);
  assert.equal(fixture.cameraBox(motion,10.9)[0],.2);
  assert.equal(fixture.cameraBox(motion,11)[0],.6);
  const speaker={framing:'fit',focus:null,camera:motion};
  assert.equal(framingView(speaker,{},'auto','standard').camera,motion);
  assert.equal(framingView(speaker,fit,'auto','standard').camera,null);
  assert.equal(framingView({...speaker,split:.5},{},'auto','standard').camera,null);
  fixture.drawFraming(context,{readyState:2,videoWidth:1920,videoHeight:1080,currentTime:11},
    framingView(speaker,{},'auto','standard'),'standard',false,false);
  assert.deepEqual(frames.at(-1),[1152,0,576,1080,0,0,1080,1920]);
  // Closing before the check finishes cannot open a stale preview or modify any cut.
  const pending=reviewFraming();
  dialog.close();
  await dialog.fire('close');
  await pending;
  assert.ok(requests[0].signal.aborted);
  assert.equal(cards.length,0);
  await reviewFraming();
  assert.deepEqual(plain(requests[1].body),{id:'project',rid:'draft',rev:3,segments:cuts});
  assert.equal(requests[1].path,'framing');
  assert.equal(video.src,'/media/project/source.mp4');
  assert.equal(video.style.visibility,'hidden');
  video.readyState=1;
  video.onloadedmetadata();
  assert.equal(video.currentTime,9);
  video.readyState=2;
  video.onseeked();
  assert.equal(video.style.visibility,'visible');
  assert.equal(cards.length,4);
  assert.equal(select('#frameApply').disabled,true);
  assert.ok(frames.at(-2)[0]<1920*.35&&frames.at(-1)[0]>1920*.35);
  controls[4].onclick();
  assert.match(select('#frameStatus').textContent,/Render this reel/);
  assert.ok(frames.at(-2)[0]>1920*.35&&frames.at(-1)[0]<1920*.35);
  select('#frameUndo').onclick();
  assert.equal(select('#frameApply').disabled,true);
  cards[1].onclick();
  assert.equal(video.currentTime,10);
  assert.match(select('#frameHint').textContent,/Possible split/);
  controls[2].onclick();
  assert.deepEqual(frames.at(-1).slice(4),[0,0,1080,1920]);
  select('#frameUndo').onclick();
  cards[0].onclick();
  controls[4].onclick();
  select('#frameSplit').valueAsNumber=35.5;
  select('#frameSplit').oninput();
  select('#frameReuse').onclick();
  assert.equal(applied.length,0);
  select('#frameApply').onclick();
  const changed={...swap,split_fraction:.355};
  assert.deepEqual(plain(applied),[[
    {start:9,end:10,...changed},{start:10,end:11},{start:11,end:12,...changed},manual
  ]]);
  assert.equal(dialog.open,false);
  assert.equal(requests.length,2,'Framing must not save or publish.');
}

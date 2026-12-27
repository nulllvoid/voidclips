'use strict';
// Node-only unit tests. This sandbox has no network, browser account or local server.
const {readFileSync}=require('node:fs');
const vm = require('node:vm');
const assert = require('node:assert/strict');
const handlers={}, submitted=[];
const modal={addEventListener(){},showModal(){this.open=true;},close(){this.open=false;}};
const doc={
  querySelector(s){return s==='#modal'?modal:{};},
  querySelectorAll(){return [];},
  addEventListener(name,fn){handlers[name]=fn;}
};
const ctx=vm.createContext({
  document:doc,window:{addEventListener(){}},location:{hash:'#library'},
  submitted,FormData:class{constructor(f){return Object.entries(f.fields||{});}},
  setTimeout(){},clearTimeout(){},assert
});
const code=readFileSync('studio/static/app.js','utf8').replace('refresh(true);health();','');
vm.runInContext(readFileSync('studio/static/styles.js','utf8'),ctx);
vm.runInContext(readFileSync('studio/static/results.js','utf8'),ctx);
vm.runInContext(code,ctx);
const run=s=>vm.runInContext(s,ctx);
const submit=(id,live,fields={})=>handlers.submit({target:{id,dataset:{live:String(live),target:modal.innerHTML.match(/data-target="([^"]*)"/)?.[1]},fields},preventDefault(){}});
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
    handlers.input({target:{name:'crop',value,closest:key=>key==='.clip'?row:null}});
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
  const player={currentTime:0};
  const query=doc.querySelector;
  doc.querySelector=s=>s==='.watch video'?player:query(s);
  run('current.r.checks={keyframes:[{time:0.2},{time:3.75}]}');
  await run("act('moment/1')");
  assert.equal(player.currentTime,3.75);
  assert.equal(submitted.length,2);
  doc.querySelector=query;
  const cue=(text)=>run("cues("+JSON.stringify(text.split(' ').map((text,i)=>({text,start:i*.2,end:(i+1)*.2})))+",[{start:0,end:10}]).some(c=>c.issues.size)");
  assert.equal(cue("decides what to show and what to show."),true);
  assert.equal(cue("decides what to show and what NOT to show."),false);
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
  await handlers.submit({preventDefault(){},target:{id:'saveStyle',dataset:{feedback:'true'},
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
  const results=run(`resultList([
    {id:'m',title:'<clip>',topic:'relatable',layout:'reaction',metrics:{views:100,retention:0,shares:1,saves:null}},
    {id:'n',title:'Next',topic:'unclassified',layout:'unclassified',metrics:null}])`);
  assert.match(results,/&lt;clip&gt;/);
  assert.match(results,/10 \/ 1k/);
  assert.match(results,/0%/);
  assert.match(results,/No 24h reading/);
  assert.match(results,/1 \/ 2/);
  assert.doesNotMatch(results,/NaN|Infinity|undefined/);
  run("api=async(path,body)=>{submitted.push({path,body});return {rows:[]};};filterResults=()=>{};");
  const report={target:{id:'recordResult',dataset:{id:'m'},fields:{views:'0',retention:'',shares:'0',saves:'',topic:'relatable',layout:'reaction'}},preventDefault(){}};
  await assert.rejects(handlers.submit(report),/Confirm the first 24 hours/);
  report.target.fields.confirmed='on';
  await handlers.submit(report);
  assert.deepEqual(JSON.parse(JSON.stringify(submitted.at(-1))),{path:'outcomes',body:{
    op:'save',id:'m',age_hours:24,topic:'relatable',layout:'reaction',views:0,retention:null,shares:0,saves:null
  }});
  console.log('Offline Studio UI checks passed');
})().catch(e=>{console.error(e);process.exitCode=1;});

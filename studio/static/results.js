'use strict';
// Manual 24-hour snapshots. This page has no access to the delivery endpoints.
let resultRows=[];
const metricNumber=n=>n==null?'—':n.toLocaleString(undefined,{maximumFractionDigits:2});
const metricRate=(n,views)=>n!=null&&views>0?1000*n/views:null;
const percent=n=>n==null?'—':metricNumber(n)+'%';
function median(values){
  const known=values.filter(Number.isFinite).sort((a,b)=>a-b);
  if(!known.length)return null;
  const n=known.length;
  return (known[Math.floor((n-1)/2)]+known[Math.floor(n/2)])/2;
}
function metricCell(n,views){
  const rate=metricRate(n,views);
  return `<td>${metricNumber(n)}${rate==null?'':`<small>${metricNumber(rate)} / 1k</small>`}</td>`;
}
function resultDetails(row){
  const info=row.render_info;
  if(!info)return '';
  const language=({en:'English',roman:'Roman Hinglish',hi:'Devanagari',none:'No generated captions',manual:'Manual captions'})[info.language];
  const opening=info.opening==='none'?'No title':info.hook;
  return `<small>v${esc(row.revision)} · ${esc(language||'Unknown language')} · ${esc(info.framing?.join(' + ')||'Framing unknown')}</small>
    <small>${esc(opening)}</small>`;
}
function resultList(rows){
  const known=rows.filter(r=>r.metrics);
  const topics=concreteChoices(data.styles.topics,true);
  const layouts=concreteChoices(data.styles.layouts,true);
  const metrics=known.map(row=>row.metrics);
  const stats=[
    ['Recorded',known.length+' / '+rows.length],
    ['Median views',metricNumber(median(metrics.map(m=>m.views)))],
    ['Median at 3s',percent(median(metrics.map(m=>m.retention)))],
    ['Median shares / 1k',metricNumber(median(metrics.map(m=>metricRate(m.shares,m.views))))],
    ['Median saves / 1k',metricNumber(median(metrics.map(m=>metricRate(m.saves,m.views))))]
  ];
  const body=rows.map(r=>{
    const m=r.metrics;
    const due=r.published_at?(r.published_at+86400)*1000:null;
    const pending=due&&Date.now()<due;
    return `<tr>
      <td>${r.permalink?out(r.permalink,esc(r.title)+' '+icon('external',12)):esc(r.title)}
        <small>${esc(topics[r.topic])} · ${esc(layouts[r.layout])}</small>${resultDetails(r)}</td>
      ${m?`<td>${metricNumber(m.views)}</td><td>${percent(m.retention)}</td>${metricCell(m.shares,m.views)}${metricCell(m.saves,m.views)}`:
           `<td colspan="4" class="missing">${pending?'24h mark · '+esc(new Date(due).toLocaleString()):'No 24h reading'}</td>`}
      <td>${pending?'':btn('recordResult/'+r.id,m?'Edit':'Add results','btn light')}</td>
    </tr>`;
  }).join('');
  return `<div class="totals">${stats.map(([name,value])=>`<div><span>${name}</span><strong>${value}</strong></div>`).join('')}</div>
    ${rows.length?`<div class="tableScroll"><table class="outcomes"><thead><tr><th>Reel</th><th>Views</th><th>At 3s</th><th>Shares</th><th>Saves</th><th><span class="small">24h</span></th></tr></thead><tbody>${body}</tbody></table></div>`:'<div class="panel empty">No published Reels match these filters.</div>'}
    <p class="small">3s retention is the percentage of starts still watching at three seconds. Rates use 1,000 views. Medians include only known values. A dash means unavailable. Compare similar posts and change one element at a time.</p>`;
}
function filterResults(){
  const area=$('#resultList');
  if(!area)return;
  const topic=$('#topicFilter').value, layout=$('#layoutFilter').value;
  const language=$('#resultLanguage')?.value, view=$('#resultView')?.value;
  area.innerHTML=resultList(resultRows.filter(r=>(!topic||topic===r.topic)&&(!layout||layout===r.layout)&&
    (!language||r.render_info?.language===language)&&(!view||r.render_info?.framing?.includes(view))));
}
async function showResults(){
  main.innerHTML=`<div class="stack">
    <div class="row">${go('published',icon('left')+'Published','back')}${btn('reloadResults','Refresh','btn light')}</div>
    <div><h2>24-hour results</h2><p>Compare Reels at the same age. Enter the first 24 hours from Instagram Insights. Earlier counts and current lifetime totals stay out of this comparison.</p></div>
    <div class="fields">
    <label>Topic<select id="topicFilter">${options({'':'All topics',...concreteChoices(data.styles.topics,true)},'')}</select></label>
    <label>Layout<select id="layoutFilter">${options({'':'All layouts',...concreteChoices(data.styles.layouts,true)},'')}</select></label>
    </div>
    <div class="fields">
    <label>Caption language<select id="resultLanguage"><option value="">All languages</option>
      <option value="en">English</option><option value="roman">Roman Hinglish</option><option value="hi">Devanagari</option><option value="none">No generated captions</option><option value="manual">Manual captions</option></select></label>
    <label>Contains view<select id="resultView"><option value="">All views</option>
      ${['Stack','Fit','Solo','Crop','Grid','Follow','Zoom'].map(v=>`<option>${v}</option>`).join('')}</select></label>
    </div>
    <div id="error" class="fail" hidden></div>
    <div id="resultList" class="stack">Loading local results…</div>
    <details class="panel"><summary>What to test next</summary>
      <p>Choose similar stories and vary the opening. Check how many viewers stay past three seconds. Keep the layout consistent until you have enough examples to compare.</p>
    </details></div>`;
  const area=$('#resultList');
  const snapshot=await api('outcomes');
  if(!area.isConnected)return;
  resultRows=snapshot.rows;
  filterResults();
}
async function resultAction(op,id){
  if(op==='reloadResults')return showResults();
  const row=resultRows.find(r=>r.id===id);
  if(!row)throw Error('Refresh the results before continuing.');
  if(op==='clearResult'){
    if(!confirm('Clear this 24-hour reading? The Reel and its labels will stay in place.'))return;
    resultRows=(await api('outcomes',{op:'remove',id})).rows;
    modal.close();filterResults();return;
  }
  const m=row.metrics;
  const input=(k,heading)=>`<label>${heading}<input name="${k}" type="number" min="0" ${k==='retention'?'max="100" step="any"':'step="1"'} ${k==='views'?'required':''} value="${esc(m?.[k])}" placeholder="${k==='views'?'Required':'Optional'}"></label>`;
  showDialog('24-hour results',`<form id="recordResult" data-id="${esc(id)}" class="stack">
    <h3>${esc(row.title)}</h3>
    <p class="small">${row.published_at?'24h mark · '+esc(new Date((row.published_at+86400)*1000).toLocaleString()):'The original posting time is unknown. Check the first 24 hours on Instagram.'} Leave unavailable metrics empty.</p>
    <div class="fields">${input('views','Views')}${input('retention','3s retention (%)')}${input('shares','Shares')}${input('saves','Saves')}</div>
    <label>Topic<select name="topic">${options(concreteChoices(data.styles.topics,true),row.topic)}</select></label>
    <label>Layout<select name="layout">${options(concreteChoices(data.styles.layouts,true),row.layout)}</select></label>
    <label class="tick"><input name="confirmed" type="checkbox" required>These figures cover exactly the first 24 hours after publication.</label>
    <div class="tools"><button class="btn primary">Save 24h results</button>${m?btn('clearResult/'+id,'Clear reading','link'):''}</div>
  </form>`);
}
async function saveResult(form,body){
  if(!body.confirmed||!body.views?.trim())throw Error('Confirm the first 24 hours and enter the view count.');
  const payload={op:'save',id:form.dataset.id,age_hours:24,topic:body.topic,layout:body.layout};
  for(const key of ['views','retention','shares','saves']){
    payload[key]=body[key]?.trim()?Number(body[key]):null;
  }
  resultRows=(await api('outcomes',payload)).rows;
  modal.close();filterResults();notify('24-hour results saved locally');
}
document.addEventListener('change',event=>{
  if(['topicFilter','layoutFilter','resultLanguage','resultView'].includes(event.target.id))filterResults();
});

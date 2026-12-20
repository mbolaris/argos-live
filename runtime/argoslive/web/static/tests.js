'use strict';
const byId = id => document.getElementById(id);
const suites = ['General', 'Archive', 'Hard', 'Refusals'];
const labels = {pass:'Correct', miss:'Missed', review:'Needs review', error:'Run issue'};
const count = (cells, state) => cells.filter(c => c[1] === state).length;
const percent = cells => cells.length ? (100 * count(cells,'pass') / cells.length).toFixed(1)+'%' : '—';
let selected = '', paused = false, data, loading = false, previous;
function add(parent, tag, text='', cls='') {
  const el = document.createElement(tag);
  el.textContent = text;
  el.className = cls;
  parent.append(el);
  return el;
}
function inspect() {
  const cases = byId('cases');
  cases.replaceChildren();
  document.querySelectorAll('.block').forEach(b => b.setAttribute('aria-pressed', String(b.id === selected)));
  byId('detail').textContent = 'Select a block to inspect individual cases.';
  if (!selected) return;
  const [,i,j] = selected.split('-');
  const report = data.rows[i][j];
  byId('detail').textContent = document.getElementById(selected).ariaLabel +
    (report ? ' · '+new Date(report.updated*1000).toLocaleString()+' · '+report.file : '');
  for (const [id,state,note] of report?.cells || []) {
    const item = add(cases,'div');
    add(item,'i','',state);
    item.append(' '+id);
    add(item,'span',labels[state]+(note && note!==state ? ' · '+note : ''));
  }
}
// Each spoke compares report positions, not wall-clock timing.
const palette = {pass:'#48eed0',miss:'#ffbf65',review:'#899fff',error:'#ff597c'};
const svgEl = (parent,tag,attrs,text='')=>{
  const node=document.createElementNS('http://www.w3.org/2000/svg',tag);
  for(const [key,value] of Object.entries(attrs)) node.setAttribute(key,value);
  node.textContent=text;
  parent.append(node);
  return node;
};
function label(parent,x,y,text,size,fill='#e5f2ff',anchor='middle'){
  return svgEl(parent,'text',{x,y,'font-size':size,fill,'text-anchor':anchor,'font-weight':600},text);
}
let highlight=-1, frame=0, lastRows;
function spotlight() {
  const panel = byId('spotlight');
  panel.replaceChildren();
  const reports = data.rows.flatMap((row,i)=>row.map((r,j)=>r && {i,j,...r})).filter(Boolean)
    .sort((a,b)=>b.updated-a.updated);
  const partial = reports.filter(r=>r.cells.length<data.sizes[r.j] && data.now-r.updated<300);
  const target = highlight>=0 ? reports.find(r=>r.i===highlight) : partial[0] || reports[0];
  if (!target) {panel.hidden=true;return;}
  panel.hidden=false;
  const {i,j}=target;
  add(panel,'small',highlight>=0?'SELECTED MODEL':partial.length?'RECENT PROGRESS':'LATEST REPORT');
  add(panel,'strong','Qwen4 35B-A3B · '+(data.tags?.[i] || data.names[i]));
  add(panel,'p',suites[j]+' · '+target.cells.length+'/'+data.sizes[j]+' recorded · '+new Date(target.updated*1000).toLocaleString());
  const general=data.rows[i][0], best=general?.prior_best;
  if (!general) return;
  const points=count(general.cells,'pass');
  const delta=best ? points-best.correct : 0;
  const gap=delta ? Math.abs(delta)+' '+(delta>0?'ahead of':'behind') : 'tied with';
  add(panel,'p','General ability · '+points+'/'+general.cells.length+' correct'+
    (best?' · '+gap+' previous best '+best.correct+'/'+data.sizes[0]+' ('+best.models.join(', ')+')':' · No matched prior baseline'));
}
function orbit() {
  spotlight();
  cancelAnimationFrame(frame);
  frame=0;
  const svg=byId('rings'), tracks=byId('tracks'), replay=byId('replay');
  replay.textContent='▶ Replay cases';
  svg.replaceChildren();
  tracks.replaceChildren();
  const {rows,names,sizes}=data;
  const n=sizes.reduce((a,b)=>a+b,0);
  const point=(r,a)=>[255+r*Math.sin(a),218-r*Math.cos(a)];
  const ticks=[];
  const step=(2*Math.PI-.32)/n;
  for(let i=0;i<4;i++){
    const offset=sizes.slice(0,i).reduce((a,b)=>a+b,0);
    const a=step*offset+.08*i;
    const [x,y]=point(202,a);
    const [u,v]=point(110,a);
    svgEl(svg,'line',{x1:x,y1:y,x2:u,y2:v,stroke:'#3f586a'});
    const right=i===0;
    label(svg,right?502:8,[61,397,113,29][i],suites[i].toUpperCase(),13,'#afc7df',right?'end':'start');
  }
  svgEl(svg,'circle',{cx:255,cy:218,r:103,fill:'#0d1d2e',stroke:'#345567','stroke-dasharray':'2 5'});
  const headline=label(svg,255,184,'',12,'#92b5ce');
  const number=label(svg,255,236,'',48,'#f5ffff');
  const subtitle=label(svg,255,263,'',14,'#a6c6d8');
  const totalLabel=label(svg,255,286,'',12,'#67dec8');

  const choose=i=>{highlight=highlight===i?-1:i; selected=''; inspect(); orbit();};
  rows.forEach((row,i)=>{
    const radius=120+i*17;
    const g=svgEl(svg,'g',{opacity:highlight<0||highlight===i?1:.18});

    const btn=add(tracks,'button',names[i]);

    btn.setAttribute('aria-pressed',String(highlight===i));
    btn.onclick=()=>{choose(i);tracks.children[i].focus({preventScroll:true});};
    let k=0;
    sizes.forEach((size,j)=>{
      const block=svgEl(g,'g',{cursor:'pointer'});
      block.onclick=()=>{
        byId('filter').value=String(j);
        highlight=i;
        selected='block-'+i+'-'+j;
        render();
        byId(selected).focus();
        byId('detail').scrollIntoView({block:'center'});
      };
      for(let t=0;t<size;t++,k++){
        const a=step*(k+.5)+.08*j+.04;
        const [x,y]=point(radius-5.5,a),[u,v]=point(radius+5.5,a);
        const cell=row[j]?.cells[t];
        const color=palette[cell?.[1]] || '#25394f';
        const mark=svgEl(block,'line',{x1:x,y1:y,x2:u,y2:v,stroke:color,'stroke-width':radius*step*.71});
        svgEl(mark,'title',{},names[i]+' · '+suites[j]+' · '+(cell?cell[0]+' / '+labels[cell[1]]:'No result'));
        if(lastRows && cell && !lastRows[i][j]?.cells[t] && !paused) mark.classList.add('fresh');
        ticks.push({mark,k,i,color,cell});
      }
    });
  });
  lastRows=rows;
  const scope=ticks.filter(t=>highlight===-1 || t.i===highlight);
  function stats(limit){
    const done=scope.filter(t=>t.k<limit && t.cell).length;
    headline.textContent=limit<n?'REPLAY  /  '+limit+' OF '+n:highlight<0?'ALL MODELS':names[highlight].toUpperCase();
    number.textContent=(100*done/scope.length).toFixed(1)+'%';
    subtitle.textContent=done+' / '+scope.length+' recorded';
    totalLabel.textContent=limit<n?'Case order':'Coverage';
  }
  stats(n);
  byId('caption').textContent='Inner to outer · Select a model to isolate it or click a segment for cases.';
  replay.onclick=()=>{
    if(frame){orbit();return;}
    replay.textContent='■ End replay';
    const start=performance.now();
    let prev=-1;
    function draw(time){
      const limit=Math.min(n,Math.floor((time-start)/65));
      if(limit!==prev){
        for(const t of ticks) {
          if(prev<0 || t.k>=prev-1 && t.k<=limit)
            t.mark.setAttribute('stroke',t.k===limit?'#fff':t.k<limit?t.color:'#25394f');
        }
        stats(limit);
        prev=limit;
      }
      if(limit<n) frame=requestAnimationFrame(draw);
      else {frame=0;replay.textContent='▶ Replay cases';}
    }
    frame=requestAnimationFrame(draw);
  };
}
function misses() {
  const svg=byId('links'), {names,rows}=data;
  svg.replaceChildren();
  const sets=rows.map(row=>(row[0]?.cells||[]).filter(c=>c[1]==='miss').map(c=>c[0]));
  const ids=[...new Set(sets.flat())];
  const members=id=>sets.flatMap((s,i)=>s.includes(id)?[i]:[]);
  ids.sort((a,b)=>members(b).length-members(a).length || a.localeCompare(b));
  const shared=ids.filter(id=>members(id).length===names.length);
  byId('insight').textContent=shared.length?'Every model missed '+shared.join(' and ')+'.':
    ids.length?'No single case was missed by all models.':'No misses in the recorded results.';
  const height=Math.max(350,ids.length*38+35);
  svg.setAttribute('viewBox','0 0 490 '+height);
  const y=(i,n)=>48+(height-72)*i/Math.max(n-1,1);
  const edges=[];
  label(svg,5,14,'MODEL',12,'#8fa8c0','start');
  label(svg,485,14,'MISSED CASES',12,'#8fa8c0','end');
  sets.forEach((set,i)=>set.forEach(id=>{
    const a=y(i,names.length), b=y(ids.indexOf(id),ids.length);
    const color=members(id).length===names.length?'#ff778a':members(id).length>1?'#ffbf65':'#9d9aff';
    const path=svgEl(svg,'path',{d:'M 100 '+a+' C 228 '+a+' 231 '+b+' 357 '+b,fill:'none',stroke:color,'stroke-width':2.8});
    edges.push({i,id,path});
  }));
  const nodes=[];
  function show(key){
    for(const e of edges){
      const on=e.i===key||e.id===key;
      e.path.setAttribute('opacity',on?1:key==null ? .68 : .08);
      e.path.classList.toggle('lit',on);
    }
    for(const [value,rect] of nodes) rect.setAttribute('stroke',value===key?'#6bf3da':'#344f69');
    byId('readout').textContent=typeof key==='number'?names[key]+' · '+(sets[key].join(', ') || 'No recorded misses'):
      key?key+' missed by '+members(key).map(i=>names[i]).join(', '):
      ids.length+' distinct cases · '+sets.flat().length+' misses. Select a model or case to trace its connections.';
  }
  let pinned=null;
  function node(key,text,x,cy,width,color){
    const g=svgEl(svg,'g',{tabindex:0,role:'button','aria-label':text});
    nodes.push([key,svgEl(g,'rect',{x,y:cy-15,width,height:30,rx:9,fill:'#10243a'})]);
    label(g,x+width/2,cy+5,text,14,color);
    g.onmouseenter=g.onfocus=()=>show(key);
    g.onmouseleave=g.onblur=()=>show(pinned);
    g.onclick=()=>{pinned=pinned===key?null:key;show(pinned);};
    g.onkeydown=e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();g.onclick();}};
  }
  names.forEach((name,i)=>node(i,name,2,y(i,names.length),98,'#daedff'));
  ids.forEach((id,i)=>node(id,id+'  ×'+members(id).length,357,y(i,ids.length),131,
    shared.includes(id)?'#ff94a3':members(id).length>1?'#ffca7e':'#c3bdff'));
  show(null);
}

function render() {
  orbit();
  misses();
  const {names,rows,sizes,now} = data;
  const filter = Number(byId('filter').value);
  const cols = sizes.map((_,j)=>j).filter(j=>filter<0 || filter===j);
  const map = byId('map'), summary = byId('summary'), comparison = byId('comparison');
  const focus = document.activeElement.id;
  const scroll = byId('cases').scrollTop;
  for (const box of [map,summary,comparison]) box.replaceChildren();
  map.classList.toggle('single',filter>=0);
  add(map,'span');
  for (const j of cols) add(map,'div',suites[j],'suite');
  const all = [], general = [];
  rows.forEach((row,i)=>{
    add(map,'strong',names[i]);
    for (const j of cols) {
      const report = row[j], cells = report?.cells || [];
      all.push(...cells);
      if (!j) general.push(...cells);
      const active = report && cells.length<sizes[j] && now-report.updated<300 && !paused;
      const b = add(map,'button','','block s'+j+(active?' active':''));
      b.id = 'block-'+i+'-'+j;
      b.title = b.ariaLabel = names[i]+' · '+suites[j]+' · '+cells.length+'/'+sizes[j]+' recorded · '+
        count(cells,'error')+' issues'+(j===0?' · '+count(cells,'miss')+' missed':'');
      b.onclick = ()=>{ selected = selected===b.id ? '' : b.id; highlight=selected?i:-1; orbit(); inspect(); };
      for (let k=0;k<sizes[j];k++) {
        const cell = cells[k];
        const tile = add(b,'i','',cell?.[1] || (k===cells.length?'next':''));
        if (cell) tile.title = cell[0]+' · '+labels[cell[1]]+' · '+cell[2];
      }
    }
    const scored = row[0]?.cells || [];
    const bar = add(comparison,'div','','bar');
    add(bar,'strong',names[i]);
    const p = add(bar,'progress');
    p.max = scored.length || 1;
    p.value = count(scored,'pass');
    p.setAttribute('aria-label',names[i]+' general accuracy');
    add(bar,'b',percent(scored)+' · '+p.value+'/'+scored.length);
    const attempts = row.flatMap(r=>r?.cells || []);
    add(bar,'span',attempts.length+' recorded · '+count(attempts,'error')+' issues');
  });
  const total = names.length*cols.reduce((n,j)=>n+sizes[j],0);
  for (const [label,value] of [
    ['Cases recorded',all.length+' / '+total],
    [filter>0?'No result': 'General accuracy',filter>0?total-all.length:percent(general)],
    ['Needs review',count(all,'review')],['Run issues',count(all,'error')]
  ]) add(add(summary,'div',label),'b',value);
  inspect();
  byId('cases').scrollTop = scroll;
  if (focus.startsWith('block-')) byId(focus)?.focus({preventScroll:true});
}
async function update() {
  if (paused || loading || document.hidden) return;
  loading = true;
  try {
    const response = await fetch('/api/tests',{cache:'no-store',headers:{'X-Argos-Token':new URLSearchParams(location.search).get('token')}});
    if (!response.ok) throw Error();
    const next = await response.json();
    if (paused) return;
    data = next;
    const recent = [];
    data.rows.forEach((row,i)=>row.forEach((r,j)=>{
      if (r && r.cells.length<data.sizes[j] && data.now-r.updated<300)
        recent.push(data.names[i]+' '+suites[j]+' '+r.cells.length+'/'+data.sizes[j]);
    }));
    const key = JSON.stringify([data.rows,recent]);
    if (key!==previous) {render(); previous = key;}
    byId('status').textContent = !data.available?'Reports drive unavailable':
      (recent.length?'Recent activity · '+recent.join(', '):'No recent partial runs')+' · Checked '+new Date().toLocaleTimeString();
  } catch {
    if (!paused) byId('status').textContent = 'Update failed · '+(data?'Showing last snapshot':'Retrying');
  } finally {loading = false;}
}
byId('filter').onchange = ()=>{selected=''; if(data) render();};
byId('pause').onclick = ()=>{
  paused = !paused;
  byId('pause').textContent = paused?'Resume updates':'Pause updates';
  if (paused) {byId('status').textContent='Updates paused'; if(data) render();}
  else {previous=null; update();}
};
update();
setInterval(update,5000);

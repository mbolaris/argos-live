'use strict';
const el = id => document.getElementById(id);
const phone = document.body.hasAttribute('data-watch-only');
const token = new URLSearchParams(location.search).get('token') || '';
const groups = [
  ['Encyclopedias','#59e4d2',/^wikipedia_(?!en_medicine)/],
  ['Computing','#82aaff',/^stackoverflow/],
  ['Practical skills','#ffc27a',/^(wikihow|appropedia|energypedia|electronics|radio|energy|shelter)/],
  ['Languages','#c2a0ff',/^wiktionary/],
  ['Learning & books','#fa91bc',/^(wikibooks|wikisource|wikiversity|physics|chemistry)/],
  ['Maps & travel','#72d5ff',/^(maps|wikivoyage)/],
  ['Home & auto','#b6ea79',/^(ifixit|mechanics|diy|repair\/(home|auto))/],
  ['Health & food','#ff937e',/^(medicine|food|water|agriculture|repair\/emergency|wikipedia_en_medicine|gutenberg_en_lcc-[rs]|gardening|cooking)/],
  ['Other','#b4c6d9',/.*/]
];
const gb = size => (size/1e9).toFixed(1);
const amount = size => size<1e9 ? Math.round(size/1e6)+' MB' : gb(size)+' GB';
const sum = rows => rows.reduce((n,row)=>n+(row.size||0),0);
let topics=[], active=null, byTitle=false, inventory;
function node(tag, text, cls) {
  const n=document.createElement(tag);
  n.textContent=text;
  if(cls) n.className=cls;
  return n;
}
function svg(tag, attrs) {
  const n=document.createElementNS('http://www.w3.org/2000/svg',tag);
  for(const [key,value] of Object.entries(attrs)) n.setAttribute(key,value);
  return n;
}
function arc(radius,width,from,length,gap,color) {
  const pad=Math.min(length*0.12,gap);
  return svg('circle',{r:radius,stroke:color,'stroke-width':width,pathLength:360,
    'stroke-dasharray':(length-pad)+' 360',transform:'rotate('+(from-90+pad/2)+')'});
}
function bookTitle(item) {
  if(item.path) return item.title;
  const id=item.slug;
  if(id.startsWith('gutenberg_en_lcc-s_') || id.startsWith('gutenberg_en_lcc-r_')) return id.includes('lcc-s')?'Gutenberg / Agriculture':'Gutenberg / Medicine';
  if(id.startsWith('maps_')) return 'United States map';
  if(id.startsWith('wikihow')) return 'wikiHow';
  if(/^wiki(pedia|tionary)_/.test(id) && !id.includes('medicine')) {
    const code=id.split('_')[1];
    const lang={en:'English',es:'Spanish',fr:'French',ar:'Arabic',hi:'Hindi',zh:'Chinese',de:'German'};
    return (id.startsWith('wikipedia')?'Wikipedia':'Wiktionary')+' / '+(lang[code]||code);
  }
  return item.title||item.slug;
}
function list() {
  const query=el('filter').value.toLowerCase().trim();
  const visible=topics.filter(t=>!active||active===t);
  const rows=visible.flatMap(t=>t.items.map(item=>({item,t}))).filter(({item,t})=>
    [bookTitle(item),item.slug,item.path,t.name].join(' ').toLowerCase().includes(query));
  rows.sort((a,b)=>Number(!!b.item.path)-Number(!!a.item.path)||(b.item.size||0)-(a.item.size||0));
  el('selection').textContent=active?.name||'All topics';
  el('matches').textContent=rows.length ? rows.length+' titles shown. '+(phone?'Open books and guides on Toronado.':'Select a title to open it locally.') : 'No matching titles. Try All topics or a shorter search.';
  const target=el('shelves');
  target.replaceChildren();
  for(const {item,t} of rows) {
    const link=!phone && (item.path||item.served);
    const card=node(link?'a':'article','','entry');
    card.style.setProperty('--color',t.color);
    if(link) {
      card.href=item.path?'/archive?'+new URLSearchParams({token,guide:item.path}):
        'http://127.0.0.1:8080/content/'+encodeURIComponent(item.slug)+'/';
      if(!item.path){card.target='_blank';card.rel='noopener noreferrer';}
    }
    const meta=item.path ? item.path.split('/')[1]+' guide' :
      [amount(item.size),item.articles && item.articles.toLocaleString()+' entries',
       item.slug.match(/\d{4}-\d{2}[a-z]?$/)?.[0],!item.served && 'Reader unavailable'].filter(Boolean).join(' \u00b7 ');
    card.append(node('small',t.name.toUpperCase()+' / '+(item.path?'CORE':'KIWIX')),
                node('strong',bookTitle(item)),node('span',meta));
    target.append(card);
  }
}
function select(topic) {
  active=topic;
  const items=(topic?[topic]:topics).flatMap(t=>t.items);
  const count=items.filter(i=>i.slug).length;
  el('size').textContent=byTitle?items.length:gb(sum(items));
  el('measure').textContent=byTitle?'TITLES':'GB';
  el('count').textContent=byTitle?(items.length-count)+' GUIDES':count+(count===1?' BOOK':' BOOKS');
  el('unit').textContent=topic?topic.name.toUpperCase():byTitle?'LIBRARY':'ALL KIWIX';
  el('all').setAttribute('aria-pressed',String(!topic));
  for(const t of topics) {
    t.button.setAttribute('aria-pressed',String(t===topic));
    t.ring.classList.toggle('dim',!!topic && t!==topic);
    t.ring.classList.toggle('chosen',t===topic);
  }
  list();
}
function render(data) {
  inventory=data;
  const total=sum(data.books);
  const weight=items=>byTitle?items.length:sum(items);
  const scale=byTitle?data.books.length+data.guides.length:total;
  el('hint').textContent=byTitle?'Each inner arc is one book or core guide. Select a topic to filter the list below.':'Outer arcs show Kiwix storage by topic. Inner arcs show individual books. Select a topic to filter the list below.';
  el('orbit').setAttribute('aria-label',byTitle?'Books and core guides by topic':'Kiwix storage by topic');
  topics=groups.map(([name,color])=>({name,color,items:[]}));
  for(const item of [...data.books,...data.guides]){
    const id=item.slug||item.path.slice(5);
    topics[groups.findIndex(g=>g[2].test(id))].items.push(item);
  }
  topics=topics.filter(t=>t.items.length).sort((a,b)=>weight(b.items)-weight(a.items));
  let start=0;
  el('arcs').replaceChildren();
  el('groups').replaceChildren();
  for(const t of topics){
    const size=sum(t.items);
    const books=t.items.filter(i=>i.slug).sort((a,b)=>b.size-a.size);
    const degrees=360*weight(t.items)/(scale||1);
    const choose=()=>{el('filter').value='';select(active===t?null:t);};
    const ring=t.ring=svg('g',{color:t.color});
    ring.append(svg('title',{}));
    ring.firstChild.textContent=t.name+' / '+(byTitle?t.items.length+' titles':amount(size));
    if(degrees) ring.append(arc(148,30,start,degrees,2,t.color));
    let angle=start;
    for(const b of (byTitle?t.items:books)){
      const length=360*weight([b])/scale;
      ring.append(arc(118,15,angle,length,1.3,t.color));
      angle+=length;
    }
    start+=degrees;
    ring.onclick=choose;
    el('arcs').append(ring);
    const button=t.button=node('button','','row');
    button.style.setProperty('--color',t.color);
    button.append(node('b',t.name),node('span',byTitle?(t.items.length-books.length)+' guides':books.length+(books.length===1?' book':' books')),node('strong',byTitle?t.items.length+' titles':amount(size)));
    button.onclick=choose;
    el('groups').append(button);
  }
  const available=data.books.filter(b=>b.served).length;
  el('status').textContent=available+' of '+data.books.length+' Kiwix books in local reader \u00b7 '+data.guides.length+' topic guides \u00b7 '+
    (data.indexed===null?'Core index unavailable':data.indexed+' core files indexed');
  el('free').textContent=gb(data.free)+' GB available';
  el('used').setAttribute('width',1000*data.used/data.total);
  el('books').setAttribute('width',1000*total/data.total);
  el('labels').replaceChildren(node('span',gb(total)+' GB Kiwix'),node('span',gb(data.used-total)+' GB other data'),
    node('span',gb(data.total-data.used)+' GB free including reserve'));
  el('capacity').setAttribute('aria-label',gb(data.used)+' of '+gb(data.total)+' GB used');
  el('all').onclick=()=>{el('filter').value='';select(null);};
  select(topics.find(t=>t.name===active?.name)||null);
}
async function load() {
  el('refresh').disabled=true;
  try {
    const response=await fetch('/api/atlas',{cache:'no-store',headers:phone?{}:{'X-Argos-Token':token}});
    if(!response.ok) throw Error();
    const data=await response.json();
    el('inventory').hidden=!data.mounted;
    if(data.mounted) render(data);
    else el('status').textContent='Archive SSD is not mounted. Reconnect it on Toronado, then refresh.';
  }catch{
    el('inventory').hidden=true;
    el('status').textContent='Archive inventory unavailable. Try refreshing.';
  }finally{el('refresh').disabled=false;}
}
for(const mode of ['storage','titles']){
  el(mode).onclick=()=>{
    byTitle=mode==='titles';
    el('storage').setAttribute('aria-pressed',String(!byTitle));
    el('titles').setAttribute('aria-pressed',String(byTitle));
    render(inventory);
  };
}
el('filter').oninput=list;
el('refresh').onclick=load;
load();

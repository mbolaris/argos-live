(() => {
  const get=id=>document.getElementById(id);
  const storage='argos.phone.key';
  let key=sessionStorage.getItem(storage), timer, history=[];
  let blocked=false, pending=false;
  function updateLapState() {
    blocked=document.body.dataset.lapBlocked==='true';
    get('run').disabled=blocked || pending;
    get('run').textContent=blocked?'Recover lap on desktop':'Start lap';
  }
  window.addEventListener('argos-lap-state',updateLapState);
  updateLapState();
  async function pollLapState() {
    if (!document.hidden) {
      try {
        const response=await fetch('/api/monitor/watch',{cache:'no-store'});
        if (response.ok) {
          const data=await response.json();
          document.body.dataset.lapBlocked=String(!!data.recovery_required);
          updateLapState();
        }
      } catch {}
    }
    setTimeout(pollLapState,10000);
  }
  if (!document.getElementById('argos-nav')) pollLapState();
  async function post(action, body={}) {
    const response=await fetch('/api/phone/'+action,{
      method:'POST',cache:'no-store',redirect:'error',
      headers:{'Content-Type':'application/json','X-Argos-Phone':'1','X-Phone-Key':key||''},
      body:JSON.stringify(body)
    });
    const data=await response.json();
    if(!response.ok) throw Error(data.error||'Request failed');
    return data;
  }
  function reset(message) {
    clearTimeout(timer);
    key=null;
    sessionStorage.removeItem(storage);
    history=[];
    get('thread').replaceChildren();
    get('message').value='';
    get('session').textContent=message;
    get('code').textContent='';
    get('pairing').hidden=false;
    get('actions').hidden=get('end').hidden=true;
    get('pair').disabled=false;
  }
  async function check() {
    clearTimeout(timer);
    if(!key) return reset('Desktop approval required');
    const current=key;
    try {
      const result=await post('status');
      if(current!==key) return;
      const ready=result.state==='ready';
      get('session').textContent=ready?'Paired · '+Math.ceil(result.seconds/60)+' min left':'Waiting for desktop approval…';
      get('actions').hidden=!ready;
      get('pairing').hidden=ready;
      get('end').hidden=false;
      get('pair').disabled=true;
      timer=setTimeout(check,ready?15000:2000);
    } catch(e) {if(current===key) reset(e.message);}
  }
  get('pair').onclick=async()=>{
    get('notice').textContent='';
    get('pair').disabled=true;
    try {
      const data=await post('pair');
      key=data.key;
      sessionStorage.setItem(storage,key);
      get('code').textContent=data.code;
      check();
    } catch(e) {reset(e.message);}
  };
  get('end').onclick=async()=>{
    try {await post('disconnect');reset('Disconnected');}
    catch(e){reset('Tab cleared. Could not confirm disconnect.');}
  };
  async function action(task) {
    const current=key;
    pending=get('run').disabled=get('send').disabled=true;
    get('notice').textContent='Working…';
    try {const message=await task(current); if(current===key)get('notice').textContent=message;}
    catch(e){get('notice').textContent=e.message;}
    finally {pending=get('send').disabled=false;get('run').disabled=blocked;}
  }
  get('run').onclick=()=>action(async()=>{
    await post('lap',{size:get('size').value});
    return 'Lap started. Open Live feed to follow it.';
  });
  get('message').form.onsubmit=e=>{
    e.preventDefault();
    const content=get('message').value.trim();
    if(!content)return;
    action(async current=>{
      const messages=[...history.slice(-8),{role:'user',content}];
      while(new TextEncoder().encode(JSON.stringify(messages)).length>30000 && messages.length>1) messages.splice(0,2);
      const reply=await post('chat',{messages});
      if(current!==key)return;
      if(!reply.answer)throw Error('The model returned no text.');
      history=[...messages,{role:'assistant',content:reply.answer}];
      for(const line of ['You · '+content,reply.model+' · '+reply.answer]){
        const p=document.createElement('p');p.textContent=line;get('thread').append(p);
      }
      get('message').value='';
      get('send').scrollIntoView({block:'nearest'});
      return reply.limited?'Output limit reached.':'';
    });
  };
  const asked=sessionStorage.getItem('argos.ask');
  if(asked){get('message').value=asked;get('asked').textContent='Your question is ready below once this phone is approved.';}
  get('message').form.addEventListener('submit',()=>sessionStorage.removeItem('argos.ask'));
  addEventListener('argos-activity',e=>{
    const tag=e.detail&&e.detail.testModel;
    get('phone-model').textContent=tag?'Answers here come from '+(window.argosWorkspace?.friendlyModel(tag)||tag)+'. ':'';
  });
  check();
})();

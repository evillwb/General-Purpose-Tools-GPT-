// Loaded only by the packaged Windows window.
(() => {
  const send = message => window.chrome.webview.postMessage(message);
  document.addEventListener('click', event => {
    const link = event.target.closest('a[download]');
    if (!link || link.origin !== location.origin || !link.pathname.startsWith('/api/')) return;
    event.preventDefault();
    send({action:'save',path:link.pathname,name:link.download || 'results.zip'});
  });
  window.loginSetting=()=>{
    const input=h('input',{type:'checkbox',id:'login-setting',disabled:true,
      onchange:e=>send({action:'login',value:e.target.checked?'yes':'no'})});
    send({action:'login',value:'read'});
    return h('label',{class:'check'},input,'Launch this copy at Windows sign-in');
  };
  window.setTrayClose=enabled=>{
    const value=enabled?'yes':'no';
    localStorage.setItem('tray-close',value);send({action:'tray',value});
  };
  window.setTrayClose(localStorage.getItem('tray-close')==='yes');
  window.chrome.webview.addEventListener('message',async ({data})=>{
    try{
      if(data==='login-on'||data==='login-off'){
        const input=$('#login-setting');
        if(input){input.checked=data==='login-on';input.disabled=false}
      }else if(data==='phone'){
        const state=await api('/api/desktop/phone');
        if(state.url)await phone('','DELETE');else await phone();
      }else if(typeof data?.drop==='string'){
        await postJSON('/api/quick-drop',{text:data.drop,expire_24h:true});
        send({action:'media',message:'Clipboard saved to Quick Drop'});
      }
    }catch(e){alert(e.message)}
  });
  const sharing = h('button',{id:'desktop-share',onclick:()=>phone()},'Phone sharing');
  $('#open-settings').before(sharing);
  function updateWindows(){
    const label=h('p',{role:'status'});
    const button=h('button',{onclick:()=>check('POST')},'Download and verify update');
    async function check(method){
      button.disabled=true;
      try{
        const status=await api('/api/desktop/update',{method});
        label.textContent=status.message;
        button.disabled=status.running;
        if(status.running&&label.isConnected)setTimeout(()=>check('GET'),1200);
      }catch(e){label.textContent=e.message;button.disabled=false}
    }
    openDialog('Windows updates',h('p',{},'Check GitHub and save the latest verified portable app in Downloads. Unchanged parts are reused. You choose when to launch it.'),button,label);
    check('GET');
  }
  function androidApp(){
    const url='https://github.com/evillwb/General-Purpose-Tools-GPT-/tree/downloads';
    const preview=h('div',{role:'status',style:'text-align:center'},'Preparing QR code…');
    openDialog('Get the Android app',preview,
      h('p',{},'Scan with your phone camera. Open the latest GPT-Hub APK on GitHub and tap Download raw file.'),
      h('small',{class:'muted'},'For ARM64 phones running Android 9 or later. Install over your existing GPT Hub app to keep its library.'),
      h('pre',{style:'white-space:pre-wrap;overflow-wrap:anywhere'},url));
    const worker=new Worker('/device-worker.js');
    worker.onmessage=({data})=>{
      worker.terminate();
      if(!data.blob){preview.textContent='Open the address below on your phone.';return;}
      const image=URL.createObjectURL(data.blob);
      preview.replaceChildren(h('img',{src:image,alt:'GitHub Android downloads',style:'width:min(100%,280px);image-rendering:pixelated'}));
      $('#dialog').addEventListener('close',()=>URL.revokeObjectURL(image),{once:true});
    };
    worker.onerror=()=>{worker.terminate();preview.textContent='Open the address below on your phone.';};
    worker.postMessage({mode:'qr',value:url});
  }
  async function phone(path='', method='GET') {
    try {
      const state = await api('/api/desktop/phone'+path,{method});
      sharing.textContent = state.url ? 'Sharing on' : 'Phone sharing';
      sharing.classList.toggle('on',!!state.url);
      if (state.url) {
        openDialog('Phone sharing',
          h('strong',{},'On the same trusted Wi-Fi, open this address on your phone.'),
          h('pre',{},state.url),h('p',{},'Pairing code'),h('pre',{},state.pin),
          h('button',{onclick:()=>phone('', 'DELETE')},'Stop sharing'),
          h('button',{onclick:androidApp},'Get Android app'));
        return;
      }
      const picker=h('select',{'aria-label':'Network address'},state.addresses.map(ip=>h('option',{value:ip},ip)));
      openDialog('Phone sharing',
        h('p',{class:'good'},'Sharing is off. Desktop tools run locally.'),
        h('button',{onclick:androidApp},'Get Android app'),
        h('p',{},'Use only on trusted Wi-Fi. The connection is unencrypted. Paired devices can access jobs, files and history.'),
        state.addresses.length?picker:h('p',{class:'muted'},'Connect to a private network to enable sharing.'),
        h('button',{class:'main',disabled:!state.addresses.length,onclick:()=>phone('?ip='+encodeURIComponent(picker.value),'POST')},'Enable phone sharing'));
    } catch(e){openDialog('Phone sharing',h('p',{class:'bad'},e.message));}
  }
  const original=openSettings;
  openSettings=async function(){
    await original();
    if($('#dialog-title').textContent==='Settings'){
      $('#dialog-body').prepend(h('h3',{},'Desktop'),
        h('div',{class:'row'}, h('button',{onclick:androidApp},'Get Android app'), h('button',{onclick:updateWindows},'Windows updates'), h('button',{onclick:()=>send({action:'gpu'})},'Connect GPU tools'),
        h('small',{class:'muted'},'Use a trusted local ML environment after restart.')));
    }
  };
})();


// WebView2 omits file-backed parts from intercepted multipart requests.
// Stream the encoded body in bounded chunks and submit only its private handle.
window.desktopFetch = async function(path, options) {
  const source = new Response(options.body);
  const reader = source.body.getReader();
  const key = crypto.randomUUID().replaceAll('-','');
  const upload = '/api/desktop/upload/'+key;
  const block = new Uint8Array(2*1024*1024);
  let used=0;
  async function flush() {
    const res=await fetch(upload,{method:'POST',body:block.subarray(0,used)});
    used=0;
    if(!res.ok) throw new Error('File transfer failed. Check the 500 MB limit.');
  }
  try {
    for(;;){
      const {done,value}=await reader.read();
      if(done)break;
      for(let offset=0;offset<value.length;){
        const n=Math.min(value.length-offset,block.length-used);
        block.set(value.subarray(offset,offset+n),used);
        offset+=n;
        used+=n;
        if(used===block.length)await flush();
      }
    }
    if(used)await flush();
    const headers=new Headers(options.headers);
    headers.set('Content-Type',source.headers.get('Content-Type'));
    headers.set('X-Hub-Upload',key);
    return await fetch(path,{...options,headers,body:new Uint8Array(0)});
  } finally {
    reader.releaseLock();
    await fetch(upload,{method:'DELETE'}).catch(()=>{});
  }
};

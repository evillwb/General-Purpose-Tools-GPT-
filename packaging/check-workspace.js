(async()=>{
  let step='startup';
  const assert=v=>{if(!v)throw Error('Assertion failed')};
  const pause=ms=>new Promise(resolve=>setTimeout(resolve,ms));
  const done=async job=>{
    for(let i=0;i<180 && active(job);i++){await pause(120);job=await api('/api/jobs/'+job.id)}
    if(job.status!=='done')throw Error(job.error||'Timed out');
    return job;
  };
  try{
    assert(document.querySelectorAll('.tile').length===56);
    step='anime';document.querySelector('[data-tool="anime"] .tile').click();
    assert($('#dialog .anime-form input[type=text]') && $('#dialog .anime-form select').options.length===3);
    $('#dialog').close();
    step='extra tools';
    for(const id of ['screen-record','file-converter','photo-size']){
      document.querySelector('[data-tool="'+id+'"] .tile').click();
      assert($('#dialog').open);$('#dialog').close();
    }
    step='offline';window.dispatchEvent(new Event('offline'));assert(connected && !$('.tile:disabled'));
    step='settings';await openSettings();assert(document.querySelector('dialog input[type=password]'));$('#dialog').close();
    step='clipboard';await api('/api/shuttle');
    step='desktop';assert(isDesktop && $('#desktop-share') && !((await api('/api/desktop/phone')).url));
    step='disk file';
    const disk=$('#disk-test').files[0];assert(disk?.size);
    const shelf=new FormData();shelf.append('file',disk);
    await api('/api/shuttle/files',{method:'POST',body:shelf});
    const row=(await api('/api/shuttle')).files.find(f=>f.name===disk.name);
    assert(row && row.size===disk.size);
    await api('/api/shuttle/files/'+row.id,{method:'DELETE'});
    step='large transfer';
    const buf=new Uint8Array(5*1024*1024+8);
    buf[buf.length-1]=123;buf[1024]=60;
    const large=new FormData();
    large.append('file',new Blob([buf]),'test.bin');
    const added=await api('/api/shuttle/files',{method:'POST',body:large});
    const route='/api/shuttle/files/'+added.id;
    const read=new Uint8Array(await (await fetch(route)).arrayBuffer());
    assert(read.length===buf.length && read[1024]===60 && read[read.length-1]===123);
    await api(route,{method:'DELETE'});
    step='editors';
    for(const id of ['crop','sign','redact','edit','forms','organize','workflow']){
      document.querySelector('[data-tool="'+id+'"] .tile').click();
      assert($('#dialog').open);$('#dialog').close();
    }
    step='photo';
    const canvas=document.createElement('canvas');
    canvas.width=120;canvas.height=160;canvas.getContext('2d').fillRect(5,5,40,40);
    const jpeg=await new Promise(resolve=>canvas.toBlob(resolve,'image/jpeg'));
    const form=new FormData();form.append('files',jpeg,'sample.jpg');
    const result=await done(await api('/api/tools/jpg-to-pdf',{method:'POST',body:form}));
    const pdf=await (await fetch(result.files[0].url)).blob();assert(pdf.size>100);
    step='preview';const preview=new FormData();preview.append('file',pdf,'image.pdf');
    const meta=await api('/api/preview',{method:'POST',body:preview});
    const image=new Image();image.src='/api/preview/'+meta.id+'/1.png?width=240';await image.decode();
    step='workflow';
    const wf=new FormData();wf.append('files',pdf,'a.pdf');wf.append('files',pdf,'b.pdf');
    wf.append('steps',JSON.stringify([{tool:'merge'},{tool:'rotate',params:{angle:'90'}}]));
    await done(await api('/api/workflows',{method:'POST',body:wf}));
    step='offline worker';
    const worker=new Worker('/device-worker.js');
    await new Promise((resolve,reject)=>{
      worker.onmessage=e=>{if(e.data.blob)resolve();if(e.data.error)reject(Error('QR failed'))};
      worker.onerror=()=>reject(Error('Worker failed'));
      worker.postMessage({mode:'qr',value:'https://example.org',files:[]});
    });
    worker.terminate();
    step='audio playback';
    const wav=new Uint8Array(44144),d=new DataView(wav.buffer);
    for(const [offset,s] of [[0,'RIFF'],[8,'WAVEfmt '],[36,'data']])wav.set(new TextEncoder().encode(s),offset);
    for(const [offset,v] of [[4,wav.length-8],[16,16],[24,22050],[28,44100],[40,44100]])d.setUint32(offset,v,true);
    for(const [offset,v] of [[20,1],[22,1],[32,2],[34,16]])d.setUint16(offset,v,true);
    for(let i=0;i<22050;i++)d.setInt16(44+2*i,7500*Math.sin(i*2*Math.PI*220/22050),true);
    const song=new FormData();song.append('files',new Blob([wav]),'sample.wav');song.append('params','{"separate":false,"tempo":120}');
    const session=await done(await api('/api/tools/guitar',{method:'POST',body:song}));
    practice(session);assert($('#dialog .measure'));$('#dialog').close();
    const src=session.files.find(f=>f.name.endsWith('.mp3')).url;
    const range=await fetch(src,{headers:{Range:'bytes=0-127'}});assert(range.status===206&&(await range.arrayBuffer()).byteLength===128);
    const audio=new Audio(src);audio.muted=true;await audio.play();await pause(320);assert(audio.currentTime>0);audio.pause();
    window.hubCheck='OK';
  }catch(e){window.hubCheck=step+' '+e.message}
})();

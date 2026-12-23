import os,sys,asyncio,threading
from pathlib import Path
import uvicorn
import core.tools_detect as detector
from core.queue import JobContext
from importlib.util import find_spec
original=detector.detect_tools
def tools():
    found=original()
    for tool in ('yt-dlp','gallery-dl'):
        if find_spec(tool.replace('-','_')):found[tool]=tool
    return found
detector.detect_tools=tools
old_run=JobContext.run
async def run(self,args,**kwargs):
    if args[0] in ('yt-dlp','gallery-dl'):
        args=[sys.executable,'-m',args[0].replace('-','_'),*args[1:]]
    return await old_run(self,args,**kwargs)
JobContext.run=run
from app import app
if '--check' in sys.argv:
    import httpx,io,pymupdf
    from PIL import Image
    async def check():
        async with app.router.lifespan_context(app):
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://127.0.0.1') as client:
                health=(await client.get('/api/health')).json()
                assert health['tool_count']==45 and not health['module_errors'],health
                assert 'General Purpose Tools' in (await client.get('/')).text
                data=io.BytesIO();Image.new('RGB',(96,96),'red').save(data,format='JPEG')
                job=(await client.post('/api/tools/jpg-to-pdf',files={'files':('image.jpg',data.getvalue())})).json()
                while job['status'] in ('queued','running'):
                    await asyncio.sleep(.05)
                    job=(await client.get('/api/jobs/'+job['id'])).json()
                assert job['status']=='done',job
                with pymupdf.open(stream=(await client.get(job['files'][0]['url'])).content,filetype='pdf') as doc:assert len(doc)==1
                for args in [['yt_dlp','--version'],['gallery_dl','--version']]:
                    proc=await asyncio.create_subprocess_exec(sys.executable,'-m',*args)
                    assert await proc.wait()==0
                for name in ('ffmpeg','ffprobe'):
                    proc=await asyncio.create_subprocess_exec(health['tools'][name]['path'],'-version')
                    assert await proc.wait()==0
    asyncio.run(check())
    print('CHECK OK - dashboard, 45 tools, JPEG to PDF, downloader and FFmpeg',flush=True)
else:
    server=uvicorn.Server(uvicorn.Config(app,host='127.0.0.1',port=int(sys.argv[1]),access_log=False))
    def stop():
        sys.stdin.readline()
        server.should_exit=True
    threading.Thread(target=stop,daemon=True).start()
    server.run()

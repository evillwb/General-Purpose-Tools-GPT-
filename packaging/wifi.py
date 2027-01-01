import secrets,ipaddress
from fastapi import Request
from fastapi.responses import HTMLResponse, RedirectResponse, PlainTextResponse
from starlette.middleware.base import BaseHTTPMiddleware
def enable_phone(app,address,port,key):
    ip=ipaddress.ip_address(address)
    if not ip.is_private or ip.is_loopback or ip.version!=4:raise ValueError('Choose a private network.')
    cookie=secrets.token_urlsafe(32)
    class Pair(BaseHTTPMiddleware):
        async def dispatch(self,request,call_next):
            if request.headers.get('host') not in (f'{address}:{port}',f'127.0.0.1:{port}'):
                return PlainTextResponse('Invalid host',403)
            if request.client.host=='127.0.0.1':return await call_next(request)
            if not ipaddress.ip_address(request.client.host).is_private:
                return PlainTextResponse('Private Wi-Fi only',403)
            if not secrets.compare_digest(request.cookies.get('hub_pair','').encode(),cookie.encode()):
                if request.method=='POST' and request.url.path=='/pair' and int(request.headers.get('content-length','0'))<1024:
                    async with request.form() as form:
                        if secrets.compare_digest(str(form.get('pin','')).encode(),key.encode()):
                            response=RedirectResponse('/',303)
                            response.set_cookie('hub_pair',cookie,httponly=True,samesite='strict')
                            return response
                return HTMLResponse('''<!doctype html><meta name="viewport" content="width=device-width,initial-scale=1"><title>Pair with GPT</title>
                <style>body{background:#0b1020;color:#e0f2fe;font:16px system-ui;margin:12vh auto;padding:24px;max-width:380px}input,button{box-sizing:border-box;padding:14px;border-radius:10px;font:inherit;width:100%;border:0;margin-top:12px}button{background:#7dd3fc}</style>
                <h1>Connect to GPT</h1><p>Enter the code displayed on your laptop.</p>
                <form method=post action=/pair><input name=pin type=password inputmode=numeric placeholder="Pairing code" maxlength=12 autocomplete=off required><button>Connect</button></form>''',401,headers={'Cache-Control':'no-store'})
            if request.url.path.startswith(('/api/settings','/api/ai/models')):
                return PlainTextResponse('Change settings on the laptop.',403)
            request.state.hub_paired=True
            return await call_next(request)
    app.add_middleware(Pair)

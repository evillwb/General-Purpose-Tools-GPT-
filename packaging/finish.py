from pathlib import Path
from zipfile import ZipFile
p=Path(__file__).resolve().parent
output=p/".build"
s=(p/'start.py').read_text().replace('    server=uvicorn.Server',"""    import socket
    addresses=['127.0.0.1']
    if os.environ.get('HUB_LAN'):
        from wifi import enable_phone
        address=os.environ['HUB_LAN']
        enable_phone(app,address,int(sys.argv[1]),os.environ.pop('HUB_PIN'))
        addresses.append(address)
    sockets=[]
    for host in addresses:
        sock=socket.socket()
        sock.bind((host,int(sys.argv[1])))
        sockets.append(sock)
    server=uvicorn.Server""").replace('access_log=False','access_log=False,proxy_headers=False').replace('server.run()','server.run(sockets=sockets)')
with ZipFile(output/'app.zip','a') as z:
 assert 'python.exe' in z.namelist()
 z.writestr('launch.py',s)
 z.write(p/'wifi.py','wifi.py')
 print(len(z.namelist()),z.getinfo('Lib/site-packages/cv2/cv2.pyd').file_size if 'Lib/site-packages/cv2/cv2.pyd' in z.namelist() else 'cv2')

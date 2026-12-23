from pathlib import Path
import sys,zipfile,io,os
from PIL import Image
src=Path(sys.argv[1]).resolve()
output=src/'packaging'/'.build'
output.mkdir(parents=True,exist_ok=True)
base=Path(sys.base_prefix)
sys.path.insert(0,str(src))
from core.icons import icon_png
Image.open(io.BytesIO(icon_png(512))).save(output/'hub.ico',sizes=[(16,16),(32,32),(48,48),(64,64),(128,128),(256,256)])
def tree(root,dest,omit=()):
 for path in root.rglob('*'):
  rel=path.relative_to(root)
  if rel.parts[0] in omit or '__pycache__' in rel.parts or path.suffix in ('.pyc','.pdb') or not path.is_file():continue
  if path.suffix=='.pth':continue
  z.write(path,dest/rel)
with zipfile.ZipFile(output/'app.zip','w',zipfile.ZIP_DEFLATED,compresslevel=3) as z:
 for f in ('python.exe','python312.dll','python3.dll','vcruntime140.dll','vcruntime140_1.dll','LICENSE.txt'):
  z.write(base/f,f)
 tree(base/'DLLs',Path('DLLs'))
 tree(base/'Lib',Path('Lib'),('site-packages','test','idlelib','ensurepip','tkinter'))
 tree(src/'.venv/Lib/site-packages',Path('Lib/site-packages'),('playwright','ruff','imageio_ffmpeg','_pytest','pytest','onnxruntime','httpx2','httpcore2'))
 for b in ['ffmpeg.exe','ffprobe.exe']:z.write(src/'.venv/Scripts'/b,b)
 for name in ['app.py','ml_task.py','music_tasks.py','README.md','VERIFICATION.md']:
  z.write(src/name,name)
 for name in ['static','routers','core']:tree(src/name,Path(name))
 z.write(src/'packaging'/'start.py','start.py')
 z.writestr('python312._pth','python312.zip\n.\nLib\nDLLs\nLib/site-packages\nimport site\n')
print(Path('work/app.zip').stat().st_size)

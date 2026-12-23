param([switch]$ML,[switch]$Media)
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
function Invoke-HubUv {
    & uv @args
    if ($LASTEXITCODE -ne 0) { throw 'uv setup failed.' }
}
$python = '.venv\Scripts\python.exe'
if (!(Test-Path -LiteralPath $python)) { Invoke-HubUv venv --python 3.12 .venv }
Invoke-HubUv pip install --python $python -r requirements-dev.txt -r requirements-extras.txt
if ($Media) {
    & npm.cmd install --prefix .venv/vendor --ignore-scripts '@ffprobe-installer/win32-x64@5.1.0'
    if ($LASTEXITCODE -ne 0) { throw 'ffprobe installation failed.' }
    $ff = & $python -c 'import imageio_ffmpeg;print(imageio_ffmpeg.get_ffmpeg_exe())'
    Copy-Item -LiteralPath $ff -Destination '.venv\Scripts\ffmpeg.exe'
    Copy-Item -LiteralPath '.venv\vendor\node_modules\@ffprobe-installer\win32-x64\ffprobe.exe' -Destination '.venv\Scripts\ffprobe.exe'
}
if ($ML) {
    $worker = '.venv\ml\Scripts\python.exe'
    if (!(Test-Path -LiteralPath $worker)) { Invoke-HubUv venv --python 3.11 .venv/ml }
    Invoke-HubUv pip install --python $worker torch==2.6.0 torchaudio==2.6.0 --index-url https://download.pytorch.org/whl/cu124
    Invoke-HubUv pip install --python $worker -r requirements-ml.txt
    # Only the bundled ONNX weights are used.
    Invoke-HubUv pip install --python $worker --no-deps basic-pitch==0.4.0
}

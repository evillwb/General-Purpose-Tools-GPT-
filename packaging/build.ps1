$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath (Split-Path -Parent $PSScriptRoot)
$python = Join-Path $PWD '.venv\Scripts\python.exe'
if (!(Test-Path -LiteralPath $python)) { throw 'Run Setup-Hub.ps1 -Media first.' }

& $python packaging/workspace_build.py
if ($LASTEXITCODE -ne 0) { throw 'Windows workspace build failed.' }
& $python packaging/pack.py "$PWD"
if ($LASTEXITCODE -ne 0) { throw 'Packaging failed.' }
& $python packaging/finish.py
if ($LASTEXITCODE -ne 0) { throw 'Finishing package failed.' }

$compiler = Join-Path $env:WINDIR 'Microsoft.NET\Framework64\v4.0.30319\csc.exe'
$build = Join-Path $PSScriptRoot '.build'
$exe = Join-Path $build 'GPT-Hub.exe'
& $compiler /nologo /codepage:65001 /target:winexe /platform:x64 /optimize+ "/out:$exe" "/win32icon:$build\hub.ico" "/resource:$build\app.zip,hub.zip" /reference:System.IO.Compression.dll /reference:System.IO.Compression.FileSystem.dll packaging\Hub.cs
if ($LASTEXITCODE -ne 0) { throw 'Executable compilation failed.' }
Write-Output $exe

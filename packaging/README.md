# Windows executable

Run the following on Windows x64 with the prerequisites described in the project README.

```powershell
.\Setup-Hub.ps1 -Media
.\packaging\build.ps1
```

The built executable is in `packaging\.build\GPT-Hub.exe`. First launch extracts its private Python runtime. The launcher opens a Windows Forms window with the Windows WebView2 Runtime. Build setup verifies the pinned Microsoft WebView2 SDK package downloaded from NuGet. Desktop requests use private process pipes. Enable Phone sharing only on trusted Wi-Fi. Settings includes Connect GPU tools for the optional ML environment. The older basic interface remains a fallback if WebView2 fails to start.

The build uses the local virtual environment, installed FFmpeg and FFprobe executables, and Windows .NET Framework compiler. The generated binary and local runtime caches are excluded from version control.

## Linux cross-build for 5.2.11

The recovery release uses `packaging/cross_build.py` with the Mono, reference assemblies and WebView2 paths described in [the media build notes](../media/README.md). It uses Python 3.12.10 from the official NuGet distribution. This distribution omits Tk, so the local web dashboard is the fallback for WebView2. The standard Windows build includes Tk.

From the repository root, install the development requirements and prepare the Windows files with uv, npm and curl. The script checks the Python, FFprobe and WebView2 archives before packaging them. Use an empty target directory for a clean dependency resolution.

```sh
mkdir -p packaging/.build
curl -fsSL https://api.nuget.org/v3-flatcontainer/python/3.12.10/python.3.12.10.nupkg -o packaging/.build/python.nupkg
(cd packaging/.build && npm pack @ffprobe-installer/win32-x64@5.1.0)
uv pip install --only-binary=:all: --target packaging/.build/win/Lib/site-packages --python-platform x86_64-pc-windows-msvc --python-version 3.12 -r requirements.txt -r requirements-extras.txt
python3 packaging/cross_build.py
```

The result is `packaging/.build/GPT-Hub.exe`. On a Windows testing machine, use the launcher's `--check` option with an empty, writable directory as its second argument for the bundled engine and WebView2 smoke checks.

# Windows executable

Run the following on Windows x64 with the prerequisites described in the project README.

```powershell
.\Setup-Hub.ps1 -Media
.\packaging\build.ps1
```

The built executable is in `packaging\.build\GPT-Hub.exe`. First launch extracts its private Python runtime. The 4.0.5 launcher opens a Windows Forms window with the Windows WebView2 Runtime. Build setup verifies the pinned Microsoft WebView2 SDK package downloaded from NuGet. Desktop requests use private process pipes. Enable Phone sharing only on trusted Wi-Fi. Settings includes Connect GPU tools for the optional ML environment. The older basic interface remains a fallback if WebView2 fails to start.

The build uses the local virtual environment, installed FFmpeg and FFprobe executables, and Windows .NET Framework compiler. The generated binary and local runtime caches are excluded from version control.

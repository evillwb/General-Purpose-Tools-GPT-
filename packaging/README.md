# Windows executable

Run the following on Windows x64 with the prerequisites described in the project README.

```powershell
.\Setup-Hub.ps1 -Media
.\packaging\build.ps1
```

The built executable is in `packaging\.build\GPT-Hub.exe`. First launch extracts its private Python runtime. The launcher opens the browser dashboard and offers an optional private Wi-Fi pairing mode. This mode uses HTTP and is intended for trusted Wi-Fi. The GPU environment can be selected from the launcher after installing it with Setup-Hub.ps1 -ML.

The build uses the local virtual environment, installed FFmpeg and FFprobe executables, and Windows .NET Framework compiler. The generated binary and local runtime caches are excluded from version control.

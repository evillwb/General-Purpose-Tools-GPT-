@echo off
setlocal
pushd "%~dp0" || exit /b 1
set "app=GPT-Hub-5.2.28.exe"
set "partfile=%app%.%RANDOM%.tmp"
if exist "%app%" goto exists
copy /b GPT-Hub.part00+GPT-Hub.part01+GPT-Hub.part02+GPT-Hub.part03+GPT-Hub.part04+GPT-Hub.part05 "%partfile%" >nul || goto fail
powershell.exe -NoProfile -Command "if ((Get-FileHash -LiteralPath $env:partfile -Algorithm SHA256 -ErrorAction Stop).Hash -ne '801322804dfa2d02c5c25db652a7dedb40cca139b1b4e1a5979b8dcd6021aaf4') { exit 1 }" || goto fail
ren "%partfile%" "%app%" || goto fail
echo Verified. Double-click %app% in this folder to open GPT Hub.
goto done
:exists
echo %app% already exists. Use a fresh folder to create another copy.
goto done
:fail
echo Could not verify GPT Hub. Extract the full ZIP to a fresh folder and try again.
:done
popd
pause

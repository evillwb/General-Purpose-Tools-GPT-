"""Exercise the Java edit plan and the APK's editor UI with a simulated Android bridge."""

import os
import wave
import json
from PIL import Image
from pathlib import Path
import subprocess
from zipfile import ZipFile

from playwright.sync_api import sync_playwright, expect

root = Path(__file__).resolve().parents[1]
out = root / ".build/testeditor"
out.mkdir(parents=True, exist_ok=True)
subprocess.run(
    [
        "java",
        "-m",
        "jdk.compiler/com.sun.tools.javac.Main",
        "-d",
        out,
        "android/EditPlan.java",
        "tests/EditPlanTest.java",
        "android/LocalExport.java",
        "tests/LocalExportTest.java",
    ],
    cwd=root,
    check=True,
)
subprocess.run(
    ["java", "-ea", "-cp", out, "io.github.evillwb.gpthub.media.EditPlanTest"],
    check=True,
)


def fixture(*args):
    subprocess.run(
        ["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", *args], check=True, cwd=out
    )


fixture("testsrc2=s=640x360:r=10", "-t", "4", "-c:v", "libvpx", "sample.webm")
fixture("anullsrc=r=44100:cl=stereo", "-t", "4", "silent.wav")
fixture(
    "testsrc2=s=640x360:r=12",
    "-f",
    "lavfi",
    "-i",
    "sine=frequency=440",
    "-t",
    "4",
    "-c:v",
    "libx264",
    "sample.mp4",
)
subprocess.run(
    ["java", "-ea", "-cp", out, "io.github.evillwb.gpthub.media.LocalExportTest"],
    cwd=out,
    check=True,
)
for ext in ["gif", "webp"]:
    with Image.open(out / ("output." + ext)) as result:
        assert (
            result.size == (480, 270)
            and 23 <= result.n_frames <= 25
            and result.info["loop"] == 0
        )
with wave.open(str(out / "output.wav")) as result:
    assert result.getnchannels() == 2 and result.getframerate() == 48000
    assert abs(result.getnframes() - 96000) < 1000
measured = subprocess.run(
    [
        "ffmpeg",
        "-hide_banner",
        "-i",
        "output.wav",
        "-af",
        "loudnorm=I=-16:TP=-1.5:LRA=11:print_format=json",
        "-f",
        "null",
        "-",
    ],
    cwd=out,
    capture_output=True,
    text=True,
    check=True,
).stderr
stats = json.JSONDecoder().raw_decode(measured[measured.index("{") :])[0]
assert abs(float(stats["input_i"]) + 16) < 0.5, stats
print("Local GIF, WebP and WAV commands passed with host FFmpeg")
base = "https://media.gpt-hub.invalid"
with ZipFile(root / ".build/release/GPT-Hub-5.2.15.apk") as apk, sync_playwright() as p:
    browser = p.chromium.launch(
        executable_path=os.getenv("CHROME", "/usr/bin/chromium"), args=["--no-sandbox"]
    )
    page = browser.new_page(viewport={"width": 360, "height": 780})
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.set_default_timeout(6000)

    def serve(route):
        path = route.request.url[len(base) :]
        mime = {
            "js": "text/javascript",
            "css": "text/css",
            "html": "text/html",
            "png": "image/png",
        }[path.split(".")[-1]]
        route.fulfill(body=apk.read("assets" + path), content_type=mime)

    page.route(base + "/**", serve)
    page.add_init_script("""
        window.HubMedia={phoneTools(){},laptopTools(){},paired(){return false}};
        window.HubDownloads={shared(){return null},jobs(){return '{"jobs":[]}'},reviewed(){return ''}};
        let state={state:'idle'},received=0;
        window.HubEditor={
          status(){return JSON.stringify(state)},
          begin(n){window.expected=n;received=0;return true},
          append(data){received+=atob(data).length;return true},
          inspect(name,lib){
            if(lib&&received!==window.expected)throw Error('incomplete library file');
            state={state:'ready',audio:true,width:lib?0:640,height:lib?0:360,duration:4000};return true},
          estimate(mode){
            const loop=mode==='gif'||mode==='webp', audio=mode==='audio'||mode==='normalize';
            return JSON.stringify({bytes:500000,width:loop?480:audio?0:640,height:loop?270:audio?0:360});
          },
          exportClip(...args){window.requested=args;state.state='encoding';state.progress=33;return ''},
          cancel(){state.state='ready';state.message='Export canceled.'},
          save(){state.share=true;state.message='Copy saved.'},
          share(){window.shared=true},
          reset(){state={state:'idle'}}
        };
        window.finishExport=()=>Object.assign(state,{state:'done',name:'sample-edited.m4a',bytes:40000});
    """)
    page.goto(base + "/index.html")
    page.context.set_offline(True)

    def click(name):
        page.get_by_role("button", name=name, exact=True).click()

    click("Media editor")
    page.locator(".studio input[type=file]").set_input_files(out / "sample.webm")
    expect(page.locator(".studio video")).not_to_have_js_property("readyState", 0)
    page.get_by_label("Start (sec)").fill("3")
    page.get_by_label("End (sec)").fill("2")
    expect(page.get_by_text("Export copy", exact=True)).to_be_disabled()
    page.get_by_label("Start (sec)").fill("0.75")
    page.get_by_label("End (sec)").fill("3.5")
    for fmt in ["gif", "webp", "normalize"]:
        page.get_by_label("Output").select_option(fmt)
        expect(page.get_by_label("Remove sound")).to_be_hidden()
        if fmt in ("gif", "webp"):
            expect(page.get_by_text("480 × 270 · 12 fps")).to_be_visible()
        if fmt == "gif":
            expect(page.locator(".studio video")).to_have_js_property("seeking", False)
            page.screenshot(path=str(root / ".build/loop-preview.png"), full_page=True)
        click("Export copy")
        assert page.evaluate("requested.slice(0,3)") == [fmt, 750, 3500]
        click("Cancel export")
    page.get_by_label("Output").select_option("balanced")
    click("Preview clip")
    expect(page.locator(".studio video")).to_have_js_property("paused", False)
    expect(page.locator(".studio video")).not_to_have_js_property("seeking", True)
    assert page.locator(".studio video").evaluate("v=>v.currentTime>=.75")
    page.locator(".studio video").evaluate("v=>v.pause()")
    assert page.evaluate("document.body.scrollWidth<=innerWidth")
    page.screenshot(path=str(root / ".build/editor-preview.png"), full_page=True)
    page.get_by_label("Remove sound").check()
    click("Export copy")
    assert page.evaluate("requested") == ["balanced", 750, 3500, True]
    click("Cancel export")
    page.get_by_label("Output").select_option("audio")
    expect(page.get_by_label("Remove sound")).to_be_hidden()
    click("Export copy")
    assert page.evaluate("requested.slice(0,3)") == ["audio", 750, 3500]
    page.evaluate("finishExport()")
    click("Save As")
    click("Share saved copy")
    assert page.evaluate("shared")
    click("Finish")
    click("Library")
    page.locator("#files").set_input_files(out / "silent.wav")
    click("Edit")
    click("Open in media editor")
    expect(page.get_by_label("Output")).to_have_value("audio")
    assert page.evaluate("expected") == (out / "silent.wav").stat().st_size
    assert page.evaluate("document.body.scrollWidth<=innerWidth")
    click("Close file")
    expect(page.get_by_text("Choose file", exact=True)).to_be_visible()
    assert not errors, errors
    browser.close()
    print(
        "Offline preview, range validation, compression options, cancel, save/share and library staging passed."
    )

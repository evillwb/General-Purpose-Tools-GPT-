"""Inspect built APK in Chromium with Android's bridge simulated, no live media."""

from pathlib import Path
import base64, io, os, wave
from zipfile import ZipFile
from playwright.sync_api import sync_playwright, expect

root = Path(__file__).resolve().parents[1]
base = "https://media.gpt-hub.invalid"
buf = io.BytesIO()
with wave.open(buf, "wb") as sample:
    sample.setparams((1, 2, 8000, 0, "NONE", "NONE"))
    sample.writeframes(bytes(32000))
data = buf.getvalue()
with ZipFile(root / ".build/release/GPT-Hub-5.2.30.apk") as apk, sync_playwright() as p:

    def serve(route):
        path = route.request.url[len(base) :]
        if path == "/internet/item":
            route.fulfill(body=data, content_type="application/octet-stream")
        else:
            types = {
                "js": "text/javascript",
                "html": "text/html",
                "css": "text/css",
                "png": "image/png",
            }
            route.fulfill(
                body=apk.read("assets" + path), content_type=types[path.split(".")[-1]]
            )

    browser = p.chromium.launch(
        executable_path=os.getenv("CHROME", "/usr/bin/chromium"), args=["--no-sandbox"]
    )
    page = browser.new_page(viewport={"width": 360, "height": 780})
    page.set_default_timeout(6000)
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.route(base + "/**", serve)
    page.add_init_script("""
    let incoming='Shared link https://example.org/test',result='',status={jobs:[],folder:'',wifi:false};
    window.HubMedia={phoneTools(){},laptopTools(){},paired(){return false}};
    window.HubDownloads={
        shared(){let s=incoming;incoming=null;return s;},
        jobs(){return JSON.stringify(status)},
        wifi(v){status.wifi=v},
        folder(){status.folder='Movies'},
        cancelPreview(){result=''},
        chapters(input){window.chapterInput=input;result=JSON.stringify([{host:'example.org',choices:[{token:'comic',comic:true,quality:'Manga chapter · CBZ',type:'application/vnd.comicbook+zip',size:-1,name:'Chapter-1.cbz'}]}]);return ''},
        collection(url){result=JSON.stringify({title:'Field recordings',skipped:2,
          items:Array.from({length:12},(_,i)=>({title:'Episode '+(i+1),host:'example.org',link:'https://example.org/'+(i+1)}))});return ''},
        preview(url){window.lastChecked=url;result=JSON.stringify([{host:'example.org',choices:[{token:'1',quality:'720p',type:'video/mp4',size:1048576,name:'clip.mp4'},
         {token:'2',quality:'Original',type:'audio/wav',size:32044,name:'silent.wav'}]}]);return '';},
        reviewed(){return result},
        enqueue(batch){window.chosen=JSON.parse(batch);status.jobs=[{name:'silent.wav',id:'item',listId:window.chosen[0].listId,destination:'Library',state:'running',speed:1000,bytes:1234,size:32044}];return ''},
        action(id,cmd){status.jobs[0].state={pause:'paused',resume:'ready',imported:'done'}[cmd];status.jobs[0].outputBytes=32044;return ''}
    }
    """)
    page.goto(base + "/index.html")

    def click(name):
        page.get_by_role("button", name=name, exact=True).click()

    expect(page.locator("textarea")).to_have_value("https://example.org/test")
    page.locator("summary").filter(has_text="Manga downloader").first.click()
    click("Review chapters")
    expect(page.get_by_label("Save to")).to_have_value("folder")
    expect(page.get_by_text("Chapter-1.cbz", exact=True)).to_be_visible()
    assert page.evaluate("chapterInput") == "https://example.org/test"
    page.get_by_label("Save to").select_option("library")
    expect(page.get_by_label("Add to playlist")).not_to_be_visible()
    page.locator("textarea").fill("分享 抖音 https://example.org/test 复制链接")
    page.get_by_label("Wi-Fi only").check()
    click("Check links")
    expect(page.get_by_text("clip.mp4", exact=True)).to_be_visible()
    page.locator(".net-review select").first.select_option("1")
    expect(page.get_by_text("silent.wav", exact=True)).to_be_visible()
    page.get_by_label("Save to").select_option("folder")
    click("Choose folder")
    expect(
        page.locator(".net-review").get_by_text("Movies", exact=True)
    ).to_be_visible()
    page.get_by_label("Save to").select_option("library")
    assert page.evaluate("document.body.scrollWidth<=innerWidth")
    page.screenshot(path=str(root / ".build/download-preview.png"), full_page=True)
    click("Download selected")
    assert page.evaluate("chosen") == [dict(token="2", mode="original", toFolder=False)]
    click("Pause")
    page.get_by_label("Download status").select_option("active")
    expect(page.get_by_text("No downloads match these filters.")).to_be_visible()
    page.get_by_label("Download status").select_option("attention")
    expect(page.get_by_role("button", name="Resume")).to_be_visible()
    page.get_by_label("Download status").select_option("all")
    click("Resume")
    expect(page.locator("#notice")).to_contain_text("Saved to library")
    click("Library")
    expect(page.locator(".track")).to_have_count(1)
    click("Downloads")
    picker = page.locator(".net-form input[type=file]")
    picker.set_input_files(
        {
            "name": "links.m3u",
            "mimeType": "audio/x-mpegurl",
            "buffer": b"#EXTM3U\nhttps://example.org/1\nhttps://example.org/2",
        }
    )
    expect(page.locator("textarea")).to_have_value(
        "#EXTM3U\nhttps://example.org/1\nhttps://example.org/2"
    )
    assert page.evaluate("lastChecked") == "https://example.org/test"
    picker.set_input_files(
        {"name": "links.zip", "mimeType": "application/zip", "buffer": b"invalid"}
    )
    expect(page.get_by_role("alert")).to_contain_text("M3U")
    page.locator("textarea").fill("https://example.org/series")
    click("Load playlist")
    expect(page.get_by_text("1–10 of 12 · 2 skipped")).to_be_visible()
    assert page.evaluate("lastChecked") == "https://example.org/test"
    click("Clear page")
    expect(page.get_by_role("button", name="Check selected (0)")).to_be_disabled()
    click("Next 10")
    expect(page.get_by_text("11–12 of 12 · 2 skipped")).to_be_visible()
    click("Previous")
    expect(page.get_by_role("button", name="Check selected (0)")).to_be_disabled()
    click("Next 10")
    page.get_by_label("12 · Episode 12").uncheck()
    assert page.evaluate("document.body.scrollWidth<=innerWidth")
    page.screenshot(path=str(root / ".build/playlist-preview.png"), full_page=True)
    click("Check selected (1)")
    expect(page.get_by_text("clip.mp4", exact=True)).to_be_visible()
    assert page.evaluate("lastChecked") == "https://example.org/11"
    page.locator(".net-review select").first.select_option("1")
    click("+ New playlist")
    expect(page.get_by_placeholder("Playlist name")).to_have_value("Field recordings")
    click("Create")
    expect(page.get_by_label("Add to playlist").locator("option:checked")).to_have_text(
        "Field recordings"
    )
    click("Download selected")
    choice = page.evaluate("chosen")[0]
    assert len(choice["listId"]) == 32 and not choice["toFolder"]
    expect(page.get_by_text("example.org · Submitted")).to_be_visible()
    click("Pause")
    click("Resume")
    expect(page.locator("#notice")).to_contain_text("Identical file")
    click("Playlists")
    click("Open")
    expect(page.locator(".track")).to_have_count(1)
    click("Rename")
    page.get_by_placeholder("Playlist name").fill("Outdoors")
    click("Save")
    expect(page.locator("#title")).to_have_text("Outdoors")
    click("Duplicate")
    click("Create")
    expect(page.locator("#title")).to_have_text("Outdoors (copy)")
    expect(page.locator(".track")).to_have_count(1)
    page.context.set_offline(True)
    page.reload()
    click("Playlists")
    expect(page.locator(".list")).to_have_count(2)
    page.locator(".list").first.get_by_role("button", name="Open").click()
    expect(page.locator(".track")).to_have_count(1)
    print(
        "Playlist paging, batch selection, offline import, rename and duplication passed."
    )
    page.evaluate("""() => Object.assign(HubMedia,{
      startExport(name){window.exported={name,chunks:[]};return true},
      appendExport(chunk){exported.chunks.push(chunk);return chunk.length<=32768},
      finishExport(){return true},
      cancelExport(){window.exported=null}
    })""")
    click("Export M3U8")
    assert page.evaluate("exported.name.endsWith('.m3u8')")
    click("Select")
    click("Select visible")
    click("Save ZIP")
    expect(page.locator("#notice")).to_contain_text("ZIP prepared")
    chunks = page.evaluate("exported.chunks")
    with ZipFile(io.BytesIO(b"".join(base64.b64decode(c) for c in chunks))) as saved:
        assert saved.read("001 - silent.wav") == data
    click("Done")
    page.locator(".track .name").click()
    expect(page.locator("#player")).to_be_visible()
    click("Downloads")
    page.evaluate("""() => {
      window.chosen=null;
      let response; HubDownloads.reviewed=()=>response; HubDownloads.preview=()=>{response=JSON.stringify([{host:"youtube.com",choices:["1080","mp3","exact1080"].map(engine=>({engine,quality:engine,type:"Experimental",size:-1,name:"file.mp4",token:engine}))}]);return ""};
    }""")
    page.locator("textarea").fill("https://youtube.com/shorts/abcdefghijk")
    click("Options")
    expect(page.locator(".net-review select").first).to_have_value("0")
    page.locator(".net-review select").first.select_option("1")
    click("Download selected")
    assert page.evaluate("chosen[0].token") == "mp3"
    page.evaluate("window.chosen=null")
    page.locator("textarea").fill("https://youtube.com/watch?v=abcdefghijk")
    click("Download")
    expect(page.locator("textarea")).to_have_value("")
    assert page.evaluate("chosen[0].token") == "mp3"
    page.locator("textarea").fill("https://youtu.be/abcdefghijk")
    click("Options")
    page.get_by_label("Format for 1 · youtube.com").select_option("2")
    click("Download")
    assert page.evaluate("chosen[0].token") == "exact1080"
    page.locator("textarea").fill("https://youtu.be/abcdefghijl")
    click("Options")
    expect(page.get_by_label("Format for 1 · youtube.com")).to_have_value("2")
    page.get_by_label("Format for 1 · youtube.com").select_option("0")
    click("Download")
    assert page.evaluate("chosen[0].token") == "1080"
    page.evaluate("""() => {
      let response;
      HubDownloads.reviewed=()=>response;
      HubDownloads.preview=()=>{response=JSON.stringify([1,2].map(n=>({host:'youtube.com',choices:['1080','mp3'].map(engine=>({engine,quality:engine,type:'Video',size:-1,name:'video.mp4',token:n+'-'+engine}))})));return ''};
    }""")
    page.locator("textarea").fill(
        "https://youtube.com/shorts/abcdefghijk\nhttps://youtube.com/shorts/abcdefghijl"
    )
    click("Check links")
    page.get_by_label("Set format for all 2 video pages").select_option("1080")
    click("Download selected")
    assert page.evaluate("chosen.map(c=>c.token)") == ["1-1080", "2-1080"]
    page.evaluate("""() => {
      window.chosen=null;
      let response;
      HubDownloads.reviewed=()=>response;
      HubDownloads.preview=()=>{response=JSON.stringify([{host:'youtube.com',choices:['1080','mp3'].map(engine=>({engine,duplicate:engine==='1080',quality:engine,type:'Video',size:-1,name:'video.mp4',token:engine}))}]);return ''};
    }""")
    page.locator("textarea").fill("https://youtu.be/abcdefghijk")
    click("Download")
    expect(page.get_by_text("Already in Downloads", exact=False)).to_be_visible()
    assert page.evaluate("chosen===null")
    page.locator(".net-review select").first.select_option("1")
    click("Download selected")
    assert page.evaluate("chosen[0].token") == "mp3"
    page.evaluate("""() => {
      let response;
      window.chosen = null;
      HubDownloads.reviewed=()=>response;
      HubDownloads.preview=()=>{response=JSON.stringify([{host:'youtube.com',choices:['1080','mp3','exact1080'].map(engine=>({engine,quality:engine,type:'Video',size:-1,name:'video.mp4',token:engine}))}]);return ''};
      HubDownloads.checkFormats=()=>{
        response=JSON.stringify([{title:"Portrait test",host:"youtube.com",choices:[
          {engine:"1080",quality:"MP4 up to 1080p",type:"Public video",sourceQuality:"720×1280",sourceBytes:6291456,name:"file.mp4",token:"limited"}
        ]}]);
        return "";
      };
    }""")
    page.locator("textarea").fill("https://youtu.be/abcdefghijk")
    click("Options")
    page.get_by_label("Format for 1 · youtube.com").select_option("2")
    click("Check available quality")
    expect(page.get_by_text("1080p only unavailable.", exact=False)).to_be_visible()
    click("Download")
    assert page.evaluate("chosen===null")
    page.get_by_label("Format for Portrait test · youtube.com").select_option("0")
    expect(
        page.get_by_text("Source · 720×1280 · about 6.0 MB", exact=False)
    ).to_be_visible()
    assert page.evaluate("document.body.scrollWidth<=innerWidth")
    expect(page.get_by_text("Select at least one file.")).to_have_count(0)
    expect(page.locator("#notice")).to_be_empty()
    click("Close player")
    page.locator(".net-review select").first.locator("..").screenshot(
        path=str(root / ".build/quality-preview.png")
    )
    click("Download selected")
    assert page.evaluate("chosen[0].token") == "limited"
    page.evaluate("""() => {
        window.chosen = null;
        HubDownloads.checkFormats=()=>{HubDownloads.reviewed=()=>JSON.stringify([
        {host:'youtube.com',error:'The site requested a human verification check.'}]);return ''};
    }""")
    page.locator("textarea").fill("https://youtu.be/abcdefghijk")
    click("Check links")
    expect(
        page.get_by_text("The site requested a human verification check.")
    ).to_be_visible()
    expect(page.get_by_role("button", name="Download selected")).to_have_count(0)
    assert page.evaluate("chosen===null")
    print(
        "Quality checks, missing presets, manual fallback and verification messages passed"
    )
    page.evaluate("""() => {
        window.activeJob={name:'Portrait.mp4',id:'separate',destination:'Library',engine:'1080',
           state:'running',transferring:true,speed:1024,bytes:512,size:1024,message:'Downloading audio'};
        HubDownloads.jobs=()=>JSON.stringify({jobs:[activeJob],folder:'',wifi:false});
    }""")
    audio = page.get_by_text("Downloading audio", exact=True)
    expect(audio).to_be_visible()
    card = audio.locator("..")
    assert card.locator("progress").evaluate("el=>el.position") == 0.5
    expect(card).to_contain_text("/s")
    for label in ["Combining video and audio", "Saving to folder"]:
        page.evaluate(
            """label=>Object.assign(activeJob,{message:label,bytes:1024,
           transferring:false,saving:label==='Saving to folder'})""",
            label,
        )
        card = page.get_by_text(label, exact=True).locator("..")
        expect(card).to_be_visible()
        assert card.locator("progress").evaluate("el=>el.position") == -1
        expect(card).not_to_contain_text("/s")
        expect(card).not_to_contain_text("left")
        expect(card.get_by_role("button", name="Pause")).to_have_count(
            0 if label == "Saving to folder" else 1
        )
    print("Stream progress, merge and folder save indicators passed")
    page.evaluate("""() => {
      window.tries=[];
      window.cancels=0;
      window.defaultBefore=localStorage.getItem('video-format');
      Object.assign(activeJob,{state:'failed',engine:'exact1080',quality:'1080p only',
          saving:false,canChangeFormat:true,message:'That format is unavailable.'});
      HubDownloads.checkRetry=id=>{window.reviewedId=id;return ''};
      HubDownloads.retryResult=()=>JSON.stringify({title:'Portrait test',choices:[
        {engine:'720',quality:'MP4 up to 720p',sourceQuality:'720×1280',sourceBytes:6291456},
        {engine:'mp3',quality:'MP3',sourceQuality:'Audio',duplicate:true}]});
      HubDownloads.cancelRetry=()=>cancels++;
      HubDownloads.retryAs=(id,format)=>{
        tries.push([id,format]);
        Object.assign(activeJob,{state:'queued',engine:format,quality:'MP4 up to 720p',
           canChangeFormat:false,message:'Queued again'});
        return '';
      };
    }""")
    page.locator("textarea").fill("https://example.org/keep-this-draft")
    click("Change format")
    dialog = page.get_by_role("dialog")
    expect(dialog).to_be_visible()
    replacement = dialog.get_by_label("New format")
    expect(replacement).to_have_value("")
    retry = dialog.get_by_role("button", name="Retry with this format")
    expect(retry).to_be_disabled()
    expect(replacement.locator("option[value=mp3]")).to_be_disabled()
    assert page.evaluate("reviewedId") == "separate"
    replacement.select_option("720")
    expect(dialog).to_contain_text("720×1280 · about 6.0 MB")
    assert dialog.evaluate("node=>node.scrollWidth<=node.clientWidth")
    dialog.screenshot(path=str(root / ".build/retry-preview.png"))
    dialog.get_by_role("button", name="Close", exact=True).click()
    expect(dialog).to_be_hidden()
    page.evaluate("""async () => {
      for(let i=0; i<300 && cancels===0; i++) await new Promise(requestAnimationFrame);
    }""")
    assert page.evaluate("cancels") == 1
    assert page.evaluate("tries.length") == 0
    page.evaluate("""() => {
      window.goodChoices=HubDownloads.retryResult;
      HubDownloads.retryResult=()=>JSON.stringify({error:'The site requested a human verification check.'});
    }""")
    click("Change format")
    expect(dialog).to_contain_text("human verification")
    expect(retry).to_have_count(0)
    page.evaluate("() => {HubDownloads.retryResult=goodChoices}")
    dialog.get_by_role("button", name="Check again").click()
    replacement.select_option("720")
    retry.click()
    expect(dialog).not_to_be_visible()
    expect(page.get_by_text("Queued again", exact=True)).to_be_visible()
    assert page.evaluate("tries") == [["separate", "720"]]
    assert page.evaluate(
        "localStorage.getItem('video-format')===defaultBefore && chosen===null"
    )
    expect(page.locator("textarea")).to_have_value(
        "https://example.org/keep-this-draft"
    )
    expect(page.get_by_role("button", name="Change format")).to_have_count(0)
    print(
        "Format retry, cancellation, verification errors and preserved defaults passed"
    )
    page.evaluate("""() => {
      let response;
      window.chosen=null;
      HubDownloads.reviewed=()=>response;
      HubDownloads.cancelPreview=()=>{response=''};
      HubDownloads.collection=()=>{response=JSON.stringify({
        title:'Trip footage', items:Array.from({length:12},(_,i)=>({
          link:'https://youtube.com/watch?v=0000000000'+i, host:'youtube.com',title:'Video '+i
        }))
      });return ''};
      HubDownloads.checkFormats=input=>{
        window.scanned=input.split('\\n');
        response=JSON.stringify({checked:3,total:scanned.length});return '';
      };
      HubDownloads.finishPreview=()=>{
        const video=(i,mp4)=>({host:'youtube.com',title:'Clip '+i,
          choices:[...mp4,'mp3'].map(engine=>({engine,
             quality:engine==='exact1080'?'1080p only':engine==='mp3'?'MP3':'MP4 up to 1080p',
             sourceQuality:engine==='mp3'?'Audio':i===0?'1080×1920':'720×1280',
             sourceBytes:engine==='mp3'?-1:6291456,duplicate:i===1&&engine==='mp3',
             name:'video.mp4',token:i+'-'+engine}))});
        response=JSON.stringify([video(0,['1080','exact1080']), video(1,['1080']),
          {host:'youtube.com',error:'Verification required.'}]);
      };
    }""")
    page.locator("textarea").fill("https://youtube.com/playlist?list=public")
    click("Load playlist")
    page.get_by_label("2 · Video 1", exact=False).first.uncheck()
    click("Check qualities")
    expect(page.get_by_text("3 of 9 links checked")).to_be_visible()
    assert page.evaluate("scanned.length===9 && scanned[1].endsWith('2')")
    click("Cancel")
    expect(page.get_by_role("button", name="Check selected (9)")).to_be_enabled()
    click("Check qualities")
    click("Review checked")
    common = page.get_by_label("Set format for all 2 video pages")
    expect(common).to_be_visible()
    assert common.locator("option").evaluate_all("a=>a.map(x=>x.value)") == ["", "1080"]
    expect(page.get_by_text("Verification required.")).to_be_visible()
    expect(page.locator(".net-totals")).to_contain_text(
        "2 of 3 selected · About 12.0 MB"
    )
    expect(page.locator(".net-totals")).to_contain_text("6 unchecked")
    common.select_option("1080")
    page.get_by_label("Format for Clip 0").select_option("2")
    expect(common).to_have_value("")
    expect(page.locator(".net-totals")).to_contain_text("1 with unknown size")
    assert page.evaluate("document.body.scrollWidth<=innerWidth")
    page.get_by_label("Speed limit").select_option("512")
    later = page.locator('input[type="datetime-local"]')
    planned = later.evaluate("""input => {
      const date=new Date(Date.now()+86400000);
      date.setMinutes(date.getMinutes()-date.getTimezoneOffset());
      input.value=date.toISOString().slice(0,16);
      return new Date(input.value).getTime();
    }""")
    click("Download selected")
    assert page.evaluate("chosen.map(c=>c.token)") == ["0-mp3", "1-1080"]
    assert page.evaluate("chosen.map(c=>[c.rate,c.startAt])") == [[512, planned]] * 2
    expect(page.get_by_role("button", name="Check selected (7)")).to_be_enabled()
    click("Next 10")
    click("Previous")
    expect(page.get_by_role("button", name="Check selected (7)")).to_be_enabled()
    print(
        "Batch inspection, progress, cancellation, early review, shared choices and sizes passed"
    )
    assert not errors, errors
    browser.close()
    print(
        "Share intent, format selection, destination, pause, resume, library import and player passed."
    )

"""Build the offline media companion. Run npm ci before this script."""

from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED
import argparse
import gzip
import hashlib
import os
import secrets
import shutil
import subprocess

ROOT = Path(__file__).resolve().parent
os.chdir(ROOT)
BUILD = ROOT / ".build"
ASSETS = BUILD / "assets"
OUT = BUILD / "release"
TOOLS = Path(os.environ.get("MEDIA_TOOLS", "/tmp/media-tools")).resolve()
NAME = "GPT-Hub-Media-5.1.5"


def run(*cmd, **kw):
    subprocess.run([str(c) for c in cmd], check=True, **kw)


def fresh(path):
    if path.exists():
        shutil.rmtree(path)
    path.mkdir(parents=True)


def archive(source, dest):
    with ZipFile(dest, "w", ZIP_DEFLATED) as z:
        for f in sorted(source.rglob("*")):
            if f.is_file():
                z.write(f, f.relative_to(source))


def reading_assets():
    from bundle_engine import artifact

    # Shared self-hosted worker assets for the desktop WebView and APK.
    model = artifact(
        BUILD / "tiny.bin",
        "https://huggingface.co/ggerganov/whisper.cpp/resolve/main/ggml-tiny-q5_1.bin",
        "818710568da3ca15689e31a743197b520007872ff9576237bda97bd1b469c3d7",
    )
    shutil.copy(model, ASSETS / "tiny.bin")
    whisper = Path("node_modules/@fugood/node-whisper-wasm")
    shutil.copy(whisper / "index.js", ASSETS / "speech-runtime.js")
    for suffix in ("js", "wasm"):
        shutil.copy(whisper / ("wasm/whisper-node." + suffix), ASSETS)
    shutil.copy("web/speech-worker.js", ASSETS)
    shutil.copy("node_modules/node-unrar-js/esm/js/unrar.wasm", ASSETS)
    # The pinned UnRAR bindings normally generate functions at runtime.
    # Use ordinary closures instead, keeping string evaluation disabled.
    rar = BUILD / "reader-rar"
    shutil.copytree("node_modules/node-unrar-js/esm", rar, dirs_exist_ok=True)
    wrapper = rar / "js/unrar.js"
    code = wrapper.read_text()
    a = code.index("function createNamedFunction(")
    b = code.index("function ", code.index(")(body)}", a))
    code = code[:a] + "function createNamedFunction(name,body){return body}" + code[b:]
    a = code.index("function craftInvokerFunction(")
    b = code.index("function __embind_register_class_function", a)
    wrapper.write_text(
        code[:a]
        + """
    function craftInvokerFunction(name,types,cls,invoke,fn){
      return function(...args){
        if(args.length!==types.length-2)throwBindingError(name);
        const destructors=[], wired=[fn];
        try{
          if(types[1]&&cls)wired.push(types[1].toWireType(destructors,this));
          args.forEach((arg,i)=>wired.push(types[i+2].toWireType(destructors,arg)));
          const result=invoke(...wired);
          if(types[0].name!=="void")return types[0].fromWireType(result);
        }finally{runDestructors(destructors)}
      }
    }
    """
        + code[b:]
    )
    for src in ("web/book-worker.js", "android/text-reader.js", "web/bubble-worker.js"):
        run(
            "node_modules/.bin/esbuild",
            src,
            "--bundle",
            "--target=chrome110",
            "--minify",
            "--outfile=" + str(ASSETS / Path(src).name),
        )
    engine = Path("node_modules/tesseract.js-core/tesseract-core-lstm.js")
    shutil.copy(engine, ASSETS / "ocr-core.js")
    shutil.copy(engine.with_suffix(".wasm"), ASSETS / "ocr-core.wasm")
    for language in ("eng", "chi_sim", "jpn", "msa"):
        model = Path(
            f"node_modules/@tesseract.js-data/{language}/4.0.0_best_int/{language}.traineddata.gz"
        )
        (ASSETS / f"{language}.traineddata").write_bytes(
            gzip.decompress(model.read_bytes())
        )


def web():
    fresh(ASSETS)
    reading_assets()
    for file in ("icon.png", "index.html", "media.css"):
        shutil.copy(Path("web") / file, ASSETS)
    run(
        "node_modules/.bin/esbuild",
        "web/main.js",
        "--bundle",
        "--platform=browser",
        "--target=chrome100",
        "--format=iife",
        "--minify",
        "--outfile=" + str(ASSETS / "media.js"),
    )
    with (ASSETS / "NOTICE.txt").open("w") as out:
        print(Path("web/reading-NOTICE.txt").read_text(),file=out)
        for f in sorted(Path("node_modules").rglob("*")):
            if f.is_file() and f.name.lower().startswith("license"):
                print(f.parent, f.read_text(), sep="\n", file=out)


def hub():
    # Keep prebuilt assets in the checkout so Windows and server installs need no JS build.
    target = ROOT.parent / "static"
    for file in ASSETS.iterdir():
        if file.name not in ("index.html", "NOTICE.txt", "icon.png", "msa.traineddata"):
            shutil.copy(file, target)
    (target / "MEDIA-LICENSE.txt").write_text(
        "\n".join(
            line.rstrip() for line in (ASSETS / "NOTICE.txt").read_text().splitlines()
        ).rstrip()
        + "\n"
    )
    page = (ASSETS / "index.html").read_text().replace("icon.png", "/icon-192.png")
    (target / "media.html").write_text(page)


def jars():
    artifacts = {
        "com/squareup/okhttp3/okhttp/3.14.9/okhttp-3.14.9.jar": "2570fab55515cbf881d7a4ceef49fc515490bc027057e666776a2832465aeca0",
        "com/squareup/okio/okio/1.17.5/okio-1.17.5.jar": "19a7ff48d86d3cf4497f7f250fbf295f430c13a528dd5b7b203f821802b886ad",
        "org/jsoup/jsoup/1.18.3/jsoup-1.18.3.jar": "5be1ccd3228ae5fd6eed1bd6d827bac2bc65b91c20e9957d16ea65f739f15302",
    }
    yield from dependencies(artifacts)


def editor_jars():
    yield from dependencies(
        {
            "io/deepmedia/community/transcoder-android/0.11.2/transcoder-android-0.11.2.aar": "1337fc69d3d2227847487c3368e9450aa4bc902bc2488361cb5c266d03593e85",
            "com/otaliastudios/opengl/egloo/0.6.1/egloo-0.6.1.aar": "8a4c08fc7a7891ef93c6a0d6016f4184b2c9675e6fe5199447b50317a1278cce",
            "org/jetbrains/kotlin/kotlin-stdlib/2.0.0/kotlin-stdlib-2.0.0.jar": "240938c4aab8e73e888703e3e7d3f87383ffe5bd536d6d5e3c100d4cd0379fcf",
            "androidx/annotation/annotation-jvm/1.8.2/annotation-jvm-1.8.2.jar": "9aab326d9492800991854360ac248f493ce7f7c3183519309b78ace9e240f6f6",
        }
    )


def dependencies(artifacts):
    import urllib.request

    folder = BUILD / "libs"
    folder.mkdir(exist_ok=True)
    for artifact, digest in artifacts.items():
        jar = folder / Path(artifact).name
        if not jar.exists():
            base = (
                "https://dl.google.com/dl/android/maven2/"
                if artifact.startswith("androidx/")
                else "https://repo.maven.apache.org/maven2/"
            )
            urllib.request.urlretrieve(base + artifact, jar)
        if hashlib.sha256(jar.read_bytes()).hexdigest() != digest:
            raise ValueError("Unexpected download checksum: " + jar.name)
        if jar.suffix == ".aar":
            with ZipFile(jar) as aar:
                jar = jar.with_suffix(".jar")
                jar.write_bytes(aar.read("classes.jar"))
        yield jar


def android():
    libraries = list(jars())
    with ZipFile(libraries[-1]) as jsoup:
        (ASSETS / "jsoup-LICENSE.txt").write_bytes(jsoup.read("META-INF/LICENSE"))
    (ASSETS / "network-NOTICE.txt").write_text(
        "OkHttp and Okio, Copyright Square, Inc. Apache License 2.0, see Apache-2.0.txt"
    )
    libraries.extend(editor_jars())
    libraries.extend(
        dependencies(
            {
                "net/lingala/zip4j/zip4j/2.12.0/zip4j-2.12.0.jar": "952cb751cd8ea7ec0397edc598ba8c9c772bdb4ab8caf4aa36f32653f0ce8cfa"
            }
        )
    )
    qpdf = Path("node_modules/@neslinesli93/qpdf-wasm")
    for name in ("qpdf.js", "qpdf.wasm"):
        shutil.copy(qpdf / "dist" / name, ASSETS)
    shutil.copy(qpdf / "LICENSE", ASSETS / "qpdf-wasm-LICENSE.txt")
    shutil.copy("android/privacy-NOTICE.txt", ASSETS)
    shutil.copy("android/editor-NOTICE.txt", ASSETS)
    shutil.copy("android/engine-NOTICE.txt", ASSETS)
    legacy = ROOT / "android/legacy"
    dex = legacy / "classes.dex"
    if (
        hashlib.sha256(dex.read_bytes()).hexdigest()
        != "1142bd8cc57d19a6248c8a314a61d5e57f76d7b9380dc3a6a0897019a0523082"
    ):
        raise ValueError(
            "Unexpected phone module. Use the supplied GPT Hub 5.1.1 module."
        )
    shutil.copy(legacy / "Apache-2.0.txt", ASSETS)
    shutil.copy("android/documents-worker.js", ASSETS)
    # The npm distribution of saxes 6.0.0 omits its upstream license.
    shutil.copy("android/saxes-LICENSE.txt", ASSETS)
    shutil.copy("android/ocr-NOTICE.txt", ASSETS)
    for module in ("office-worker", "scan-worker", "creative-worker"):
        run(
            "node_modules/.bin/esbuild",
            "android/" + module + ".js",
            "--bundle",
            "--platform=browser",
            "--target=chrome110",
            "--format=iife",
            "--minify",
            "--outfile=" + str(ASSETS / (module + ".js")),
        )
    tools = ASSETS / "tools"
    tools.mkdir()
    for name in [
        "device.js",
        "device-worker.js",
        "shuttle.js",
        "player.js",
        "recorder.js",
        "pdf.js",
        "qr.js",
        "PDF-LICENSE.md",
        "QR-LICENSE.md",
    ]:
        shutil.copy(ROOT.parent / "static" / name, tools)
    shutil.copy(ASSETS / "icon.png", tools / "icon-192.png")
    page = (ROOT.parent / "static/index.html").read_text(encoding="utf8")
    hook = (ROOT / "android/dashboard.js").read_text(encoding="utf8")
    (tools / "index.html").write_text(
        page.replace("/* DESKTOP_HOOK */", hook), encoding="utf8"
    )
    sdk = TOOLS / "android-35/android.jar"
    t = TOOLS / "android-15"
    stage = BUILD / "android"
    fresh(stage)
    classes = stage / "classes"
    classes.mkdir()
    drawable = stage / "res/drawable-xxxhdpi"
    drawable.mkdir(parents=True)
    shutil.copy(ASSETS / "icon.png", drawable / "hub.png")
    run(t / "aapt2", "compile", "--dir", stage / "res", "-o", stage / "res.zip")
    base = stage / "base.apk"
    run(
        t / "aapt2",
        "link",
        "-o",
        base,
        "-I",
        sdk,
        "--manifest",
        "android/AndroidManifest.xml",
        "-A",
        ASSETS,
        stage / "res.zip",
    )
    run(
        "java",
        "-m",
        "jdk.compiler/com.sun.tools.javac.Main",
        "-source",
        "8",
        "-target",
        "8",
        "-bootclasspath",
        f"{sdk}:{t}/core-lambda-stubs.jar",
        "-classpath",
        os.pathsep.join(map(str, libraries)),
        "-d",
        classes,
        *Path("android").glob("*.java"),
    )
    archive(classes, stage / "classes.jar")
    run(
        t / "d8",
        "--min-api",
        "28",
        "--release",
        "--lib",
        sdk,
        "--output",
        stage,
        stage / "classes.jar",
        *libraries,
    )
    with ZipFile(base, "a", ZIP_DEFLATED) as z:
        z.write(stage / "classes.dex", "classes.dex")
        z.write(dex, "classes2.dex")
        from bundle_engine import bundle

        bundle(z, BUILD / "engine")
    aligned = stage / "aligned.apk"
    run(t / "zipalign", "-P", "16", "4", base, aligned)
    key = BUILD / "personal.p12"
    password = BUILD / "key.pass"
    if not password.exists() and not key.exists():
        password.touch(mode=0o600)
        password.write_text(secrets.token_hex(32))
    env = {**os.environ, "HUB_PASSWORD": password.read_text().strip()}
    if not key.exists():
        run(
            "keytool",
            "-genkeypair",
            "-keystore",
            key,
            "-alias",
            "hub",
            "-storepass:env",
            "HUB_PASSWORD",
            "-storetype",
            "PKCS12",
            "-keyalg",
            "RSA",
            "-keysize",
            "3072",
            "-validity",
            "10000",
            "-dname",
            "CN=GPT Hub Media Personal",
            env=env,
        )
        key.chmod(0o600)
    apk = OUT / "GPT-Hub-5.2.29.apk"
    run(
        t / "apksigner",
        "sign",
        "--ks",
        key,
        "--ks-pass",
        "env:HUB_PASSWORD",
        "--v4-signing-enabled",
        "false",
        "--out",
        apk,
        aligned,
        env=env,
    )
    run(t / "apksigner", "verify", "--verbose", "--print-certs", apk)
    run(t / "zipalign", "-c", "-P", "16", "4", apk)


def windows():
    from PIL import Image

    mono = TOOLS / "mono"
    runtime = mono / "usr/lib/mono/4.5"
    refs = TOOLS / "refs/build/.NETFramework/v4.6.2"
    env = {
        **os.environ,
        "MONO_CFG_DIR": str(mono / "etc"),
        "MONO_PATH": str(runtime),
        "LD_LIBRARY_PATH": str(mono / "usr/lib"),
    }
    stage = BUILD / "windows"
    fresh(stage)
    shutil.copytree(ASSETS, stage / "assets")
    webzip = TOOLS / "web.zip"
    if (
        hashlib.sha256(webzip.read_bytes()).hexdigest()
        != "d035807b2aaba871e8c014759626f566e96934e6ce6f0587056ee81d5228c373"
    ):
        raise ValueError("Expected Microsoft.Web.WebView2 1.0.3405.78")
    webrefs = ["Microsoft.Web.WebView2.Core.dll", "Microsoft.Web.WebView2.WinForms.dll"]
    with ZipFile(webzip) as z:
        for lib in ["lib/net462/" + x for x in webrefs] + [
            "runtimes/win-x64/native/WebView2Loader.dll",
            "LICENSE.txt",
        ]:
            (stage / Path(lib).name).write_bytes(z.read(lib))
    Image.open(ASSETS / "icon.png").save(
        BUILD / "hub.ico", sizes=[(n, n) for n in (16, 32, 48, 64, 128)]
    )

    def compile_cs(source, out, libraries, *extra):
        references = [
            refs / (name + ".dll")
            for name in (
                "mscorlib",
                "System",
                "System.Core",
                "System.Windows.Forms",
                "System.Drawing",
            )
        ]
        run(
            mono / "usr/bin/mono",
            runtime / "mcs.exe",
            "-noconfig",
            "-nostdlib",
            "-target:winexe",
            "-platform:x64",
            "-optimize+",
            "-win32icon:.build/hub.ico",
            "-out:" + str(out),
            *["-r:" + str(r) for r in references + libraries],
            *extra,
            source,
            env=env,
        )

    compile_cs("windows/Media.cs", stage / "Media.exe", [stage / x for x in webrefs])
    archive(stage, BUILD / "payload.zip")
    compile_cs(
        "windows/Launcher.cs",
        OUT / (NAME + ".exe"),
        [
            refs / "System.IO.Compression.dll",
            refs / "System.IO.Compression.FileSystem.dll",
        ],
        "-resource:.build/payload.zip,media.zip",
    )


if __name__ == "__main__":
    args = argparse.ArgumentParser()
    args.add_argument(
        "target",
        choices=["all", "web", "android", "windows", "hub"],
        default="all",
        nargs="?",
    )
    target = args.parse_args().target
    OUT.mkdir(parents=True, exist_ok=True)
    web()
    if target in ("all", "hub"):
        hub()
    if target in ("all", "windows"):
        windows()
    if target in ("all", "android"):
        android()

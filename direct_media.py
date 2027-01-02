"""Run packaged extractors without a local proxy or inbound socket."""

import ipaddress
import os
import runpy
import sys
from pathlib import PureWindowsPath


def program_name(executable, command):
    # CreateProcess often receives a null application name and a single
    # command line. Inspect its first field without reinterpreting arguments.
    if executable is None:
        if isinstance(command, (list, tuple)):
            executable = command[0]
        else:
            line = os.fsdecode(command).lstrip()
            executable = (
                line[1:].partition('"')[0]
                if line.startswith('"')
                else line.split(None, 1)[0]
            )
    return PureWindowsPath(os.fsdecode(executable)).stem.casefold()


def guard(event, args):
    if event == "socket.bind":
        raise PermissionError("Listening sockets are disabled.")
    if event == "socket.connect":
        host, port, *_ = args[1]
        address = ipaddress.ip_address(host)
        if (
            port not in (80, 443)
            or not address.is_global
            or address.is_multicast
            or address.is_reserved
        ):
            raise PermissionError("Public web destinations only.")
    if event == "subprocess.Popen" and program_name(*args[:2]) in ("ffmpeg", "ffprobe"):
        # Allow local media processing. Keep remote transfers in the checked transport.
        argv = str(args[1]).lower()
        if "://" in argv.replace("file://", ""):
            raise PermissionError("Use the native media transport.")


if __name__ == "__main__":
    module = sys.argv.pop(1)
    assert module in ("yt_dlp", "gallery_dl")
    for k in list(os.environ):
        if k.lower().endswith("_proxy"):
            del os.environ[k]
    sys.addaudithook(guard)
    if module == "yt_dlp":
        from core.video_options import activate, fit

        cap = 0
        if sys.argv[1:2] == ["--hub-fit"]:
            del sys.argv[1]
            cap = int(sys.argv.pop(1))
        if sys.argv[1:2] == ["--hub-update"]:
            del sys.argv[1]
            activate(sys.argv.pop(1))
        if cap:
            from yt_dlp import YoutubeDL

            init = YoutubeDL.__init__

            def limited(self, *args, **kwargs):
                init(self, *args, **kwargs)
                if self.format_selector:
                    self.format_selector = fit(self.format_selector, cap)

            YoutubeDL.__init__ = limited
    if (
        module == "yt_dlp"
        and len(sys.argv) > 2
        and sys.argv[-2] == "--"
        and "pornhub." in sys.argv[-1]
    ):
        from core.public_video import bind_page

        bind_page(sys.argv[-1])
    if module == "yt_dlp":
        from core.public_video import enable_share_links

        enable_share_links()
    runpy.run_module(module, run_name="__main__", alter_sys=True)

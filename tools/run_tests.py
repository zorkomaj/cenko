"""Run the JavaScript tests in headless Chrome: py tools/run_tests.py"""

import functools
import html
import os
import re
import subprocess
import sys
import tempfile
import threading
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CHROME = os.environ.get("CHROME", r"C:\Program Files\Google\Chrome\Application\chrome.exe")


class Handler(SimpleHTTPRequestHandler):
    # Set here because the Windows registry can give .js a type that modules reject.
    extensions_map = {**SimpleHTTPRequestHandler.extensions_map, ".js": "text/javascript"}

    def log_message(self, format, *args):
        pass


class Server(ThreadingHTTPServer):
    def handle_error(self, request, client_address):
        # Chrome may drop connections when it exits.
        if not isinstance(sys.exc_info()[1], ConnectionError):
            super().handle_error(request, client_address)


def dump_dom(url):
    with tempfile.TemporaryDirectory(prefix="cenko-chrome-", ignore_cleanup_errors=True) as profile:
        done = subprocess.run(
            [
                CHROME,
                "--headless=new",
                "--disable-gpu",
                "--no-first-run",
                "--disable-extensions",
                f"--user-data-dir={profile}",
                "--virtual-time-budget=30000",
                "--dump-dom",
                url,
            ],
            capture_output=True,
            encoding="utf-8",
            errors="replace",
            timeout=90,
        )
    return done.stdout


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    server = Server(("127.0.0.1", 0), functools.partial(Handler, directory=str(ROOT)))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        dom = dump_dom(f"http://127.0.0.1:{server.server_port}/tests/test.html")
    except (OSError, subprocess.TimeoutExpired) as error:
        print(f"Could not run Chrome: {error}")
        return 1
    finally:
        server.shutdown()
        server.server_close()

    out = re.search(r'<pre id="out">(.*?)</pre>', dom, re.DOTALL)
    result = re.search(r'<body[^>]*\bdata-result="(\w+)"', dom)
    if out:
        print(html.unescape(out.group(1)).rstrip())
    if not result:
        print("The test page did not finish.")
        return 1
    return 0 if result.group(1) == "pass" else 1


if __name__ == "__main__":
    sys.exit(main())

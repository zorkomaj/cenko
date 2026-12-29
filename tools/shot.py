"""Save a screenshot of a page of the site: py tools/shot.py <url-path> <out.png> [width height]"""

import functools
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

from run_tests import CHROME, ROOT, Handler, Server


def shoot(url, out, width, height):
    with tempfile.TemporaryDirectory(prefix="cenko-chrome-", ignore_cleanup_errors=True) as profile:
        subprocess.run(
            [
                CHROME,
                "--headless=new",
                "--disable-gpu",
                "--no-first-run",
                "--disable-extensions",
                "--hide-scrollbars",
                f"--user-data-dir={profile}",
                f"--window-size={width},{height}",
                "--virtual-time-budget=3000",
                f"--screenshot={out}",
                url,
            ],
            capture_output=True,
            timeout=60,
        )


def main():
    if len(sys.argv) not in (3, 5):
        print(__doc__)
        return 2
    path = sys.argv[1].lstrip("/")
    out = Path(sys.argv[2]).resolve()
    # Chrome does not open a window narrower than 500.
    width, height = map(int, sys.argv[3:]) if len(sys.argv) == 5 else (500, 900)

    out.unlink(missing_ok=True)
    server = Server(("127.0.0.1", 0), functools.partial(Handler, directory=str(ROOT)))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        shoot(f"http://127.0.0.1:{server.server_port}/{path}", out, width, height)
    except (OSError, subprocess.TimeoutExpired) as error:
        print(f"Could not run Chrome: {error}")
        return 1
    finally:
        server.shutdown()
        server.server_close()

    if not out.exists():
        print("Chrome saved no picture.")
        return 1
    print(out)
    return 0


if __name__ == "__main__":
    sys.exit(main())

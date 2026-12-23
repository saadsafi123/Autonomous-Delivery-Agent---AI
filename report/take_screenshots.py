"""Take every picture of the dashboard again (README, report, docs) with one command:

    python report/take_screenshots.py            the dashboard pages -> report/screenshots/   (about 2 minutes, needs Google Chrome)
    python report/take_screenshots.py risk plan  only these pictures
    python report/take_screenshots.py --city     the drawn city behind the maps of the Python figures -> src/project/art/  (only after the drawing changed)

It starts the dashboard and a hidden Chrome of its own, opens each page by its link, jumps to an interesting moment and stops both again.
Run it after a change of the dashboard, then rebuild the report with `python report/build_report.py`.
"""
from __future__ import annotations

import asyncio
import base64
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import websockets  # noqa: E402  (comes with streamlit's own requirements)
from PIL import Image  # noqa: E402

from src import config as C  # noqa: E402

SHOTS, ART = ROOT / "report" / "screenshots", ROOT / "src" / "project" / "art"
APP_PORT, CHROME_PORT = 8765, 9765
CHROME = [r"C:\Program Files\Google\Chrome\Application\chrome.exe", r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe", "google-chrome", "chromium", "chrome"]
READY = "document.querySelector('[data-testid=stApp]')?.getAttribute('data-test-script-state') === 'notRunning' && !document.querySelector('.wait') && document.querySelectorAll('[role=tab]').length > 0"
# file name, link, JavaScript for the map page (the moment to show), button on the page to press first, window (width, height, sharpness), only the map?
PAGES = [
    ("live_day", "", "go(D.slot * 4.35)", None, (1280, 720, 1.25), False),
    ("plan", "page=Schedule %26 routes", "go(D.slot * 2.2)", None, (1280, 720, 1.25), False),
    ("timetable", "page=Schedule %26 routes", None, "Timetable", (1280, 720, 1.25), False),
    ("risk", "page=Risk&day=1&slot=7", None, None, (1280, 720, 1.25), False),
    ("rival_game", "page=Rival game&game=5", "go(gaveUp)", None, (1280, 720, 1.25), False),
    ("dispatcher", "page=Dispatcher", None, None, (1280, 720, 1.25), False),
    ("report_live_day", "", "go(D.slot * 4.35)", None, (1010, 740, 2), True),                   # narrow windows: the text stays readable in a report column
    ("report_dispatcher", "page=Dispatcher", None, None, (680, 648, 2), False),
    ("report_rival_game", "page=Rival game&game=5", "go(gaveUp - 2)", None, (1000, 740, 2), True),
]


class Browser:
    """A hidden Chrome, steered through its debugging port."""

    async def __aenter__(self):
        exe = next((p for p in CHROME if shutil.which(p) or Path(p).exists()), None)
        if not exe:
            sys.exit("Google Chrome was not found. The saved pictures in report/screenshots/ stay as they are.")
        self.profile = tempfile.mkdtemp()
        self.proc = subprocess.Popen([exe, "--headless=new", f"--remote-debugging-port={CHROME_PORT}", f"--user-data-dir={self.profile}", "--no-first-run", "--hide-scrollbars", "about:blank"],
                                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        tabs = wait_for(f"http://127.0.0.1:{CHROME_PORT}/json", 30)
        self.ws = await websockets.connect(next(t for t in json.loads(tabs) if t["type"] == "page")["webSocketDebuggerUrl"], max_size=None)
        self.n = 0
        return self

    async def __aexit__(self, *_):
        await self.ws.close()
        self.proc.kill()
        self.proc.wait()
        shutil.rmtree(self.profile, ignore_errors=True)

    async def call(self, method, **params):
        self.n += 1
        await self.ws.send(json.dumps({"id": self.n, "method": method, "params": params}))
        while True:
            answer = json.loads(await asyncio.wait_for(self.ws.recv(), 120))
            if answer.get("id") == self.n:
                return answer.get("result", {})

    async def js(self, code):
        r = await self.call("Runtime.evaluate", expression=code, returnByValue=True, awaitPromise=True)
        if "exceptionDetails" in r:
            raise RuntimeError(r["exceptionDetails"].get("exception", {}).get("description", "JavaScript error")[:300])
        return r["result"].get("value")

    async def open(self, url, size=(1280, 720, 1)):
        w, h, sharp = size
        await self.call("Emulation.setDeviceMetricsOverride", width=w, height=h, deviceScaleFactor=sharp, mobile=False)
        await self.call("Page.navigate", url=url)
        await asyncio.sleep(1.5)

    async def until(self, code, seconds=150):
        for _ in range(int(seconds / .4)):
            if await self.js(code):
                return
            await asyncio.sleep(.4)
        raise TimeoutError(f"the page was not ready after {seconds} s")

    async def picture(self):
        return Image.open(io.BytesIO(base64.b64decode((await self.call("Page.captureScreenshot", format="png"))["data"]))).convert("RGB")


def wait_for(url, seconds):
    for _ in range(int(seconds / .3)):
        try:
            return urllib.request.urlopen(url, timeout=2).read()
        except OSError:
            time.sleep(.3)
    sys.exit(f"no answer from {url}")


async def dashboard(only=()):
    server = subprocess.Popen([sys.executable, "-m", "streamlit", "run", str(ROOT / "app" / "control_tower.py"), "--server.port", str(APP_PORT), "--server.headless", "true"],
                              cwd=ROOT, env=dict(os.environ, PYTHONWARNINGS="ignore"), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        wait_for(f"http://localhost:{APP_PORT}/_stcore/health", 60)
        async with Browser() as b:
            for name, link, moment, press, size, only_map in PAGES if not only else [p for p in PAGES if p[0] in only]:
                await b.open(f"http://localhost:{APP_PORT}/?" + link.replace(" ", "%20"), size)
                await b.until(READY)
                if press:
                    await b.js(f"[...document.querySelectorAll('button')].find(x => x.innerText.trim() === '{press}').click()")
                    await asyncio.sleep(6)
                await asyncio.sleep(2)
                if moment:
                    await b.js(f"document.querySelector('iframe').contentWindow.eval({json.dumps(moment)}); 1")
                if only_map:
                    await b.js("document.querySelector('iframe').scrollIntoView({block: 'start'})")
                await asyncio.sleep(2)
                im = await b.picture()
                if only_map:
                    x, y, w, h = await b.js("(r => [r.x, r.y, r.width, r.height])(document.querySelector('iframe').getBoundingClientRect())")
                    im = im.crop(tuple(round(v * size[2]) for v in (x, max(0, y), x + w, y + h)))       # the names are inside every map page
                im.save(SHOTS / f"{name}.png", optimize=True)
                print(f"{name}.png  {im.width} x {im.height}", flush=True)
    finally:
        server.kill()
        server.wait()


async def city():
    """The city as the dashboard draws it, without stations, depot and arrows (the figures add those, because the viva mode can change them)."""
    from src.project import ui_map as M
    data = M._city(C.DEFAULT, False) | {"one_way": [], "stations": [], "start": [-9, -9]}
    page = f"""<script>const D = {json.dumps(data, default=int)}; const N = D.grid.length, S = 48, ROAD = 0, GRASS = 1, MUD = 2, FORD = 3, BLOCKED = -1;
const at = (r, c) => (r < 0 || c < 0 || r >= N || c >= N) ? BLOCKED : D.grid[r][c]; {M.painters()}
const icon = f => {{ const c = document.createElement("canvas"); c.width = c.height = S * 3; const g = c.getContext("2d"); g.scale(3, 3); g.beginPath(); g.roundRect(0, 0, S, S, 6); g.clip(); f(g); return c.toDataURL(); }};
window.OUT = {{city: city.toDataURL(), depot: icon(paintDepot), station: icon(g => {{ paintRoad(g, 0, 0, rng(1, 1)); paintStation(g); }})}};</script>"""
    with tempfile.TemporaryDirectory() as d:
        (Path(d) / "city.html").write_text(page, encoding="utf-8")
        async with Browser() as b:
            await b.open((Path(d) / "city.html").as_uri())
            await b.until("!!window.OUT", 20)
            ART.mkdir(exist_ok=True)
            for name in ("city", "depot", "station"):
                im = Image.open(io.BytesIO(base64.b64decode((await b.js(f"OUT.{name}")).split(",")[1])))
                if name == "city":
                    im.convert("RGB").save(ART / f"city_{C.INSTANCE.instance_id}.jpg", quality=88)
                else:
                    im.save(ART / f"{name}.png", optimize=True)
    print("wrote", *sorted(p.name for p in ART.iterdir()))


if __name__ == "__main__":
    print(C.stamp())
    asyncio.run(city() if "--city" in sys.argv else dashboard(sys.argv[1:]))

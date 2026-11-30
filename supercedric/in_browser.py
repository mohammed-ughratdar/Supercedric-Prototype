"""Launch EspoCRM with the assistant bound to its visible browser tab."""

import asyncio
import json
import os
import shutil
import socket
import sys
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit
from uuid import uuid4

import uvicorn
from playwright.async_api import Error as PlaywrightError, Page, Worker

from supercedric.app import WEB, DemoRuntime, app

EXTENSION = Path(__file__).with_name("extension")
LOOPBACK = "127.0.0.1"


@asynccontextmanager
async def local_server() -> AsyncIterator[tuple[DemoRuntime, str, asyncio.Task]]:
    with socket.socket() as listener:
        listener.bind((LOOPBACK, 0))
        port = listener.getsockname()[1]
        server = uvicorn.Server(uvicorn.Config(app, host=LOOPBACK, port=port, access_log=False))
        task = asyncio.create_task(server.serve(sockets=[listener]))
        try:
            while not server.started:
                if task.done():
                    await task
                    raise RuntimeError("The local Supercedric server could not start.")
                await asyncio.sleep(.05)
            yield app.state.runtime, f"http://{LOOPBACK}:{port}", task
        finally:
            server.should_exit = True
            await task


def build_extension(destination: Path, demo_url: str, api_base: str, session_id: str, bind_token: str) -> None:
    crm = urlsplit(demo_url)
    hostname = crm.hostname
    host = f"[{hostname}]" if hostname and ":" in hostname else hostname
    crm_match = f"{crm.scheme}://{host}/*"
    shutil.copytree(EXTENSION, destination)
    for filename in ("app.js", "voice.js", "microphone.js", "styles.css"):
        shutil.copyfile(WEB / filename, destination / filename)

    manifest = {
        "manifest_version": 3,
        "name": "Supercedric",
        "version": "0.1.0",
        "minimum_chrome_version": "116",
        "permissions": ["sidePanel", "storage"],
        "host_permissions": [crm_match, f"http://{LOOPBACK}/*"],
        "background": {"service_worker": "worker.js"},
        "content_scripts": [{"matches": [crm_match], "js": ["launcher.js"]}],
    }
    config = {
        "apiBase": api_base,
        "sessionId": session_id,
        "bindToken": bind_token,
        "crmOrigin": f"{crm.scheme}://{crm.netloc}",
    }
    (destination / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    (destination / "config.js").write_text(f"globalThis.supercedricPanel = {json.dumps(config)};\n", encoding="utf-8")


@asynccontextmanager
async def open_crm_tab(runtime: DemoRuntime, api_base: str) -> AsyncIterator[tuple[Page, Worker]]:
    with TemporaryDirectory(prefix="supercedric-browser-") as folder:
        root = Path(folder)
        extension = root / "extension"
        session_id, bind_token = uuid4().hex, uuid4().hex
        build_extension(extension, runtime.settings.demo_url, api_base, session_id, bind_token)
        context = await runtime.playwright.chromium.launch_persistent_context(
            root / "profile",
            channel="chromium",
            headless=False,
            chromium_sandbox=os.environ.get("SUPERCEDRIC_CHROMIUM_SANDBOX") == "1",
            locale="en-US",
            no_viewport=True,
            args=[f"--disable-extensions-except={extension}", f"--load-extension={extension}"],
        )
        try:
            worker = context.service_workers[0] if context.service_workers else await context.wait_for_event("serviceworker")
            extension_id = urlsplit(worker.url).netloc
            page = context.pages[0] if context.pages else await context.new_page()
            page.set_default_timeout(15_000)
            await page.goto(f"chrome-extension://{extension_id}/connect.html#{bind_token}", wait_until="domcontentloaded")
            await page.locator('body[data-bound="true"]').wait_for()
            runtime.attach_session(session_id, page)
            await page.goto(runtime.settings.demo_url, wait_until="commit", timeout=30_000)
            await page.get_by_role("button", name="Open Supercedric assistant").wait_for(timeout=30_000)
            yield page, worker
        finally:
            runtime.sessions.pop(session_id, None)
            runtime.attached_session_id = None
            await context.close()


async def run() -> None:
    async with local_server() as (runtime, api_base, server):
        async with open_crm_tab(runtime, api_base) as (page, _):
            print("EspoCRM is ready. Click Supercedric in the lower-right corner to open the assistant.", flush=True)
            closed = asyncio.Event()
            page.once("close", lambda _: closed.set())
            if page.is_closed():
                return
            wait_for_close = asyncio.create_task(closed.wait())
            try:
                await asyncio.wait((wait_for_close, server), return_when=asyncio.FIRST_COMPLETED)
            finally:
                wait_for_close.cancel()
                await asyncio.gather(wait_for_close, return_exceptions=True)


def main() -> int:
    try:
        asyncio.run(run())
    except (PlaywrightError, RuntimeError, OSError) as error:
        print(f"Supercedric stopped. {str(error).splitlines()[0]}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

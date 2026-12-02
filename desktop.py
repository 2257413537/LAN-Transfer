"""Native desktop window and background LAN Transfer server."""

import asyncio
import os
import secrets
import socket
import sys
import threading
from pathlib import Path
from urllib.parse import urlsplit

import webview
from aiohttp import web

import server


class NativeFolderPicker:
    def __init__(self):
        self.selections = {}
        self.lock = threading.Lock()

    def remember(self, path):
        selection = secrets.token_urlsafe(32)
        with self.lock:
            self.selections[selection] = path
        return {"selection": selection, "name": path.name}

    def get(self, selection):
        with self.lock:
            return self.selections.get(selection)

    def discard(self, selection):
        with self.lock:
            self.selections.pop(selection, None)


def storage_directory():
    override = os.environ.get("LAN_TRANSFER_HOME")
    if override:
        return Path(override).expanduser().resolve()
    if not getattr(sys, "frozen", False):
        return server.BASE_DIR
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "LAN Transfer"
    return Path(sys.executable).resolve().parent


def bind_listener():
    listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        try:
            listener.bind((server.HOST, server.PORT))
        except OSError:
            listener.bind((server.HOST, 0))
        listener.setblocking(False)
        return listener
    except OSError:
        listener.close()
        raise


def main():
    storage = storage_directory()
    folder_picker = NativeFolderPicker()
    results = {}
    ready = threading.Event()

    async def serve():
        results["loop"] = asyncio.get_running_loop()
        results["shutdown"] = asyncio.Event()
        with bind_listener() as listener:
            port = listener.getsockname()[1]
            app = server.create_app(
                data_dir=storage / "data", upload_dir=storage / "uploads", port=port,
                native_folder_picker=folder_picker,
            )
            runner = web.AppRunner(app, handler_cancellation=True)
            await runner.setup()
            try:
                await web.SockSite(runner, listener).start()
                results["port"] = port
                ready.set()
                await results["shutdown"].wait()
            finally:
                await runner.cleanup()

    def run_server():
        try:
            asyncio.run(serve())
        except Exception as error:
            results["error"] = error
            ready.set()

    thread = threading.Thread(target=run_server, daemon=True)
    thread.start()
    ready.wait()
    if "error" in results:
        error = results["error"]
        if sys.platform == "darwin":
            from AppKit import NSAlert

            alert = NSAlert.alloc().init()
            alert.setMessageText_("LAN Transfer 无法启动")
            alert.setInformativeText_(str(error))
            alert.runModal()
            return
        raise error

    port = results["port"]
    webview.settings["ALLOW_DOWNLOADS"] = True
    icon = server.BASE_DIR / "public" / "app.ico"
    origin = f"http://localhost:{port}"
    window = webview.create_window(
        "LAN Transfer", url=origin, width=1200, height=800,
        min_size=(800, 600), text_select=True,
    )

    def app_page_open():
        location = urlsplit(window.get_current_url() or "")
        return f"{location.scheme}://{location.netloc}" == origin and location.path in ("", "/")

    def choose_folder():
        if not app_page_open():
            return None
        dialog = webview.FileDialog.FOLDER if hasattr(webview, "FileDialog") else webview.FOLDER_DIALOG
        paths = window.create_file_dialog(dialog)
        if paths and app_page_open():
            return folder_picker.remember(Path(paths[0]))
        return None

    def discard_folder(selection):
        if isinstance(selection, str) and app_page_open():
            folder_picker.discard(selection)

    window.expose(choose_folder, discard_folder)
    try:
        webview.start(
            debug=False, private_mode=False, storage_path=str(storage / "data" / "webview"),
            icon=str(icon) if sys.platform == "win32" and icon.exists() else None,
        )
    finally:
        results["loop"].call_soon_threadsafe(results["shutdown"].set)
        thread.join()


if __name__ == "__main__":
    main()

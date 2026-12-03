"""Native desktop window and background LAN Transfer server."""

import asyncio
import http.client
import json
import logging
import os
import socket
import sys
import threading
import time
import webbrowser
from pathlib import Path
from urllib.parse import urlsplit

import webview
from aiohttp import ClientError, ClientSession, WSServerHandshakeError, web

import server


PROJECT_URL = "https://github.com/2257413537/LAN-Transfer"
ABOUT_LINKS = {
    "repository": PROJECT_URL,
    "releases": f"{PROJECT_URL}/releases",
    "license": f"{PROJECT_URL}/blob/main/LICENSE",
    "qq_platform": "https://q.qq.com/qqbot/openclaw/login.html",
}
LOG = logging.getLogger(__name__)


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


def read_instance(data_dir):
    instance = server.load_json(data_dir / server.INSTANCE_INFO, {})
    if isinstance(instance, dict):
        port, token = instance.get("port"), instance.get("token")
        if type(port) is int and 1 <= port <= 65535 and isinstance(token, str) and len(token) == 43:
            return port, token
    return None


async def connect_to_running_service(data_dir, results, ready, activation):
    deadline = time.monotonic() + 2
    async with ClientSession() as session:
        while ready.is_set() or time.monotonic() < deadline:
            try:
                instance = read_instance(data_dir)
                if instance and results.get("port", instance[0]) == instance[0]:
                    port, token = instance
                    connect = session.ws_connect(
                        f"http://127.0.0.1:{port}{server.ACTIVATION_PATH}", heartbeat=10,
                        headers={server.ACTIVATION_HEADER: token},
                    )
                    socket = await asyncio.wait_for(connect, 0.6)
                    async with socket:
                        results["port"] = port
                        results["attached"] = True
                        ready.set()
                        async for message in socket:
                            if message.type == web.WSMsgType.TEXT and message.json().get("action") == "focus":
                                activation.set()
            except WSServerHandshakeError as error:
                if error.status == 409:
                    if not ready.is_set():
                        results["activated"] = True
                        ready.set()
                    return
            except (OSError, ValueError, ClientError, asyncio.TimeoutError):
                pass
            await asyncio.sleep(0.2)
    raise server.InstanceAlreadyRunning("已有实例正在使用此数据目录。若它是旧版，请退出或更新旧版后重试。")


def local_instance_request(data_dir, port, method, route, data=None):
    instance = read_instance(data_dir)
    if not instance or instance[0] != port:
        raise RuntimeError("LAN Transfer 服务尚未就绪")
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=3)
    try:
        connection.request(
            method, route, body=json.dumps(data) if data is not None else None,
            headers={server.ACTIVATION_HEADER: instance[1], "Content-Type": "application/json"},
        )
        response = connection.getresponse()
        if response.status == 200:
            return json.load(response)
        if response.status not in (202, 204):
            detail = response.read(512).decode("utf-8", errors="replace")
            raise RuntimeError(detail or "无法连接到 LAN Transfer 服务")
        return None
    finally:
        connection.close()


def folder_selection(data_dir, port, method, data):
    return local_instance_request(data_dir, port, method, server.FOLDER_SELECTION_PATH, data)


def stop_attached_service(data_dir, port):
    if read_instance(data_dir) is None:
        return
    try:
        local_instance_request(data_dir, port, "POST", server.SHUTDOWN_PATH)
    except RuntimeError as error:
        raise RuntimeError("请通过启动此后台服务的终端或服务管理工具停止它。") from error
    deadline = time.monotonic() + 8
    while time.monotonic() < deadline:
        if read_instance(data_dir) is None:
            return
        time.sleep(0.1)
    raise RuntimeError("仍有后台服务在运行。若由服务管理工具自动重启，请在那里停止它。")


def show_startup_error(message):
    if sys.platform == "darwin":
        from AppKit import NSAlert

        alert = NSAlert.alloc().init()
        alert.setMessageText_("LAN Transfer 无法启动")
        alert.setInformativeText_(message)
        alert.runModal()
    elif sys.platform == "win32":
        import ctypes

        ctypes.windll.user32.MessageBoxW(None, message, "LAN Transfer 无法启动", 0x10)
    else:
        raise SystemExit(message)


def main():
    storage = storage_directory()
    data_dir = storage / "data"
    results = {}
    ready = threading.Event()
    activation = threading.Event()
    closing = threading.Event()

    def wake_window():
        if closing.is_set():
            return False
        activation.set()
        return True

    async def run_owned_service():
        with bind_listener() as listener:
            port = listener.getsockname()[1]
            app = server.create_app(
                data_dir=data_dir, upload_dir=storage / "uploads", port=port,
                activate_window=wake_window,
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

    async def run_attached_window():
        connected = asyncio.create_task(connect_to_running_service(data_dir, results, ready, activation))
        shutdown = asyncio.create_task(results["shutdown"].wait())
        try:
            done, _ = await asyncio.wait((connected, shutdown), return_when=asyncio.FIRST_COMPLETED)
            if connected in done:
                await connected
                if not results.get("activated"):
                    await shutdown
        finally:
            for task in (connected, shutdown):
                task.cancel()
            await asyncio.gather(connected, shutdown, return_exceptions=True)

    async def serve():
        results["loop"] = asyncio.get_running_loop()
        results["shutdown"] = asyncio.Event()
        try:
            await run_owned_service()
        except server.InstanceAlreadyRunning:
            try:
                await run_attached_window()
            except server.InstanceAlreadyRunning as error:
                # The previous desktop instance may have shut down while we were connecting.
                try:
                    await run_owned_service()
                except server.InstanceAlreadyRunning:
                    raise error from None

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
        show_startup_error(str(results["error"]))
        return
    if results.get("activated"):
        return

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
            return folder_selection(data_dir, port, "POST", {"path": str(paths[0])})
        return None

    def discard_folder(selection):
        if isinstance(selection, str) and app_page_open():
            folder_selection(data_dir, port, "DELETE", {"selection": selection})

    def open_about_link(key):
        if isinstance(key, str) and key in ABOUT_LINKS and app_page_open():
            if not webbrowser.open(ABOUT_LINKS[key]):
                raise RuntimeError("无法打开浏览器")

    window.expose(choose_folder, discard_folder, open_about_link)
    window.events.closed += closing.set
    minimized = threading.Event()
    window.events.minimized += minimized.set
    window.events.restored += minimized.clear

    def show_window():
        if minimized.is_set():
            window.restore()
        window.show()

    focus = show_window
    setup_window = None
    if sys.platform == "darwin":
        from PyObjCTools import AppHelper

        from mac_lifecycle import MacLifecycle

        menu_drops = []
        menu_drops_lock = threading.Lock()
        drop_errors = 0

        def take_menu_drops():
            if not app_page_open():
                return None
            nonlocal drop_errors
            with menu_drops_lock:
                items = menu_drops.copy()
                menu_drops.clear()
                failed, drop_errors = drop_errors, 0
            return {"items": items, "failed": failed}

        def stage_files(paths):
            def register():
                nonlocal drop_errors
                items = []
                for path in paths:
                    try:
                        items.append(folder_selection(data_dir, port, "POST", {"path": path, "kind": "file"}))
                    except (OSError, ValueError, RuntimeError, http.client.HTTPException):
                        LOG.warning("Could not stage one dragged file")
                with menu_drops_lock:
                    menu_drops.extend(items)
                    drop_errors += len(paths) - len(items)
                if app_page_open():
                    window.evaluate_js("document.dispatchEvent(new Event('lan-transfer-menu-drop'))")

            threading.Thread(target=register, daemon=True).start()

        stop_external = None
        if results.get("attached"):
            def stop_external():
                stop_attached_service(data_dir, port)

        lifecycle = MacLifecycle(
            window, data_dir / "desktop-settings.json",
            show_window=show_window, begin_shutdown=closing.set, stop_external_service=stop_external,
            stage_files=stage_files,
        )
        setup_window = lifecycle.install_status_item

        def get_quit_behavior():
            if app_page_open():
                return lifecycle.get_quit_behavior()
            raise RuntimeError("无法访问退出设置")

        def set_quit_behavior(value):
            if not app_page_open():
                raise RuntimeError("无法访问退出设置")
            lifecycle.set_quit_behavior(value)

        def focus():
            AppHelper.callAfter(lifecycle.reveal)

        window.expose(get_quit_behavior, set_quit_behavior, take_menu_drops)
        window.events.closing += lifecycle.request_close

    def focus_on_request():
        if setup_window is not None and window.events.shown.wait(20):
            AppHelper.callAfter(setup_window)
        while activation.wait():
            activation.clear()
            if closing.is_set():
                return
            focus()

    try:
        webview.start(
            focus_on_request,
            debug=False, private_mode=False, storage_path=str(data_dir / "webview"),
            icon=str(icon) if sys.platform == "win32" and icon.exists() else None,
        )
    finally:
        closing.set()
        activation.set()
        results["loop"].call_soon_threadsafe(results["shutdown"].set)
        thread.join()


if __name__ == "__main__":
    main()

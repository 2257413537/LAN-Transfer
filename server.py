import asyncio
import base64
import errno
import hashlib
import hmac
import io
import ipaddress
import json
import logging
import os
import re
import secrets
import signal
import socket
import stat
import tempfile
import threading
import time
import unicodedata
import uuid
import zipfile
from datetime import datetime
from pathlib import Path
from urllib.parse import quote, unquote, urlsplit

import qrcode
from aiohttp import web
from aiohttp.multipart import BodyPartReader

from qq_bot import CONFIG_NAME as QQ_CONFIG_NAME, MAX_QQ_SEND_SIZE, QQInbox

HOST = "0.0.0.0"
PORT = 8080
BASE_DIR = Path(__file__).resolve().parent
MAX_UPLOADS = 4
UPLOAD_CHUNK_SIZE = 64 * 1024
PAIRING_SECONDS = 300
SESSION_COOKIE = "lan_transfer_session"
INSTANCE_INFO = ".instance.json"
ACTIVATION_PATH = "/api/local/activate"
ACTIVATION_HEADER = "X-LAN-Transfer-Instance"
FOLDER_SELECTION_PATH = "/api/local/folder-selection"
SHUTDOWN_PATH = "/api/local/shutdown"
FILE_ID = re.compile(r"[0-9a-f]{12}|[0-9a-f]{32}")
UPLOAD_ID = re.compile(r"[0-9a-f]{32}")
MANAGED_FILE = re.compile(r"[0-9a-f]{32}\.(blob|part)")
WINDOWS_DEVICE_NAME = re.compile(
    r"CON|PRN|AUX|NUL|(?:COM|LPT)[0-9¹²³]", re.IGNORECASE,
)
PREVIEW_TYPES = {
    ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
    ".gif": "image/gif", ".webp": "image/webp", ".bmp": "image/bmp",
    ".ico": "image/x-icon",
}
LOG = logging.getLogger(__name__)
QQ_INBOX = "qq-inbox"
QQ_NAME = "QQ 收件箱"


class InstanceAlreadyRunning(RuntimeError):
    pass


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


def detect_lan_ip():
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.connect(("8.8.8.8", 80))
            return sock.getsockname()[0]
    except OSError:
        return "127.0.0.1"


def load_json(path, default):
    if not path.exists():
        return default
    with path.open(encoding="utf-8") as file:
        return json.load(file)


def save_json(path, data):
    temp_path = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=path.parent, delete=False
        ) as file:
            temp_path = Path(file.name)
            json.dump(data, file, ensure_ascii=False, indent=2)
            file.flush()
            os.fsync(file.fileno())
        temp_path.replace(path)
    finally:
        if temp_path:
            temp_path.unlink(missing_ok=True)


def digest(secret):
    return hashlib.sha256(secret.encode()).hexdigest()


def device_type(user_agent):
    user_agent = user_agent.lower()
    for keys, kind, name, icon in (
        (("ipad",), "ipad", "iPad", "tablet_mac"),
        (("iphone", "ipod"), "ios", "iPhone", "phone_iphone"),
        (("android",), "android", "Android", "phone_android"),
        (("macintosh", "mac os"), "mac", "Mac", "laptop"),
        (("windows",), "windows", "Windows PC", "laptop"),
        (("linux",), "linux", "Linux PC", "laptop"),
    ):
        if any(key in user_agent for key in keys):
            return kind, name, icon
    return "unknown", "Device", "devices"


def can_read(entry, device_id, host=False):
    if entry.get("to_id") == QQ_INBOX:
        return host
    return entry.get("to_id", "all") == "all" or device_id in (
        entry["from_id"], entry.get("to_id")
    )


def can_delete(entry, device_id, host):
    if entry.get("to_id") == QQ_INBOX:
        return host
    return entry["from_id"] == device_id or (host and entry.get("to_id", "all") == "all")


class TransferState:
    def __init__(self, data_dir, upload_dir, static_dir, port, lan_ip):
        self.upload_dir = upload_dir.resolve()
        self.static_dir = static_dir
        self.port = port
        self.lan_ip = lan_ip
        self.messages_file = data_dir / "messages.json"
        self.devices_file = data_dir / "devices.json"
        data_dir.mkdir(parents=True, exist_ok=True)
        self.upload_dir.mkdir(parents=True, exist_ok=True)
        self.history = load_json(self.messages_file, [])
        self.devices = load_json(self.devices_file, {})
        self.sessions = {
            device["session_digest"]: device_id
            for device_id, device in self.devices.items()
            if "session_digest" in device
        }
        self.files = {
            entry["id"]: entry for entry in self.history if entry["type"] == "file"
        }
        self.connections = {}
        self.host_sockets = set()
        self.qq_inbox = None
        self.qq_uploads = set()
        self.code = ""
        self.code_expires = 0
        self.active_uploads = set()
        self.activation_token = secrets.token_urlsafe(32)
        self.desktop_socket = None
        self.collect_orphans()

    def collect_orphans(self):
        referenced = {entry["content"] for entry in self.files.values()}
        for path in self.upload_dir.iterdir():
            if path.is_symlink() or not path.is_file():
                continue
            if MANAGED_FILE.fullmatch(path.name) and path.name not in referenced:
                self.remove_upload(path)

    def pairing_code(self):
        now = time.monotonic()
        if now >= self.code_expires:
            self.code = f"{secrets.randbelow(100_000_000):08d}"
            self.code_expires = now + PAIRING_SECONDS
        return self.code

    def current_device(self, request):
        secret = request.cookies.get(SESSION_COOKIE, "")
        if len(secret) != 43:
            return None
        return self.sessions.get(digest(secret))

    def create_device(self, user_agent, legacy_id=None, host=False):
        secret = secrets.token_urlsafe(32)
        session_digest = digest(secret)
        legacy = self.devices.get(legacy_id) if legacy_id else None
        if host and legacy and "session_digest" not in legacy:
            device_id = legacy_id
            device = {**legacy, "session_digest": session_digest}
        else:
            device_id = uuid.uuid4().hex
            kind, base, icon = device_type(user_agent)
            name = base
            names = {device["name"] for device in self.devices.values()}
            number = 2
            while name in names:
                name = f"{base} ({number})"
                number += 1
            device = {
                "id": device_id, "name": name, "type": kind, "icon": icon,
                "session_digest": session_digest,
            }
        devices = {**self.devices, device_id: device}
        save_json(self.devices_file, devices)
        self.devices = devices
        self.sessions[session_digest] = device_id
        return device_id, secret

    def public_device(self, device_id):
        device = self.devices[device_id]
        return {
            **{key: device[key] for key in ("id", "name", "type", "icon")},
            "online": bool(self.connections.get(device_id)),
        }

    def append_message(self, entry):
        history = [*self.history, entry]
        save_json(self.messages_file, history)
        self.history = history
        if entry["type"] == "file":
            self.files[entry["id"]] = entry

    def remove_messages(self, entries):
        ids = {entry["id"] for entry in entries}
        history = [entry for entry in self.history if entry["id"] not in ids]
        save_json(self.messages_file, history)
        self.history = history
        for entry in entries:
            if entry["type"] != "file":
                continue
            self.files.pop(entry["id"], None)
            path = self.file_path(entry)
            if path:
                self.remove_upload(path)

    def file_path(self, entry):
        name = entry["content"]
        if not isinstance(name, str) or not name or "/" in name or "\\" in name:
            return None
        path = self.upload_dir / name
        if path.is_symlink() or not path.is_file():
            return None
        return path

    def remove_upload(self, path):
        try:
            path.unlink(missing_ok=True)
        except OSError:
            LOG.exception("Could not remove upload %s", path)

    async def send_to(self, payload, device_ids=None):
        # Take a snapshot because sockets can connect or disconnect during sends.
        recipients = [
            ws for device_id, sockets in self.connections.items()
            if device_ids is None or device_id in device_ids
            for ws in sockets
        ]
        if recipients:
            await asyncio.gather(*(send_event(ws, payload) for ws in recipients))

    async def publish_message(self, entry):
        if entry["to_id"] == QQ_INBOX:
            await self.send_to_host({"action": "new_message", "message": public_message(entry)})
            return
        recipients = None if entry["to_id"] == "all" else {entry["from_id"], entry["to_id"]}
        await self.send_to({"action": "new_message", "message": public_message(entry)}, recipients)

    async def send_to_host(self, payload):
        await asyncio.gather(*(send_event(ws, payload) for ws in self.host_sockets))

    def qq_device(self):
        if self.qq_inbox or any(entry.get("to_id") == QQ_INBOX for entry in self.history):
            status = self.qq_inbox.status() if self.qq_inbox else {"online": False, "enabled": False}
            return {"id": QQ_INBOX, "name": QQ_NAME, "type": "qq", "icon": "devices", **status}
        return None


STATE = web.AppKey("transfer_state", TransferState)
NATIVE_FOLDER_PICKER = web.AppKey("native_folder_picker")
QQ_CONFIGURE = web.AppKey("qq_configure")


def public_message(entry):
    if entry["type"] != "file":
        return entry
    message = {key: value for key, value in entry.items() if key != "content"}
    message["preview"] = Path(entry.get("filename") or "").suffix.lower() in PREVIEW_TYPES
    return message


async def send_event(ws, payload):
    try:
        await asyncio.wait_for(ws.send_json(payload), timeout=5)
    except (ConnectionError, asyncio.TimeoutError):
        await ws.close()


def is_loopback(value):
    if value == "localhost":
        return True
    try:
        address = ipaddress.ip_address(value or "")
        return address.is_loopback or (
            isinstance(address, ipaddress.IPv6Address)
            and address.ipv4_mapped is not None
            and address.ipv4_mapped.is_loopback
        )
    except ValueError:
        return False


def is_host(request):
    return is_loopback(request.remote) and is_loopback(urlsplit(f"//{request.host}").hostname)


@web.middleware
async def protect_request(request, handler):
    # The app is addressed by its LAN IP or localhost. Arbitrary hostname
    # aliases would allow a browser to rebind a foreign origin to the LAN.
    try:
        authority = urlsplit(f"//{request.host}")
        host = authority.hostname
        if authority.netloc != request.host or authority.username is not None:
            raise ValueError
        if host != "localhost":
            ipaddress.ip_address(host or "")
        if authority.port is not None and not 1 <= authority.port <= 65535:
            raise ValueError
    except ValueError:
        raise web.HTTPForbidden(text="Use the LAN IP address or localhost")
    origin = request.headers.get("Origin")
    if (request.method not in ("GET", "HEAD") or request.path == "/ws") and origin:
        if origin != f"{request.scheme}://{request.host}":
            raise web.HTTPForbidden(text="Origin denied")
    response = await handler(request)
    response.headers.setdefault("Cache-Control", "no-store")
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("Cross-Origin-Resource-Policy", "same-origin")
    return response


async def session_handler(request):
    state = request.app[STATE]
    if state.current_device(request):
        return web.json_response({"ok": True})
    try:
        data = await request.clone(client_max_size=8192).json()
    except ValueError:
        raise web.HTTPBadRequest(text="Invalid session request")
    if not isinstance(data, dict):
        raise web.HTTPBadRequest(text="Invalid session request")
    host = is_host(request)
    if not host:
        code = data.get("code", "")
        if not isinstance(code, str) or not re.fullmatch(r"[0-9]{8}", code):
            raise web.HTTPForbidden(text="Pairing code required")
        if time.monotonic() >= state.code_expires or not hmac.compare_digest(code, state.code):
            raise web.HTTPForbidden(text="Pairing code is invalid or expired")
    legacy_id = data.get("legacy_id")
    if not isinstance(legacy_id, str):
        legacy_id = None
    _, secret = state.create_device(request.headers.get("User-Agent", ""), legacy_id, host)
    if not host:
        state.code_expires = 0
    response = web.json_response({"ok": True})
    response.set_cookie(
        SESSION_COOKIE, secret, httponly=True, samesite="Strict",
        secure=request.secure, max_age=365 * 24 * 60 * 60,
    )
    return response


def require_device(request):
    device_id = request.app[STATE].current_device(request)
    if device_id is None:
        raise web.HTTPUnauthorized(text="Pair with this host first")
    return device_id


async def qq_setup_handler(request):
    if not is_host(request):
        raise web.HTTPForbidden(text="请在运行 LAN Transfer 的电脑上连接 QQ")
    require_device(request)
    if request.method == "POST":
        try:
            data = await request.clone(client_max_size=4096).json()
        except ValueError:
            raise web.HTTPBadRequest(text="QQ 凭证格式无效") from None
        if not isinstance(data, dict):
            raise web.HTTPBadRequest(text="QQ 凭证格式无效")
        app_id = data.get("app_id")
        secret = data.get("app_secret")
        if not isinstance(app_id, str) or not re.fullmatch(r"[0-9]{1,32}", app_id.strip()):
            raise web.HTTPBadRequest(text="AppID 应为 QQ 开放平台显示的数字")
        if not isinstance(secret, str) or not re.fullmatch(r"[^\s]{1,256}", secret.strip()):
            raise web.HTTPBadRequest(text="请粘贴 QQ 开放平台复制的 AppSecret")
        await request.app[QQ_CONFIGURE](app_id.strip(), secret.strip())
    return web.json_response({"inbox": request.app[STATE].qq_device()})


def require_target(state, target):
    if not isinstance(target, str) or (target != "all" and target not in state.devices):
        raise ValueError("Unknown recipient")
    return target


def new_message(state, device_id, target, kind, content, **details):
    return {
        "id": details.pop("id", uuid.uuid4().hex),
        "from_id": device_id, "to_id": target, "type": kind, "content": content,
        "from_name": QQ_NAME if device_id == QQ_INBOX else state.devices[device_id]["name"],
        "filename": None, "size": None, "timestamp": datetime.now().astimezone().isoformat(),
        **details,
    }


async def delete_messages(state, ws, device_id, host, ids):
    if not isinstance(ids, list) or not 1 <= len(ids) <= 1000 or any(
        not isinstance(item, str) or not FILE_ID.fullmatch(item) for item in ids
    ):
        raise ValueError("Invalid message selection")
    selected = set(ids)
    entries = [entry for entry in state.history if entry["id"] in selected]
    if any(not can_delete(entry, device_id, host) for entry in entries):
        raise ValueError("You can only delete your own messages. The host can also delete shared messages.")
    state.remove_messages(entries)
    removed = {}
    inbox_ids = []
    for entry in entries:
        target = entry.get("to_id", "all")
        if target == QQ_INBOX:
            inbox_ids.append(entry["id"])
            continue
        recipients = None if target == "all" else frozenset((entry["from_id"], target))
        removed.setdefault(recipients, []).append(entry["id"])
    for recipients, ids_removed in removed.items():
        await state.send_to({"action": "messages_deleted", "ids": ids_removed}, recipients)
    if inbox_ids:
        await state.send_to_host({"action": "messages_deleted", "ids": inbox_ids})
    await send_event(ws, {"action": "delete_confirmed", "ids": ids})


async def delete_device(state, request, current, target):
    if not is_host(request) or not isinstance(target, str) or target == current or target not in state.devices:
        raise ValueError("Only the host can remove other devices")
    if state.connections.get(target):
        raise ValueError("Only offline devices can be removed")
    devices = state.devices.copy()
    removed = devices.pop(target)
    save_json(state.devices_file, devices)
    state.devices = devices
    state.sessions.pop(removed.get("session_digest"), None)
    await state.send_to({"action": "device_deleted", "device_id": target})


async def ws_handler(request):
    device_id = require_device(request)
    state = request.app[STATE]
    host = is_host(request)
    ws = web.WebSocketResponse(max_msg_size=128 * 1024, heartbeat=25)
    await ws.prepare(request)
    if state.current_device(request) != device_id:
        await ws.close(code=1008)
        return ws
    sockets = state.connections.setdefault(device_id, set())
    was_online = bool(sockets)
    sockets.add(ws)
    if host:
        state.host_sockets.add(ws)
    try:
        devices = [state.public_device(key) for key in state.devices]
        if host and (inbox := state.qq_device()):
            devices.append(inbox)
        await send_event(ws, {
            "action": "registered", "device_id": device_id, "host": host,
            "devices": devices,
            "history": [
                public_message(entry) for entry in state.history if can_read(entry, device_id, host)
            ][-1000:],
        })
        if not was_online:
            await state.send_to({"action": "device_update", "device": state.public_device(device_id)})
        async for msg in ws:
            if msg.type != web.WSMsgType.TEXT:
                continue
            action = None
            try:
                data = json.loads(msg.data)
                if not isinstance(data, dict):
                    raise ValueError("Invalid request")
                action = data.get("action")
                if action == "send_message":
                    target = require_target(state, data.get("to", "all"))
                    content = data.get("content")
                    if not isinstance(content, str) or not 1 <= len(content.strip()) <= 2000:
                        raise ValueError("Message must be 1–2000 characters")
                    entry = new_message(state, device_id, target, "text", content.strip())
                    state.append_message(entry)
                    await state.publish_message(entry)
                elif action == "send_qq_text":
                    if not host or not state.qq_inbox:
                        raise ValueError("请在运行 LAN Transfer 的电脑上连接 QQ")
                    content = data.get("content")
                    if not isinstance(content, str) or not 1 <= len(content.strip()) <= 2000:
                        raise ValueError("请输入 1–2000 个字符")
                    content = content.strip()
                    await state.qq_inbox.send_text(content)
                    entry = new_message(state, device_id, QQ_INBOX, "text", content)
                    try:
                        state.append_message(entry)
                    except OSError:
                        LOG.exception("Could not save sent QQ message")
                        await send_event(ws, {"action": "qq_text_sent", "saved": False})
                    else:
                        await send_event(ws, {"action": "qq_text_sent", "saved": True})
                        await state.publish_message(entry)
                elif action == "delete_messages":
                    await delete_messages(state, ws, device_id, host, data.get("ids"))
                elif action == "delete_device":
                    await delete_device(state, request, device_id, data.get("device_id"))
                else:
                    raise ValueError("Unknown action")
            except ValueError as error:
                message = "Invalid JSON" if isinstance(error, json.JSONDecodeError) else str(error)
                await send_event(ws, {"action": "error", "request": action, "message": message})
            except OSError:
                LOG.exception("WebSocket operation failed")
                await send_event(ws, {"action": "error", "request": action, "message": "Could not update storage"})
    finally:
        state.host_sockets.discard(ws)
        sockets.discard(ws)
        if not sockets:
            state.connections.pop(device_id, None)
            await state.send_to({"action": "device_update", "device": state.public_device(device_id)})
    return ws


def display_filename(filename):
    name = filename.replace("\\", "/").rsplit("/", 1)[-1]
    name = "".join(char for char in name if char.isprintable()).strip()
    return name[:255] if name not in ("", ".", "..") else "unnamed"


def attachment_id(device_id, upload_id):
    if upload_id is None:
        return uuid.uuid4().hex
    if not UPLOAD_ID.fullmatch(upload_id):
        raise ValueError("上传标识无效")
    return digest(f"{device_id}:{upload_id}")[:32]


async def store_upload(state, device_id, target, upload_id, write, *, folder=False, relay=None):
    inbox = device_id == target == QQ_INBOX
    temporary = destination = None
    committed = False
    try:
        if not inbox and relay is None:
            require_target(state, target)
        file_id = attachment_id(device_id, upload_id)
        existing = state.files.get(file_id)
        if existing:
            if (existing["from_id"] == device_id and existing["to_id"] == target
                    and bool(existing.get("folder_name")) == folder):
                return existing
            raise web.HTTPConflict(text="上传标识已被使用")
        if file_id in state.active_uploads:
            raise web.HTTPConflict(text="此附件仍在上传，请稍后重试")
        if len(state.active_uploads) >= MAX_UPLOADS:
            raise web.HTTPTooManyRequests(text="同时上传的附件过多，请稍后重试")

        state.active_uploads.add(file_id)
        try:
            path = state.upload_dir / f"{file_id}.part"
            with path.open("xb") as output:
                temporary = path
                name = await write(output)
                output.flush()
                os.fsync(output.fileno())
                size = output.tell()

            if not inbox and relay is None:
                require_target(state, target)
            if not inbox and device_id not in state.devices:
                raise web.HTTPUnauthorized(text="设备已断开配对")
            blob = state.upload_dir / f"{file_id}.blob"
            temporary.replace(blob)
            destination = blob
            details = {"folder_name": name} if folder else {}
            filename = display_filename(name)[:251] + ".zip" if folder else name
            entry = new_message(
                state, device_id, target, "file", blob.name,
                id=file_id, filename=filename, size=size, **details,
            )
            if relay is not None:
                await relay(blob, filename)
            try:
                state.append_message(entry)
            except OSError:
                if relay is None:
                    raise
                # QQ already accepted this file. Keep the receipt in memory to avoid a duplicate on retry.
                LOG.exception("Could not save sent QQ attachment history")
                state.history.append(entry)
                state.files[entry["id"]] = entry
            committed = True
        finally:
            if not committed and (leftover := destination or temporary):
                state.remove_upload(leftover)
            state.active_uploads.remove(file_id)
    except (ValueError, AssertionError, zipfile.LargeZipFile) as error:
        raise web.HTTPBadRequest(text=str(error) if isinstance(error, ValueError) else "附件数据无效") from error
    except OSError as error:
        if error.errno in (errno.ENOSPC, getattr(errno, "EDQUOT", errno.ENOSPC)):
            raise web.HTTPInsufficientStorage(text="主机磁盘空间不足") from error
        LOG.exception("Upload failed")
        raise web.HTTPInternalServerError(text="主机无法读取或保存附件") from error

    await asyncio.shield(state.publish_message(entry))
    return entry


def write_file_chunk(output, chunk, max_size):
    if max_size is not None and output.tell() + len(chunk) > max_size:
        raise web.HTTPRequestEntityTooLarge(max_size=max_size, actual_size=output.tell() + len(chunk),
                                            text="发往 QQ 的文件不能超过 4 MiB")
    output.write(chunk)


async def write_file_upload(request, output, max_size=None):
    reader = await request.multipart()
    field = await reader.next()
    if not isinstance(field, BodyPartReader) or field.name != "file" or field.filename is None:
        raise ValueError("缺少文件")
    while chunk := await field.read_chunk(UPLOAD_CHUNK_SIZE):
        write_file_chunk(output, chunk, max_size)
    if await reader.next() is not None:
        raise ValueError("每次上传只接收一个文件")
    return display_filename(field.filename)


def folder_path_parts(path):
    parts = path.split("/")
    if any(
        part in ("", ".", "..") or part.endswith((".", " "))
        or any(ord(char) < 32 for char in part)
        or any(char in part for char in '\\:<>"|?*')
        or WINDOWS_DEVICE_NAME.fullmatch(part.split(".", 1)[0].rstrip())
        for part in parts
    ):
        raise ValueError("文件夹包含无法安全解压的路径")
    return parts


class FolderArchive:
    def __init__(self, archive, name):
        if len(folder_path_parts(name)) != 1:
            raise ValueError("文件夹名称无效")
        self.archive = archive
        self.root = name
        self.paths = {}
        self.directories = set()
        self.archive.writestr(name + "/", b"")

    def path(self, relative, *, directory=False):
        parts = folder_path_parts(relative)
        name = self.root
        for index, part in enumerate(parts):
            name += "/" + part
            is_parent = index < len(parts) - 1
            is_directory = directory or is_parent
            key = unicodedata.normalize("NFC", name).casefold()
            previous = self.paths.get(key)
            if previous and (previous != (name, True) or not is_directory):
                raise ValueError("文件夹内有重复或冲突的路径")
            self.paths[key] = (name, is_directory)
        return name

    def add_directory(self, relative):
        name = self.path(relative, directory=True)
        if name in self.directories:
            raise ValueError("文件夹内有重复的目录")
        self.archive.writestr(name + "/", b"")
        self.directories.add(name)

    def open_file(self, relative):
        # The multipart stream does not give us a trustworthy file size in advance.
        return self.archive.open(self.path(relative), "w", force_zip64=True)


async def write_folder_upload(request, archive):
    reader = await request.multipart()
    while (field := await reader.next()) is not None:
        if not isinstance(field, BodyPartReader):
            raise ValueError("文件夹数据无效")
        kind, separator, path = (field.name or "").partition(":")
        if not separator:
            raise ValueError("缺少文件夹内的相对路径")
        relative = unquote(path, errors="strict")
        if kind == "directory" and field.filename is None:
            if await field.read_chunk(UPLOAD_CHUNK_SIZE):
                raise ValueError("目录条目不能包含文件内容")
            archive.add_directory(relative)
        elif kind == "file" and field.filename is not None:
            with archive.open_file(relative) as output:
                while chunk := await field.read_chunk(UPLOAD_CHUNK_SIZE):
                    output.write(chunk)
        else:
            raise ValueError("文件夹条目无效")


def local_entry_mode(entry):
    info = entry.lstat()
    if (stat.S_ISLNK(info.st_mode)
            or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
        raise ValueError("文件夹包含链接，请移除链接后重试")
    return info.st_mode


async def write_local_folder(root, archive, upload_dir):
    if not stat.S_ISDIR(local_entry_mode(root)):
        raise ValueError("所选文件夹已不可用")
    resolved_root = root.resolve()
    if upload_dir.is_relative_to(resolved_root) or resolved_root.is_relative_to(upload_dir):
        raise ValueError("请选择与应用上传目录分开的文件夹")

    pending = [root]
    while pending:
        directory = pending.pop()
        if not stat.S_ISDIR(local_entry_mode(directory)):
            raise ValueError("所选文件夹在上传时发生变化")
        for entry in directory.iterdir():
            relative = entry.relative_to(root).as_posix()
            mode = local_entry_mode(entry)
            if stat.S_ISDIR(mode):
                archive.add_directory(relative)
                pending.append(entry)
            elif stat.S_ISREG(mode):
                with entry.open("rb") as source, archive.open_file(relative) as output:
                    while chunk := source.read(UPLOAD_CHUNK_SIZE):
                        output.write(chunk)
                        await asyncio.sleep(0)
            else:
                raise ValueError("文件夹包含无法读取的条目")
            await asyncio.sleep(0)


async def upload_handler(request):
    device_id = require_device(request)
    state = request.app[STATE]
    target = request.query.get("to", "all")
    relay = None
    max_size = None
    if target == QQ_INBOX:
        if not is_host(request) or not state.qq_inbox:
            raise web.HTTPForbidden(text="请在运行 LAN Transfer 的电脑上连接 QQ")
        relay = state.qq_inbox.send_file
        max_size = MAX_QQ_SEND_SIZE
    selection = request.query.get("selection")
    picker = request.app[NATIVE_FOLDER_PICKER]
    if selection is not None and not is_host(request):
        raise web.HTTPForbidden(text="此设备无法使用原生附件")

    async def write(output):
        if selection is None:
            return await write_file_upload(request, output, max_size)
        path = picker.get(selection)
        if path is None or not stat.S_ISREG(local_entry_mode(path)):
            raise ValueError("所选文件已不可用")
        with path.open("rb") as source:
            while chunk := source.read(UPLOAD_CHUNK_SIZE):
                write_file_chunk(output, chunk, max_size)
                await asyncio.sleep(0)
        return display_filename(path.name)

    async def upload():
        entry = await store_upload(state, device_id, target, request.query.get("upload_id"), write, relay=relay)
        if selection is not None:
            picker.discard(selection)
        return entry

    if relay is None:
        entry = await upload()
    else:
        task = asyncio.create_task(upload())
        state.qq_uploads.add(task)

        def upload_finished(done):
            state.qq_uploads.discard(done)
            if not done.cancelled():
                done.exception()

        task.add_done_callback(upload_finished)
        entry = await asyncio.shield(task)
    return web.json_response({"ok": True, "message": public_message(entry)})


async def upload_folder_handler(request):
    device_id = require_device(request)
    state = request.app[STATE]
    selection = request.query.get("selection")
    picker = request.app.get(NATIVE_FOLDER_PICKER)
    if selection is not None and (picker is None or not is_host(request)):
        raise web.HTTPForbidden(text="此设备无法使用原生文件夹选择器")

    async def write(output):
        root = picker.get(selection) if selection is not None else None
        if selection is not None and root is None:
            raise ValueError("所选文件夹已失效，请重新选择")
        name = root.name if root is not None else request.query.get("name", "")
        with zipfile.ZipFile(output, "w", allowZip64=True) as zip_file:
            archive = FolderArchive(zip_file, name)
            if root is None:
                await write_folder_upload(request, archive)
            else:
                await write_local_folder(root, archive, state.upload_dir)
        return name

    entry = await store_upload(
        state, device_id, request.query.get("to", "all"), request.query.get("upload_id"), write, folder=True,
    )
    if selection is not None:
        picker.discard(selection)
    return web.json_response({"ok": True, "message": public_message(entry)})

async def serve_file(request, preview=False):
    device_id = require_device(request)
    state = request.app[STATE]
    file_id = request.match_info["file_id"]
    entry = state.files.get(file_id) if FILE_ID.fullmatch(file_id) else None
    if not entry or not can_read(entry, device_id, is_host(request)):
        raise web.HTTPNotFound(text="File not found")
    path = state.file_path(entry)
    if not path:
        raise web.HTTPNotFound(text="File not found")
    filename = display_filename(entry.get("filename") or "unnamed")
    headers = {
        "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff",
        "Cross-Origin-Resource-Policy": "same-origin",
    }
    if preview:
        media_type = PREVIEW_TYPES.get(Path(filename).suffix.lower())
        if not media_type:
            raise web.HTTPUnsupportedMediaType(text="Preview unavailable for this file type")
        headers["Content-Type"] = media_type
        headers["Content-Security-Policy"] = "default-src 'none'; sandbox"
    else:
        headers["Content-Type"] = "application/octet-stream"
        headers["Content-Disposition"] = f"attachment; filename=download; filename*=UTF-8''{quote(filename, safe='')}"
    return web.FileResponse(path, headers=headers)


async def download_handler(request):
    return await serve_file(request)


async def preview_handler(request):
    return await serve_file(request, preview=True)


async def index_handler(request):
    return web.FileResponse(
        request.app[STATE].static_dir / "index.html",
        headers={"Content-Security-Policy": "frame-ancestors 'none'"},
    )


async def app_info_handler(request):
    try:
        version = (BASE_DIR / "VERSION").read_text(encoding="utf-8").strip()
    except OSError:
        version = ""
    return web.json_response({"version": version})


async def lan_info_handler(request):
    require_device(request)
    state = request.app[STATE]
    result = {"url": f"http://{state.lan_ip}:{state.port}"}
    if is_host(request):
        result["code"] = state.pairing_code()
        # Keep the pairing code out of HTTP request URLs and access logs.
        image = qrcode.make(f'{result["url"]}/#pair={result["code"]}')
        buffer = io.BytesIO()
        image.save(buffer, format="PNG")
        result["qr"] = base64.b64encode(buffer.getvalue()).decode("ascii")
    return web.json_response(result)


async def close_connections(app):
    if STATE not in app:
        return
    state = app[STATE]
    sockets = [ws for group in state.connections.values() for ws in group]
    if state.desktop_socket is not None and state.desktop_socket.prepared:
        sockets.append(state.desktop_socket)
    await asyncio.gather(*(ws.close(code=1001, message=b"Server shutting down") for ws in sockets))


def create_app(
    *, data_dir=None, upload_dir=None, static_dir=None, port=PORT, lan_ip=None,
    native_folder_picker=None, activate_window=None, stop_service=None,
):
    data_dir = data_dir or BASE_DIR / "data"
    upload_dir = upload_dir or BASE_DIR / "uploads"
    static_dir = static_dir or BASE_DIR / "public"
    lan_ip = lan_ip or detect_lan_ip()

    async def storage_context(app):
        data_dir.mkdir(parents=True, exist_ok=True)
        with (data_dir / ".instance.lock").open("a+b") as lock:
            try:
                if os.name == "nt":
                    import msvcrt

                    lock.seek(0)
                    msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
                else:
                    import fcntl

                    fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError as error:
                if error.errno not in (errno.EACCES, errno.EAGAIN, errno.EDEADLK):
                    raise
                raise InstanceAlreadyRunning("LAN Transfer is already using this data directory") from error
            state = app[STATE] = TransferState(data_dir, upload_dir, static_dir, port, lan_ip)
            instance_file = data_dir / INSTANCE_INFO
            try:
                try:
                    save_json(instance_file, {"port": port, "token": state.activation_token})
                except OSError:
                    LOG.warning("Could not write local instance information", exc_info=True)
                yield
            finally:
                try:
                    instance_file.unlink(missing_ok=True)
                except OSError:
                    LOG.warning("Could not remove local instance information", exc_info=True)

    def require_local_instance(request):
        state = request.app[STATE]
        supplied = request.headers.get(ACTIVATION_HEADER, "").encode()
        if not is_host(request) or not hmac.compare_digest(supplied, state.activation_token.encode()):
            raise web.HTTPForbidden()
        return state

    async def focus_attached_window(state):
        socket = state.desktop_socket
        if socket is None or not socket.prepared or socket.closed:
            return False
        await send_event(socket, {"action": "focus"})
        return not socket.closed

    async def activate_handler(request):
        state = require_local_instance(request)
        if activate_window is not None:
            if activate_window() is False:
                raise web.HTTPServiceUnavailable()
        elif not await focus_attached_window(state):
            return web.Response(text="browser")
        return web.Response(text="desktop")

    async def attach_desktop_handler(request):
        state = require_local_instance(request)
        if activate_window is not None:
            if activate_window() is False:
                raise web.HTTPServiceUnavailable()
            raise web.HTTPConflict()
        if state.desktop_socket is not None and not state.desktop_socket.closed:
            await focus_attached_window(state)
            raise web.HTTPConflict()
        socket = web.WebSocketResponse(heartbeat=10, max_msg_size=1024)
        state.desktop_socket = socket
        try:
            await socket.prepare(request)
            async for _ in socket:
                pass
        finally:
            if state.desktop_socket is socket:
                state.desktop_socket = None
        return socket

    async def select_folder_handler(request):
        require_local_instance(request)
        picker = request.app[NATIVE_FOLDER_PICKER]
        try:
            data = await request.clone(client_max_size=65536).json()
        except ValueError:
            raise web.HTTPBadRequest() from None
        if not isinstance(data, dict):
            raise web.HTTPBadRequest()
        if request.method == "DELETE":
            selection = data.get("selection")
            if not isinstance(selection, str):
                raise web.HTTPBadRequest()
            picker.discard(selection)
            return web.Response(status=204)
        path = data.get("path")
        if not isinstance(path, str) or not Path(path).is_absolute():
            raise web.HTTPBadRequest()
        path = Path(path)
        if data.get("kind") == "file":
            try:
                if not stat.S_ISREG(local_entry_mode(path)):
                    raise ValueError("此附件不是普通文件")
                size = path.stat().st_size
            except (OSError, ValueError) as error:
                raise web.HTTPBadRequest(text="无法读取所选文件") from error
            return web.json_response({**picker.remember(path), "size": size})
        return web.json_response(picker.remember(path))

    async def shutdown_handler(request):
        require_local_instance(request)
        if stop_service is None:
            raise web.HTTPConflict(text="请通过启动此服务的工具停止它")
        asyncio.get_running_loop().call_later(0.15, stop_service)
        return web.Response(status=202)

    app = web.Application(middlewares=[protect_request])
    app[NATIVE_FOLDER_PICKER] = native_folder_picker or NativeFolderPicker()
    app.cleanup_ctx.append(storage_context)

    async def qq_context(app):
        state = app[STATE]
        setup_lock = asyncio.Lock()

        async def receive(upload_id, write):
            async def write_safely(output):
                return display_filename(await write(output))

            return await store_upload(state, QQ_INBOX, QQ_INBOX, upload_id, write_safely)

        async def receive_text(message_id, content):
            if any(entry["id"] == message_id for entry in state.history):
                return
            entry = new_message(state, QQ_INBOX, QQ_INBOX, "text", content, id=message_id)
            state.append_message(entry)
            await state.publish_message(entry)

        async def update():
            await state.send_to_host({"action": "device_update", "device": state.qq_device()})

        inbox = QQInbox.from_config(data_dir, receive, update, save_json, receive_text=receive_text)
        state.qq_inbox = inbox
        task = asyncio.create_task(inbox.run()) if inbox else None

        async def run_after_stop(inbox, previous_task):
            if previous_task:
                await asyncio.gather(previous_task, return_exceptions=True)
            await inbox.run()

        async def configure(app_id, secret):
            nonlocal task
            async with setup_lock:
                candidate = QQInbox(app_id, secret, data_dir, receive, update, save_json, receive_text=receive_text)
                try:
                    await candidate.verify_credentials()
                except ValueError as error:
                    raise web.HTTPBadRequest(text=str(error)) from None
                current = state.qq_inbox
                if state.qq_uploads or (current and current.send_lock.locked()):
                    raise web.HTTPConflict(text="QQ 正在发送，请等发送结束后再更换机器人")
                try:
                    save_json(data_dir / QQ_CONFIG_NAME, {"app_id": app_id, "app_secret": secret})
                except OSError:
                    LOG.exception("Could not save QQ configuration")
                    raise web.HTTPInternalServerError(text="电脑未能保存 QQ 配置") from None
                # Read the binding again after verification; it may have completed in the meantime.
                replacement = QQInbox(app_id, secret, data_dir, receive, update, save_json, receive_text=receive_text)
                replacement.token, replacement.token_expiry = candidate.token, candidate.token_expiry
                if task:
                    task.cancel()
                state.qq_inbox = replacement
                task = asyncio.create_task(run_after_stop(replacement, task))

            await update()

        app[QQ_CONFIGURE] = configure
        try:
            yield
        finally:
            await asyncio.gather(*state.qq_uploads, return_exceptions=True)
            if task:
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)

    app.cleanup_ctx.append(qq_context)
    app.router.add_get("/ws", ws_handler)
    app.router.add_post("/api/session", session_handler)
    app.router.add_get("/api/qq/setup", qq_setup_handler)
    app.router.add_post("/api/qq/setup", qq_setup_handler)
    app.router.add_post(ACTIVATION_PATH, activate_handler)
    app.router.add_get(ACTIVATION_PATH, attach_desktop_handler)
    app.router.add_post(FOLDER_SELECTION_PATH, select_folder_handler)
    app.router.add_delete(FOLDER_SELECTION_PATH, select_folder_handler)
    app.router.add_post(SHUTDOWN_PATH, shutdown_handler)
    app.router.add_post("/api/upload", upload_handler)
    app.router.add_post("/api/upload-folder", upload_folder_handler)
    app.router.add_get("/api/download/{file_id}", download_handler)
    app.router.add_get("/api/file/{file_id}", preview_handler)
    app.router.add_get("/api/lan-info", lan_info_handler)
    app.router.add_get("/api/app-info", app_info_handler)
    app.router.add_get("/", index_handler)
    app.router.add_static("/static", static_dir)
    app.on_shutdown.append(close_connections)
    return app


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    lan_ip = detect_lan_ip()
    app = create_app(lan_ip=lan_ip, stop_service=lambda: signal.raise_signal(signal.SIGTERM))
    print(f"  Host: http://localhost:{PORT}")
    print(f"  LAN:  http://{lan_ip}:{PORT}")
    try:
        web.run_app(app, host=HOST, port=PORT, print=None, handler_cancellation=True)
    except InstanceAlreadyRunning:
        raise SystemExit("LAN Transfer 已在运行，请使用已打开的桌面窗口或网页。") from None

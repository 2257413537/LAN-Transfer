"""Exchange messages with a paired QQ Bot private chat."""

import asyncio
import base64
import hashlib
import hmac
import json
import logging
import secrets
import ssl
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import PurePosixPath
from urllib.parse import quote, unquote, urljoin

import certifi
from aiohttp import (
    ClientConnectorCertificateError, ClientError, ClientSession, ClientTimeout, DummyCookieJar,
    TCPConnector, web,
)
from yarl import URL

LOG = logging.getLogger(__name__)
CONFIG_NAME = "qq-bot.json"
TOKEN_URL = "https://bots.qq.com/app/getAppAccessToken"
API_URL = "https://api.sgroup.qq.com"
PRIVATE_MESSAGE_INTENT = 1 << 25
REPLY_WINDOW_SECONDS = 60 * 60
MAX_REPLIES = 5
MAX_ATTACHMENT_SIZE = 100 * 1024 * 1024
MAX_QQ_SEND_SIZE = 4 * 1024 * 1024
QQ_MEDIA_DOMAINS = ("qq.com", "qq.com.cn", "qpic.cn", "qlogo.cn")


class QQRequestRejected(ValueError):
    pass


def qq_http_session(timeout):
    # Frozen builds may point OpenSSL at a certificate directory on the build machine.
    context = ssl.create_default_context()
    context.load_verify_locations(cafile=certifi.where())
    return ClientSession(
        connector=TCPConnector(ssl=context), timeout=ClientTimeout(total=timeout), cookie_jar=DummyCookieJar(),
    )


@dataclass
class ReplyWindow:
    message_id: str
    expires: float
    next_sequence: int


def media_url(raw):
    url = URL("https:" + raw if raw.startswith("//") else raw)
    host = url.host or ""
    if (
        url.scheme != "https" or url.port != 443 or url.user is not None
        or not any(host == domain or host.endswith("." + domain) for domain in QQ_MEDIA_DOMAINS)
    ):
        raise ValueError("QQ 附件地址不受支持")
    return url


class QQInbox:
    @classmethod
    def from_config(cls, data_dir, receive, update, save_json, *, receive_text):
        try:
            config = json.loads((data_dir / CONFIG_NAME).read_text(encoding="utf-8"))
            app_id, secret = config["app_id"], config["app_secret"]
            if not isinstance(app_id, str) or not app_id.isdecimal() or not isinstance(secret, str) or not secret:
                raise ValueError
        except FileNotFoundError:
            return None
        except (OSError, ValueError, TypeError, KeyError):
            LOG.warning("QQ 收件箱配置无法读取，请检查 %s", CONFIG_NAME)
            return None
        return cls(app_id, secret, data_dir, receive, update, save_json, receive_text=receive_text)

    def __init__(self, app_id, secret, data_dir, receive, update, save_json, *, receive_text):
        self.app_id = app_id
        self.secret = secret
        self.receive = receive
        self.receive_text = receive_text
        self.update = update
        self.save_json = save_json
        self.binding_file = data_dir / "qq-binding.json"
        try:
            binding = json.loads(self.binding_file.read_text(encoding="utf-8"))
            owner = binding.get("openid") if isinstance(binding, dict) and binding.get("app_id") == app_id else None
        except (OSError, ValueError):
            owner = None
        self.owner = owner if isinstance(owner, str) and owner else None
        self.pair_code = None if self.owner else secrets.token_hex(6)
        self.online = False
        self.error = ""
        self.token = ""
        self.token_expiry = 0
        self.session_id = None
        self.sequence = None
        self.messages = asyncio.Queue(maxsize=32)
        self.http = None
        self.reply_window = None
        self.send_lock = asyncio.Lock()

    def status(self):
        return {
            "enabled": True, "online": self.online,
            "pair_code": self.pair_code, "error": self.error,
        }

    async def set_status(self, online, error=""):
        if (self.online, self.error) != (online, error):
            self.online, self.error = online, error
            await self.update()

    async def verify_credentials(self):
        async with qq_http_session(timeout=10) as http:
            try:
                await self.authorization(http)
            except ClientConnectorCertificateError as error:
                raise ValueError("无法验证 QQ 服务器的 HTTPS 证书") from error
            except ClientError as error:
                if 400 <= getattr(error, "status", 0) < 500:
                    raise ValueError("QQ 未接受凭证，请确认 AppID 和 AppSecret 来自同一个机器人") from error
                raise ValueError("无法连接 QQ 验证凭证，请检查网络后重试") from error
            except TimeoutError as error:
                raise ValueError("QQ 验证超时，请稍后重试") from error
            except (ValueError, KeyError, TypeError) as error:
                raise ValueError("QQ 未接受凭证，请确认 AppID 和 AppSecret 来自同一个机器人") from error

    async def authorization(self, http):
        # QQ tokens expire while the computer sleeps, even if its monotonic clock pauses.
        if time.time() >= self.token_expiry:
            async with http.post(
                TOKEN_URL, json={"appId": self.app_id, "clientSecret": self.secret},
                allow_redirects=False,
            ) as response:
                response.raise_for_status()
                body = await response.json()
            if not isinstance(body, dict) or not body.get("access_token"):
                raise ValueError("QQ 凭证验证失败")
            self.token = body["access_token"]
            self.token_expiry = time.time() + max(1, int(body["expires_in"]) - 60)
        return f"QQBot {self.token}"

    async def api(self, http, method, path, **kwargs):
        for attempt in range(2):
            auth = await self.authorization(http)
            async with http.request(
                method, API_URL + path, headers={"Authorization": auth},
                allow_redirects=False, **kwargs,
            ) as response:
                if response.status == 401 and attempt == 0:
                    self.token_expiry = 0
                    continue
                if not 200 <= response.status < 300:
                    error = QQRequestRejected if 400 <= response.status < 500 else ValueError
                    raise error(f"QQ 接口返回 HTTP {response.status}")
                result = await response.json()
                if not isinstance(result, dict):
                    raise ValueError("QQ 接口返回了无效响应")
                if result.get("code") not in (None, 0, "0"):
                    raise QQRequestRejected("QQ 接口拒绝了请求")
                return result

    async def run(self):
        async with qq_http_session(timeout=20) as http:
            self.http = http
            worker = asyncio.create_task(self.process_messages(http))
            delay = 2
            try:
                while True:
                    try:
                        await self.connect(http)
                        error = "QQ 连接已断开，正在重连"
                    except ClientConnectorCertificateError:
                        error = "无法验证 QQ 服务器的 HTTPS 证书"
                    except (ClientError, TimeoutError, ValueError, KeyError, TypeError) as exc:
                        error = str(exc) if isinstance(exc, ValueError) and str(exc).startswith("QQ ") else "QQ 连接失败，正在重连"
                    if self.online:
                        delay = 2
                    if self.online or self.error != error:
                        LOG.info("QQ 收件箱：%s", error)
                    await self.set_status(False, error)
                    await asyncio.sleep(delay)
                    delay = min(delay * 2, 60)
            finally:
                self.http = None
                worker.cancel()
                await asyncio.gather(worker, return_exceptions=True)

    async def post_text(self, http, openid, content, *, message_id=None, sequence=1):
        return await self.post_message(http, openid, {"msg_type": 0, "content": content},
                                       message_id=message_id, sequence=sequence)

    async def post_message(self, http, openid, body, *, message_id=None, sequence=1):
        if message_id:
            body = {**body, "msg_id": message_id, "msg_seq": sequence}
        return await self.api(http, "POST", f"/v2/users/{quote(openid, safe='')}/messages", json=body)

    async def send_text(self, content):
        async with self.send_lock:
            self.require_ready()
            await self.send_to_owner({"msg_type": 0, "content": content})

    def require_ready(self):
        if not self.owner:
            raise ValueError("请先在 QQ 私聊中绑定机器人")
        if not self.online or self.http is None:
            raise ValueError("QQ 尚未连接，请稍后再发送")

    async def upload_file(self, path, filename):
        with path.open("rb") as source:
            data = source.read(MAX_QQ_SEND_SIZE + 1)
        if not data or len(data) > MAX_QQ_SEND_SIZE:
            raise ValueError("发往 QQ 的文件大小须大于 0、且不超过 4 MiB")
        body = {"file_type": 4, "file_name": filename,
                "file_data": base64.b64encode(data).decode("ascii"), "srv_send_msg": False}
        try:
            result = await self.api(self.http, "POST", f"/v2/users/{quote(self.owner, safe='')}/files", json=body)
            file_info = result.get("file_info")
            if isinstance(file_info, str) and file_info:
                return file_info
        except QQRequestRejected as error:
            raise ValueError("QQ 拒绝上传文件，请检查机器人权限或更换文件后重试") from error
        except (ClientError, TimeoutError, ValueError, KeyError, TypeError) as error:
            raise ValueError("未能上传文件到 QQ，请稍后重试") from error
        raise ValueError("QQ 未返回可发送的附件，请更换文件后重试")

    async def send_file(self, path, filename):
        async with self.send_lock:
            self.require_ready()
            file_info = await self.upload_file(path, filename)
            await self.send_to_owner({"msg_type": 7, "content": " ", "media": {"file_info": file_info}})

    async def send_to_owner(self, body):
        window = self.reply_window
        if window and (time.time() >= window.expires or window.next_sequence > MAX_REPLIES):
            window = None
        reply = {}
        if window:
            reply = {"message_id": window.message_id, "sequence": window.next_sequence}
            window.next_sequence += 1
        try:
            result = await self.post_message(self.http, self.owner, body, **reply)
        except QQRequestRejected as error:
            if not window:
                raise ValueError("QQ 拒绝了主动发送。请先在手机 QQ 给机器人发一条消息，再试一次") from error
            raise ValueError("QQ 拒绝了这条消息。可以在手机 QQ 给机器人发一条新消息后再试") from error
        except (ClientError, TimeoutError, ValueError, KeyError, TypeError) as error:
            raise ValueError("未收到 QQ 的发送确认，请先检查手机 QQ") from error
        if not result.get("id"):
            raise ValueError("未收到 QQ 的发送确认，请先检查手机 QQ")

    def remember_reply_window(self, message_id, timestamp, reserved_reply):
        window = self.reply_window
        if window and window.message_id == message_id:
            return
        received = time.time()
        if isinstance(timestamp, str):
            try:
                received = min(received, datetime.fromisoformat(timestamp.replace("Z", "+00:00")).timestamp())
            except ValueError:
                pass
        expiry = received + REPLY_WINDOW_SECONDS
        if window and window.expires > expiry:
            return
        self.reply_window = ReplyWindow(message_id, expiry, 2 if reserved_reply else 1)

    async def connect(self, http):
        gateway = URL((await self.api(http, "GET", "/gateway/bot"))["url"])
        if gateway.scheme != "wss" or not (gateway.host or "").endswith(".qq.com"):
            raise ValueError("QQ 网关地址不受支持")
        auth = await self.authorization(http)
        async with http.ws_connect(gateway, max_msg_size=512 * 1024) as socket:
            hello = await asyncio.wait_for(socket.receive_json(), timeout=15)
            if hello["op"] != 10:
                raise ValueError("QQ 网关握手失败")
            interval = hello["d"]["heartbeat_interval"] / 1000
            resume_id, resume_sequence = self.session_id, self.sequence
            # An old session is tried once. Keep it only if QQ confirms the resume.
            self.session_id = self.sequence = None
            if resume_id and resume_sequence is not None:
                self.sequence = resume_sequence
                await socket.send_json({
                    "op": 6, "d": {"token": auth, "session_id": resume_id, "seq": resume_sequence},
                })
            else:
                await socket.send_json({
                    "op": 2, "d": {"token": auth, "intents": PRIVATE_MESSAGE_INTENT, "shard": [0, 1]},
                })
            now = time.monotonic()
            handshake_deadline = now + 20
            deadline = now + min(interval, 15)
            connected = False
            awaiting_ack = False
            while True:
                now = time.monotonic()
                if not connected and now >= handshake_deadline:
                    raise ValueError("QQ 网关未确认连接，正在重连")
                next_deadline = deadline if connected else min(deadline, handshake_deadline)
                try:
                    message = await socket.receive(timeout=max(0.001, next_deadline - now))
                except TimeoutError:
                    if not connected and time.monotonic() >= handshake_deadline:
                        raise ValueError("QQ 网关未确认连接，正在重连") from None
                    if awaiting_ack:
                        return
                    await socket.send_json({"op": 1, "d": self.sequence})
                    awaiting_ack = True
                    deadline = time.monotonic() + interval
                    continue
                if message.type != web.WSMsgType.TEXT:
                    if socket.close_code in (4004, 4007, 4009, 9001, 9005):
                        self.session_id = self.sequence = None
                        self.token_expiry = 0
                    return
                packet = message.json()
                op = packet["op"]
                if op == 11:
                    awaiting_ack = False
                elif op == 1:
                    await socket.send_json({"op": 1, "d": self.sequence})
                elif op == 7:
                    return
                elif op == 9:
                    self.session_id = self.sequence = None
                    raise ValueError("QQ 网关拒绝了会话")
                elif op == 0:
                    event = packet.get("t")
                    if event in ("READY", "RESUMED"):
                        self.session_id = packet["d"]["session_id"] if event == "READY" else resume_id
                        connected = True
                        LOG.info("QQ 收件箱已连接")
                        await self.set_status(True)
                    elif event == "C2C_MESSAGE_CREATE":
                        # Reconnect and resume if the receiver is temporarily backed up.
                        try:
                            self.messages.put_nowait(packet["d"])
                        except asyncio.QueueFull:
                            return
                    if packet.get("s") is not None:
                        self.sequence = packet["s"]

    async def process_messages(self, http):
        while True:
            message = await self.messages.get()
            try:
                await self.handle_message(http, message)
            except (ClientError, TimeoutError, OSError, ValueError, KeyError, TypeError):
                LOG.warning("QQ 私聊消息处理失败")

    async def handle_message(self, http, message):
        openid = (message.get("author") or {}).get("user_openid")
        msg_id = message.get("id")
        if not isinstance(openid, str) or not openid or not isinstance(msg_id, str) or not msg_id:
            return

        async def reply(content):
            await self.post_text(http, openid, content, message_id=msg_id)

        content = message.get("content")
        content = content.strip() if isinstance(content, str) else ""
        if not self.owner:
            prefix, sep, code = content.partition(" ")
            if prefix == "绑定" and sep and code.strip().isascii() and hmac.compare_digest(code.strip(), self.pair_code):
                self.save_json(self.binding_file, {"app_id": self.app_id, "openid": openid})
                self.owner, self.pair_code = openid, None
                self.remember_reply_window(msg_id, message.get("timestamp"), reserved_reply=True)
                await self.update()
                await reply("绑定成功。这里可以和电脑的 QQ 收件箱互发文字和附件。")
            return
        if openid != self.owner:
            return
        attachments = message.get("attachments") or []
        self.remember_reply_window(msg_id, message.get("timestamp"), reserved_reply=bool(attachments))
        if content:
            text_id = hashlib.sha256(f"{self.app_id}:text:{msg_id}".encode()).hexdigest()[:32]
            await self.receive_text(text_id, content)
        if not attachments:
            return

        saved = failed = 0
        for index, attachment in enumerate(attachments):
            upload_id = hashlib.sha256(f"{self.app_id}:{msg_id}:{index}".encode()).hexdigest()[:32]

            async def write(output):
                return await self.download(http, attachment, output)

            try:
                await self.receive(upload_id, write)
                saved += 1
            except (ClientError, TimeoutError, web.HTTPException, ValueError, KeyError, TypeError) as exc:
                failed += 1
                LOG.warning("QQ 附件保存失败 (%s)", getattr(exc, "status", type(exc).__name__))
        if failed:
            await reply(f"已保存 {saved} 个附件，{failed} 个未能保存。请重新发送失败的文件（单个上限 100 MB）。")
        else:
            await reply(f"已保存 {saved} 个附件到电脑的 QQ 收件箱。")

    async def download(self, http, attachment, output):
        url = media_url(attachment["url"])
        size = attachment.get("size")
        if isinstance(size, int) and size > MAX_ATTACHMENT_SIZE:
            raise ValueError("QQ 附件太大")
        for _ in range(4):
            headers = {}
            if url.host == "multimedia.nt.qq.com.cn":
                headers["Authorization"] = await self.authorization(http)
            async with http.get(
                url, headers=headers, allow_redirects=False,
                timeout=ClientTimeout(total=300, sock_connect=15, sock_read=25),
            ) as response:
                if response.status in (301, 302, 303, 307, 308):
                    url = media_url(urljoin(str(url), response.headers["Location"]))
                    continue
                if response.status != 200:
                    raise ValueError(f"QQ 附件下载返回 HTTP {response.status}")
                if response.content_length is not None and response.content_length > MAX_ATTACHMENT_SIZE:
                    raise ValueError("QQ 附件太大")
                async for chunk in response.content.iter_chunked(64 * 1024):
                    if output.tell() + len(chunk) > MAX_ATTACHMENT_SIZE:
                        raise ValueError("QQ 附件太大")
                    output.write(chunk)
                disposition = response.content_disposition
                return (
                    attachment.get("filename") or (disposition and disposition.filename)
                    or unquote(PurePosixPath(url.path).name) or "qq-attachment"
                )
        raise ValueError("QQ 附件重定向次数过多")

import asyncio
import errno
import io
import json
import tempfile
import unittest
import zipfile
from contextlib import asynccontextmanager
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
from urllib.parse import quote

from aiohttp import CookieJar, FormData, WSMessage, WSServerHandshakeError
from aiohttp.test_utils import TestClient, TestServer
from aiohttp import web

import server
from qq_bot import QQRequestRejected


class TransferTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.app = server.create_app(
            data_dir=self.root / "data", upload_dir=self.root / "uploads",
            lan_ip="192.168.1.20",
        )
        self.http = TestServer(self.app)
        await self.http.start_server()
        self.addAsyncCleanup(self.http.close)
        self.host = await self.client()
        self.lan_headers = {"Host": "192.168.1.20"}

    async def client(self):
        client = TestClient(self.http, cookie_jar=CookieJar(unsafe=True))
        await client.start_server()
        self.addAsyncCleanup(client.close)
        return client

    async def pair(self, client, host=False):
        if host:
            response = await client.post("/api/session", json={})
        else:
            info = await self.host.get("/api/lan-info")
            self.assertEqual(info.status, 200)
            code = (await info.json())["code"]
            response = await client.post("/api/session", json={"code": code}, headers=self.lan_headers)
        self.assertEqual(response.status, 200, await response.text())
        self.assertTrue(response.cookies[server.SESSION_COOKIE]["httponly"])
        return response

    async def event(self, ws, action):
        while True:
            event = await ws.receive_json(timeout=3)
            if event["action"] == action:
                return event

    async def socket(self, client, host=False):
        ws = await client.ws_connect("/ws", headers={} if host else self.lan_headers)
        registration = await self.event(ws, "registered")
        return ws, registration

    async def test_about_version_is_available_without_pairing(self):
        response = await self.host.get("/api/app-info")
        self.assertEqual(response.status, 200)
        self.assertEqual(await response.json(), {
            "version": (server.BASE_DIR / "VERSION").read_text(encoding="utf-8").strip(),
        })

    async def test_existing_instance_handoff_requires_token_and_local_host(self):
        instance_file = self.root / "data" / server.INSTANCE_INFO
        marker = server.load_json(instance_file, None)
        self.assertEqual(marker["port"], server.PORT)
        self.assertEqual((await self.host.post(server.ACTIVATION_PATH)).status, 403)
        headers = {server.ACTIVATION_HEADER: marker["token"]}
        denied = await self.host.post(server.ACTIVATION_PATH, headers={**headers, **self.lan_headers})
        self.assertEqual(denied.status, 403)
        allowed = await self.host.post(server.ACTIVATION_PATH, headers=headers)
        self.assertEqual(allowed.status, 200)
        self.assertEqual(await allowed.text(), "browser")

        async with self.host.ws_connect(server.ACTIVATION_PATH, headers=headers) as window:
            activated = await self.host.post(server.ACTIVATION_PATH, headers=headers)
            self.assertEqual(await activated.text(), "desktop")
            self.assertEqual(await window.receive_json(timeout=2), {"action": "focus"})
            with self.assertRaises(WSServerHandshakeError) as duplicate:
                await self.host.ws_connect(server.ACTIVATION_PATH, headers=headers)
            self.assertEqual(duplicate.exception.status, 409)
            self.assertEqual(await window.receive_json(timeout=2), {"action": "focus"})
        self.assertIsNone(self.app[server.STATE].desktop_socket)

        other = web.AppRunner(server.create_app(
            data_dir=self.root / "data", upload_dir=self.root / "uploads", lan_ip="192.168.1.20",
        ))
        try:
            with self.assertRaises(server.InstanceAlreadyRunning):
                await other.setup()
        finally:
            await other.cleanup()
        self.assertEqual(server.load_json(instance_file, None), marker)
        await self.http.close()
        self.assertFalse(instance_file.exists())

    async def test_local_folder_selection_requires_instance_token(self):
        marker = server.load_json(self.root / "data" / server.INSTANCE_INFO, None)
        headers = {server.ACTIVATION_HEADER: marker["token"]}
        folder = self.root / "我的文件夹"
        (folder / "空目录").mkdir(parents=True)
        data = {"path": str(folder)}
        denied = await self.host.post(server.FOLDER_SELECTION_PATH, json=data)
        self.assertEqual(denied.status, 403)
        selected = await self.host.post(server.FOLDER_SELECTION_PATH, json=data, headers=headers)
        selection = await selected.json()
        self.assertEqual(set(selection), {"name", "selection"})
        self.assertEqual(selection["name"], folder.name)
        await self.pair(self.host, host=True)
        result = await self.host.post(
            "/api/upload-folder", params={"selection": selection["selection"]},
        )
        self.assertEqual(result.status, 200, await result.text())
        entry = (await result.json())["message"]
        response = await self.host.get(f"/api/download/{entry['id']}")
        with zipfile.ZipFile(io.BytesIO(await response.read())) as archive:
            self.assertTrue(archive.getinfo("我的文件夹/空目录/").is_dir())

    async def test_native_file_selection_streams_only_after_send(self):
        marker = server.load_json(self.root / "data" / server.INSTANCE_INFO, None)
        headers = {server.ACTIVATION_HEADER: marker["token"]}
        source = self.root / "拖入.txt"
        source.write_bytes(b"menu bar file")
        selected = await self.host.post(
            server.FOLDER_SELECTION_PATH, json={"path": str(source), "kind": "file"}, headers=headers,
        )
        self.assertEqual(selected.status, 200)
        selection = await selected.json()
        self.assertEqual(selection["size"], source.stat().st_size)
        self.assertEqual(self.app[server.STATE].history, [])
        await self.pair(self.host, host=True)
        result = await self.host.post("/api/upload", params={"selection": selection["selection"]})
        self.assertEqual(result.status, 200, await result.text())
        entry = (await result.json())["message"]
        response = await self.host.get(f"/api/download/{entry['id']}")
        self.assertEqual(await response.read(), b"menu bar file")

    async def test_local_shutdown_requires_token_and_schedules_callback(self):
        stop = asyncio.Event()
        app = server.create_app(
            data_dir=self.root / "shutdown-data", upload_dir=self.root / "shutdown-uploads",
            lan_ip="192.168.1.20", stop_service=stop.set,
        )
        async with TestClient(TestServer(app)) as client:
            token = app[server.STATE].activation_token
            denied = await client.post(server.SHUTDOWN_PATH)
            self.assertEqual(denied.status, 403)
            headers = {server.ACTIVATION_HEADER: token}
            denied = await client.post(server.SHUTDOWN_PATH, headers={**headers, **self.lan_headers})
            self.assertEqual(denied.status, 403)
            self.assertFalse(stop.is_set())
            response = await client.post(server.SHUTDOWN_PATH, headers=headers)
            self.assertEqual(response.status, 202)
            await asyncio.wait_for(stop.wait(), 2)

    async def upload(self, client, target, data=b"document", filename="附件 #1.txt", **query):
        form = FormData(quote_fields=False)
        form.add_field("file", data, filename=filename)
        return await client.post("/api/upload", params={"to": target, **query}, data=form)

    async def test_pairing_and_private_delivery(self):
        await self.pair(self.host, host=True)
        peer = await self.client()
        guest = await self.client()
        response = await guest.post("/api/session", json={}, headers=self.lan_headers)
        self.assertEqual(response.status, 403)
        with self.assertRaises(WSServerHandshakeError) as denied:
            await guest.ws_connect("/ws", headers=self.lan_headers)
        self.assertEqual(denied.exception.status, 401)
        response = await self.pair(peer)
        info = await peer.get("/api/lan-info", headers=self.lan_headers)
        self.assertNotIn("code", await info.json())
        await self.pair(guest)

        host_ws, host = await self.socket(self.host, host=True)
        peer_ws, device = await self.socket(peer)
        guest_ws, observer = await self.socket(guest)
        peer_id = device["device_id"]
        self.assertNotEqual(peer_id, response.cookies[server.SESSION_COOKIE].value)
        self.assertEqual(set(observer["devices"][0]), {"id", "name", "type", "icon", "online"})
        await host_ws.send_json({"action": "send_message", "to": peer_id, "content": "private"})
        self.assertEqual((await self.event(peer_ws, "new_message"))["message"]["content"], "private")
        self.assertEqual((await self.event(host_ws, "new_message"))["message"]["content"], "private")
        await host_ws.send_json({"action": "send_message", "to": "all", "content": "shared"})
        self.assertEqual((await self.event(guest_ws, "new_message"))["message"]["content"], "shared")

        _, reconnected_guest = await self.socket(guest)
        _, reconnected_peer = await self.socket(peer)
        self.assertEqual([item["content"] for item in reconnected_guest["history"]], ["shared"])
        self.assertEqual([item["content"] for item in reconnected_peer["history"]], ["private", "shared"])
        self.assertNotEqual(host["device_id"], peer_id)

    async def test_file_access_and_confirmed_delete(self):
        await self.pair(self.host, host=True)
        peer = await self.client()
        guest = await self.client()
        await self.pair(peer)
        await self.pair(guest)
        host_ws, _ = await self.socket(self.host, host=True)
        peer_ws, device = await self.socket(peer)

        content = b"transfer contents" * 65536
        result = await self.upload(self.host, device["device_id"], io.BytesIO(content))
        self.assertEqual(result.status, 200, await result.text())
        entry = (await result.json())["message"]
        file_id = entry["id"]
        self.assertNotIn("content", entry)
        url = f"/api/download/{file_id}"
        download = await peer.get(url)
        self.assertEqual(await download.read(), content)
        self.assertTrue(download.headers["Content-Disposition"].startswith("attachment;"))
        self.assertIn("%23", download.headers["Content-Disposition"])
        self.assertEqual((await guest.get(url)).status, 404)
        self.assertEqual((await peer.get(f"/api/file/{file_id}")).status, 415)

        await peer_ws.send_json({"action": "delete_messages", "ids": [file_id]})
        self.assertEqual((await self.event(peer_ws, "error"))["request"], "delete_messages")
        await host_ws.send_json({"action": "delete_messages", "ids": [file_id]})
        self.assertEqual((await self.event(host_ws, "delete_confirmed"))["ids"], [file_id])
        self.assertEqual((await self.event(peer_ws, "messages_deleted"))["ids"], [file_id])
        self.assertEqual((await peer.get(url)).status, 404)
        self.assertEqual(list((self.root / "uploads").iterdir()), [])
        self.assertEqual(server.load_json(self.root / "data" / "messages.json", None), [])

    async def test_qq_reconnect_identifies_after_an_unconfirmed_resume(self):
        inbox = server.QQInbox("123", "secret", self.root / "data", None, AsyncMock(), None, receive_text=None)
        inbox.session_id, inbox.sequence = "pre-sleep-session", 17
        hello = {"op": 10, "d": {"heartbeat_interval": 30000}}
        closed = WSMessage(web.WSMsgType.CLOSED, None, None)
        ready = WSMessage(web.WSMsgType.TEXT, json.dumps({
            "op": 0, "t": "READY", "s": 1, "d": {"session_id": "fresh-session"},
        }), None)
        sockets = iter([
            SimpleNamespace(close_code=1006, receive_json=AsyncMock(return_value=hello),
                            send_json=AsyncMock(), receive=AsyncMock(return_value=closed)),
            SimpleNamespace(close_code=1006, receive_json=AsyncMock(return_value=hello),
                            send_json=AsyncMock(), receive=AsyncMock(side_effect=[ready, closed])),
        ])

        @asynccontextmanager
        async def connect_socket(*_args, **_kwargs):
            socket = next(sockets)
            yield socket
            attempted.append(socket.send_json.call_args.args[0])

        attempted = []
        http = SimpleNamespace(ws_connect=connect_socket)
        with patch.object(inbox, "api", new=AsyncMock(return_value={"url": "wss://gateway.qq.com"})), patch.object(
            inbox, "authorization", new=AsyncMock(return_value="QQBot test-token"),
        ):
            await inbox.connect(http)
            self.assertIsNone(inbox.session_id)
            await inbox.connect(http)

        self.assertEqual(attempted[0]["op"], 6)
        self.assertEqual(attempted[0]["d"]["seq"], 17)
        self.assertEqual(attempted[1]["op"], 2)
        self.assertEqual(inbox.session_id, "fresh-session")
        self.assertTrue(inbox.online)

    async def test_qq_setup_validates_credentials_and_shows_live_binding(self):
        await self.pair(self.host, host=True)
        peer = await self.client()
        await self.pair(peer)
        host_ws, _ = await self.socket(self.host, host=True)
        endpoint = "/api/qq/setup"
        credentials = {"app_id": "123456", "app_secret": "qq-test-secret"}
        config_file = self.root / "data" / "qq-bot.json"
        self.assertEqual(await (await self.host.get(endpoint)).json(), {"inbox": None})
        self.assertEqual((await peer.get(endpoint, headers=self.lan_headers)).status, 403)
        self.assertEqual((await peer.post(endpoint, json=credentials, headers=self.lan_headers)).status, 403)
        self.assertEqual((await self.host.post(endpoint, json={"app_id": "invalid"})).status, 400)
        bad_origin = {"Origin": "https://example.com"}
        self.assertEqual((await self.host.post(endpoint, json=credentials, headers=bad_origin)).status, 403)

        async def start(inbox):
            await inbox.set_status(True)
            await asyncio.Future()

        with patch.object(server.QQInbox, "run", start), patch.object(
            server.QQInbox, "verify_credentials", new_callable=AsyncMock,
        ) as verify:
            verify.side_effect = ValueError("QQ 未接受凭证")
            invalid = await self.host.post(endpoint, json=credentials)
            self.assertEqual(invalid.status, 400)
            self.assertNotIn(credentials["app_secret"], await invalid.text())
            self.assertFalse(config_file.exists())

            verify.side_effect = None
            accepted = await self.host.post(endpoint, json=credentials)
            self.assertEqual(accepted.status, 200, await accepted.text())
            self.assertNotIn(credentials["app_secret"], await accepted.text())
            self.assertEqual(server.load_json(config_file, None), credentials)
            while True:
                device = (await self.event(host_ws, "device_update"))["device"]
                if device["id"] == server.QQ_INBOX and device["online"]:
                    break
            self.assertEqual(device["id"], server.QQ_INBOX)
            self.assertTrue(device["pair_code"])

            inbox = self.app[server.STATE].qq_inbox
            with patch.object(inbox, "api", new_callable=AsyncMock):
                await inbox.handle_message(None, {
                    "id": "pair-message", "author": {"user_openid": "owner"},
                    "content": f"绑定 {device['pair_code']}",
                })
            self.assertIsNone((await self.event(host_ws, "device_update"))["device"]["pair_code"])
            status = await (await self.host.get(endpoint)).json()
            self.assertTrue(status["inbox"]["online"])
            self.assertIsNone(status["inbox"]["pair_code"])
            verify.side_effect = ValueError("QQ 未接受凭证")
            self.assertEqual((await self.host.post(endpoint, json={**credentials, "app_id": "9"})).status, 400)
            self.assertIs(self.app[server.STATE].qq_inbox, inbox)
            self.assertEqual(server.load_json(config_file, None), credentials)

    async def test_qq_inbox_pairing_upload_and_host_only_access(self):
        state = self.app[server.STATE]

        async def receive(upload_id, write):
            return await server.store_upload(state, server.QQ_INBOX, server.QQ_INBOX, upload_id, write)

        receive_text = AsyncMock()
        inbox = state.qq_inbox = server.QQInbox(
            "123", "secret", self.root / "data", receive, AsyncMock(), server.save_json,
            receive_text=receive_text,
        )
        await self.pair(self.host, host=True)
        peer = await self.client()
        await self.pair(peer)
        host_ws, host = await self.socket(self.host, host=True)
        peer_ws, guest = await self.socket(peer)
        self.assertEqual(host["devices"][-1]["pair_code"], inbox.pair_code)
        self.assertNotIn(server.QQ_INBOX, [device["id"] for device in guest["devices"]])

        content = b"QQ attachment"

        async def download(_, attachment, output):
            output.write(content)
            return attachment["filename"]

        paired = {"author": {"user_openid": "owner"}, "id": "pair", "content": f"绑定 {inbox.pair_code}"}
        message = {"author": paired["author"], "id": "file", "attachments": [{"filename": "test.pdf"}]}
        with patch.object(inbox, "api", new_callable=AsyncMock) as api, patch.object(inbox, "download", download):
            await inbox.handle_message(None, paired)
            self.assertIsNone(inbox.pair_code)
            await inbox.handle_message(None, {**message, "author": {"user_openid": "other"}})
            self.assertEqual(state.history, [])
            await inbox.handle_message(None, message)
            await inbox.handle_message(None, message)
            self.assertEqual(len(state.history), 1)
            self.assertIn("已保存 1 个附件", api.call_args.kwargs["json"]["content"])

        file_id = (await self.event(host_ws, "new_message"))["message"]["id"]
        url = f"/api/download/{file_id}"
        response = await self.host.get(url)
        self.assertEqual(await response.read(), content)
        self.assertEqual((await peer.get(url, headers=self.lan_headers)).status, 404)
        await peer_ws.send_json({"action": "send_message", "to": server.QQ_INBOX, "content": "test"})
        for _ in range(10):
            event = await peer_ws.receive_json(timeout=3)
            self.assertNotEqual(event["action"], "new_message")
            if event["action"] == "error":
                break
        self.assertEqual(event["action"], "error")
        _, reconnected_guest = await self.socket(peer)
        self.assertEqual(reconnected_guest["history"], [])
        await host_ws.send_json({"action": "delete_messages", "ids": [file_id]})
        self.assertEqual((await self.event(host_ws, "delete_confirmed"))["ids"], [file_id])
        self.assertEqual((await self.host.get(url)).status, 404)

        inbox.http = object()
        inbox.online = True
        await peer_ws.send_json({"action": "send_qq_text", "content": "guest attempt"})
        self.assertEqual((await self.event(peer_ws, "error"))["request"], "send_qq_text")
        with patch.object(inbox, "api", new_callable=AsyncMock, return_value={"id": "qq-id"}) as api:
            await inbox.handle_message(None, {"author": paired["author"], "id": "text", "content": "手机消息"})
            receive_text.assert_awaited_once()
            self.assertEqual(receive_text.call_args.args[1], "手机消息")
            api.assert_not_awaited()

            await host_ws.send_json({"action": "send_qq_text", "content": "电脑消息"})
            self.assertTrue((await self.event(host_ws, "qq_text_sent"))["saved"])
            sent = (await self.event(host_ws, "new_message"))["message"]
            self.assertEqual(sent["content"], "电脑消息")
            self.assertEqual(api.call_args.args[2], "/v2/users/owner/messages")
            self.assertEqual(api.call_args.kwargs["json"], {
                "msg_type": 0, "content": "电脑消息", "msg_id": "text", "msg_seq": 1,
            })

            inbox.reply_window = None
            api.side_effect = QQRequestRejected("unavailable")
            await host_ws.send_json({"action": "send_qq_text", "content": "主动消息"})
            rejection = await self.event(host_ws, "error")
            self.assertIn("主动发送", rejection["message"])
            self.assertNotIn("msg_id", api.call_args.kwargs["json"])
            self.assertEqual([entry["content"] for entry in state.history], ["电脑消息"])
            _, guest = await self.socket(peer)
            self.assertEqual(guest["history"], [])

        upload_id = "a" * 32

        async def upload_to_qq(client, data, headers=None):
            body = FormData()
            body.add_field("file", io.BytesIO(data), filename="demo.txt")
            return await client.post(f"/api/upload?to={server.QQ_INBOX}&upload_id={upload_id}",
                                     data=body, headers=headers)

        with patch.object(inbox, "api", new_callable=AsyncMock) as api:
            self.assertEqual((await upload_to_qq(peer, b"blocked", self.lan_headers)).status, 403)
            self.assertEqual((await upload_to_qq(self.host, b"x" * (server.MAX_QQ_SEND_SIZE + 1))).status, 413)
            api.assert_not_awaited()

            api.side_effect = QQRequestRejected("unavailable")
            self.assertEqual((await upload_to_qq(self.host, b"QQ file")).status, 400)
            self.assertEqual(list(state.upload_dir.iterdir()), [])
            api.reset_mock()
            api.side_effect = [{"file_info": "opaque-token"}, {"id": "outgoing-attachment"}]
            response = await upload_to_qq(self.host, b"QQ file")
            self.assertEqual(response.status, 200, await response.text())
            entry = (await response.json())["message"]
            self.assertEqual(entry["filename"], "demo.txt")
            self.assertEqual(api.call_args_list[0].args[2], "/v2/users/owner/files")
            self.assertEqual(api.call_args_list[0].kwargs["json"], {
                "file_type": 4, "file_name": "demo.txt", "file_data": "UVEgZmlsZQ==", "srv_send_msg": False,
            })
            self.assertEqual(api.call_args_list[1].kwargs["json"]["media"], {"file_info": "opaque-token"})
            repeated = await upload_to_qq(self.host, b"QQ file")
            self.assertEqual((await repeated.json())["message"]["id"], entry["id"])
            self.assertEqual(api.await_count, 2)
            url = f"/api/download/{entry['id']}"
            self.assertEqual(await (await self.host.get(url)).read(), b"QQ file")
            self.assertEqual((await peer.get(url, headers=self.lan_headers)).status, 404)

    async def test_download_legacy_attachment_after_restart(self):
        session = (await self.pair(self.host, host=True)).cookies[server.SESSION_COOKIE].value
        state = self.app[server.STATE]
        (state.upload_dir / "legacy.txt").write_bytes(b"legacy file")
        file_id = "abcdefabcdef"
        state.append_message(server.new_message(
            state, next(iter(state.devices)), "all", "file", "legacy.txt",
            id=file_id, filename="旧附件.txt", size=11,
        ))
        await self.http.close()
        restarted = server.create_app(
            data_dir=self.root / "data", upload_dir=self.root / "uploads", lan_ip="192.168.1.20",
        )
        async with TestClient(TestServer(restarted)) as client:
            response = await client.get(
                f"/api/download/{file_id}", cookies={server.SESSION_COOKIE: session},
            )
            self.assertEqual(response.status, 200)
            self.assertEqual(await response.read(), b"legacy file")

    async def test_disk_full_releases_failed_upload_and_allows_retry(self):
        await self.pair(self.host, host=True)
        upload_id = "a" * 32
        with patch.object(server.os, "fsync", side_effect=OSError(errno.ENOSPC, "disk full")):
            first = await self.upload(self.host, "all", upload_id=upload_id)
            self.assertEqual(first.status, 507, await first.text())
            self.assertEqual(list((self.root / "uploads").iterdir()), [])
        second = await self.upload(self.host, "all", upload_id=upload_id)
        self.assertEqual(second.status, 200, await second.text())
        third = await self.upload(self.host, "all", b"different", upload_id=upload_id)
        self.assertEqual(await second.json(), await third.json())
        self.assertEqual(len(self.app[server.STATE].history), 1)
        self.assertEqual(len(list((self.root / "uploads").iterdir())), 1)

    async def test_folder_upload_download_and_path_rejection(self):
        await self.pair(self.host, host=True)
        peer = await self.client()
        await self.pair(peer)
        observer = await self.client()
        await self.pair(observer)
        host_ws, host = await self.socket(self.host, host=True)
        peer_ws, device = await self.socket(peer)

        form = FormData()
        form.add_field("directory:" + quote("空目录"), "")
        form.add_field("file:" + quote("子目录/文件 #1.txt", safe=""), b"nested", filename="file")
        result = await self.host.post(
            "/api/upload-folder", params={"to": device["device_id"], "name": "资料"}, data=form,
        )
        self.assertEqual(result.status, 200, await result.text())
        entry = (await self.event(peer_ws, "new_message"))["message"]
        self.assertEqual(entry["folder_name"], "资料")
        self.assertEqual(entry["filename"], "资料.zip")
        self.assertEqual(entry["from_id"], host["device_id"])
        self.assertFalse(entry["preview"])
        url = f"/api/download/{entry['id']}"
        self.assertEqual((await observer.get(url)).status, 404)
        response = await peer.get(url)
        with zipfile.ZipFile(io.BytesIO(await response.read())) as archive:
            self.assertTrue(archive.getinfo("资料/空目录/").is_dir())
            self.assertEqual(archive.read("资料/子目录/文件 #1.txt"), b"nested")

        for paths in (("../escape",), ("a", "a/b"), ("a", "A")):
            with self.subTest(paths=paths):
                form = FormData()
                for path in paths:
                    form.add_field("file:" + quote(path, safe=""), b"x", filename="file")
                denied = await self.host.post("/api/upload-folder", params={"name": "资料"}, data=form)
                self.assertEqual(denied.status, 400, await denied.text())
        self.assertEqual(len(list((self.root / "uploads").iterdir())), 1)
        await host_ws.send_json({"action": "delete_messages", "ids": [entry["id"]]})
        await self.event(host_ws, "delete_confirmed")
        self.assertEqual((await peer.get(url)).status, 404)
        self.assertEqual(list((self.root / "uploads").iterdir()), [])

    async def test_interrupted_upload_cleans_up_and_can_retry(self):
        await self.pair(self.host, host=True)
        upload_id = "b" * 32

        async def partial_body():
            yield (b'--test\r\nContent-Disposition: form-data; name="file"; filename="test"\r\n\r\n'
                   + b"x" * (server.UPLOAD_CHUNK_SIZE * 3))
            await asyncio.Future()

        pending = asyncio.create_task(self.host.post(
            "/api/upload", params={"upload_id": upload_id}, data=partial_body(),
            headers={"Content-Type": "multipart/form-data; boundary=test"},
        ))

        async def wait_until(predicate):
            while not predicate():
                await asyncio.sleep(0.01)

        upload_dir = self.root / "uploads"
        try:
            await asyncio.wait_for(wait_until(lambda: any(
                path.stat().st_size for path in upload_dir.glob("*.part")
            )), 3)
            conflict = await self.upload(self.host, "all", upload_id=upload_id)
            self.assertEqual(conflict.status, 409)
        finally:
            pending.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await pending
        await asyncio.wait_for(wait_until(lambda: not list(upload_dir.iterdir())), 3)
        self.assertFalse(self.app[server.STATE].history)
        retry = await self.upload(self.host, "all", upload_id=upload_id)
        self.assertEqual(retry.status, 200, await retry.text())

    async def test_pairing_codes_are_single_use(self):
        await self.pair(self.host, host=True)
        first = await self.client()
        second = await self.client()
        info = await (await self.host.get("/api/lan-info")).json()
        self.assertTrue(info["qr"])
        for client, expected in ((first, 200), (second, 403)):
            response = await client.post(
                "/api/session", json={"code": info["code"]}, headers=self.lan_headers,
            )
            self.assertEqual(response.status, expected)


if __name__ == "__main__":
    unittest.main()

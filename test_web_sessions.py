"""Проверки временного переподключения и независимости вкладок."""
import asyncio
import json
import unittest
from aiohttp import WSMsgType
from aiohttp.test_utils import TestClient, TestServer
import server


class WebSessionsTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.client = TestClient(TestServer(server.create_app()))
        await self.client.start_server()
        self.sockets = []

    async def asyncTearDown(self):
        for socket in self.sockets:
            await socket.close()
        await self.client.close()

    async def connect(self, session):
        ws = await self.client.ws_connect('/ws')
        self.sockets.append(ws)
        await ws.send_json({'type': 'hello', 'session': session, 'rows': 30, 'cols': 65})
        ready = await ws.receive_json(timeout=5)
        self.assertEqual(ready['type'], 'ready')
        return ws, ready

    async def read_until(self, ws, needle):
        raw = bytearray()
        async with asyncio.timeout(8):
            while needle not in raw.decode('utf-8', errors='replace'):
                msg = await ws.receive()
                self.assertEqual(msg.type, WSMsgType.BINARY)
                raw.extend(msg.data)
        return raw.decode('utf-8', errors='replace')

    async def test_reconnect_restores_screen_and_process(self):
        key = 'test-session-one-0123456789'
        ws, ready = await self.connect(key)
        self.assertFalse(ready['resumed'])
        await self.read_until(ws, 'Главное меню')
        await ws.send_json({'type': 'input', 'data': '1\r'})
        await self.read_until(ws, 'Как зовут')
        pid = server._sessions[key].proc.pid
        await ws.send_json({'type': 'input', 'data': 'Гость\r'})
        await self.read_until(ws, 'ВЫБОР ПЕРСОНАЖА')
        await ws.close()
        await asyncio.sleep(.1)
        ws2, ready2 = await self.connect(key)
        self.assertTrue(ready2['resumed'])
        self.assertEqual(pid, server._sessions[key].proc.pid)
        replay = await self.read_until(ws2, 'ВЫБОР ПЕРСОНАЖА')
        self.assertIn('Гость', replay)
        await ws2.send_json({'type': 'input', 'data': '1\r'})
        await self.read_until(ws2, 'Берёшь этого героя')
        await ws2.send_json({'type': 'ping'})
        while True:
            msg = await asyncio.wait_for(ws2.receive(), timeout=5)
            if msg.type == WSMsgType.TEXT and json.loads(msg.data).get('type') == 'pong':
                break

    async def test_restart_does_not_affect_other_session(self):
        one = 'test-session-one-0123456789'
        two = 'test-session-two-0123456789'
        ws1, _ = await self.connect(one)
        await self.read_until(ws1, 'Главное меню')
        ws2, _ = await self.connect(two)
        await self.read_until(ws2, 'Главное меню')
        await ws2.send_json({'type': 'input', 'data': '1\r'})
        await self.read_until(ws2, 'Как зовут')
        second_pid = server._sessions[two].proc.pid
        result = await self.client.post('/restart', json={'session': one})
        self.assertEqual(result.status, 200)
        self.assertNotIn(one, server._sessions)
        self.assertEqual(server._sessions[two].proc.pid, second_pid)
        await ws2.send_json({'type': 'input', 'data': 'Друг\r'})
        await self.read_until(ws2, 'ВЫБОР ПЕРСОНАЖА')
        ws3, ready = await self.connect(one)
        self.assertFalse(ready['resumed'])
        await self.read_until(ws3, 'Главное меню')

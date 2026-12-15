
import json
import os
import sys
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

# Add project root to path
current_dir = os.path.dirname(os.path.abspath(__file__))
project_root = os.path.dirname(current_dir)
sys.path.insert(0, project_root)

from migasfree_connect.tunnel import TunnelEngine  # noqa: E402

class TestTunnelEngine(unittest.IsolatedAsyncioTestCase):

    def setUp(self):
        self.engine = TunnelEngine(local_port=1234, service="ssh")

    def test_init(self):
        self.assertEqual(self.engine.local_port, 1234)
        self.assertEqual(self.engine.service, "ssh")
        self.assertFalse(self.engine.active)

    def test_get_ssl_context_none(self):
        self.engine.relay_url = "ws://relay.example.com"
        ctx = self.engine._get_ssl_context()
        self.assertIsNone(ctx)

    def test_get_ssl_context_wss(self):
        self.engine.relay_url = 'WSS://relay.example.com'
        ctx = self.engine._get_ssl_context()
        self.assertIsNotNone(ctx)
        self.assertEqual(ctx.verify_mode, __import__('ssl').CERT_REQUIRED)
        self.assertTrue(ctx.check_hostname)

    async def test_start_fail_no_relay(self):
        with self.assertRaises(ValueError):
            await self.engine.start({})

    @patch('websockets.connect', new_callable=AsyncMock)
    async def test_handle_tcp_client_flow(self, mock_ws_connect):
        # Mock WebSocket
        mock_ws = AsyncMock()
        mock_ws.recv.side_effect = [
            json.dumps({"type": "connect_ok"}),
            json.dumps({"type": "tunnel_started"})
        ]
        # Simulate receiving data from WS
        mock_ws.__aiter__.return_value = [
            json.dumps({"type": "tunnel_data", "data": "48656c6c6f"}), # "Hello" in hex
            json.dumps({"type": "tunnel_closed"})
        ]
        mock_ws_connect.return_value = mock_ws
        
        # Mock StreamReader/Writer
        mock_reader = AsyncMock()
        mock_reader.read.side_effect = [b"World", b""] # Data TO websocket
        mock_writer = MagicMock()
        mock_writer.drain = AsyncMock()
        mock_writer.wait_closed = AsyncMock()

        self.engine.active = True
        self.engine.selected_agent = {"id": "agent1", "relay": "ws://relay"}
        self.engine.relay_url = "ws://relay"
        
        await self.engine._handle_tcp_client(mock_reader, mock_writer)
        
        # Check if "World" was sent to WS (hex encoded)
        # One of the calls to ws.send should contain "576f726c64"
        sent_messages = [json.loads(c.args[0]) for c in mock_ws.send.call_args_list]
        self.assertTrue(any(m.get("data") == "576f726c64" for m in sent_messages if m.get("type") == "tunnel_data"))
        
        # Check if "Hello" (from WS) was written to TCP
        mock_writer.write.assert_called_with(b"Hello")

    async def test_stop(self):
        self.engine.server = MagicMock()
        self.engine.server.wait_closed = AsyncMock()
        self.engine.active = True
        
        # Mock active connections
        mock_ws = AsyncMock()
        mock_writer = MagicMock()
        mock_writer.wait_closed = AsyncMock()
        self.engine.active_connections = {
            "t1": {"ws": mock_ws, "writer": mock_writer, "tasks": [MagicMock()]}
        }
        
        await self.engine.stop()
        self.assertFalse(self.engine.active)
        mock_ws.close.assert_called_once()
        mock_writer.close.assert_called_once()
        self.engine.server.close.assert_called_once()

    def test_get_ssl_context_no_ca(self):
        self.engine.relay_url = "wss://relay"
        self.engine.ca = None
        ctx = self.engine._get_ssl_context()
        self.assertIsNotNone(ctx)
        self.assertEqual(ctx.verify_mode, __import__('ssl').CERT_REQUIRED)
        self.assertTrue(ctx.check_hostname)

    def test_get_ssl_context_no_verify_hostname_without_ca_raises(self):
        self.engine.relay_url = "wss://relay"
        self.engine.ca = None
        self.engine.verify_hostname = False
        with self.assertRaises(ValueError):
            self.engine._get_ssl_context()

    async def test_start_ephemeral_port_updates_local_port(self):
        engine = TunnelEngine(local_port=0, service="ssh")
        await engine.start({"id": "agent1", "relay": "ws://relay"})
        try:
            self.assertGreater(engine.local_port, 0)
            self.assertLessEqual(engine.local_port, 65535)
        finally:
            await engine.stop()

    def test_is_ws_open_legacy_and_v14(self):
        legacy_open = MagicMock(open=True)
        legacy_closed = MagicMock(open=False)
        self.assertTrue(TunnelEngine._is_ws_open(legacy_open))
        self.assertFalse(TunnelEngine._is_ws_open(legacy_closed))

        v14_open = MagicMock(spec=['state'])
        v14_open.state = MagicMock()
        v14_open.state.name = 'OPEN'
        v14_closed = MagicMock(spec=['state'])
        v14_closed.state = MagicMock()
        v14_closed.state.name = 'CLOSED'
        self.assertTrue(TunnelEngine._is_ws_open(v14_open))
        self.assertFalse(TunnelEngine._is_ws_open(v14_closed))

    @patch('websockets.connect', new_callable=AsyncMock)
    async def test_connect_relay_headers_kwarg(self, mock_ws_connect):
        await self.engine.connect_relay("ws://relay", extra_headers={"X-Agent-ID": "1"})
        kwargs = mock_ws_connect.call_args.kwargs
        self.assertTrue("additional_headers" in kwargs or "extra_headers" in kwargs)

    def test_validate_relay_url_warns_on_ws(self):
        with self.assertLogs('migasfree_connect.tunnel', level='WARNING') as cm:
            url = TunnelEngine.validate_relay_url('ws://relay.example.com/ws')
        self.assertEqual(url, 'ws://relay.example.com/ws')
        self.assertTrue(any('ws://' in msg for msg in cm.output))

    def test_validate_relay_url_rejects_invalid_scheme(self):
        for bad in ('', None, 'http://relay.example.com', 'wss://'):
            with self.assertRaises(ValueError):
                TunnelEngine.validate_relay_url(bad)

if __name__ == '__main__':
    unittest.main()

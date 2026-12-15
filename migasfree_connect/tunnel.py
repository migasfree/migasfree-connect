
import asyncio
import inspect
import json
import logging
import ssl
import uuid
from contextlib import suppress
from typing import Any, Dict, Optional
from urllib.parse import urlparse

import websockets

from .ssl_config import SSLConfig
from .utils.crypto import extract_cn_from_cert

logger = logging.getLogger(__name__)

BUFFER_SIZE = 8192
WEBSOCKET_CONFIG = {
    'ping_interval': 20,
    'ping_timeout': 60,
    'close_timeout': 10,
    'max_size': 10**7,
}

class TunnelEngine:
    """
    Core engine for establishing TCP-over-WebSocket tunnels.
    """
    def __init__(
        self,
        local_port: int,
        service: str,
        cert: Optional[str] = None,
        key: Optional[str] = None,
        ca: Optional[str] = None,
        verify_hostname: bool = True,
    ) -> None:
        self.local_port = local_port
        self.service = service
        self.cert = cert
        self.key = key
        self.ca = ca
        self.verify_hostname = verify_hostname
        self.client_cn = extract_cn_from_cert(self.cert) if self.cert else None

        self.active = False
        self.server: Optional[asyncio.AbstractServer] = None
        self.active_connections: Dict[str, dict] = {}
        self.relay_url: Optional[str] = None
        self.selected_agent: Optional[dict] = None

    @staticmethod
    def validate_relay_url(relay_url: Optional[str]) -> str:
        """Validates relay WebSocket URL and warns on unencrypted ws:// scheme."""
        if not isinstance(relay_url, str) or not relay_url:
            raise ValueError('Agent has no registered Relay URL')
        parsed = urlparse(relay_url)
        if parsed.scheme not in ('ws', 'wss') or not parsed.netloc:
            raise ValueError(f'Invalid relay WebSocket URL: {relay_url}')
        if parsed.scheme == 'ws':
            msg = 'Relay URL uses unencrypted ws:// scheme; traffic is not TLS-protected.'
            logger.warning(msg)
            print(f'⚠️  Warning: {msg}')
        return relay_url

    async def start(self, agent: dict) -> None:
        """Starts the local TCP server."""
        self.selected_agent = agent
        self.relay_url = self.validate_relay_url(agent.get('relay'))

        self.server = await asyncio.start_server(
            self._handle_tcp_client,
            '127.0.0.1',
            self.local_port,
        )
        if self.local_port == 0 and self.server.sockets:
            self.local_port = self.server.sockets[0].getsockname()[1]
        self.active = True
        print(f'✅ Tunnel listening on port {self.local_port}')

    async def stop(self) -> None:
        """Stops the engine and closes all connections."""
        self.active = False
        for _tunnel_id, conn in list(self.active_connections.items()):
            tasks = conn.get('tasks', [])
            for task in tasks:
                if not task.done():
                    task.cancel()
            if tasks:
                with suppress(Exception):
                    await asyncio.gather(*tasks, return_exceptions=True)

            ws = conn.get('ws')
            if ws:
                with suppress(Exception):
                    await ws.close()

            writer = conn.get('writer')
            if writer:
                with suppress(Exception):
                    writer.close()
                    await writer.wait_closed()
        self.active_connections.clear()
        if self.server:
            self.server.close()
            await self.server.wait_closed()
            print('🔌 Tunnel closed')

    def _get_ssl_context(self, relay_url: Optional[str] = None) -> Optional[ssl.SSLContext]:
        target_url = relay_url if relay_url is not None else self.relay_url
        if not target_url or urlparse(target_url).scheme != 'wss':
            return None

        ssl_config = SSLConfig(
            key_file=self.key,
            cert_file=self.cert,
            ca_file=self.ca,
            verify_hostname=self.verify_hostname,
        )
        return ssl_config.context

    @staticmethod
    def _is_ws_open(ws: Any) -> bool:
        open_attr = getattr(ws, 'open', None)
        if isinstance(open_attr, bool):
            return open_attr
        state = getattr(ws, 'state', None)
        return getattr(state, 'name', None) == 'OPEN'

    async def connect_relay(
        self,
        relay_url: str,
        extra_headers: Optional[Dict[str, str]] = None,
        timeout: float = 5.0,
    ) -> Any:
        """Opens a WebSocket connection to the Relay server with compatible header kwargs."""
        connect_kwargs: Dict[str, Any] = WEBSOCKET_CONFIG.copy()
        ssl_ctx = self._get_ssl_context(relay_url)
        if ssl_ctx:
            connect_kwargs['ssl'] = ssl_ctx

        if extra_headers:
            try:
                params = inspect.signature(websockets.connect).parameters
                header_key = 'additional_headers' if 'additional_headers' in params else 'extra_headers'
            except (TypeError, ValueError):
                header_key = 'extra_headers'
            connect_kwargs[header_key] = extra_headers

        try:
            return await asyncio.wait_for(websockets.connect(relay_url, **connect_kwargs), timeout=timeout)
        except TypeError as e:
            if extra_headers and 'extra_headers' in str(e) and 'extra_headers' in connect_kwargs:
                del connect_kwargs['extra_headers']
                connect_kwargs['additional_headers'] = extra_headers
                return await asyncio.wait_for(websockets.connect(relay_url, **connect_kwargs), timeout=timeout)
            raise

    async def _handle_tcp_client(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        tunnel_id = f'cli-{uuid.uuid4()}'
        ws = None
        try:
            if not self.relay_url or not self.selected_agent:
                raise ValueError('TunnelEngine is not started with a valid agent/relay')

            extra_headers = {'X-Agent-ID': str(self.selected_agent['id'])}
            if self.selected_agent.get('server_ip'):
                extra_headers['X-Server-IP'] = str(self.selected_agent['server_ip'])

            ws = await self.connect_relay(self.relay_url, extra_headers=extra_headers)

            # Protocol handshake
            await ws.send(json.dumps({'type': 'connect_client', 'mode': 'tcp_tunnel'}))
            connect_ack_raw = await asyncio.wait_for(ws.recv(), timeout=10)
            connect_ack = json.loads(connect_ack_raw)
            if connect_ack.get('type') == 'error':
                logger.error(f"Relay connection rejected: {connect_ack.get('message')}")
                return

            await ws.send(json.dumps({
                'type': 'start_tcp_tunnel',
                'id': self.selected_agent['id'],
                'tunnel_id': tunnel_id,
                'service': self.service,
                'client_cn': self.client_cn,
            }))

            resp = await asyncio.wait_for(ws.recv(), timeout=10)
            resp_data = json.loads(resp)
            if resp_data.get('type') != 'tunnel_started':
                logger.error(f"Error starting tunnel: {resp_data.get('message')}")
                return

            async def tcp_to_ws() -> None:
                try:
                    while self.active:
                        data = await reader.read(BUFFER_SIZE)
                        if not data:
                            break
                        await ws.send(json.dumps({'type': 'tunnel_data', 'tunnel_id': tunnel_id, 'data': data.hex()}))
                except asyncio.CancelledError:
                    raise
                except Exception as exc:
                    logger.debug(f'tcp_to_ws ended ({tunnel_id}): {exc}')

            async def ws_to_tcp() -> None:
                try:
                    async for msg in ws:
                        if not self.active:
                            break
                        message = json.loads(msg)
                        if message.get('type') == 'tunnel_data':
                            data_hex = message.get('data', '')
                            if data_hex:
                                writer.write(bytes.fromhex(data_hex))
                                await writer.drain()
                        elif message.get('type') == 'tunnel_closed':
                            break
                except asyncio.CancelledError:
                    raise
                except Exception as exc:
                    logger.debug(f'ws_to_tcp ended ({tunnel_id}): {exc}')

            task_tcp = asyncio.create_task(tcp_to_ws())
            task_ws = asyncio.create_task(ws_to_tcp())
            self.active_connections[tunnel_id] = {'ws': ws, 'writer': writer, 'tasks': [task_tcp, task_ws]}
            _done, pending = await asyncio.wait({task_tcp, task_ws}, return_when=asyncio.FIRST_COMPLETED)
            for pending_task in pending:
                pending_task.cancel()
            if pending:
                await asyncio.gather(*pending, return_exceptions=True)

        except Exception as e:
            if self.active:
                logger.error(f"Tunnel error: {e}")
        finally:
            self.active_connections.pop(tunnel_id, None)
            if ws:
                with suppress(Exception):
                    if self._is_ws_open(ws):
                        await ws.send(json.dumps({'type': 'close_tunnel', 'tunnel_id': tunnel_id}))
                    await ws.close()
            with suppress(Exception):
                writer.close()
                await writer.wait_closed()

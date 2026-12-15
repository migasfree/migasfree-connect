
import argparse
import asyncio
import json
import logging
import sys
import uuid
from contextlib import suppress
from typing import Optional

from .auth import check_credentials
from .launcher import execute_client_async
from .manager import ManagerClient
from .ssl_config import to_bool
from .tunnel import TunnelEngine

# Try migasfree-client integration
try:
    from migasfree_client import settings
    from migasfree_client.utils import get_config

    _client_conf = get_config(settings.CONF_FILE, 'client') or {}
    FQDN = (_client_conf.get('server') or '').strip()
    VERIFY_HOSTNAME = to_bool(_client_conf.get('verify_hostname', True), default=True)
except Exception:
    FQDN = ''
    VERIFY_HOSTNAME = True


async def execute_remote_command(
    engine: TunnelEngine,
    manager: ManagerClient,
    command: str,
    agent_id: Optional[str] = None,
) -> int:
    """Executes a command on the remote agent directly via WebSocket."""
    print('=' * 70)
    print('🔧 Remote Command Execution')
    print('=' * 70)

    agent = await manager.select_agent(agent_id)
    if not agent:
        return 1

    try:
        relay_url = engine.validate_relay_url(agent.get('relay'))
    except ValueError as exc:
        print(f'❌ {exc}')
        return 1

    exec_id = f'exec-{uuid.uuid4()}'
    print(f'✅ Target: {agent["name"]}')
    print(f'✅ Command: {command}')
    print()

    extra_headers = {'X-Agent-ID': str(agent['id'])}
    if agent.get('server_ip'):
        extra_headers['X-Server-IP'] = str(agent['server_ip'])

    ws = None
    try:
        ws = await engine.connect_relay(relay_url, extra_headers=extra_headers)
        await ws.send(json.dumps({'type': 'connect_client', 'mode': 'exec'}))
        ack_raw = await asyncio.wait_for(ws.recv(), timeout=10)
        ack_data = json.loads(ack_raw)
        if ack_data.get('type') == 'error':
            print(f"❌ Error: {ack_data.get('message', 'Relay rejected connection')}")
            return 1

        await ws.send(json.dumps({
            'type': 'execute_command',
            'id': agent['id'],
            'exec_id': exec_id,
            'command': command,
            'client_cn': engine.client_cn,
        }))

        resp = await asyncio.wait_for(ws.recv(), timeout=10)
        resp_data = json.loads(resp)
        if resp_data.get('type') != 'exec_started':
            print(f"❌ Error: {resp_data.get('error', 'Unexpected response')}")
            return 1

        print('✅ Execution started\n' + '-' * 70)
        exit_code: Optional[int] = None
        async for message_raw in ws:
            message = json.loads(message_raw)
            msg_type = message.get('type')
            if msg_type == 'exec_output':
                print(message.get('data', ''), end='', flush=True)
            elif msg_type == 'exec_complete':
                exit_code = int(message.get('exit_code', 0))
                break
            elif msg_type == 'exec_error':
                print(f'\n❌ Execution error: {message.get("error")}')
                return 1

        print('\n' + '-' * 70)
        return exit_code if exit_code is not None else 1
    except Exception as e:
        print(f'❌ Error: {e}')
        return 1
    finally:
        if ws is not None:
            with suppress(Exception):
                await ws.close()

async def run_cli() -> int:
    parser = argparse.ArgumentParser(description='Migasfree Connect - Multi-protocol Tunnel Client')
    parser.add_argument('user', nargs='?', help='User for SSH/RDP')
    parser.add_argument('-t', '--type', default='ssh', choices=['ssh', 'vnc', 'rdp', 'exec'], help='Service type')
    parser.add_argument('-a', '--agent', help='Agent ID (CID)')
    parser.add_argument('-m', '--manager', default=f'https://{FQDN}' if FQDN else 'https://', help='Manager URL')
    parser.add_argument('-p', '--port', type=int, default=0, help='Local port')
    parser.add_argument('-c', '--command', help='Remote command (SSH only)')
    parser.add_argument('-e', '--exec-command', help='Remote command (exec mode)')
    parser.add_argument(
        '--no-verify-hostname',
        action='store_false',
        dest='verify_hostname',
        default=VERIFY_HOSTNAME,
        help='Disable TLS hostname verification (requires trusted CA certificate)',
    )
    parser.add_argument('-v', '--debug', action='store_true', help='Enable debug logging')

    args = parser.parse_args()
    logging.basicConfig(
        level=logging.DEBUG if args.debug else logging.WARNING,
        format='%(levelname)s %(name)s: %(message)s',
    )
    
    if args.type == 'ssh' and not args.user:
        parser.error('User required for SSH')
    if args.type == 'exec' and not args.exec_command:
        parser.error('Exec command required (-e)')

    # 1. Credentials
    cert, key, ca = check_credentials(args.manager)

    # 2. Engines
    try:
        manager = ManagerClient(args.manager, cert, key, ca, verify_hostname=args.verify_hostname)
        engine = TunnelEngine(args.port, args.type, cert, key, ca, verify_hostname=args.verify_hostname)
    except (ValueError, FileNotFoundError) as exc:
        print(f'❌ Configuration error: {exc}')
        return 1

    try:
        if args.type == 'exec':
            return await execute_remote_command(engine, manager, args.exec_command, args.agent)

        # 3. Connect Flow
        print('=' * 70)
        print(f'🔐 Tunnel {args.type.upper()} over WebSocket')
        print('=' * 70)

        agent = await manager.select_agent(args.agent)
        if not agent:
            return 1

        try:
            await engine.start(agent)
            exit_code = await execute_client_async(
                args.type, engine.local_port, args.user, [args.command] if args.command else None
            )
            print(f'\n✅ Session {args.type.upper()} finished')
            return exit_code
        finally:
            await engine.stop()
    finally:
        manager.close()

def main() -> None:
    try:
        sys.exit(asyncio.run(run_cli()))
    except KeyboardInterrupt:
        print('\n\n✅ Cancelled by user')
        sys.exit(130)

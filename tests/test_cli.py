import json
import os
import sys
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

# Add project root to path
current_dir = os.path.dirname(os.path.abspath(__file__))
project_root = os.path.dirname(current_dir)
sys.path.insert(0, project_root)

from migasfree_connect.cli import execute_remote_command, run_cli  # noqa: E402
from migasfree_connect.manager import ManagerClient  # noqa: E402
from migasfree_connect.tunnel import TunnelEngine  # noqa: E402


class TestCLI(unittest.IsolatedAsyncioTestCase):
    @patch('websockets.connect', new_callable=AsyncMock)
    @patch('migasfree_connect.manager.ManagerClient.select_agent', new_callable=AsyncMock)
    async def test_execute_remote_command_success(self, mock_select, mock_ws_connect):
        mock_select.return_value = {'id': 'agent1', 'name': 'Agent 1', 'relay': 'wss://relay', 'server_ip': None}

        class AsyncWSMock:
            def __init__(self):
                self.recv_count = 0
                self.closed = False

            async def send(self, data):
                return None

            async def close(self):
                self.closed = True

            async def recv(self):
                self.recv_count += 1
                if self.recv_count == 1:
                    return json.dumps({'type': 'connect_ok'})
                return json.dumps({'type': 'exec_started'})

            def __aiter__(self):
                async def gen():
                    yield json.dumps({'type': 'exec_output', 'data': 'hello'})
                    yield json.dumps({'type': 'exec_complete', 'exit_code': 0})

                return gen()

        ws_mock = AsyncWSMock()
        mock_ws_connect.return_value = ws_mock

        engine = TunnelEngine(0, 'exec')
        manager = ManagerClient('http://manager')

        exit_code = await execute_remote_command(engine, manager, 'ls', agent_id='CID-1')
        self.assertEqual(exit_code, 0)
        mock_select.assert_called_once_with('CID-1')
        self.assertTrue(ws_mock.closed)
        self.assertIn('ssl', mock_ws_connect.call_args.kwargs)

    @patch('websockets.connect', new_callable=AsyncMock)
    @patch('migasfree_connect.manager.ManagerClient.select_agent', new_callable=AsyncMock)
    async def test_execute_remote_command_connect_error_ack(self, mock_select, mock_ws_connect):
        mock_select.return_value = {'id': 'agent1', 'name': 'Agent 1', 'relay': 'ws://relay'}
        ws_mock = AsyncMock()
        ws_mock.recv.return_value = json.dumps({'type': 'error', 'message': 'Forbidden'})
        mock_ws_connect.return_value = ws_mock

        engine = TunnelEngine(0, 'exec')
        manager = ManagerClient('http://manager')
        exit_code = await execute_remote_command(engine, manager, 'ls')
        self.assertEqual(exit_code, 1)
        ws_mock.close.assert_awaited_once()

    @patch('migasfree_connect.cli.argparse.ArgumentParser.parse_args')
    @patch('migasfree_connect.cli.check_credentials')
    @patch('migasfree_connect.cli.execute_remote_command', new_callable=AsyncMock)
    async def test_run_cli_exec_passes_agent(self, mock_exec_remote, mock_creds, mock_args):
        mock_args.return_value = MagicMock(
            user=None,
            type='exec',
            agent='CID-4',
            manager='http://manager',
            port=0,
            command=None,
            exec_command='uptime',
            verify_hostname=True,
            debug=False,
        )
        mock_creds.return_value = ('cert', 'key', 'ca')
        mock_exec_remote.return_value = 0

        exit_code = await run_cli()
        self.assertEqual(exit_code, 0)
        self.assertEqual(mock_exec_remote.call_args.args[2], 'uptime')
        self.assertEqual(mock_exec_remote.call_args.args[3], 'CID-4')

    @patch('migasfree_connect.cli.argparse.ArgumentParser.parse_args')
    @patch('migasfree_connect.cli.check_credentials')
    @patch('migasfree_connect.cli.ManagerClient.select_agent', new_callable=AsyncMock)
    @patch('migasfree_connect.cli.TunnelEngine.start', new_callable=AsyncMock)
    @patch('migasfree_connect.cli.execute_client_async', new_callable=AsyncMock)
    @patch('migasfree_connect.cli.TunnelEngine.stop', new_callable=AsyncMock)
    async def test_run_cli_ssh(self, mock_stop, mock_exec_client, mock_start, mock_select, mock_creds, mock_args):
        mock_args.return_value = MagicMock(
            user='tux',
            type='ssh',
            agent='agent1',
            manager='http://manager',
            port=0,
            command=None,
            exec_command=None,
            verify_hostname=True,
            debug=False,
        )
        mock_creds.return_value = ('cert', 'key', 'ca')
        mock_select.return_value = {'id': 'agent1', 'name': 'Agent 1'}
        mock_exec_client.return_value = 0

        exit_code = await run_cli()
        self.assertEqual(exit_code, 0)
        mock_start.assert_called_once()
        mock_exec_client.assert_called_once()
        mock_stop.assert_called_once()

    @patch('migasfree_connect.cli.argparse.ArgumentParser.parse_args')
    async def test_run_cli_invalid_ssh(self, mock_args):
        mock_args.return_value = MagicMock(
            user=None,
            type='ssh',
            agent='agent1',
            manager='http://manager',
            port=0,
            command=None,
            exec_command=None,
            debug=False,
        )
        with patch('sys.stderr', new_callable=MagicMock), self.assertRaises(SystemExit):
            await run_cli()

    @patch('migasfree_connect.manager.ManagerClient.select_agent', new_callable=AsyncMock)
    async def test_execute_remote_command_no_agent(self, mock_select):
        mock_select.return_value = None
        engine = TunnelEngine(0, 'exec')
        manager = ManagerClient('http://manager')

        exit_code = await execute_remote_command(engine, manager, 'ls')
        self.assertEqual(exit_code, 1)

    @patch('migasfree_connect.manager.ManagerClient.select_agent', new_callable=AsyncMock)
    async def test_execute_remote_command_no_relay(self, mock_select):
        mock_select.return_value = {'id': 'agent1', 'name': 'Agent 1'}
        engine = TunnelEngine(0, 'exec')
        manager = ManagerClient('http://manager')

        exit_code = await execute_remote_command(engine, manager, 'ls')
        self.assertEqual(exit_code, 1)


if __name__ == '__main__':
    unittest.main()

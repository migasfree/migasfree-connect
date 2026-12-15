
import os
import sys
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

# Add project root to path
current_dir = os.path.dirname(os.path.abspath(__file__))
project_root = os.path.dirname(current_dir)
sys.path.insert(0, project_root)

from migasfree_connect.manager import ManagerClient  # noqa: E402

class TestManagerClient(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.manager_url = "https://manager.example.com"
        self.client = ManagerClient(self.manager_url)

    @patch('requests.Session.get')
    async def test_get_agents_success(self, mock_get):
        # Mock successful response
        mock_resp = MagicMock()
        mock_resp.json.return_value = {
            "agents": [
                {"id": "1", "name": "Agent 1", "services": ["ssh"]},
                {"id": "2", "name": "Agent 2", "services": ["vnc"]}
            ]
        }
        mock_resp.raise_for_status = MagicMock()
        mock_get.return_value = mock_resp

        agents = await self.client.get_agents()
        
        self.assertEqual(len(agents), 2)
        self.assertEqual(agents[0]["name"], "Agent 1")
        mock_get.assert_called_once()
        self.assertIs(mock_get.call_args.kwargs['verify'], True)

    @patch('requests.Session.get')
    async def test_get_agents_failure(self, mock_get):
        import requests
        mock_get.side_effect = requests.RequestException("Connection error")

        agents = await self.client.get_agents()
        
        self.assertEqual(agents, [])

    def test_init_verify_hostname_false_without_ca_fails_closed(self):
        with self.assertRaises(ValueError):
            ManagerClient(self.manager_url, verify_hostname=False)

    @patch('migasfree_connect.manager.ManagerClient.get_agents', new_callable=AsyncMock)
    async def test_select_agent_direct(self, mock_get_agents):
        mock_get_agents.return_value = [
            {"id": "cid-123", "name": "Test Agent"}
        ]
        
        agent = await self.client.select_agent("cid-123")
        self.assertEqual(agent["name"], "Test Agent")

    @patch('migasfree_connect.manager.ManagerClient.get_agents', new_callable=AsyncMock)
    async def test_select_agent_auto_single(self, mock_get_agents):
        mock_get_agents.return_value = [
            {"id": "1", "name": "Only Agent"}
        ]
        
        agent = await self.client.select_agent()
        self.assertEqual(agent["name"], "Only Agent")

    @patch('builtins.input', return_value="2")
    @patch('migasfree_connect.manager.ManagerClient.get_agents', new_callable=AsyncMock)
    async def test_select_agent_manual(self, mock_get_agents, mock_input):
        mock_get_agents.return_value = [
            {"id": 1, "name": "Agent 1"},
            {"id": 2, "name": "Agent 2"}
        ]
        
        agent = await self.client.select_agent()
        self.assertEqual(agent["name"], "Agent 2")

    @patch('migasfree_connect.manager.ManagerClient.get_agents', new_callable=AsyncMock)
    async def test_select_agent_cid_prefix(self, mock_get_agents):
        mock_get_agents.return_value = [
            {"id": "42", "name": "Agent 42"}
        ]
        agent = await self.client.select_agent("CID-42")
        self.assertEqual(agent["name"], "Agent 42")

if __name__ == '__main__':
    unittest.main()

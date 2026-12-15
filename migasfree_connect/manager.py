
import asyncio
import logging
from typing import List, Optional, Tuple, Union

import requests

from .ssl_config import StrictSSLCompatAdapter

logger = logging.getLogger(__name__)
CONNECTION_TIMEOUT = 5


class ManagerClient:
    def __init__(
        self,
        manager_url: str,
        cert: Optional[str] = None,
        key: Optional[str] = None,
        ca: Optional[str] = None,
        verify_hostname: bool = True,
    ) -> None:
        self.manager_url = manager_url.rstrip('/')
        self.cert = cert
        self.key = key
        self.ca = ca
        self.verify_hostname = verify_hostname
        self.session = requests.Session()
        adapter = StrictSSLCompatAdapter(
            verify_hostname=self.verify_hostname,
            ca_file=self.ca,
            cert_file=self.cert,
            key_file=self.key,
        )
        self.session.mount('https://', adapter)

    def close(self) -> None:
        """Closes the underlying HTTP session."""
        self.session.close()

    def _get_agents_request(self, verify: Union[str, bool], cert: Optional[Tuple[str, str]]) -> requests.Response:
        """Performs the synchronous request to get agents."""
        return self.session.get(
            f'{self.manager_url}/manager/v1/private/tunnel/agents',
            timeout=CONNECTION_TIMEOUT,
            verify=verify,
            cert=cert,
        )

    async def get_agents(self) -> List[dict]:
        """Queries the Manager for available agents."""
        try:
            verify_param: Union[str, bool] = self.ca if self.ca else True
            cert_param = (self.cert, self.key) if self.cert and self.key else None

            loop = asyncio.get_running_loop()
            resp = await loop.run_in_executor(
                None,
                self._get_agents_request,
                verify_param,
                cert_param,
            )
            resp.raise_for_status()
            data = resp.json()
            if not isinstance(data, dict):
                return []
            agents = data.get('agents', [])
            return agents if isinstance(agents, list) else []
        except requests.RequestException as e:
            logger.error(f"Error contacting Manager: {e}")
            print(f'❌ Error contacting Manager: {e}')
            return []

    async def select_agent(self, target_agent_id: Optional[str] = None) -> Optional[dict]:
        """Interactive or direct agent selection."""
        print(f'📋 Querying Manager at {self.manager_url}')
        agents = await self.get_agents()

        if not agents:
            print('❌ No agents available')
            return None

        # Direct selection
        if target_agent_id:
            target = target_agent_id[4:] if target_agent_id.startswith('CID-') else target_agent_id
            for agent in agents:
                agent_id = str(agent.get('id', ''))
                if target == agent_id or target_agent_id == agent_id:
                    print(f'\n✅ Agent selected: {agent.get("name", agent_id)}')
                    return agent
            print(f'❌ Agent {target_agent_id} not found')
            return None

        # Auto-selection if only one
        if len(agents) == 1:
            agent = agents[0]
            print(f'\n✅ Using: {agent["name"]}')
            return agent

        # Manual selection
        print(f'\n📊 Available Agents ({len(agents)}):')
        for idx, agent in enumerate(agents, 1):
            services = agent.get('services', [])
            services_str = f' [{", ".join(services)}]' if services else ''
            print(f'   [{idx}] {agent["name"]}{services_str}')
            print(f'       ID: {str(agent.get("id", ""))[:24]}...')

        loop = asyncio.get_running_loop()
        while True:
            try:
                selection = (await loop.run_in_executor(None, input, f'\n👉 Select an agent [1-{len(agents)}]: ')).strip()
                idx = int(selection) - 1
                if 0 <= idx < len(agents):
                    agent = agents[idx]
                    print(f'✅ Selected: {agent["name"]}')
                    return agent
                print('❌ Invalid number')
            except (ValueError, EOFError, KeyboardInterrupt):
                print('\n❌ Cancelled or invalid input')
                return None

# Migasfree Connect

<!-- markdownlint-disable MD033 -->
<div align="center">

![Version](https://img.shields.io/badge/version-1.0.6-blue?style=for-the-badge&logo=none)
![Python](https://img.shields.io/badge/python-3.8%2B-blue?style=for-the-badge&logo=python&logoColor=white)
![Platform](https://img.shields.io/badge/platform-linux%20%7C%20win-lightgrey?style=for-the-badge&logo=linux)
![License](https://img.shields.io/badge/license-GPLv3-green?style=for-the-badge&logo=open-source-initiative&logoColor=white)

</div>
<!-- markdownlint-enable MD033 -->

Client for **migasfree remote tunnel sessions**. This tool allows you to connect to remote agents via SSH, VNC, or RDP through the Migasfree secure tunnel infrastructure.

```mermaid
graph LR
    User([User]) -->|TCP| Client[migasfree-connect]
    Client -->|WebSocket wss| Relay[Relay Server]
    Relay -->|Reverse Tunnel| Agent[Remote Device]
    Agent -->|Localhost| Service[SSH/VNC/RDP]
    
    style Client fill:#3b82f6,stroke:#333,color:white
    style Relay fill:#10b981,stroke:#333,color:white
```

## Features

- **Multi-protocol Support**: SSH, VNC, and RDP connections
- **Remote Execution**: Direct command execution via WebSocket (without SSH)
- **Secure**: Hardened mTLS authentication with client certificates
- **WebSocket Tunneling**: Traverses firewalls and proxies
- **Modular Architecture**: Clean separation of concerns for easy extension
- **Cross-Platform**: Linux and Windows support
- **Auto-discovery**: Lists available agents from the Manager

## Requirements

- Python 3.8+
- `websockets`
- `requests`
- `urllib3`
- `cryptography` (for native certificate extraction)
- **Optional**: `migasfree-client` (for automatic server configuration)
- **Clients**:
  - SSH: `openssh-client`
  - VNC: `xtightvncviewer` (or similar)
  - RDP: `freerdp2-x11` (xfreerdp)

## Installation

### Debian/Ubuntu

```bash
sudo dpkg -i migasfree-connect_*.deb
sudo apt-get install -f  # To install dependencies
```

### RPM-based systems

```bash
sudo rpm -ivh migasfree-connect-*.rpm
```

### Windows (Installation)

#### Automatic Installation

Download the Windows package and run the installer as Administrator:

```cmd
cd migasfree-connect-<VERSION>
install.bat
```

This will:

- Install Python dependencies (`cryptography`, `requests`, `websockets`, `urllib3`)
- Copy the entry script and `migasfree_connect` package to `%ProgramFiles%\migasfree-connect`
- Add the installation directory to your system `PATH` (idempotently, preserving `REG_EXPAND_SZ`)

#### Manual Installation

1. Install Python 3.8+ from [python.org](https://www.python.org/downloads/)
2. Install from source (recommended):

   ```cmd
   pip install .
   ```

   Or install dependencies manually and copy both `migasfree-connect` and the `migasfree_connect\` package directory to a directory in your `PATH`:

   ```cmd
   pip install cryptography requests websockets urllib3
   ```

#### Windows Uninstallation

```cmd
uninstall.bat
```

### From Source (pip)

```bash
pip install .
```

### Development Installation

```bash
pip install -e ".[dev]"
```

## Setup

First time you run the tool, it will ask for a **Client Certificate** (.p12) to authenticate with the Migasfree Manager. Valid mTLS credentials (admin certificate) are required.

Certificates are stored in:

- **Linux**: `~/.migasfree-connect/<server>/`
- **Windows**: `%USERPROFILE%\.migasfree-connect\<server>\`

## Usage

```bash
migasfree-connect [USER] [OPTIONS]
```

### Examples

**SSH Connection:**

```bash
migasfree-connect -t ssh -a CID-4 -m https://<FQDN> root
```

**Execute Remote Command (SSH):**

```bash
migasfree-connect -t ssh -a CID-4 -m https://<FQDN> root -c "ls -la"
```

**VNC Connection:**

```bash
migasfree-connect -t vnc -a CID-4 -m https://<FQDN>
```

**RDP Connection:**

```bash
migasfree-connect -t rdp -a CID-4 -m https://<FQDN> tux
```

**Direct Remote Command Execution (Low Latency):**

```bash
migasfree-connect -t exec -e "uptime" -a CID-4 -m https://<FQDN>
```

### Options

| Option                  | Description                                                               |
| ----------------------- | ------------------------------------------------------------------------- |
| `user`                  | Remote username (required for SSH, optional for RDP)                      |
| `-t, --type`            | Service type: `ssh`, `vnc`, `rdp`, `exec`                                 |
| `-a, --agent`           | Connect to a specific agent by ID                                         |
| `-m, --manager`         | Migasfree Manager URL                                                     |
| `-p, --port`            | Local port to bind the tunnel (`0` = automatic)                           |
| `-c, --command`         | Command to execute remotely (SSH type only)                               |
| `-e, --exec-command`    | Command to execute remotely (Direct exec type)                            |
| `--no-verify-hostname`  | Disable TLS hostname verification (requires trusted CA certificate)       |
| `-v, --debug`           | Enable debug logging                                                      |

## Architecture

Migasfree Connect has been refactored into a modular Python package for better maintainability and security.

- **`migasfree_connect.auth`**: mTLS credential handling and PKCS#12 extraction.
- **`migasfree_connect.ssl_config`**: TLS 1.2+ context builder, `Verify_Hostname` enforcement, and CA pinning.
- **`migasfree_connect.manager`**: Manager API client.
- **`migasfree_connect.tunnel`**: WebSocket tunnel engine.
- **`migasfree_connect.launcher`**: Client application launcher (Factory Pattern for multi-protocol support).

See [Architecture Decision Records (ADR)](docs/adr/) for detailed historical decisions.

## Development & Testing

We ❤️ contributions. See [CONTRIBUTING.md](CONTRIBUTING.md) for guidelines.

### Running Tests

```bash
# Install dev dependencies
pip install .[dev]

# Run all tests
pytest

# Test coverage
pytest --cov=migasfree_connect tests/
```

## Build

### Linux

To build DEB and RPM packages:

```bash
./build.sh [VERSION]
```

### Windows (Build)

To build a Windows distribution package:

```cmd
build.bat [VERSION]
```

This creates a ZIP file in `dist/` containing:

- `migasfree-connect` script and `migasfree_connect/` package
- `install.bat` and `uninstall.bat`
- Documentation

Packages are generated in `dist/`.

## Troubleshooting

- **Certificate Error**: Ensure your `.p12` file is valid and you have the correct password.
- **Connection Refused**: Check if the agent has the selected service (SSH/VNC/RDP) enabled and running.
- **No Agents**: Ensure you are connected to the correct Manager URL (`-m`).
- **SSH host key issues**: The tool automatically disables host key checking for localhost tunnels.

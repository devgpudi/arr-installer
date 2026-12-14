# ARR Stack Installer

An interactive Python installer for a self-hosted media stack using Docker Compose.

This project does more than generate containers. It also waits for first boot, extracts API keys, applies shared credentials, links Prowlarr to Sonarr and Radarr, configures qBittorrent as a download client, connects Bazarr to Sonarr/Radarr, and can bootstrap Jellyseerr and Dashy.

## Table of Contents

- [Included Services](#included-services)
- [Features](#features)
- [Prerequisites](#prerequisites)
- [Installation](#installation)
- [Usage](#usage)
- [Generated Layout](#generated-layout)
- [Service Notes and Manual Steps](#service-notes-and-manual-steps)
- [Backup and Restore](#backup-and-restore)
- [Migration Notes](#migration-notes)
- [Updating or Rebuilding](#updating-or-rebuilding)
- [Troubleshooting](#troubleshooting)
- [License](#license)

## Included Services

- **qBittorrent** - Torrent client, with WebUI authentication enabled
- **Prowlarr** - Indexer manager
- **Radarr** - Movie collection manager
- **Sonarr** - TV series collection manager
- **Jellyfin** - Media server
- **Jellyseerr** - Request management for Jellyfin
- **Bazarr** - Subtitle management
- **FlareSolverr** - Cloudflare bypass for indexers
- **Dashy** - Dashboard for all services

## Features

- Interactive CLI built with `questionary` and `rich`
- Service selection during install
- Server IPv4 address prompt used by Dashy, Jellyseerr, status links, and the final summary
- Optional port binding to the selected IP on Linux
- Shared admin credential setup for Jellyfin, Prowlarr, Radarr, Sonarr, and qBittorrent
- Password confirmation and minimum-length check
- Automatic API key extraction and first-boot waiting
- Automatic linking between Prowlarr, Sonarr, and Radarr
- Automatic root folder creation in Radarr and Sonarr
- Automatic Bazarr linking to Sonarr and Radarr through the Bazarr API
- Automatic qBittorrent download-client setup with the shared credentials
- Optional Jellyseerr bootstrap using Jellyfin, Radarr, and Sonarr
- Optional Dashy config generation using the selected server IP
- Idempotent reruns for Jellyseerr Radarr/Sonarr entries
- Live progress table with active-step spinners and thread-safe updates
- Healthchecks for LinuxServer containers
- Rotating log output in `arr_installer.log`

## Prerequisites

Install these before running the script:

- [Docker](https://docs.docker.com/get-docker/) with Docker Compose support
- [uv](https://github.com/astral-sh/uv)
- Git
- Python `>=3.12` (see [`pyproject.toml`](pyproject.toml))

The script has been tested on Windows and Fedora Server.

## Installation

```bash
git clone https://github.com/devgpudi/arr-installer.git
cd arr-installer
uv sync
```

To activate the virtual environment manually (optional, as `uv run` handles this automatically):

**Linux/macOS:**
```bash
source .venv/bin/activate
```

**Windows:**
```powershell
.venv\Scripts\activate
```

## Usage

Run the installer:

```bash
uv run main.py
```

Optional flags:

```bash
uv run main.py --verbose
uv run main.py --debug
```

Both flags write DEBUG details to `arr_installer.log`. The default file log level is INFO.

### Interactive Flow Notes

- The install path is expanded, resolved, created if needed, and checked for write access
- You choose the timezone and the IPv4 address used in service links
- You can optionally bind published ports only to that IP
- Selecting `Jellyseerr` also enables `Jellyfin`, `Radarr`, and `Sonarr`
- Selecting `FlareSolverr` also enables `Prowlarr`
- The script asks for one shared admin username, password, and email
- The same admin credentials are used by qBittorrent WebUI and by the download-client entries in Sonarr/Radarr/Prowlarr

### Server IP and Port Binding

The selected IP is used in generated service URLs and in Jellyseerr external URLs. It does not change container-to-container traffic, which keeps using Compose service names such as `prowlarr`, `radarr`, `sonarr`, `jellyfin`, and `qbittorrent`.

If the IP belongs to the machine and you confirm port binding, Compose publishes ports like `192.168.1.10:8080:8080`. This restricts access through that interface. The installer also uses that IP (instead of `localhost`) for its own API calls when binding is enabled.

> **Docker Desktop note**: binding a Windows/macOS host LAN IP inside the Docker VM can fail with `cannot assign requested address`. Keep binding disabled on Docker Desktop, or rerun the installer and choose not to bind.

## Generated Layout

The installer creates a server directory like this:

```
Server/
├── docker-compose.yml
├── config/
│   ├── qbittorrent/
│   ├── prowlarr/
│   ├── radarr/
│   ├── sonarr/
│   ├── jellyfin/
│   ├── jellyseerr/
│   ├── bazarr/
│   └── dashy/
└── data/
    ├── torrents/
    └── media/
        ├── movies/
        └── tv/
```

`docker-compose.yml` is generated from a Python data structure and validated with `docker compose config` before startup. When an existing file is overwritten, the previous version is kept as `docker-compose.yml.bak`.

### What Matters for Backup

- **`docker-compose.yml`**: The stack definition generated by the installer
- **`config/`**: Service state, API keys, app settings, user databases, and integration config
- **`data/`**: Downloads and media folders created by the installer layout

## Service Notes and Manual Steps

- **Prowlarr**: add your indexers after installation. Indexer credentials are not collected by the installer.
- **Bazarr**: the installer connects Bazarr to Sonarr and Radarr, but subtitle providers and language profiles still need to be configured in the Bazarr UI.
- **qBittorrent**: WebUI authentication is enabled and uses the shared admin credentials. Ports `8080`, `6881/tcp`, and `6881/udp` are published. On re-runs, an existing `config/qbittorrent/qBittorrent/qBittorrent.conf` is preserved, so the WebUI keeps the password from the first install; to change it, stop the stack and update the password in qBittorrent's options (or remove that file so the installer seeds it again).
- **Jellyseerr**: runs as Compose service `seerr` and connects to Jellyfin, Radarr, and Sonarr using container hostnames.
- **Dashy**: generated from the selected server IP. Regenerating an existing configuration asks for confirmation.
- **FlareSolverr**: linked to Prowlarr automatically when both are selected.

## Backup and Restore

### What to Back Up

At minimum, back up the full install directory you chose during setup.

For a complete recovery or migration, keep:

- `docker-compose.yml`
- The entire `config/` directory
- The entire `data/` directory if your downloads and media live there

You do **not** need to back up:

- `.venv/`
- `.uv-cache/`
- `__pycache__/`
- `arr_installer.log` and its rotated copies

### Recommended Backup Procedure

1. Stop the stack cleanly from the generated server directory:

   ```bash
   docker compose down
   ```

2. Copy the whole install directory to your backup target.

   **Windows:**
   ```powershell
   robocopy C:\Server D:\Backups\Server /MIR
   ```

   **Linux:**
   ```bash
   rsync -a /opt/server/ /backup/server/
   ```

3. Start the stack again on the original machine if needed:

   ```bash
   docker compose up -d
   ```

### Restore on Another Server

To move the stack to a new machine:

1. Install Docker and Docker Compose on the new server
2. Install `uv` only if you plan to run the installer again (not required just to restore)
3. Copy the backed-up install directory to the new server
4. Open a shell in that restored directory
5. Start the stack:

   ```bash
   docker compose up -d
   ```

In most cases, restoring the generated directory is enough. The containers mount relative paths from that directory, so the stack can usually be moved as a single unit.

### When to Rerun the Installer

Rerun `uv run main.py` only if you want to generate a fresh install or rebuild configuration intentionally.

If you already restored a working backup, prefer starting it with:

```bash
docker compose up -d
```

This avoids overwriting an existing `docker-compose.yml`, Dashy config, or app state. The installer keeps a `.bak` copy of the Compose file, but service configuration should still be treated as valuable state.

## Migration Notes

If the new server has a different LAN IP, review these items after restore:

- **`config/dashy/conf.yml`**
  - Dashy shortcuts are generated using the server IP chosen during install
- **Jellyseerr settings**
  - External service URLs are written using the chosen server IP during bootstrap
- Any bookmarks, reverse proxy config, or firewall rules outside this repo

Internal container-to-container links (such as `prowlarr`, `radarr`, `sonarr`, `bazarr`, and `qbittorrent`) generally keep working as long as the same Compose service names are preserved.

## Updating or Rebuilding

From the generated server directory:

```bash
docker compose pull
docker compose up -d
```

If a published port is already used, the installer lists or stops the conflicting containers only after confirmation. Container-name conflicts also require confirmation before removal.

## Troubleshooting

- If startup or API setup fails, inspect `arr_installer.log`
- If `uv sync` fails, verify your Python version is `>=3.12`
- If Docker reports `port is already allocated`, stop the container using that port or choose a different server IP
- If Docker Desktop rejects a host-IP port binding, rerun the installer and disable port binding
- If some services do not appear in Dashy after a migration, update `config/dashy/conf.yml` with the new host/IP and restart Dashy
- If Jellyseerr points to old host addresses after a migration, update its settings from the UI or restore/edit its config and restart the stack
- On Windows, stop the stack before backups and avoid editing files while containers run; SQLite databases on bind mounts can be corrupted by concurrent access

## License

This project is licensed under the MIT License. See [`LICENSE`](LICENSE).

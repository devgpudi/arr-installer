# arr-installer

Interactive, TRaSH-Guides-compliant `*arr` stack installer, NAS share discoverer, and auto-configurator for Debian/Ubuntu servers (tested on **Ubuntu Server 26.04.1 LTS** and **Debian 13 Trixie**).

## Features

- **Guided TUI Wizard with Checkboxes ("Ticks")**: Toggle which services to install or remove:
  - **Radarr** (`:7878`) — Movies
  - **Sonarr** (`:8989`) — TV Shows
  - **Lidarr** (`:8686`) — Music
  - **Prowlarr** (`:9696`) — Central Indexer Manager (auto-synced to Radarr, Sonarr & Lidarr)
  - **Jackett** (`:9117`) — Torrent indexer proxy, exposed to Prowlarr as a single Torznab feed
  - **FlareSolverr** (`:8191`) — Cloudflare/DDoS-GUARD bypass proxy for Prowlarr & Jackett
  - **qBittorrent** (`:8081`) — Torrent Downloader with Auto TMM & TRaSH categories
  - **Jellyfin** (`:8096`) — Media Server with automatic `/dev/dri` hardware transcoding passthrough
  - **Recyclarr** (daily cron) — Official TRaSH Guides Quality Profiles & Custom Formats sync for Radarr & Sonarr
- **Single Unified Login Chosen Upfront**:
  - Choose one admin username and password at the very start of the wizard — automatically applied across Radarr, Sonarr, Lidarr, Prowlarr, qBittorrent, and Jellyfin so there's no per-app password setup needed later.
- **Optional Guided Indexer Setup (Prowlarr)**:
  - Tick popular Torrent indexers (**YTS, EZTV, 1337x, Nyaa.si**, or Custom Torznab) right in the wizard — Prowlarr automatically syncs them straight into Radarr, Sonarr, and Lidarr.
  - Jackett is wired into Prowlarr automatically: every tracker configured in Jackett is exposed through its "all" Torznab feed.
  - FlareSolverr is registered as a Prowlarr indexer proxy and configured in Jackett, so Cloudflare-protected sites work out of the box.
- **Local or Auto-Discovered NAS Storage**:
  - Choose a local folder on your mini PC, **or** enter your NAS IP/hostname to auto-discover both **NFS** (`showmount`) and **SMB/CIFS** (`smbclient`) shares.
  - Configures boot-safe `/etc/fstab` (`x-systemd.automount,_netdev,nofail`), root-only `0600` SMB credentials, and a Docker systemd mount drop-in (`RequiresMountsFor=`) so containers never write to the local SSD if the NAS is offline.
- **Full [TRaSH Guides](https://trash-guides.info/) Auto-Configuration**:
  - Unified `/data` container mount for instant atomic moves and hardlinks (`/data/torrents/{incomplete,complete/{movies,tv,music}}`, `/data/media/{movies,tv,music}`).
  - Local SSD config/SQLite storage (`/opt/arr-stack/config/<app>`).
  - Jellyfin-compatible TRaSH naming schemes, `copyUsingHardlinks=true`, `downloadPropersAndRepacks=doNotPrefer`, qBittorrent categories, Prowlarr full sync, Recyclarr v8 TRaSH profiles/CFs, and Jellyfin libraries.
- **Re-runnable & Live Storage Migration**:
  - Re-run `sudo ./install.sh` anytime to add/remove apps or migrate storage (e.g. Local → NAS or NAS → Local). Existing settings are pre-selected from `/opt/arr-stack/state.json`, mounts and `docker-compose.yml` are updated cleanly, and an optional `rsync -aH` step copies or moves existing media while preserving hardlinks.

## Notes

- Jackett and Prowlarr can both reach the same tracker. If you add an indexer directly in Prowlarr **and** configure the same site in Jackett, results may be duplicated — prefer one path per tracker.
- FlareSolverr is optional but strongly recommended for Cloudflare-protected indexers.
- Usenet is not part of this stack: qBittorrent is the sole download client.

## Quick Start (on Debian/Ubuntu Server)

```bash
git clone https://github.com/devgpudi/arr-installer.git
cd arr-installer
sudo ./install.sh
```

> If the executable bit was lost (for example when downloading a ZIP or checking out on Windows), run `chmod +x install.sh` or `sudo bash install.sh`.

### Optional CLI Flags

- **Preview without making changes**:
  ```bash
  sudo ./install.sh --dry-run
  ```
- **Unattended / reproducible run from a JSON config**:
  ```bash
  sudo ./install.sh --config my-stack.json
  ```

## Architecture & Paths on Server

| Path | Purpose |
| :--- | :--- |
| `/opt/arr-stack/docker-compose.yml` | Generated Compose stack |
| `/opt/arr-stack/.env` | PUID/PGID, TZ, `MEDIA_ROOT`, `CONFIG_DIR` |
| `/opt/arr-stack/state.json` | Persisted wizard selections for re-runs & migrations |
| `/opt/arr-stack/config/<app>` | App configs & SQLite databases (always on local SSD) |
| `/etc/arr-stack/.smbcredentials` | Root-only (`0600`) SMB credentials when SMB auth is used |
| `/etc/systemd/system/docker.service.d/arr-mounts.conf` | Ensures Docker waits for NAS mount before starting containers |

## Development & Tests

```bash
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
.venv/bin/pytest -v
```

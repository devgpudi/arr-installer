"""Mocked API tests for Radarr, Sonarr, Lidarr, Prowlarr, Jackett, Jellyfin & hardlinks."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import httpx
from rich.console import Console

from arr_installer.configurators.jackett import configure_jackett
from arr_installer.configurators.jellyfin import configure_jellyfin
from arr_installer.configurators.lidarr import configure_lidarr
from arr_installer.configurators.prowlarr import configure_prowlarr
from arr_installer.configurators.qbittorrent import (
    configure_qbittorrent,
    update_qbittorrent_conf_credentials,
)
from arr_installer.configurators.radarr import configure_radarr
from arr_installer.configurators.sonarr import configure_sonarr
from arr_installer.models import IndexerSpec, RuntimeSecrets, StackState
from arr_installer.verify import check_hardlink_and_atomic_move


def _write_arr_xml(config_dir: Path, app: str, key: str) -> None:
    d = config_dir / app
    d.mkdir(parents=True, exist_ok=True)
    (d / "config.xml").write_text(
        f"<Config><ApiKey>{key}</ApiKey></Config>\n", encoding="utf-8"
    )


def test_radarr_sonarr_lidarr_and_prowlarr_configurators(tmp_path: Path) -> None:
    _write_arr_xml(tmp_path, "radarr", "radarr_key")
    _write_arr_xml(tmp_path, "sonarr", "sonarr_key")
    _write_arr_xml(tmp_path, "lidarr", "lidarr_key")
    _write_arr_xml(tmp_path, "prowlarr", "prowlarr_key")

    recorded: list[tuple[str, str, Any]] = []

    def arr_handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        method = request.method
        body = json.loads(request.content.decode()) if request.content else None
        recorded.append((method, path, body))

        if path.endswith("/rootfolder") and method == "GET":
            return httpx.Response(200, json=[])
        if path.endswith("/qualityprofile") and method == "GET":
            return httpx.Response(200, json=[{"id": 1, "name": "Standard"}])
        if path.endswith("/metadataprofile") and method == "GET":
            return httpx.Response(200, json=[{"id": 1, "name": "Standard"}])
        if path.endswith("/config/host") and method == "GET":
            return httpx.Response(
                200,
                json={
                    "id": 1,
                    "authenticationMethod": "none",
                    "authenticationRequired": "enabled",
                    "username": "",
                    "password": "",
                    "passwordConfirmation": "",
                },
            )
        if path.endswith("/config/mediamanagement") and method == "GET":
            return httpx.Response(
                200,
                json={
                    "id": 1,
                    "copyUsingHardlinks": False,
                    "downloadPropersAndRepacks": "preferAndUpgrade",
                    "enableMediaInfo": False,
                    "createEmptyMovieFolders": True,
                    "createEmptySeriesFolders": True,
                    "createEmptyArtistFolders": True,
                    "deleteEmptyFolders": False,
                },
            )
        if path.endswith("/config/naming") and method == "GET":
            return httpx.Response(
                200,
                json={
                    "id": 1,
                    "renameMovies": False,
                    "renameEpisodes": False,
                    "renameTracks": False,
                    "replaceIllegalCharacters": False,
                    "colonReplacementFormat": "delete",
                    "multiEpisodeStyle": 0,
                    "standardMovieFormat": "",
                    "movieFolderFormat": "",
                    "standardEpisodeFormat": "",
                    "dailyEpisodeFormat": "",
                    "animeEpisodeFormat": "",
                    "seriesFolderFormat": "",
                    "seasonFolderFormat": "",
                    "specialsFolderFormat": "",
                    "standardTrackFormat": "",
                    "multiDiscTrackFormat": "",
                    "artistFolderFormat": "",
                },
            )
        if path.endswith("/downloadclient") and method == "GET":
            return httpx.Response(
                200,
                json=[{"id": 5, "implementation": "Sabnzbd", "name": "SABnzbd"}],
            )
        if path.endswith("/downloadclient/schema") and method == "GET":
            return httpx.Response(
                200,
                json=[
                    {
                        "implementation": "QBittorrent",
                        "name": "",
                        "fields": [
                            {"name": "host", "value": "localhost"},
                            {"name": "port", "value": 8080},
                            {"name": "useSsl", "value": False},
                            {"name": "username", "value": ""},
                            {"name": "password", "value": ""},
                            {"name": "movieCategory", "value": ""},
                            {"name": "tvCategory", "value": ""},
                            {"name": "musicCategory", "value": ""},
                        ],
                    },
                ],
            )
        if path.endswith("/appprofile") and method == "GET":
            return httpx.Response(200, json=[{"id": 1, "name": "Standard"}])
        if path.endswith("/indexer") and method == "GET":
            return httpx.Response(200, json=[])
        if path.endswith("/indexer/schema") and method == "GET":
            return httpx.Response(
                200,
                json=[
                    {
                        "name": "YTS",
                        "implementation": "Cardigann",
                        "protocol": "torrent",
                        "appProfileId": 0,
                        "indexerUrls": ["https://yts.pw/"],
                        "fields": [
                            {"name": "baseUrl", "value": None},
                        ],
                    },
                    {
                        "name": "Generic Torznab",
                        "implementation": "Torznab",
                        "protocol": "torrent",
                        "appProfileId": 0,
                        "indexerUrls": [""],
                        "fields": [
                            {"name": "baseUrl", "value": ""},
                            {"name": "apiPath", "value": "/api"},
                            {"name": "apiKey", "value": ""},
                        ],
                    },
                ],
            )
        if path.endswith("/indexerproxy") and method == "GET":
            return httpx.Response(200, json=[])
        if path.endswith("/indexerproxy/schema") and method == "GET":
            return httpx.Response(
                200,
                json=[
                    {
                        "implementation": "FlareSolverr",
                        "name": "FlareSolverr",
                        "fields": [
                            {"name": "host", "value": "http://localhost:8191/"},
                            {"name": "requestTimeout", "value": 60},
                        ],
                    },
                ],
            )
        if path.endswith("/applications") and method == "GET":
            return httpx.Response(
                200,
                json=[{"id": 99, "implementation": "Lidarr", "name": "Lidarr"}],
            )
        if path.endswith("/applications/schema") and method == "GET":
            return httpx.Response(
                200,
                json=[
                    {
                        "implementation": impl,
                        "name": impl,
                        "fields": [
                            {"name": "prowlarrUrl", "value": ""},
                            {"name": "baseUrl", "value": ""},
                            {"name": "apiKey", "value": ""},
                        ],
                    }
                    for impl in ("Radarr", "Sonarr", "Lidarr")
                ],
            )
        return httpx.Response(200, json=body or {"id": 1})

    client = httpx.Client(transport=httpx.MockTransport(arr_handler))
    console = Console(quiet=True)

    r_key = configure_radarr(
        qbittorrent_creds=("testuser", "SuperPassword123"),
        admin_creds=("testuser", "SuperPassword123"),
        console=console,
        config_dir=tmp_path,
        client=client,
        skip_wait=True,
    )
    s_key = configure_sonarr(
        qbittorrent_creds=("testuser", "SuperPassword123"),
        admin_creds=("testuser", "SuperPassword123"),
        console=console,
        config_dir=tmp_path,
        client=client,
        skip_wait=True,
    )
    l_key = configure_lidarr(
        qbittorrent_creds=("testuser", "SuperPassword123"),
        admin_creds=("testuser", "SuperPassword123"),
        console=console,
        config_dir=tmp_path,
        client=client,
        skip_wait=True,
    )
    assert (r_key, s_key, l_key) == ("radarr_key", "sonarr_key", "lidarr_key")

    configure_prowlarr(
        arr_api_keys={"radarr": r_key, "sonarr": s_key},
        removed_apps=["lidarr"],
        admin_creds=("testuser", "SuperPassword123"),
        indexers=[
            IndexerSpec(
                schema_name="YTS",
                display_name="YTS",
            ),
        ],
        flaresolverr_url="http://flaresolverr:8191",
        jackett_api_key="jackett_key_123",
        console=console,
        config_dir=tmp_path,
        client=client,
        skip_wait=True,
    )

    # Verify user indexers + Jackett bridge were registered with appProfileId=1
    idx_posts = [b for m, p, b in recorded if m == "POST" and p.endswith("/indexer")]
    assert len(idx_posts) == 2
    yts_post = next(b for b in idx_posts if b["name"] == "YTS")
    assert yts_post["appProfileId"] == 1
    assert any(f["name"] == "baseUrl" and f["value"] == "https://yts.pw/" for f in yts_post["fields"])

    jackett_post = next(b for b in idx_posts if b["name"] == "Jackett")
    fields = {f["name"]: f["value"] for f in jackett_post["fields"]}
    assert fields["baseUrl"] == "http://jackett:9117"
    assert fields["apiPath"] == "/api/v2.0/indexers/all/results/torznab/api"
    assert fields["apiKey"] == "jackett_key_123"

    # Verify FlareSolverr proxy was registered with the internal Docker host
    proxy_posts = [
        b for m, p, b in recorded if m == "POST" and p.endswith("/indexerproxy")
    ]
    assert len(proxy_posts) == 1
    proxy_fields = {f["name"]: f["value"] for f in proxy_posts[0]["fields"]}
    assert proxy_fields["host"] == "http://flaresolverr:8191"
    assert proxy_fields["requestTimeout"] == 60

    assert any(
        m == "POST" and p.endswith("/command") and b.get("name") == "ApplicationIndexerSync"
        for m, p, b in recorded
    )

    # Verify host forms auth was enabled across all 4 Servarr apps
    host_puts = [b for m, p, b in recorded if m == "PUT" and "/config/host/" in p]
    assert len(host_puts) == 4
    assert all(
        h["authenticationMethod"] == "forms" and h["username"] == "testuser"
        for h in host_puts
    )

    # Verify only qBittorrent (port 8081) is registered and legacy SABnzbd clients were removed
    dc_posts = [b for m, p, b in recorded if m == "POST" and p.endswith("/downloadclient")]
    assert len(dc_posts) == 3
    assert all(d["implementation"] == "QBittorrent" for d in dc_posts)
    assert sum(
        1
        for m, p, _ in recorded
        if m == "DELETE" and p.endswith("/downloadclient/5")
    ) == 3

    # Verify Lidarr rootfolder included default profiles and Prowlarr deleted removed Lidarr
    root_posts = [b for m, p, b in recorded if m == "POST" and p.endswith("/rootfolder")]
    assert any(b["path"] == "/data/media/movies" for b in root_posts)
    assert any(b["path"] == "/data/media/tv" for b in root_posts)
    assert any(
        b["path"] == "/data/media/music" and b["defaultMetadataProfileId"] == 1
        for b in root_posts
    )
    assert any(m == "DELETE" and p.endswith("/applications/99") for m, p, _ in recorded)


def test_prowlarr_removes_flaresolverr_and_jackett_integrations(tmp_path: Path) -> None:
    _write_arr_xml(tmp_path, "prowlarr", "prowlarr_key")

    recorded: list[tuple[str, str]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        method = request.method
        path = request.url.path
        recorded.append((method, path))
        if path.endswith("/applications") and method == "GET":
            return httpx.Response(200, json=[])
        if path.endswith("/indexerproxy") and method == "GET":
            return httpx.Response(
                200, json=[{"id": 7, "implementation": "FlareSolverr", "name": "FlareSolverr"}]
            )
        if path.endswith("/indexer") and method == "GET":
            return httpx.Response(200, json=[{"id": 8, "name": "Jackett"}])
        return httpx.Response(204)

    client = httpx.Client(transport=httpx.MockTransport(handler))
    configure_prowlarr(
        arr_api_keys={},
        removed_apps=["flaresolverr", "jackett"],
        console=Console(quiet=True),
        config_dir=tmp_path,
        client=client,
        skip_wait=True,
    )

    assert ("DELETE", "/api/v1/indexerproxy/7") in recorded
    assert ("DELETE", "/api/v1/indexer/8") in recorded


def test_jackett_configurator_sets_flaresolverr(tmp_path: Path) -> None:
    server_config = tmp_path / "jackett" / "Jackett" / "ServerConfig.json"
    server_config.parent.mkdir(parents=True)
    server_config.write_text(
        json.dumps({"APIKey": "jackett_key_123", "FlareSolverrUrl": ""}),
        encoding="utf-8",
    )

    current = {"flaresolverrurl": "", "flaresolverr_maxtimeout": 5000}
    updates: list[dict[str, Any]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/v2.0/server/config":
            if request.method == "POST":
                body = json.loads(request.content.decode())
                updates.append(body)
                current["flaresolverrurl"] = body["flaresolverrurl"]
                current["flaresolverr_maxtimeout"] = body["flaresolverr_maxtimeout"]
                return httpx.Response(204)
            return httpx.Response(200, json=dict(current))
        return httpx.Response(404)

    client = httpx.Client(transport=httpx.MockTransport(handler))
    key = configure_jackett(
        console=Console(quiet=True),
        config_dir=tmp_path,
        base_url="http://127.0.0.1:9117",
        flaresolverr_url="http://flaresolverr:8191",
        client=client,
        skip_wait=True,
    )
    assert key == "jackett_key_123"
    assert len(updates) == 1
    assert updates[0]["flaresolverrurl"] == "http://flaresolverr:8191"
    assert updates[0]["flaresolverr_maxtimeout"] == 60_000

    # Second run is idempotent: values already match, so no POST is issued
    key2 = configure_jackett(
        console=Console(quiet=True),
        config_dir=tmp_path,
        base_url="http://127.0.0.1:9117",
        flaresolverr_url="http://flaresolverr:8191",
        client=client,
        skip_wait=True,
    )
    assert key2 == "jackett_key_123"
    assert len(updates) == 1


def test_qbittorrent_configurator() -> None:
    prefs_written: dict[str, Any] = {}
    cats_created: dict[str, str] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        body = request.content.decode()
        if path == "/api/v2/auth/login":
            if "password=TempBootPass" in body:
                return httpx.Response(200, text="Ok.")
            return httpx.Response(200, text="Fails.")
        if path == "/api/v2/app/setPreferences":
            from urllib.parse import parse_qs

            parsed = parse_qs(body)
            prefs_written.update(json.loads(parsed["json"][0]))
            return httpx.Response(200)
        if path == "/api/v2/torrents/categories":
            return httpx.Response(200, json={})
        if path == "/api/v2/torrents/createCategory":
            from urllib.parse import parse_qs

            parsed = parse_qs(body)
            cats_created[parsed["category"][0]] = parsed["savePath"][0]
            return httpx.Response(200)
        return httpx.Response(200)

    client = httpx.Client(transport=httpx.MockTransport(handler))
    user, pwd = configure_qbittorrent(
        RuntimeSecrets(admin_username="testuser", admin_password="SuperPassword123"),
        console=Console(quiet=True),
        client=client,
        skip_wait=True,
        temp_password_override="TempBootPass",
    )
    assert (user, pwd) == ("testuser", "SuperPassword123")
    assert prefs_written["save_path"] == "/data/torrents/complete"
    assert prefs_written["temp_path"] == "/data/torrents/incomplete"
    assert prefs_written["auto_tmm_enabled"] is True
    assert prefs_written["web_ui_username"] == "testuser"
    assert prefs_written["web_ui_password"] == "SuperPassword123"
    assert cats_created == {
        "movies": "/data/torrents/complete/movies",
        "tv": "/data/torrents/complete/tv",
        "music": "/data/torrents/complete/music",
    }


def test_jellyfin_wizard_and_libraries(tmp_path: Path) -> None:
    created_libs: list[str] = []
    keys_items: list[dict[str, str]] = []
    pw_updates: list[dict[str, Any]] = []
    wizard_done = False

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal wizard_done
        path = request.url.path
        if path == "/System/Info/Public":
            return httpx.Response(200, json={"StartupWizardCompleted": wizard_done})
        if path == "/Startup/Complete":
            wizard_done = True
            return httpx.Response(204)
        if path == "/Users/AuthenticateByName":
            return httpx.Response(200, json={"AccessToken": "tok123"})
        if path == "/Auth/Keys" and request.method == "POST":
            keys_items.append({"AppName": "arr-installer", "AccessToken": "jf_api_key_abc"})
            return httpx.Response(204)
        if path == "/Auth/Keys" and request.method == "GET":
            return httpx.Response(200, json={"Items": keys_items})
        if path == "/Users" and request.method == "GET":
            return httpx.Response(
                200,
                json=[{"Id": "u1", "Name": "admin", "Policy": {"IsAdministrator": True}}],
            )
        if path == "/Users/Password" and request.method == "POST":
            pw_updates.append(json.loads(request.content.decode()))
            return httpx.Response(204)
        if path == "/Library/VirtualFolders" and request.method == "GET":
            return httpx.Response(200, json=[])
        if path == "/Library/VirtualFolders" and request.method == "POST":
            created_libs.append(request.url.params["name"])
            return httpx.Response(204)
        return httpx.Response(204)

    api_key_file = tmp_path / ".jellyfin_apikey"
    client = httpx.Client(transport=httpx.MockTransport(handler))
    state = StackState(apps=["radarr", "sonarr", "lidarr", "jellyfin"])

    # 1. First install completes wizard, saves persistent API key, adds libraries
    ok = configure_jellyfin(
        state,
        RuntimeSecrets(admin_username="admin", admin_password="InitialPassword!"),
        console=Console(quiet=True),
        api_key_file=api_key_file,
        client=client,
        skip_wait=True,
    )
    assert ok is True
    assert created_libs == ["Movies", "TV Shows", "Music"]
    assert api_key_file.read_text(encoding="utf-8").strip() == "jf_api_key_abc"

    # 2. Re-run with a NEW password updates Jellyfin's password via the saved API key
    ok2 = configure_jellyfin(
        state,
        RuntimeSecrets(admin_username="admin", admin_password="NewPassword999!"),
        console=Console(quiet=True),
        api_key_file=api_key_file,
        client=client,
        skip_wait=True,
    )
    assert ok2 is True
    assert pw_updates == [{"NewPw": "NewPassword999!"}]


def test_qbittorrent_conf_pbkdf2_reset() -> None:
    sample_v5 = (
        "[Preferences]\n"
        "General\\Locale=en\n\n"
        "[WebUI]\n"
        "Address=*\n"
        'Password_PBKDF2="@ByteArray(old:hash)"\n'
        "Port=8081\n"
    )
    updated = update_qbittorrent_conf_credentials(
        sample_v5, "testuser", "NewPass123!", salt=b"0123456789abcdef"
    )
    assert "Username=testuser\n" in updated
    assert 'Password_PBKDF2="@ByteArray(' in updated
    assert "old:hash" not in updated
    assert "Port=8081\n" in updated


def test_hardlink_and_atomic_move_local(tmp_path: Path) -> None:
    hardlink_ok, atomic_ok, note = check_hardlink_and_atomic_move(tmp_path)
    assert hardlink_ok is True
    assert atomic_ok is True
    assert note is None

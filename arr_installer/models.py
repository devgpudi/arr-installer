"""Data models for installer configuration, state, and migration diffs."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from posixpath import join as posix_join
from typing import Any, Literal

StorageMode = Literal["local", "nas"]
NasProtocol = Literal["nfs", "smb"]
MigrationAction = Literal["copy_keep", "move", "skip"]


@dataclass
class NasShare:
    """A single discovered share on a NAS server."""

    protocol: NasProtocol
    host: str
    share_path: str  # e.g. "/export/media" for NFS or "media" for SMB
    description: str = ""

    @property
    def display_label(self) -> str:
        proto = self.protocol.upper()
        hint = " (Recommended for hardlinks)" if self.protocol == "nfs" else ""
        desc = f" — {self.description}" if self.description else ""
        return f"[{proto}] {self.share_path}{desc}{hint}"


@dataclass
class NasConfig:
    """Persisted NAS mount settings (never stores plaintext passwords)."""

    protocol: NasProtocol
    host: str
    share_path: str
    mount_point: str = "/mnt/media"
    subfolder: str = ""
    smb_username: str = ""
    smb_guest: bool = False

    def media_root(self) -> str:
        base = self.mount_point.rstrip("/")
        sub = self.subfolder.strip().strip("/")
        return posix_join(base, sub) if sub else base


@dataclass
class StorageConfig:
    """Storage configuration for both local and NAS setups."""

    mode: StorageMode = "local"
    local_path: str = "/srv/media"
    nas: NasConfig | None = None

    @property
    def media_root(self) -> str:
        if self.mode == "nas" and self.nas is not None:
            return self.nas.media_root()
        return self.local_path

    @property
    def mount_point(self) -> str | None:
        if self.mode == "nas" and self.nas is not None:
            return self.nas.mount_point
        return None


@dataclass
class IndexerSpec:
    """Ephemeral Prowlarr torrent indexer specification (API keys are never saved to state.json)."""

    schema_name: str  # e.g. "YTS", "Generic Torznab"
    display_name: str
    api_key: str = ""
    base_url: str = ""
    api_path: str = ""


@dataclass
class RuntimeSecrets:
    """Ephemeral credentials held in memory only for the current execution."""

    admin_username: str = "admin"
    admin_password: str = ""
    smb_password: str = ""
    jellyfin_username: str = ""
    jellyfin_password: str = ""
    indexers: list[IndexerSpec] = field(default_factory=list)

    @property
    def effective_jellyfin_username(self) -> str:
        return self.jellyfin_username or self.admin_username or "admin"

    @property
    def effective_jellyfin_password(self) -> str:
        return self.jellyfin_password or self.admin_password


@dataclass
class StackState:
    """Full persisted configuration of the *arr stack."""

    apps: list[str] = field(
        default_factory=lambda: [
            "radarr",
            "sonarr",
            "prowlarr",
            "jackett",
            "flaresolverr",
            "qbittorrent",
            "jellyfin",
            "recyclarr",
        ]
    )
    storage: StorageConfig = field(default_factory=StorageConfig)
    puid: int = 1000
    pgid: int = 1000
    username: str = "ubuntu"
    admin_username: str = "admin"
    timezone: str = "Etc/UTC"
    recyclarr_preset: str = "hd_1080p"
    jellyfin_hw_transcoding: bool = True
    jellyfin_media_readonly: bool = False
    render_gid: int | None = None
    video_gid: int | None = None
    schema_version: int = 1

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> StackState:
        storage_raw = data.get("storage", {})
        nas_raw = storage_raw.get("nas")
        nas_cfg = NasConfig(**nas_raw) if isinstance(nas_raw, dict) else None
        storage_cfg = StorageConfig(
            mode=storage_raw.get("mode", "local"),
            local_path=storage_raw.get("local_path", "/srv/media"),
            nas=nas_cfg,
        )
        return cls(
            apps=list(data.get("apps", [])),
            storage=storage_cfg,
            puid=int(data.get("puid", 1000)),
            pgid=int(data.get("pgid", 1000)),
            username=str(data.get("username", "ubuntu")),
            admin_username=str(data.get("admin_username", "admin")),
            timezone=str(data.get("timezone", "Etc/UTC")),
            recyclarr_preset=str(data.get("recyclarr_preset", "hd_1080p")),
            jellyfin_hw_transcoding=bool(data.get("jellyfin_hw_transcoding", True)),
            jellyfin_media_readonly=bool(data.get("jellyfin_media_readonly", False)),
            render_gid=data.get("render_gid"),
            video_gid=data.get("video_gid"),
            schema_version=int(data.get("schema_version", 1)),
        )


@dataclass
class StateDiff:
    """Differences between a previously installed StackState and a new desired state."""

    is_first_install: bool
    added_apps: list[str] = field(default_factory=list)
    removed_apps: list[str] = field(default_factory=list)
    storage_changed: bool = False
    old_media_root: str | None = None
    new_media_root: str = ""
    nas_mount_changed: bool = False
    recyclarr_preset_changed: bool = False

    @property
    def needs_stack_stop_before_storage(self) -> bool:
        return (not self.is_first_install) and (
            self.storage_changed or self.nas_mount_changed
        )

    @property
    def has_any_changes(self) -> bool:
        return any(
            [
                self.is_first_install,
                self.added_apps,
                self.removed_apps,
                self.storage_changed,
                self.nas_mount_changed,
                self.recyclarr_preset_changed,
            ]
        )

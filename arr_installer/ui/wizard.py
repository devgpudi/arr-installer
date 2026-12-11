"""Interactive guided TUI wizard with checkboxes, NAS discovery, and migration prompts."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import questionary
import questionary.prompts.common as _q_common
from questionary import Choice, Style
from rich.console import Console
from rich.panel import Panel
from rich.table import Table

from arr_installer.constants import (
    DEFAULT_LOCAL_MEDIA_DIR,
    DEFAULT_NAS_MOUNT_POINT,
    RECYCLARR_PRESETS,
)
from arr_installer.docker.registry import APP_ORDER, APP_REGISTRY
from arr_installer.models import (
    IndexerSpec,
    MigrationAction,
    NasConfig,
    NasShare,
    RuntimeSecrets,
    StackState,
    StateDiff,
    StorageConfig,
)
from arr_installer.state import diff_states
from arr_installer.system.nas import (
    check_nas_reachable,
    discover_nfs_shares,
    discover_smb_shares,
)
from arr_installer.system.storage import directory_has_files
from arr_installer.system.ubuntu import SystemInfo

# Render unmistakable [✓] / [ ] ticks instead of ● / ○ dots
_q_common.INDICATOR_SELECTED = "[✓]"
_q_common.INDICATOR_UNSELECTED = "[ ]"

# Explicit `noreverse` prevents prompt_toolkit's default solid-block highlight on ticked items
_STYLE = Style(
    [
        ("qmark", "fg:#00d7af bold"),
        ("question", "bold"),
        ("answer", "fg:#5fd7ff bold"),
        ("pointer", "fg:#00d7ff bold"),
        ("highlighted", "fg:#00d7ff bold noreverse"),
        ("selected", "fg:#5fd787 noreverse"),
        ("text", "noreverse"),
        ("separator", "fg:#808080 bold"),
        ("instruction", "fg:#808080"),
    ]
)

_INDEXER_PRESETS: list[tuple[str, str, bool, str]] = [
    # (schema_name, display_name, needs_api_key, description)
    ("YTS", "YTS", False, "Public movie torrent indexer (no API key needed)"),
    ("EZTV", "EZTV", False, "Public TV torrent indexer (no API key needed)"),
    ("1337x", "1337x", False, "Public general torrent indexer (no API key needed)"),
    ("Nyaa.si", "Nyaa.si", False, "Public anime torrent indexer (no API key needed)"),
    ("Generic Torznab", "Custom Torznab", True, "Any private/custom Torznab indexer (URL + API key)"),
]


@dataclass
class WizardResult:
    """Output collected from the interactive wizard."""

    state: StackState
    secrets: RuntimeSecrets
    diff: StateDiff
    migration_action: MigrationAction = "skip"
    purge_removed_configs: bool = False


def _ask(question: questionary.Question):
    """Execute a questionary prompt and exit cleanly on Ctrl+C."""
    answer = question.ask()
    if answer is None:
        raise KeyboardInterrupt("Wizard cancelled by user.")
    return answer


def _prompt_apps(existing: StackState | None) -> list[str]:
    selected_defaults = set(existing.apps) if existing else None
    choices: list[Choice] = []
    for app_id in APP_ORDER:
        app = APP_REGISTRY[app_id]
        port_tag = f"[:{app.port}]" if app.port else "[cron]"
        checked = (
            (app_id in selected_defaults)
            if selected_defaults is not None
            else app.default_selected
        )
        choices.append(
            Choice(
                title=f"{app.name:<11} {port_tag:<8} {app.description}",
                value=app_id,
                checked=checked,
            )
        )

    while True:
        apps: list[str] = _ask(
            questionary.checkbox(
                "Select the programs to install:",
                choices=choices,
                instruction="(↑/↓ move, SPACE to tick [✓] / untick [ ], ENTER to confirm)",
                style=_STYLE,
            )
        )
        if apps:
            return apps
        print("Please select at least one program.")


def _prompt_nas_storage(
    existing_nas: NasConfig | None,
    secrets: RuntimeSecrets,
    console: Console,
) -> NasConfig:
    default_host = existing_nas.host if existing_nas else ""
    while True:
        host: str = _ask(
            questionary.text(
                "Enter your NAS IP address or hostname:",
                default=default_host,
                validate=lambda v: True if v.strip() else "Host/IP cannot be empty",
                style=_STYLE,
            )
        ).strip()

        with console.status(f"Checking connectivity to {host}..."):
            reachable = check_nas_reachable(host)

        if not reachable:
            retry = _ask(
                questionary.confirm(
                    f"Could not reach {host} on NFS/SMB/ICMP. Try a different IP?",
                    default=True,
                    style=_STYLE,
                )
            )
            if retry:
                continue

        discovered: list[NasShare] = []

        # 1. Discover NFS shares
        with console.status(f"Scanning NFS exports on {host}..."):
            nfs_shares, nfs_err = discover_nfs_shares(host)
        if nfs_shares:
            console.print(f"[green]✓[/green] Found {len(nfs_shares)} NFS export(s).")
            discovered.extend(nfs_shares)
        elif nfs_err:
            console.print(f"[dim]NFS scan: {nfs_err}[/dim]")

        # 2. Discover SMB shares (guest first, then optionally with credentials)
        smb_username = existing_nas.smb_username if existing_nas else ""
        smb_guest = True
        with console.status(f"Scanning SMB shares on {host} (guest)..."):
            smb_shares, smb_err = discover_smb_shares(host, guest=True)

        if smb_shares:
            console.print(f"[green]✓[/green] Found {len(smb_shares)} SMB share(s) via guest.")
            discovered.extend(smb_shares)
        else:
            try_auth = _ask(
                questionary.confirm(
                    "Probe SMB shares with a username & password?",
                    default=(not bool(discovered)),
                    style=_STYLE,
                )
            )
            if try_auth:
                smb_guest = False
                smb_username = _ask(
                    questionary.text(
                        "SMB username:",
                        default=smb_username,
                        validate=lambda v: True if v.strip() else "Username required",
                        style=_STYLE,
                    )
                ).strip()
                secrets.smb_password = _ask(
                    questionary.password("SMB password:", style=_STYLE)
                )
                with console.status(f"Scanning SMB shares on {host} as {smb_username}..."):
                    smb_shares, smb_err = discover_smb_shares(
                        host,
                        username=smb_username,
                        password=secrets.smb_password,
                        guest=False,
                    )
                if smb_shares:
                    console.print(
                        f"[green]✓[/green] Found {len(smb_shares)} SMB share(s) as {smb_username}."
                    )
                    discovered.extend(smb_shares)
                elif smb_err:
                    console.print(f"[yellow]![/yellow] SMB scan failed: {smb_err}")

        # Let user choose from discovered shares OR enter manually
        share_choices: list[Choice] = [
            Choice(title=s.display_label, value=s) for s in discovered
        ]
        share_choices.append(
            Choice(title="Enter share path manually...", value="MANUAL")
        )
        share_choices.append(
            Choice(title="Re-scan / enter a different NAS IP", value="RESCAN")
        )

        picked = _ask(
            questionary.select(
                f"Select the shared folder on {host} to use for your *arr stack:",
                choices=share_choices,
                style=_STYLE,
            )
        )

        if picked == "RESCAN":
            continue

        if picked == "MANUAL":
            proto = _ask(
                questionary.select(
                    "Protocol:",
                    choices=[
                        Choice("NFS (Recommended for Linux hardlinks)", "nfs"),
                        Choice("SMB / CIFS", "smb"),
                    ],
                    style=_STYLE,
                )
            )
            share_path = _ask(
                questionary.text(
                    "Share path (e.g. /volume1/media for NFS or media for SMB):",
                    validate=lambda v: True if v.strip() else "Share path required",
                    style=_STYLE,
                )
            ).strip()
            selected_share = NasShare(protocol=proto, host=host, share_path=share_path)
        else:
            selected_share = picked

        # If SMB was chosen via guest scan, ask if mount requires auth credentials
        if selected_share.protocol == "smb" and smb_guest:
            needs_creds = _ask(
                questionary.confirm(
                    "Does mounting this SMB share require a username and password?",
                    default=True,
                    style=_STYLE,
                )
            )
            if needs_creds:
                smb_guest = False
                smb_username = _ask(
                    questionary.text(
                        "SMB username:",
                        default=smb_username,
                        validate=lambda v: True if v.strip() else "Username required",
                        style=_STYLE,
                    )
                ).strip()
                secrets.smb_password = _ask(
                    questionary.password("SMB password:", style=_STYLE)
                )

        default_mp = (
            existing_nas.mount_point if existing_nas else str(DEFAULT_NAS_MOUNT_POINT)
        )
        mount_point = _ask(
            questionary.text(
                "Local mount point on this Ubuntu server:",
                default=default_mp,
                validate=lambda v: True if v.strip().startswith("/") else "Use an absolute path",
                style=_STYLE,
            )
        ).strip()

        default_sub = existing_nas.subfolder if existing_nas else ""
        subfolder = _ask(
            questionary.text(
                "Optional subfolder inside the NAS share (leave empty to use share root):",
                default=default_sub,
                style=_STYLE,
            )
        ).strip().strip("/")

        return NasConfig(
            protocol=selected_share.protocol,
            host=host,
            share_path=selected_share.share_path,
            mount_point=mount_point,
            subfolder=subfolder,
            smb_username=smb_username if selected_share.protocol == "smb" else "",
            smb_guest=smb_guest if selected_share.protocol == "smb" else False,
        )


def _prompt_storage(
    existing: StackState | None,
    secrets: RuntimeSecrets,
    console: Console,
) -> StorageConfig:
    prev = existing.storage if existing else StorageConfig()

    mode = _ask(
        questionary.select(
            "Where do you want to store your media & downloads?",
            choices=[
                Choice(
                    "Local folder on this mini PC",
                    value="local",
                ),
                Choice(
                    "NAS server (auto-discover NFS & SMB shared folders)",
                    value="nas",
                ),
            ],
            default=prev.mode,
            style=_STYLE,
        )
    )

    if mode == "local":
        default_local = prev.local_path or str(DEFAULT_LOCAL_MEDIA_DIR)
        local_path = _ask(
            questionary.text(
                "Enter the local folder path for media & downloads:",
                default=default_local,
                validate=lambda v: True if v.strip().startswith("/") else "Use an absolute path",
                style=_STYLE,
            )
        ).strip()
        return StorageConfig(
            mode="local",
            local_path=local_path,
            nas=None,
        )

    # NAS mode
    nas_cfg = _prompt_nas_storage(prev.nas, secrets, console)
    return StorageConfig(
        mode="nas",
        local_path=prev.local_path,
        nas=nas_cfg,
    )


def _render_summary(
    result: WizardResult,
    sys_info: SystemInfo,
    console: Console,
) -> None:
    state = result.state
    diff = result.diff

    table = Table(title="Deployment Plan Summary", show_header=True, header_style="bold cyan")
    table.add_column("Setting", style="bold")
    table.add_column("Value")

    table.add_row("Host", f"{sys_info.os_pretty_name} ({sys_info.primary_ip})")
    table.add_row("Selected Apps", ", ".join(APP_REGISTRY[a].name for a in state.apps))
    if diff.added_apps and not diff.is_first_install:
        table.add_row("Apps to Add", f"[green]{', '.join(diff.added_apps)}[/green]")
    if diff.removed_apps:
        table.add_row("Apps to Remove", f"[red]{', '.join(diff.removed_apps)}[/red]")

    if state.storage.mode == "nas" and state.storage.nas:
        nas = state.storage.nas
        table.add_row(
            "Storage (NAS)",
            f"{nas.protocol.upper()}://{nas.host}{':' if nas.protocol == 'nfs' else '/'}"
            f"{nas.share_path} → {state.storage.media_root}",
        )
    else:
        table.add_row("Storage (Local)", state.storage.media_root)

    if diff.storage_changed and diff.old_media_root:
        table.add_row(
            "Storage Migration",
            f"{diff.old_media_root} → {diff.new_media_root} (action: {result.migration_action})",
        )

    table.add_row("User / Permissions", f"{state.username} (PUID={state.puid}, PGID={state.pgid}, UMASK=002)")
    auth_desc = (
        f"{state.admin_username} / •••••••• (applied to all selected web apps)"
        if result.secrets.admin_password
        else f"{state.admin_username} (preserving existing passwords)"
    )
    table.add_row("Web UI Login", auth_desc)
    table.add_row("Timezone", state.timezone)
    if "recyclarr" in state.apps and ("radarr" in state.apps or "sonarr" in state.apps):
        table.add_row("TRaSH Preset (Recyclarr)", RECYCLARR_PRESETS.get(state.recyclarr_preset, state.recyclarr_preset))
    if "jellyfin" in state.apps:
        hw = "Enabled (/dev/dri)" if state.jellyfin_hw_transcoding and sys_info.has_dri else "Disabled"
        table.add_row("Jellyfin HW Transcoding", hw)
    if "flaresolverr" in state.apps:
        table.add_row(
            "FlareSolverr",
            "Cloudflare bypass for Prowlarr"
            + (" & Jackett" if "jackett" in state.apps else ""),
        )
    if "jackett" in state.apps and "prowlarr" in state.apps:
        table.add_row("Jackett ↔ Prowlarr", "All Jackett indexers exposed as a Torznab feed")
    if result.secrets.indexers:
        table.add_row(
            "Prowlarr Indexers",
            ", ".join(idx.display_name for idx in result.secrets.indexers),
        )

    console.print()
    console.print(table)
    console.print()


def _prompt_indexers(apps: list[str], secrets: RuntimeSecrets) -> None:
    """Optionally prompt for Torrent indexers in Prowlarr."""
    if "prowlarr" not in apps:
        return

    add_idx = _ask(
        questionary.confirm(
            "Configure torrent indexers in Prowlarr now? "
            "(Auto-syncs to Radarr, Sonarr & Lidarr)",
            default=False,
            style=_STYLE,
        )
    )
    if not add_idx:
        return

    choices: list[Choice] = []
    for schema_name, display, needs_key, desc in _INDEXER_PRESETS:
        choices.append(
            Choice(
                title=f"{display:<16} {desc}",
                value=(schema_name, display, needs_key),
                checked=False,
            )
        )

    picked = _ask(
        questionary.checkbox(
            "Select torrent indexers to add to Prowlarr:",
            choices=choices,
            instruction="(↑/↓ move, SPACE to tick [✓] / untick [ ], ENTER to confirm)",
            style=_STYLE,
        )
    )
    for schema_name, display, needs_key in picked:
        if schema_name == "Generic Torznab":
            custom_name = _ask(
                questionary.text(
                    f"Display name for {display}:",
                    validate=lambda v: True if v.strip() else "Name cannot be empty",
                    style=_STYLE,
                )
            ).strip()
            base_url = _ask(
                questionary.text(
                    f"Base URL for {custom_name} (e.g. https://api.example.com):",
                    validate=lambda v: True if v.strip().startswith("http") else "Enter a valid http(s) URL",
                    style=_STYLE,
                )
            ).strip()
            api_key = _ask(
                questionary.password(
                    f"API key for {custom_name}:",
                    validate=lambda v: True if v.strip() else "API key cannot be empty",
                    style=_STYLE,
                )
            ).strip()
            secrets.indexers.append(
                IndexerSpec(
                    schema_name=schema_name,
                    display_name=custom_name,
                    api_key=api_key,
                    base_url=base_url,
                )
            )
        elif needs_key:
            api_key = _ask(
                questionary.password(
                    f"Enter your {display} API key:",
                    validate=lambda v: True if v.strip() else "API key cannot be empty",
                    style=_STYLE,
                )
            ).strip()
            secrets.indexers.append(
                IndexerSpec(
                    schema_name=schema_name,
                    display_name=display,
                    api_key=api_key,
                )
            )
        else:
            secrets.indexers.append(
                IndexerSpec(
                    schema_name=schema_name,
                    display_name=display,
                )
            )


def _prompt_unified_credentials(
    existing: StackState | None,
    apps: list[str],
    secrets: RuntimeSecrets,
) -> str:
    """Prompt once upfront for unified admin username & password across all apps."""
    default_user = existing.admin_username if existing else "admin"
    secrets.admin_username = default_user

    auth_apps = {"radarr", "sonarr", "lidarr", "prowlarr", "qbittorrent", "jellyfin"}
    selected_auth_apps = [a for a in apps if a in auth_apps]
    if not selected_auth_apps:
        return default_user

    newly_added_auth = (
        [a for a in selected_auth_apps if a not in existing.apps]
        if existing
        else selected_auth_apps
    )

    if existing is not None:
        update_creds = _ask(
            questionary.confirm(
                "Set or update the unified Web UI username & password for your apps?"
                + (
                    f" (Recommended: newly added {', '.join(newly_added_auth)})"
                    if newly_added_auth
                    else " (No keeps your existing passwords)"
                ),
                default=bool(newly_added_auth),
                style=_STYLE,
            )
        )
        if not update_creds:
            return default_user

    username = _ask(
        questionary.text(
            "Choose a Web UI admin username (used across all selected apps):",
            default=default_user,
            validate=lambda v: True if v.strip() else "Username cannot be empty",
            style=_STYLE,
        )
    ).strip()

    while True:
        password = _ask(
            questionary.password(
                "Choose a Web UI admin password (used across all selected apps):",
                validate=lambda v: True if len(v) >= 6 else "Use at least 6 characters",
                style=_STYLE,
            )
        )
        confirm = _ask(
            questionary.password(
                "Confirm Web UI admin password:",
                style=_STYLE,
            )
        )
        if password == confirm:
            secrets.admin_username = username
            secrets.admin_password = password
            return username
        print("Passwords did not match. Please try again.")


def run_wizard(
    sys_info: SystemInfo,
    existing: StackState | None,
    console: Console,
) -> WizardResult:
    """Execute the full interactive TUI wizard and return desired state + actions."""
    mode_banner = (
        "[bold yellow]Existing installation detected[/bold yellow] — "
        "your current settings are pre-selected. Any changes (including Local ↔ NAS storage) "
        "will be applied cleanly."
        if existing
        else "Fresh setup wizard — configures Docker Compose & TRaSH Guides best practices."
    )
    console.print(
        Panel.fit(
            f"[bold cyan]Automated *arr Stack Installer[/bold cyan]\n{mode_banner}",
            border_style="cyan",
        )
    )

    secrets = RuntimeSecrets()

    # 1. Apps checklist
    apps = _prompt_apps(existing)

    # 2. Unified Web UI credentials upfront for ALL selected apps
    admin_username = _prompt_unified_credentials(existing, apps, secrets)

    # 3. Storage & NAS discovery
    storage = _prompt_storage(existing, secrets, console)

    # 4. TRaSH / Recyclarr preset
    recyclarr_preset = existing.recyclarr_preset if existing else "hd_1080p"
    if "recyclarr" in apps and ("radarr" in apps or "sonarr" in apps):
        recyclarr_preset = _ask(
            questionary.select(
                "Choose a TRaSH Guides quality profile preset for Recyclarr:",
                choices=[
                    Choice(title=label, value=key)
                    for key, label in RECYCLARR_PRESETS.items()
                ],
                default=recyclarr_preset,
                style=_STYLE,
            )
        )

    # 5. System preferences
    default_tz = existing.timezone if existing else sys_info.timezone
    timezone = _ask(
        questionary.text(
            "Timezone (e.g. Europe/London, America/New_York, Etc/UTC):",
            default=default_tz,
            style=_STYLE,
        )
    ).strip() or "Etc/UTC"

    hw_transcoding = existing.jellyfin_hw_transcoding if existing else sys_info.has_dri
    if "jellyfin" in apps and sys_info.has_dri:
        hw_transcoding = _ask(
            questionary.confirm(
                "GPU detected (/dev/dri). Enable hardware transcoding in Jellyfin?",
                default=hw_transcoding,
                style=_STYLE,
            )
        )

    # 6. Optional Prowlarr torrent indexers (e.g. YTS, EZTV, 1337x, etc.)
    _prompt_indexers(apps, secrets)

    new_state = StackState(
        apps=apps,
        storage=storage,
        puid=existing.puid if existing else sys_info.default_uid,
        pgid=existing.pgid if existing else sys_info.default_gid,
        username=existing.username if existing else sys_info.default_user,
        admin_username=admin_username,
        timezone=timezone,
        recyclarr_preset=recyclarr_preset,
        jellyfin_hw_transcoding=hw_transcoding and sys_info.has_dri,
        render_gid=sys_info.render_gid,
        video_gid=sys_info.video_gid,
    )

    diff = diff_states(existing, new_state)

    # 7. Storage migration prompt if moving from one storage location to another
    migration_action: MigrationAction = "skip"
    if diff.storage_changed and diff.old_media_root:
        has_data = directory_has_files(Path(diff.old_media_root))
        if has_data:
            console.print(
                f"\n[bold yellow]Storage location changed:[/bold yellow] "
                f"[cyan]{diff.old_media_root}[/cyan] → [cyan]{diff.new_media_root}[/cyan]"
            )
            migration_action = _ask(
                questionary.select(
                    "Existing files were found in the previous storage folder. How should we migrate them?",
                    choices=[
                        Choice(
                            "Copy with rsync (preserves hardlinks; keeps old copy as backup)",
                            value="copy_keep",
                        ),
                        Choice(
                            "Move with rsync (preserves hardlinks; removes old copy after transfer)",
                            value="move",
                        ),
                        Choice(
                            "Skip copying (start fresh or use media already on the new storage)",
                            value="skip",
                        ),
                    ],
                    default="copy_keep",
                    style=_STYLE,
                )
            )

    # 8. Confirm handling of removed apps
    purge_removed = False
    if diff.removed_apps:
        purge_removed = _ask(
            questionary.confirm(
                f"Also delete config folders for removed apps ({', '.join(diff.removed_apps)})? "
                "(No keeps them safe as backups)",
                default=False,
                style=_STYLE,
            )
        )

    result = WizardResult(
        state=new_state,
        secrets=secrets,
        diff=diff,
        migration_action=migration_action,
        purge_removed_configs=purge_removed,
    )

    _render_summary(result, sys_info, console)

    confirmed = _ask(
        questionary.confirm(
            "Proceed with installation and configuration?",
            default=True,
            style=_STYLE,
        )
    )
    if not confirmed:
        raise KeyboardInterrupt("Aborted at confirmation step.")

    return result

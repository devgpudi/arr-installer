# Dashy configuration
import logging
from pathlib import Path

import yaml

from config import SERVICE_DIRS, SERVICES


def pre_configure_dashy(
    base_path: Path, selected_services: set[str], server_ip: str
):
    config_file = base_path / SERVICE_DIRS["dashy"] / "conf.yml"
    config_file.parent.mkdir(parents=True, exist_ok=True)

    items = [
        {
            "title": spec.label,
            "description": spec.description,
            "icon": spec.icon,
            "url": f"http://{server_ip}:{spec.port}",
            "statusCheck": True,
        }
        for key, spec in SERVICES.items()
        if key in selected_services
    ]

    document = {
        "pageInfo": {
            "title": "ARR Stack",
            "description": "Self-hosted media stack dashboard",
            "navLinks": [
                {
                    "title": "GitHub",
                    "path": "https://github.com/devgpudi/arr-installer",
                },
                {
                    "title": "Docs",
                    "path": "https://github.com/devgpudi/arr-installer#readme",
                },
            ],
        },
        "appConfig": {
            "theme": "colorful",
            "layout": "auto",
            "iconSize": "medium",
            "language": "en",
        },
        "sections": [
            {
                "name": "Media Stack",
                "icon": "fas fa-server",
                "items": items,
            }
        ],
    }

    if config_file.exists():
        backup = config_file.with_name("conf.yml.bak")
        backup.write_text(
            config_file.read_text(encoding="utf-8"), encoding="utf-8"
        )
        logging.info("Backed up existing Dashy configuration to %s", backup)

    config_file.write_text(
        yaml.safe_dump(document, sort_keys=False, allow_unicode=True),
        encoding="utf-8",
    )
    logging.info("Generated Dashy configuration.")

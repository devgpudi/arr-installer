# Utility functions
import logging
import os
import socket


def get_lan_ip() -> str:
    """Detects the primary LAN IP address of the host machine."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("8.8.8.8", 80))
            ip = s.getsockname()[0]
            logging.info("Detected LAN IP: %s", ip)
            return ip
    except Exception as exc:
        logging.warning("Failed to detect LAN IP, defaulting to localhost: %s", exc)
        return "127.0.0.1"


def host_ip_addresses() -> set[str]:
    """Returns the IPv4 addresses currently assigned to this machine."""
    addresses: set[str] = set()
    try:
        hostname = socket.gethostname()
        for result in socket.getaddrinfo(hostname, None, socket.AF_INET):
            addresses.add(result[4][0])
    except Exception as exc:
        logging.debug("Could not enumerate host IPv4 addresses: %s", exc)

    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("8.8.8.8", 80))
            addresses.add(s.getsockname()[0])
    except Exception:
        pass

    addresses.add("127.0.0.1")
    return addresses


def get_puid_pgid() -> tuple[int, int]:
    """Uses the current user/group on POSIX and the LinuxServer default on Windows."""
    getuid = getattr(os, "getuid", None)
    getgid = getattr(os, "getgid", None)
    if callable(getuid) and callable(getgid):
        return int(getuid()), int(getgid())
    return 1000, 1000

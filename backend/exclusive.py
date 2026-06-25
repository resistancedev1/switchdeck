"""
Exclusive console mode for SwitchDeck.

Stops all unnecessary background services and launches
Steam in a dedicated Gamescope session for a pure
console (kiosk) experience on Nintendo Switch Lite.
"""

import logging
import os
from pathlib import Path
from typing import Optional
from backend.utils import (
    run_command, get_systemd_service_status,
    stop_service, start_service,
)

logger = logging.getLogger("switchdeck.exclusive")

# Services safe to disable on Switch Lite for gaming mode
STOPPABLE_SERVICES = [
    # Display managers (stopping these frees VT for Gamescope)
    "lightdm",
    "gdm",
    "gdm3",
    "sddm",
    "lxdm",
    # Bluetooth (rarely needed for gaming)
    "bluetooth",
    # Printing
    "cups",
    "cups-browsed",
    # Avahi/mDNS
    "avahi-daemon",
    # Unnecessary system services
    "ModemManager",
    "whoopsie",            # Ubuntu error reporting
    "kerneloops",
    "apport",
    "unattended-upgrades",
    "apt-daily-upgrade",
    "apt-daily",
    "snapd",
    "packagekit",
    "fwupd",
    # Desktop components
    "accounts-daemon",
    "polkit",              # keep if Steam needs it
    "udisks2",
    "upower",
    "rtkit-daemon",
    # Network time (optional)
    "systemd-timesyncd",
    # Thermal (keep Switch-specific)
    # "nv_thermald",  -- KEEP: Tegra thermal management
]

# Services that should NEVER be stopped
_PROTECTED_SERVICES = [
    "sshd",
    "systemd-journald",
    "systemd-udevd",
    "dbus",
    "systemd-logind",
    "NetworkManager",
    "wpa_supplicant",
    "systemd-resolved",
]

CONFIG_DIR = Path(os.path.expanduser("~/.config/switchdeck"))
EXCLUSIVE_STATE = CONFIG_DIR / "exclusive_state.json"

# systemd service for auto-boot into Steam (Steam Deck-style)
AUTOBOOT_SERVICE = Path("/etc/systemd/system/switchdeck-autoboot.service")
AUTOBOOT_SCRIPT = CONFIG_DIR / "autoboot-launch.sh"

AUTOBOOT_SERVICE_TEMPLATE = """[Unit]
Description=SwitchDeck Auto-Boot: Steam via Gamescope
After=multi-user.target network.target sound.target
Before=display-manager.service
Conflicts=getty@tty1.service
Wants=network.target

[Service]
Type=simple
User={user}
TTYPath=/dev/tty1
StandardInput=tty
StandardOutput=tty
StandardError=journal
Environment="XDG_RUNTIME_DIR=/run/user/{uid}"
Environment="DISPLAY=:0"
Environment="PULSE_SERVER=unix:/run/user/{uid}/pulse/native"
ExecStartPre=/bin/sh -c 'echo performance > /sys/devices/system/cpu/cpu0/cpufreq/scaling_governor 2>/dev/null || true'
ExecStart={script}
Restart=on-failure
RestartSec=5
KillMode=mixed
TimeoutStopSec=10

[Install]
WantedBy=multi-user.target
"""

AUTOBOOT_SCRIPT_TEMPLATE = """#!/bin/bash
# SwitchDeck Auto-Boot Launch
# Boots directly into Steam — no desktop, just like Steam Deck.

# Stop display managers
for dm in lightdm gdm gdm3 sddm lxdm; do
    systemctl stop "$dm" 2>/dev/null
done

# Kill compositors
pkill -9 -f compton 2>/dev/null || true
pkill -9 -f picom 2>/dev/null || true
pkill -9 -f compiz 2>/dev/null || true

# Set performance governor
echo performance > /sys/devices/system/cpu/cpu0/cpufreq/scaling_governor 2>/dev/null || true

# Overclock if profile is set
{gamescope_cmd}

exit 0
"""


class ExclusiveMode:
    """Manages exclusive console/kiosk mode."""

    def __init__(self):
        self._active = False
        self._stopped_services: list[str] = []
        self._load_state()

    # ── Service management ──────────────────────────────────────────────────

    def get_all_services(self) -> list[dict]:
        """Get status of all managed services."""
        result = []
        for svc in STOPPABLE_SERVICES:
            status = get_systemd_service_status(svc)
            result.append({
                "name": svc,
                "status": status,
                "stopped": svc in self._stopped_services,
                "protected": svc in _PROTECTED_SERVICES,
            })
        return sorted(result, key=lambda s: s["name"])

    def toggle_service(self, name: str) -> bool:
        """Toggle a service on/off. Adds to the 'stop list' for exclusive mode."""
        if name in _PROTECTED_SERVICES:
            logger.warning(f"Refusing to toggle protected service: {name}")
            return False

        if name in self._stopped_services:
            self._stopped_services.remove(name)
            if self._active:
                start_service(name)
        else:
            self._stopped_services.append(name)
            if self._active:
                stop_service(name)

        self._save_state()
        return True

    # ── Exclusive mode ─────────────────────────────────────────────────────

    def is_active(self) -> bool:
        """Check if exclusive mode is currently active."""
        return self._active

    def start(self) -> tuple[bool, str]:
        """Enter exclusive console mode.

        1. Stops display manager (lightdm/gdm/sddm)
        2. Stops all services in the stop list
        3. Sets performance governor
        4. Prepares for Gamescope launch

        Returns (success, message).
        """
        if self._active:
            return True, "Already in exclusive mode"

        logger.info("Entering exclusive console mode...")
        stopped = []

        # 1. Stop display manager to free the VT
        dm_stopped = False
        for dm in ("lightdm", "gdm", "gdm3", "sddm", "lxdm"):
            status = get_systemd_service_status(dm)
            if status == "active":
                if stop_service(dm):
                    stopped.append(dm)
                    dm_stopped = True
                    logger.info(f"Stopped display manager: {dm}")
                break

        if not dm_stopped:
            logger.warning("No display manager stopped — exclusive mode may not work")

        # 2. Stop configured services
        for svc in self._stopped_services:
            if svc not in stopped:
                if stop_service(svc):
                    stopped.append(svc)

        # 3. Performance governor
        try:
            for cpu in Path("/sys/devices/system/cpu").glob("cpu[0-9]*"):
                gov_path = cpu / "cpufreq/scaling_governor"
                if gov_path.exists():
                    gov_path.write_text("performance")
        except OSError:
            pass

        # 4. Kill compositors
        for comp in ("compton", "picom", "compiz"):
            run_command(f"pkill -9 -f {comp} 2>/dev/null || true")

        self._active = True
        self._save_state()

        msg = f"Exclusive mode active. Stopped: {', '.join(stopped) if stopped else 'none'}"
        logger.info(msg)
        return True, msg

    def stop(self) -> tuple[bool, str]:
        """Exit exclusive console mode. Restores stopped services."""
        if not self._active:
            return True, "Not in exclusive mode"

        logger.info("Exiting exclusive console mode...")
        started = []

        # Restore stopped services
        for svc in self._stopped_services:
            if start_service(svc):
                started.append(svc)

        # Restore display manager
        for dm in ("lightdm", "gdm", "gdm3", "sddm", "lxdm"):
            status = get_systemd_service_status(dm)
            if status != "active":
                try:
                    start_service(dm)
                    started.append(dm)
                except Exception:
                    pass
                break

        self._active = False
        self._save_state()

        msg = f"Exclusive mode deactivated. Restored: {', '.join(started) if started else 'none'}"
        logger.info(msg)
        return True, msg

    # ── Persistence ─────────────────────────────────────────────────────────

    def _load_state(self) -> None:
        """Load exclusive mode state from disk."""
        CONFIG_DIR.mkdir(parents=True, exist_ok=True)
        if EXCLUSIVE_STATE.exists():
            try:
                import json
                data = json.loads(EXCLUSIVE_STATE.read_text())
                self._stopped_services = data.get("stopped_services", [])
                self._active = data.get("active", False)
            except (json.JSONDecodeError, OSError):
                self._stopped_services = []
                self._active = False

    def _save_state(self) -> None:
        """Save exclusive mode state to disk."""
        CONFIG_DIR.mkdir(parents=True, exist_ok=True)
        try:
            import json
            EXCLUSIVE_STATE.write_text(json.dumps({
                "active": self._active,
                "stopped_services": self._stopped_services,
            }, indent=2))
        except OSError as e:
            logger.error(f"Failed to save exclusive mode state: {e}")

    def get_status(self) -> dict:
        """Get exclusive mode status for the frontend."""
        return {
            "active": self._active,
            "stopped_services": list(self._stopped_services),
            "managed_services": self.get_all_services(),
            "autoboot": self.get_autoboot_status(),
        }

    # ── Auto-boot (Steam Deck-like instant boot) ────────────────────────────

    def setup_autoboot(self, gamescope_cmd: str = "") -> tuple[bool, str]:
        """Create systemd service + launch script for auto-boot into Steam.

        Enables the systemd service so that on next boot the system
        goes straight into Steam via Gamescope — no desktop, no login.
        Uses a separate VT (tty1) so it doesn't conflict with the
        current session until reboot.

        Args:
            gamescope_cmd: Full gamescope + steam command line.
                          If empty, falls back to a simpler 'steam -fullscreen'.
        """
        CONFIG_DIR.mkdir(parents=True, exist_ok=True)

        user = os.environ.get("USER", os.environ.get("SUDO_USER", "deck"))
        uid = os.getuid()
        if user == "root" and "SUDO_USER" in os.environ:
            user = os.environ["SUDO_USER"]
            import pwd
            uid = pwd.getpwnam(user).pw_uid

        if not gamescope_cmd.strip():
            # Fallback: direct Steam without Gamescope
            gamescope_cmd = "steam -fullscreen -bigpicture -gamepadui"

        # 1. Write the launch script
        script_content = AUTOBOOT_SCRIPT_TEMPLATE.format(
            gamescope_cmd=gamescope_cmd,
        )
        try:
            AUTOBOOT_SCRIPT.write_text(script_content)
            AUTOBOOT_SCRIPT.chmod(0o755)
            logger.info(f"Auto-boot script written: {AUTOBOOT_SCRIPT}")
        except OSError as e:
            return False, f"Failed to write script: {e}"

        # 2. Write the systemd service
        service_content = AUTOBOOT_SERVICE_TEMPLATE.format(
            user=user,
            uid=uid,
            script=AUTOBOOT_SCRIPT,
        )
        try:
            AUTOBOOT_SERVICE.write_text(service_content)
            logger.info(f"Auto-boot service written: {AUTOBOOT_SERVICE}")
        except OSError as e:
            return False, f"Failed to write service: {e}"

        # 3. Enable the service
        rc, out, err = run_command("systemctl daemon-reload && systemctl enable switchdeck-autoboot.service")
        if rc != 0:
            return False, f"Failed to enable service: {err or out}"

        self._save_state()
        return True, (
            "Auto-boot ENABLED. On next reboot, the Switch will boot directly "
            "into Steam — just like a Steam Deck. No desktop, no login.\n\n"
            "To get back to desktop: reboot and hold a key, or SSH in and run:\n"
            "  systemctl disable switchdeck-autoboot.service\n"
            "  systemctl start lightdm"
        )

    def remove_autoboot(self) -> tuple[bool, str]:
        """Disable auto-boot and remove the systemd service."""
        started = []

        # Disable the service
        run_command("systemctl disable switchdeck-autoboot.service 2>/dev/null")
        run_command("systemctl daemon-reload")

        # Remove files
        for f in (AUTOBOOT_SERVICE, AUTOBOOT_SCRIPT):
            try:
                if f.exists():
                    f.unlink()
                    started.append(str(f))
            except OSError:
                pass

        self._save_state()
        return True, (
            "Auto-boot DISABLED. System will boot normally into the desktop.\n"
            f"Removed: {', '.join(started)}"
        )

    def get_autoboot_status(self) -> dict:
        """Check whether auto-boot is configured."""
        service_exists = AUTOBOOT_SERVICE.exists()
        enabled = False
        if service_exists:
            rc, out, _ = run_command("systemctl is-enabled switchdeck-autoboot.service")
            enabled = (rc == 0 and out.strip() == "enabled")

        return {
            "enabled": enabled,
            "service_exists": service_exists,
            "script_exists": AUTOBOOT_SCRIPT.exists(),
            "service_path": str(AUTOBOOT_SERVICE) if service_exists else None,
            "script_path": str(AUTOBOOT_SCRIPT) if AUTOBOOT_SCRIPT.exists() else None,
        }

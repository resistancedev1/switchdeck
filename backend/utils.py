"""
System utilities for SwitchDeck plugin.

Provides safe sysfs access, shell command execution,
hardware detection, and temperature monitoring
for the Tegra X1+ on L4T Linux.

Optimized for Switch Lite 4GB RAM: expensive operations
use TTL caching to avoid repeated sysfs I/O and
subprocess spawning.
"""

import os
import re
import time
import subprocess
import logging
from functools import wraps
from pathlib import Path
from typing import Optional

logger = logging.getLogger("switchdeck")

# ── TTL Cache ──────────────────────────────────────────────────────────────────


def _ttl_cache(ttl_seconds: float):
    """Simple TTL cache decorator for functions returning simple types.
    Not thread-safe — fine for a single-threaded Decky plugin."""

    def decorator(func):
        cache = {"value": None, "expires": 0.0}

        @wraps(func)
        def wrapper(*args, **kwargs):
            now = time.monotonic()
            if now < cache["expires"] and cache["value"] is not None:
                return cache["value"]
            cache["value"] = func(*args, **kwargs)
            cache["expires"] = now + ttl_seconds
            return cache["value"]

        wrapper.cache_clear = lambda: cache.update(value=None, expires=0.0)
        return wrapper

    return decorator

# ── Sysfs helpers ────────────────────────────────────────────────────────────


def read_sysfs(path: str) -> Optional[str]:
    """Safely read a sysfs file, returning stripped content or None."""
    try:
        raw = Path(path).read_text().strip()
        return raw
    except (OSError, PermissionError) as e:
        logger.warning(f"sysfs read failed: {path} — {e}")
        return None


def write_sysfs(path: str, value: str) -> bool:
    """Safely write a value to a sysfs file. Returns True on success."""
    try:
        Path(path).write_text(str(value))
        return True
    except (OSError, PermissionError) as e:
        logger.error(f"sysfs write failed: {path} = {value} — {e}")
        return False


def read_sysfs_int(path: str) -> Optional[int]:
    """Read a sysfs file as integer."""
    val = read_sysfs(path)
    if val is None:
        return None
    try:
        return int(val)
    except ValueError:
        return None


def find_sysfs_path(pattern: str, root: str = "/sys") -> Optional[str]:
    """Find the first matching sysfs path by glob pattern."""
    import glob as g
    matches = g.glob(pattern, root_dir=root, recursive=True)
    if matches:
        return os.path.join(root, matches[0])
    return None


# ── Shell helpers ────────────────────────────────────────────────────────────


def run_command(cmd: str, timeout: int = 10) -> tuple[int, str, str]:
    """
    Run a shell command. Returns (returncode, stdout, stderr).
    Runs in the en_US.UTF-8 locale for predictable output.
    """
    try:
        proc = subprocess.run(
            cmd,
            shell=True,
            capture_output=True,
            text=True,
            timeout=timeout,
            env={**os.environ, "LC_ALL": "en_US.UTF-8"},
        )
        return proc.returncode, proc.stdout.strip(), proc.stderr.strip()
    except subprocess.TimeoutExpired:
        logger.error(f"Command timed out ({timeout}s): {cmd}")
        return -1, "", "timeout"
    except Exception as e:
        logger.error(f"Command failed: {cmd} — {e}")
        return -1, "", str(e)


_command_exists_cache: dict[str, bool] = {}


def command_exists(name: str) -> bool:
    """Check if a binary is available on PATH (cached)."""
    if name not in _command_exists_cache:
        _command_exists_cache[name] = run_command(f"which {name}")[0] == 0
    return _command_exists_cache[name]


_systemd_status_cache: dict[str, tuple[float, str]] = {}


def get_systemd_service_status(service: str) -> str:
    """Get systemd service state (cached 15s): active, inactive, failed, not-found."""
    now = time.monotonic()
    if service in _systemd_status_cache:
        cached_at, cached_val = _systemd_status_cache[service]
        if now - cached_at < 15.0:
            return cached_val
    rc, out, _ = run_command(f"systemctl is-active {service}")
    result = out if rc in (0, 3) else "unknown"
    _systemd_status_cache[service] = (now, result)
    return result


def stop_service(service: str) -> bool:
    """Stop and disable a systemd service. Returns True on success."""
    rc, _, _ = run_command(f"systemctl stop {service} && systemctl disable {service}")
    return rc == 0


def start_service(service: str) -> bool:
    """Enable and start a systemd service. Returns True on success."""
    rc, _, _ = run_command(f"systemctl enable {service} && systemctl start {service}")
    return rc == 0


# ── Hardware detection ───────────────────────────────────────────────────────


def detect_tegra_model() -> Optional[str]:
    """Detect Tegra chip model from device-tree."""
    compat = read_sysfs("/proc/device-tree/compatible")
    if compat:
        if "tegra210" in compat:
            return "Tegra X1 (T210)"
        if "tegra210b01" in compat:
            return "Tegra X1+ (T210B01)"
    return None


def is_switch_lite() -> bool:
    """Heuristic: check if this is a Switch Lite."""
    model = read_sysfs("/proc/device-tree/model")
    if model:
        return "switch" in model.lower() and "lite" in model.lower()
    return False


def get_kernel_version() -> str:
    """Return kernel version string."""
    return run_command("uname -r")[1] or "unknown"


def get_available_governors() -> list[str]:
    """List available CPU frequency governors."""
    raw = read_sysfs("/sys/devices/system/cpu/cpu0/cpufreq/scaling_available_governors")
    if raw:
        return raw.split()
    return []


def is_root() -> bool:
    """Check if running as root (needed for sysfs writes)."""
    return os.geteuid() == 0


# ── Temperature monitoring ──────────────────────────────────────────────────


@_ttl_cache(5.0)
def get_temperatures() -> dict[str, float]:
    """Read all thermal zones (cached 5s). Returns {name: temp_celsius}."""
    temps = {}
    thermal_root = Path("/sys/class/thermal")
    if not thermal_root.exists():
        return temps

    for zone in sorted(thermal_root.glob("thermal_zone*")):
        zone_type = read_sysfs(str(zone / "type")) or f"unknown_{zone.name}"
        temp_raw = read_sysfs_int(str(zone / "temp"))
        if temp_raw is not None:
            temps[zone_type] = temp_raw / 1000.0  # millicelsius → celsius
    return temps


@_ttl_cache(30.0)
def get_battery_info() -> dict[str, str]:
    """Get battery status (cached 30s — changes slowly)."""
    info = {}
    battery_root = Path("/sys/class/power_supply")
    for bat in battery_root.glob("*/"):
        capacity = read_sysfs(str(bat / "capacity"))
        status = read_sysfs(str(bat / "status"))
        if capacity:
            info["capacity"] = f"{capacity}%"
        if status:
            info["status"] = status
        break  # take first battery
    return info


@_ttl_cache(10.0)
def get_mem_info() -> dict[str, int]:
    """Get memory info from /proc/meminfo (cached 10s)."""
    info = {}
    try:
        for line in Path("/proc/meminfo").read_text().splitlines():
            if ":" in line:
                key, val = line.split(":", 1)
                val = val.strip().replace(" kB", "").replace(" KB", "")
                try:
                    info[key.strip()] = int(val)
                except ValueError:
                    pass
    except OSError:
        pass
    return info

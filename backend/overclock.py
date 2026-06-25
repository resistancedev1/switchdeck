"""
Overclocking controller for Tegra X1+ on Nintendo Switch Lite.

Manages CPU, GPU, and RAM frequencies via Linux sysfs.
All frequencies are in MHz for the public API; sysfs uses KHz internally.
"""

import logging
import os
import glob as _glob
from pathlib import Path
from typing import Optional
from backend.utils import read_sysfs, read_sysfs_int, write_sysfs

logger = logging.getLogger("switchdeck.overclock")

# ── Sysfs paths for Tegra X1+ on L4T ────────────────────────────────────────

_SYSFS_CPU_CUR_FREQ = "/sys/devices/system/cpu/cpu0/cpufreq/scaling_cur_freq"
_SYSFS_CPU_MAX_FREQ = "/sys/devices/system/cpu/cpu0/cpufreq/scaling_max_freq"
_SYSFS_CPU_MIN_FREQ = "/sys/devices/system/cpu/cpu0/cpufreq/scaling_min_freq"
_SYSFS_CPU_GOVERNOR = "/sys/devices/system/cpu/cpu0/cpufreq/scaling_governor"
_SYSFS_CPU_AVAIL_FREQS = "/sys/devices/system/cpu/cpu0/cpufreq/scaling_available_frequencies"

# GPU devfreq — discovered dynamically (path varies across L4T kernel versions)
# Known possible locations for Tegra GM20B (57000000.gpu):
#   /sys/devices/57000000.gpu/devfreq/57000000.gpu/
#   /sys/devices/platform/57000000.gpu/devfreq/57000000.gpu/
#   /sys/devices/soc0/57000000.gpu/devfreq/57000000.gpu/
#   /sys/devices/platform/host1x/57000000.gpu/devfreq/57000000.gpu/
_GPU_DEVFREQ_ROOT: Optional[str] = None  # Discovered at init

# RAM / EMC clock (debugfs — may require debugfs mounted)
_SYSFS_EMC_RATE = "/sys/kernel/debug/clk/emc/clk_rate"
_SYSFS_EMC_MAX = "/sys/kernel/debug/clk/emc/max_rate"

# ── Safe limits for Switch Lite (Tegra X1+) ─────────────────────────────────

SAFE_LIMITS = {
    "cpu_min": 102,       # 102 MHz (minimum A57)
    "cpu_base": 1020,     # 1020 MHz (stock base)
    "cpu_max": 2091,      # 2091 MHz (safe OC ceiling)
    "gpu_min": 76,        # 76 MHz (idle)
    "gpu_base": 307,      # 307 MHz (stock portable)
    "gpu_docked": 460,    # 460 MHz (stock docked profile)
    "gpu_max": 921,       # 921 MHz (safe OC ceiling)
    "ram_base": 1600,     # 1600 MHz (stock)
    "ram_max": 2133,      # 2133 MHz (safe OC ceiling)
}

# ── Path discovery ──────────────────────────────────────────────────────────

def _discover_gpu_devfreq_path() -> Optional[str]:
    """Find the Tegra GPU devfreq sysfs directory.

    Tries known patterns and falls back to a glob search.
    The device is always address 57000000.gpu (Tegra GM20B), but the
    parent bus path varies across L4T kernel versions.
    """
    # Known path patterns (most common first)
    candidates = [
        "/sys/devices/57000000.gpu/devfreq/57000000.gpu",
        "/sys/devices/platform/57000000.gpu/devfreq/57000000.gpu",
        "/sys/devices/soc0/57000000.gpu/devfreq/57000000.gpu",
        "/sys/devices/platform/host1x/57000000.gpu/devfreq/57000000.gpu",
        "/sys/devices/57000000.gpu/devfreq/57000000.gpu",
    ]

    for path in candidates:
        max_freq = os.path.join(path, "max_freq")
        if os.path.exists(max_freq):
            logger.info(f"GPU devfreq found at: {path}")
            return path

    # Fallback: glob search under /sys/devices
    try:
        pattern = "/sys/devices/**/devfreq/57000000.gpu/max_freq"
        matches = _glob.glob(pattern, recursive=True)
        if matches:
            discovered = os.path.dirname(matches[0])
            logger.info(f"GPU devfreq discovered via glob: {discovered}")
            return discovered
    except Exception:
        pass

    logger.warning("GPU devfreq sysfs not found — GPU overclocking unavailable")
    return None


def _get_gpu_path(attr: str) -> str:
    """Get the full path for a GPU devfreq attribute."""
    global _GPU_DEVFREQ_ROOT
    if _GPU_DEVFREQ_ROOT is None:
        _GPU_DEVFREQ_ROOT = _discover_gpu_devfreq_path()
    if _GPU_DEVFREQ_ROOT is None:
        return ""  # Will fail existence check downstream
    return os.path.join(_GPU_DEVFREQ_ROOT, attr)


def _gpu_sysfs_available() -> bool:
    """Check if GPU devfreq sysfs is accessible."""
    path = _get_gpu_path("max_freq")
    return bool(path and os.path.exists(path))


def _debugfs_available() -> bool:
    """Check if debugfs is mounted (required for RAM/EMC control)."""
    try:
        with open("/proc/mounts") as f:
            for line in f:
                if "debugfs" in line:
                    return True
    except OSError:
        pass
    return os.path.exists(_SYSFS_EMC_RATE)


def _ensure_debugfs() -> bool:
    """Try to mount debugfs if not already available. Returns True if usable."""
    if _debugfs_available():
        return True
    # Try to mount
    try:
        os.makedirs("/sys/kernel/debug", exist_ok=True)
        rc = os.system("mount -t debugfs none /sys/kernel/debug 2>/dev/null")
        if rc == 0 and _debugfs_available():
            logger.info("debugfs mounted successfully")
            return True
    except OSError:
        pass
    logger.warning("debugfs not available — RAM frequency control disabled")
    return False


class OverclockController:
    """Controls CPU, GPU, and RAM frequencies for Tegra X1+."""

    def __init__(self):
        self._tegra_model: Optional[str] = None

    # ── CPU ─────────────────────────────────────────────────────────────────

    def get_cpu_current_freq(self) -> Optional[int]:
        """Current CPU frequency in MHz (reads cpu0)."""
        val = read_sysfs_int(_SYSFS_CPU_CUR_FREQ)
        return val // 1000 if val else None

    def get_cpu_max_freq(self) -> Optional[int]:
        """Current max CPU frequency limit in MHz."""
        val = read_sysfs_int(_SYSFS_CPU_MAX_FREQ)
        return val // 1000 if val else None

    def set_cpu_max_freq(self, mhz: int) -> bool:
        """Set the CPU max frequency (MHz). Clamped to safe limits."""
        mhz = max(SAFE_LIMITS["cpu_min"], min(mhz, SAFE_LIMITS["cpu_max"]))
        success = write_sysfs(_SYSFS_CPU_MAX_FREQ, str(mhz * 1000))
        if success:
            logger.info(f"CPU max freq set to {mhz} MHz")
        return success

    def set_cpu_min_freq(self, mhz: int) -> bool:
        """Set the CPU min frequency (MHz)."""
        mhz = max(SAFE_LIMITS["cpu_min"], min(mhz, SAFE_LIMITS["cpu_max"]))
        return write_sysfs(_SYSFS_CPU_MIN_FREQ, str(mhz * 1000))

    def get_governor(self) -> Optional[str]:
        """Get current CPU governor."""
        return read_sysfs(_SYSFS_CPU_GOVERNOR)

    def set_governor(self, governor: str) -> bool:
        """Set CPU governor (performance, powersave, ondemand, etc.)."""
        valid = {"performance", "powersave", "ondemand", "conservative", "schedutil", "userspace"}
        if governor not in valid:
            logger.error(f"Invalid governor: {governor}. Valid: {valid}")
            return False
        return write_sysfs(_SYSFS_CPU_GOVERNOR, governor)

    def get_available_cpu_freqs(self) -> list[int]:
        """List all available CPU frequency steps in MHz."""
        raw = read_sysfs(_SYSFS_CPU_AVAIL_FREQS)
        if raw:
            return sorted([int(f) // 1000 for f in raw.split()])
        return []

    # Core paths discovered once at init — CPU count doesn't change at runtime
    _cpu_core_paths: Optional[list[str]] = None

    def get_all_cpu_freqs(self) -> list[Optional[int]]:
        """Get current frequency of all CPU cores in MHz.
        Core paths are cached after first call — CPU topology is static."""
        if self._cpu_core_paths is None:
            self._cpu_core_paths = sorted(
                _glob.glob("/sys/devices/system/cpu/cpu[0-9]*/cpufreq/scaling_cur_freq")
            )
        freqs = []
        for path in self._cpu_core_paths:
            try:
                with open(path) as f:
                    freqs.append(int(f.read().strip()) // 1000)
            except (OSError, ValueError):
                freqs.append(None)
        return freqs

    # ── GPU ─────────────────────────────────────────────────────────────────

    def get_gpu_current_freq(self) -> Optional[int]:
        """Current GPU frequency in MHz."""
        if not _gpu_sysfs_available():
            return None
        val = read_sysfs_int(_get_gpu_path("cur_freq"))
        return val // 1000000 if val else None  # Hz → MHz

    def get_gpu_max_freq(self) -> Optional[int]:
        """Current max GPU frequency in MHz."""
        path = _get_gpu_path("max_freq")
        if not path:
            return None
        val = read_sysfs_int(path)
        return val // 1000000 if val else None

    def set_gpu_max_freq(self, mhz: int) -> bool:
        """Set GPU max frequency (MHz). Clamped to safe limits."""
        path = _get_gpu_path("max_freq")
        if not path:
            logger.warning("GPU devfreq not available — cannot set GPU freq")
            return False
        mhz = max(SAFE_LIMITS["gpu_min"], min(mhz, SAFE_LIMITS["gpu_max"]))
        success = write_sysfs(path, str(mhz * 1000000))  # MHz → Hz
        if success:
            logger.info(f"GPU max freq set to {mhz} MHz")
        return success

    def set_gpu_governor(self, governor: str) -> bool:
        """Set GPU devfreq governor (performance, simple_ondemand, etc.)."""
        path = _get_gpu_path("governor")
        if not path:
            return False
        return write_sysfs(path, governor)

    def get_gpu_governor(self) -> Optional[str]:
        """Get current GPU devfreq governor."""
        return read_sysfs(_get_gpu_path("governor"))

    def get_available_gpu_freqs(self) -> list[int]:
        """List all available GPU frequency steps in MHz."""
        raw = read_sysfs(_get_gpu_path("available_frequencies"))
        if raw:
            return sorted([int(f) // 1000000 for f in raw.split()])
        return []

    # ── RAM / EMC ───────────────────────────────────────────────────────────

    def get_ram_freq(self) -> Optional[int]:
        """Current EMC (RAM) clock in MHz. Requires debugfs."""
        if not _ensure_debugfs():
            return None
        val = read_sysfs_int(_SYSFS_EMC_RATE)
        return val // 1000000 if val else None  # Hz → MHz

    def set_ram_freq(self, mhz: int) -> bool:
        """Set EMC (RAM) clock in MHz. Requires unlocked debugfs."""
        if not _ensure_debugfs():
            logger.warning("debugfs not available — cannot set RAM freq")
            return False
        mhz = max(SAFE_LIMITS["ram_base"], min(mhz, SAFE_LIMITS["ram_max"]))
        success = write_sysfs(_SYSFS_EMC_RATE, str(mhz * 1000000))
        if success:
            logger.info(f"RAM freq set to {mhz} MHz")
        return success

    def get_ram_max_freq(self) -> Optional[int]:
        """Max supported EMC rate in MHz."""
        if not _ensure_debugfs():
            return None
        val = read_sysfs_int(_SYSFS_EMC_MAX)
        return val // 1000000 if val else None

    # ── Composite ───────────────────────────────────────────────────────────

    def get_all_status(self) -> dict:
        """Return a full hardware status snapshot for the frontend."""
        return {
            "cpu_current": self.get_cpu_current_freq(),
            "cpu_max": self.get_cpu_max_freq(),
            "cpu_all": self.get_all_cpu_freqs(),
            "governor": self.get_governor(),
            "gpu_current": self.get_gpu_current_freq(),
            "gpu_max": self.get_gpu_max_freq(),
            "gpu_governor": self.get_gpu_governor(),
            "gpu_path": _GPU_DEVFREQ_ROOT,
            "ram_current": self.get_ram_freq(),
            "ram_max_hw": self.get_ram_max_freq(),
            "debugfs_available": _debugfs_available(),
            "available_cpu_freqs": self.get_available_cpu_freqs(),
            "available_gpu_freqs": self.get_available_gpu_freqs(),
        }

    def apply_profile(self, cpu_mhz: int, gpu_mhz: int, ram_mhz: int,
                      governor: str = "performance",
                      gpu_governor: str = "performance") -> dict[str, bool]:
        """Apply a full clock profile. Returns success per-setting."""
        return {
            "cpu_max": self.set_cpu_max_freq(cpu_mhz),
            "gpu_max": self.set_gpu_max_freq(gpu_mhz),
            "ram": self.set_ram_freq(ram_mhz),
            "governor": self.set_governor(governor),
            "gpu_governor": self.set_gpu_governor(gpu_governor),
        }

    def get_safe_limits(self) -> dict:
        """Return the safe operating limits for Switch Lite."""
        return dict(SAFE_LIMITS)

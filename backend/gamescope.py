"""
Gamescope integration for SwitchDeck.

Handles installation, configuration, and launch of Gamescope
compositor for Steam on Nintendo Switch Lite.

IMPORTANT: Gamescope is primarily x86/x86_64 (uses SSE intrinsics
and x86-specific assembler). On ARM64 (Tegra X1+), it will NOT
compile from source without significant porting effort. This module
detects the architecture and provides appropriate fallback to
direct Steam launch with -gamepadui (Steam's built-in gamepad UI,
same as Steam Deck uses).
"""

import logging
import os
import platform
from pathlib import Path
from typing import Optional
from backend.utils import run_command, command_exists

logger = logging.getLogger("switchdeck.gamescope")

# Gamescope config paths
CONFIG_DIR = Path(os.path.expanduser("~/.config/switchdeck"))
GAMESCOPE_CONF = CONFIG_DIR / "gamescope.conf"
GAMESCOPE_LAUNCH_SCRIPT = CONFIG_DIR / "launch-steam-gamescope.sh"

# Switch Lite screen
SWITCH_LITE_RES = (1280, 720)
SWITCH_LITE_REFRESH = 60

# Architectures where Gamescope is known to work
_GAMESCOPE_SUPPORTED_ARCHES = {"x86_64", "amd64", "i686", "i386", "x86"}
_GAMESCOPE_UNSUPPORTED_ARCHES = {"aarch64", "armv7l", "armv6l", "armv8l", "arm64"}


class GamescopeManager:
    """Manages Gamescope installation, config, and launch."""

    def __init__(self):
        self._installed: Optional[bool] = None
        self._arch = platform.machine().lower()
        self._is_arm = self._arch in _GAMESCOPE_UNSUPPORTED_ARCHES
        if self._is_arm:
            logger.info(
                f"ARM architecture detected ({self._arch}). "
                "Gamescope is x86-only and will not work. "
                "Falling back to direct Steam launch with -gamepadui."
            )

    # ── Architecture info ──────────────────────────────────────────────────

    def get_arch(self) -> str:
        """Return the detected CPU architecture."""
        return self._arch

    def is_arm(self) -> bool:
        """Check if running on ARM (where Gamescope is unavailable)."""
        return self._is_arm

    # ── Installation ────────────────────────────────────────────────────────

    def is_installed(self) -> bool:
        """Check if Gamescope binary is available."""
        if self._installed is None:
            self._installed = command_exists("gamescope")
        return self._installed

    def install(self) -> tuple[bool, str]:
        """Install Gamescope. Tries apt first, then building from source.

        On ARM64 (Tegra X1+): Gamescope will NOT compile — returns
        a clear message with fallback instructions."""
        if self.is_installed():
            return True, "Already installed"

        # Try apt first (L4T may have a patched package)
        rc, out, err = run_command(
            "apt-get update && apt-get install -y gamescope",
            timeout=120,
        )
        if rc == 0 and command_exists("gamescope"):
            self._installed = True
            return True, "Installed via apt"

        # On ARM: source build will fail — Gamescope uses x86 SSE intrinsics
        if self._is_arm:
            logger.warning(
                "Gamescope is not available for ARM64. "
                "Steam's built-in -gamepadui mode will be used instead."
            )
            return False, (
                "Gamescope is NOT available on ARM64 (Nintendo Switch Tegra X1+).\n"
                "It relies on x86-specific code (SSE intrinsics, assembler) and\n"
                "has not been ported to ARM.\n\n"
                "Steam will launch directly with its own gamepad UI mode\n"
                "(-gamepadui -fullscreen -bigpicture), which is the same\n"
                "mode used by Steam Deck and works well on Switch Lite.\n\n"
                "To launch Steam in this mode, use:\n"
                "  steam -gamepadui -fullscreen -bigpicture\n\n"
                "Or enable Auto-Boot in the Exclusive tab."
            )

        # Try building from source (x86 only path)
        logger.info("gamescope not in repos, attempting source build...")
        return self._build_from_source()

    def _build_from_source(self) -> tuple[bool, str]:
        """Build Gamescope from Valve's GitHub repo."""
        deps = (
            "meson cmake ninja-build "
            "libwayland-dev wayland-protocols "
            "libdrm-dev libx11-dev libxcomposite-dev "
            "libxrender-dev libxdamage-dev libxext-dev "
            "libxfixes-dev libxxf86vm-dev libxtst-dev "
            "libsdl2-dev libvulkan-dev vulkan-headers "
            "libcap-dev libpixman-1-dev libinput-dev "
            "libxkbcommon-dev libglm-dev "
            "stb"
        )

        build_script = f"""
set -e
BUILD_DIR=/tmp/gamescope-build
rm -rf "$BUILD_DIR"
mkdir -p "$BUILD_DIR"
cd "$BUILD_DIR"

# Install deps
apt-get install -y {deps}

# Clone and build
git clone --depth 1 https://github.com/ValveSoftware/gamescope.git
cd gamescope
git submodule update --init
meson setup build/
ninja -C build/
ninja -C build/ install
ldconfig
"""
        rc, out, err = run_command(build_script, timeout=600)
        if rc != 0:
            logger.error(f"Gamescope build failed: {err}")
            return False, f"Build failed: {err[:200]}"

        self._installed = command_exists("gamescope")
        if self._installed:
            return True, "Built from source"
        return False, "Build completed but binary not found"

    # ── Configuration ───────────────────────────────────────────────────────

    def get_flags(self) -> dict:
        """Get current Gamescope launch flags."""
        defaults = {
            "render_width": 640,
            "render_height": 360,
            "output_width": 1280,
            "output_height": 720,
            "refresh": 60,
            "fsr": True,
            "fsr_sharpness": 2,
            "adaptive_sync": False,
            "backend": "sdl",
            "borderless": True,
            "fullscreen": True,
            "nested_width": 1280,
            "nested_height": 720,
            "nested_refresh": 60,
            "prefer_vk_device": "",
        }
        if GAMESCOPE_CONF.exists():
            try:
                import json
                saved = json.loads(GAMESCOPE_CONF.read_text())
                defaults.update(saved)
            except (json.JSONDecodeError, OSError):
                pass
        return defaults

    def save_flags(self, flags: dict) -> bool:
        """Save Gamescope launch flags to config."""
        CONFIG_DIR.mkdir(parents=True, exist_ok=True)
        try:
            import json
            GAMESCOPE_CONF.write_text(json.dumps(flags, indent=2))
            return True
        except OSError as e:
            logger.error(f"Failed to save gamescope config: {e}")
            return False

    def set_fsr(self, enabled: bool, sharpness: int = 2) -> bool:
        """Enable/disable FSR with given sharpness (0-20)."""
        flags = self.get_flags()
        flags["fsr"] = enabled
        flags["fsr_sharpness"] = max(0, min(sharpness, 20))
        return self.save_flags(flags)

    def set_render_resolution(self, width: int, height: int) -> bool:
        """Set the internal render resolution (before FSR upscale)."""
        flags = self.get_flags()
        flags["render_width"] = max(320, min(width, flags["output_width"]))
        flags["render_height"] = max(200, min(height, flags["output_height"]))
        return self.save_flags(flags)

    def set_output_resolution(self, width: int, height: int) -> bool:
        """Set output (display) resolution."""
        flags = self.get_flags()
        flags["output_width"] = width
        flags["output_height"] = height
        return self.save_flags(flags)

    def set_refresh(self, hz: int) -> bool:
        """Set target refresh rate."""
        flags = self.get_flags()
        flags["refresh"] = max(30, min(hz, 120))
        return self.save_flags(flags)

    # ── Launch script generation ────────────────────────────────────────────

    def build_cmdline(self) -> str:
        """Build the Gamescope command line from current config.

        If Gamescope is not installed, returns a direct Steam launch
        command using Steam's built-in gamepad UI (same as Steam Deck)."""
        if not self.is_installed():
            return "steam -gamepadui -fullscreen -bigpicture"

        f = self.get_flags()

        parts = ["gamescope"]

        # Render resolution
        parts.append(f"-w {f['render_width']}")
        parts.append(f"-h {f['render_height']}")

        # Output resolution
        parts.append(f"-W {f['output_width']}")
        parts.append(f"-H {f['output_height']}")

        # Refresh rate
        parts.append(f"-r {f['refresh']}")

        # FSR
        if f["fsr"]:
            parts.append("--fsr")
            parts.append(f"--fsr-sharpness {f['fsr_sharpness']}")

        # Adaptive sync
        if f["adaptive_sync"]:
            parts.append("--adaptive-sync")

        # Backend
        parts.append(f"--backend {f['backend']}")

        # Fullscreen + borderless
        if f["fullscreen"]:
            parts.append("--fullscreen")
        if f["borderless"]:
            parts.append("--borderless")

        # Nested mode
        parts.append(f"--nested-width {f['nested_width']}")
        parts.append(f"--nested-height {f['nested_height']}")
        parts.append(f"--nested-refresh {f['nested_refresh']}")

        # Steam
        parts.append("-- steam -gamepadui -fullscreen -bigpicture")

        return " \\\n  ".join(parts)

    def generate_launch_script(self) -> Optional[str]:
        """Generate a launch script for Steam. Uses Gamescope if available,
        otherwise falls back to Steam's built-in gamepad UI mode."""
        CONFIG_DIR.mkdir(parents=True, exist_ok=True)

        if self.is_installed():
            mode = "Gamescope nested session"
        elif self._is_arm:
            mode = "Direct Steam (Gamescope unavailable on ARM64)"
        else:
            mode = "Direct Steam (Gamescope not installed)"

        script = f"""#!/bin/bash
# SwitchDeck Launch Script
# Generated by SwitchDeck plugin
#
# Mode: {mode}
# Target: Nintendo Switch Lite (Tegra X1+)

# Kill existing compositors
pkill -9 -f compton 2>/dev/null || true
pkill -9 -f picom 2>/dev/null || true

# Set performance governor
echo performance > /sys/devices/system/cpu/cpu0/cpufreq/scaling_governor 2>/dev/null || true

# Launch Steam
{self.build_cmdline()}
"""
        try:
            GAMESCOPE_LAUNCH_SCRIPT.write_text(script)
            os.chmod(GAMESCOPE_LAUNCH_SCRIPT, 0o755)
            return str(GAMESCOPE_LAUNCH_SCRIPT)
        except OSError as e:
            logger.error(f"Failed to write launch script: {e}")
            return None

    def get_launch_script_path(self) -> Optional[str]:
        """Get path to existing launch script, if it exists."""
        if GAMESCOPE_LAUNCH_SCRIPT.exists():
            return str(GAMESCOPE_LAUNCH_SCRIPT)
        return None

    # ── Status ──────────────────────────────────────────────────────────────

    def get_status(self) -> dict:
        """Get full Gamescope status for the frontend."""
        flags = self.get_flags()
        return {
            "installed": self.is_installed(),
            "arch": self._arch,
            "is_arm": self._is_arm,
            "arm_warning": (
                "Gamescope is x86-only. On ARM64 (Tegra X1+), "
                "Steam's built-in -gamepadui mode is used instead. "
                "This is the same mode Steam Deck uses — it works well."
            ) if self._is_arm else None,
            "flags": flags,
            "cmdline": self.build_cmdline(),
            "launch_script": self.get_launch_script_path(),
            "fsr_enabled": flags.get("fsr", True),
            "render_res": f"{flags['render_width']}x{flags['render_height']}",
            "output_res": f"{flags['output_width']}x{flags['output_height']}",
        }

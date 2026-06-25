"""
Display and overlay management for SwitchDeck.

Controls screen resolution, Steam overlay quality,
FPS limiting, and MangoHud configuration.
"""

import logging
import os
from pathlib import Path
from typing import Optional
from backend.utils import run_command, command_exists

logger = logging.getLogger("switchdeck.display")

# Steam config paths
_STEAM_HOME = os.path.expanduser("~/.steam/steam")
_STEAM_USERDATA = os.path.join(_STEAM_HOME, "userdata")


class DisplayController:
    """Manages display resolution, overlay, and FPS settings."""

    def __init__(self):
        self._displays_cache: Optional[list[dict]] = None

    # ── Display detection ───────────────────────────────────────────────────

    def get_displays(self) -> list[dict]:
        """Detect connected displays via xrandr. Returns list of display dicts."""
        rc, out, _ = run_command("xrandr --query")
        if rc != 0:
            return []

        displays = []
        for line in out.splitlines():
            if " connected" not in line:
                continue
            parts = line.split()
            name = parts[0]
            # Parse resolution from line like "1920x1080+0+0"
            res_match = None
            primary = "primary" in line
            for p in parts:
                if "x" in p and "+" in p:
                    res_match = p.split("+")[0]
                    break
            width, height = (1280, 720)
            if res_match and "x" in res_match:
                try:
                    w, h = res_match.split("x")
                    width, height = int(w), int(h)
                except ValueError:
                    pass

            displays.append({
                "name": name,
                "width": width,
                "height": height,
                "primary": primary,
                "connected": True,
            })

        self._displays_cache = displays
        return displays

    def get_current_resolution(self) -> Optional[tuple[int, int]]:
        """Get primary display resolution."""
        displays = self.get_displays()
        for d in displays:
            if d["primary"]:
                return d["width"], d["height"]
        if displays:
            return displays[0]["width"], displays[0]["height"]
        return None

    # ── Resolution control ──────────────────────────────────────────────────

    def set_resolution(self, display: str, width: int, height: int) -> bool:
        """Set a display mode via xrandr."""
        rc, _, err = run_command(
            f"xrandr --output {display} --mode {width}x{height}"
        )
        if rc != 0:
            logger.error(f"Failed to set resolution: {err}")
            return False
        logger.info(f"Resolution set: {display} → {width}x{height}")
        return True

    def add_custom_mode(self, width: int, height: int, refresh: int = 60) -> bool:
        """Add a custom resolution mode via xrandr. Returns True on success."""
        # Generate modeline via cvt
        rc, out, _ = run_command(f"cvt {width} {height} {refresh}")
        if rc != 0:
            logger.error("cvt not available — install xcvt or cvt package")
            return False

        # cvt output: "Modeline "1280x720_60.00"  74.50  1280 ..."
        modeline = out.split('Modeline "')[1] if 'Modeline "' in out else ""
        if not modeline:
            return False
        modeline_name, modeline_params = modeline.split('"', 1)

        # xrandr --newmode
        rc, _, _ = run_command(f'xrandr --newmode {modeline_name} {modeline_params.strip()}')
        if rc != 0:
            return False

        # xrandr --addmode
        display = self.get_displays()[0]["name"] if self.get_displays() else "DSI-1"
        rc, _, _ = run_command(f"xrandr --addmode {display} {modeline_name}")
        return rc == 0

    # ── Steam overlay quality ───────────────────────────────────────────────

    def set_steam_overlay_quality(self, level: str) -> bool:
        """Configure Steam overlay render quality.

        Levels: 'low', 'medium', 'high'
        - low: disables animations, blur, smooth scrolling
        - medium: default Steam overlay settings
        - high: enables all effects
        """
        level = level.lower()
        valid = {"low", "medium", "high"}
        if level not in valid:
            logger.error(f"Invalid overlay level: {level}")
            return False

        # Steam settings via ~/.steam/registry.vdf or via command line flags
        # We set environment hints for the Steam runtime
        env_settings = {
            "low": {
                "STEAM_FORCE_DESKTOPUI_SCALING": "0.5",
                "SDL_RENDER_SCALE_QUALITY": "0",
                "LIBGL_FORCE_SOFTWARE": "0",
            },
            "medium": {
                "STEAM_FORCE_DESKTOPUI_SCALING": "1.0",
                "SDL_RENDER_SCALE_QUALITY": "1",
            },
            "high": {
                "STEAM_FORCE_DESKTOPUI_SCALING": "1.5",
                "SDL_RENDER_SCALE_QUALITY": "2",
            },
        }

        # Write to Steam launch config
        config_dir = Path(_STEAM_HOME) / "config"
        config_dir.mkdir(parents=True, exist_ok=True)
        overlay_conf = config_dir / "switchdeck_overlay.conf"

        try:
            with open(overlay_conf, "w") as f:
                for k, v in env_settings[level].items():
                    f.write(f'{k}="{v}"\n')
            logger.info(f"Steam overlay quality set to: {level}")
            return True
        except OSError as e:
            logger.error(f"Failed to write overlay config: {e}")
            return False

    def get_steam_overlay_quality(self) -> str:
        """Read current overlay quality level."""
        overlay_conf = Path(_STEAM_HOME) / "config" / "switchdeck_overlay.conf"
        if not overlay_conf.exists():
            return "medium"
        try:
            content = overlay_conf.read_text()
            if "0.5" in content:
                return "low"
            if "1.5" in content:
                return "high"
            return "medium"
        except OSError:
            return "medium"

    def set_steam_scale_factor(self, factor: float) -> bool:
        """Set Steam UI scale factor (0.5 - 2.0)."""
        factor = max(0.5, min(factor, 2.0))
        config_dir = Path(_STEAM_HOME) / "config"
        config_dir.mkdir(parents=True, exist_ok=True)
        overlay_conf = config_dir / "switchdeck_overlay.conf"

        try:
            existing = {}
            if overlay_conf.exists():
                for line in overlay_conf.read_text().splitlines():
                    if "=" in line:
                        k, v = line.split("=", 1)
                        existing[k.strip()] = v.strip().strip('"')

            existing["STEAM_FORCE_DESKTOPUI_SCALING"] = str(factor)

            with open(overlay_conf, "w") as f:
                for k, v in existing.items():
                    f.write(f'{k}="{v}"\n')
            return True
        except OSError as e:
            logger.error(f"Failed to set scale factor: {e}")
            return False

    # ── FPS control ─────────────────────────────────────────────────────────

    def set_fps_limit(self, fps: int) -> bool:
        """Set FPS limit via libstrangle (strangle) if available."""
        if fps <= 0:
            return self._remove_fps_limit()

        if command_exists("strangle"):
            # Write MangoHud config with fps_limit
            self._write_mangohud_fps(fps)
            return True
        else:
            logger.warning("strangle not installed; FPS limiting unavailable")
            return False

    def get_fps_limit(self) -> Optional[int]:
        """Get current FPS limit from MangoHud config."""
        conf = self._read_mangohud_config()
        if "fps_limit" in conf:
            try:
                return int(conf["fps_limit"])
            except ValueError:
                pass
        return None

    def _write_mangohud_fps(self, fps: int) -> None:
        """Write fps_limit to MangoHud config."""
        conf = self._read_mangohud_config()
        conf["fps_limit"] = str(fps)
        self._save_mangohud_config(conf)

    def _remove_fps_limit(self) -> bool:
        """Remove FPS limit from MangoHud config."""
        conf = self._read_mangohud_config()
        conf.pop("fps_limit", None)
        return self._save_mangohud_config(conf)

    def _read_mangohud_config(self) -> dict[str, str]:
        """Read MangoHud config file."""
        conf_path = Path(os.path.expanduser("~/.config/MangoHud/MangoHud.conf"))
        conf = {}
        if conf_path.exists():
            for line in conf_path.read_text().splitlines():
                line = line.strip()
                if "=" in line and not line.startswith("#"):
                    k, v = line.split("=", 1)
                    conf[k.strip()] = v.strip()
        return conf

    def _save_mangohud_config(self, conf: dict[str, str]) -> bool:
        """Save MangoHud config file."""
        conf_path = Path(os.path.expanduser("~/.config/MangoHud/MangoHud.conf"))
        conf_path.parent.mkdir(parents=True, exist_ok=True)
        try:
            with open(conf_path, "w") as f:
                for k, v in conf.items():
                    f.write(f"{k}={v}\n")
            return True
        except OSError as e:
            logger.error(f"Failed to write MangoHud config: {e}")
            return False

    # ── MangoHud setup ──────────────────────────────────────────────────────

    def setup_mangohud(self) -> bool:
        """Install and configure MangoHud for performance overlay."""
        if command_exists("mangohud"):
            logger.info("MangoHud already installed")
            return True

        rc, _, err = run_command("apt-get install -y mangohud", timeout=60)
        if rc != 0:
            logger.error(f"MangoHud install failed: {err}")
            return False
        return True

    def enable_mangohud_overlay(self, enabled: bool = True) -> bool:
        """Set MangoHud as the default Vulkan/OpenGL layer."""
        mangohud_conf = self._read_mangohud_config()
        if enabled:
            mangohud_conf["fps"] = "1"
            mangohud_conf["gpu_temp"] = "1"
            mangohud_conf["cpu_temp"] = "1"
            mangohud_conf["ram"] = "1"
        else:
            for k in ("fps", "gpu_temp", "cpu_temp", "ram"):
                mangohud_conf.pop(k, None)
        return self._save_mangohud_config(mangohud_conf)

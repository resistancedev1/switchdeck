"""
SwitchDeck - Performance plugin for Steam on Nintendo Switch Lite.

Entry point for Decky Loader. Provides RPC methods to the frontend
for overclocking, display control, Gamescope, exclusive mode,
and performance profiles.
"""

import decky_plugin
from backend.overclock import OverclockController
from backend.display import DisplayController
from backend.gamescope import GamescopeManager
from backend.exclusive import ExclusiveMode
from backend.profiles import ProfileManager
from backend.utils import get_temperatures, get_battery_info, get_mem_info


class Plugin:
    """Main SwitchDeck plugin class. Decky calls _main() on load, _unload() on exit."""

    def __init__(self):
        self.oc = OverclockController()
        self.display = DisplayController()
        self.gamescope = GamescopeManager()
        self.exclusive = ExclusiveMode()
        self.profiles = ProfileManager()

    # ── Lifecycle ───────────────────────────────────────────────────────────

    async def _main(self):
        """Plugin loaded. Decky calls this automatically."""
        decky_plugin.logger.info("SwitchDeck plugin loaded")
        # Restore last active profile if safe (only battery/balanced).
        # Performance and Turbo require explicit user action — auto-applying
        # them after a crash could cause thermal issues.
        active = self.profiles.get_active_profile()
        if active:
            prof = self.profiles.get_profile(active)
            if prof:
                # Only auto-apply safe profiles
                if active in ("battery", "balanced"):
                    await self.apply_profile(active)
                    decky_plugin.logger.info(
                        f"Auto-restored safe profile: {active}"
                    )
                else:
                    decky_plugin.logger.warning(
                        f"Profile '{active}' was active before shutdown but is "
                        f"high-power — NOT auto-applied. Select it manually."
                    )

    async def _unload(self):
        """Plugin being unloaded. Clean up."""
        decky_plugin.logger.info("SwitchDeck plugin unloading")
        # Don't revert clocks — let them persist across plugin reloads.
        # Exclusive mode cleanup is handled separately.

    # ── Overclocking RPC ────────────────────────────────────────────────────

    async def get_hw_status(self) -> dict:
        """Full hardware status for the status bar."""
        status = self.oc.get_all_status()
        status["temperatures"] = get_temperatures()
        status["battery"] = get_battery_info()
        status["mem"] = get_mem_info()
        return status

    async def set_cpu_freq(self, mhz: int) -> bool:
        """Set CPU max frequency in MHz."""
        return self.oc.set_cpu_max_freq(mhz)

    async def set_gpu_freq(self, mhz: int) -> bool:
        """Set GPU max frequency in MHz."""
        return self.oc.set_gpu_max_freq(mhz)

    async def set_ram_freq(self, mhz: int) -> bool:
        """Set RAM (EMC) frequency in MHz."""
        return self.oc.set_ram_freq(mhz)

    async def set_governor(self, governor: str) -> bool:
        """Set CPU governor."""
        return self.oc.set_governor(governor)

    async def get_safe_limits(self) -> dict:
        """Get safe clock limits for Switch Lite."""
        return self.oc.get_safe_limits()

    async def get_cpu_freqs(self) -> list:
        """Get per-core CPU frequencies."""
        return self.oc.get_all_cpu_freqs()

    async def get_temps(self) -> dict:
        """Get current system temperatures."""
        return get_temperatures()

    async def get_battery(self) -> dict:
        """Get battery info."""
        return get_battery_info()

    # ── Display RPC ─────────────────────────────────────────────────────────

    async def get_displays(self) -> list:
        """Get connected display info."""
        return self.display.get_displays()

    async def set_resolution(self, display: str, width: int, height: int) -> bool:
        """Set a display resolution."""
        return self.display.set_resolution(display, width, height)

    async def set_steam_overlay_quality(self, level: str) -> bool:
        """Set Steam overlay quality: low, medium, high."""
        return self.display.set_steam_overlay_quality(level)

    async def get_steam_overlay_quality(self) -> str:
        """Get current Steam overlay quality level."""
        return self.display.get_steam_overlay_quality()

    async def set_steam_scale(self, factor: float) -> bool:
        """Set Steam UI scale factor (0.5 - 2.0)."""
        return self.display.set_steam_scale_factor(factor)

    async def set_fps_limit(self, fps: int) -> bool:
        """Set global FPS limit."""
        return self.display.set_fps_limit(fps)

    async def get_fps_limit(self) -> int:
        """Get current FPS limit."""
        return self.display.get_fps_limit() or 0

    async def setup_mangohud(self) -> bool:
        """Install MangoHud."""
        return self.display.setup_mangohud()

    async def toggle_mangohud(self, enabled: bool) -> bool:
        """Enable/disable MangoHud overlay."""
        return self.display.enable_mangohud_overlay(enabled)

    # ── Gamescope RPC ───────────────────────────────────────────────────────

    async def get_gamescope_status(self) -> dict:
        """Get Gamescope installation and config status."""
        return self.gamescope.get_status()

    async def install_gamescope(self) -> dict:
        """Install Gamescope. Returns {success, message}."""
        ok, msg = self.gamescope.install()
        return {"success": ok, "message": msg}

    async def set_gamescope_flags(self, flags: dict) -> bool:
        """Save Gamescope launch flags."""
        return self.gamescope.save_flags(flags)

    async def get_gamescope_flags(self) -> dict:
        """Get current Gamescope flags."""
        return self.gamescope.get_flags()

    async def set_gamescope_fsr(self, enabled: bool, sharpness: int = 2) -> bool:
        """Enable/disable FSR."""
        return self.gamescope.set_fsr(enabled, sharpness)

    async def set_gamescope_render_res(self, width: int, height: int) -> bool:
        """Set Gamescope internal render resolution."""
        return self.gamescope.set_render_resolution(width, height)

    async def set_gamescope_output_res(self, width: int, height: int) -> bool:
        """Set Gamescope output resolution."""
        return self.gamescope.set_output_resolution(width, height)

    async def set_gamescope_refresh(self, hz: int) -> bool:
        """Set Gamescope refresh rate."""
        return self.gamescope.set_refresh(hz)

    async def get_gamescope_cmdline(self) -> str:
        """Get the current Gamescope command line."""
        return self.gamescope.build_cmdline()

    async def generate_launch_script(self) -> str:
        """Generate the Gamescope+Steam launch script. Returns path."""
        path = self.gamescope.generate_launch_script()
        return path or ""

    # ── Exclusive Mode RPC ──────────────────────────────────────────────────

    async def get_exclusive_status(self) -> dict:
        """Get exclusive mode status."""
        return self.exclusive.get_status()

    async def start_exclusive_mode(self) -> dict:
        """Enter exclusive console mode. Returns {success, message}."""
        ok, msg = self.exclusive.start()
        return {"success": ok, "message": msg}

    async def stop_exclusive_mode(self) -> dict:
        """Exit exclusive console mode. Returns {success, message}."""
        ok, msg = self.exclusive.stop()
        return {"success": ok, "message": msg}

    async def toggle_service(self, name: str) -> bool:
        """Toggle a system service on/off."""
        return self.exclusive.toggle_service(name)

    async def get_services(self) -> list:
        """Get all managed services and their status."""
        return self.exclusive.get_all_services()

    # ── Auto-Boot RPC (Steam Deck-like: boot straight into Steam) ────────────

    async def setup_autoboot(self) -> dict:
        """Enable auto-boot into Steam via Gamescope at system startup."""
        cmdline = self.gamescope.build_cmdline()
        ok, msg = self.exclusive.setup_autoboot(cmdline)
        return {"success": ok, "message": msg}

    async def remove_autoboot(self) -> dict:
        """Disable auto-boot, restore normal desktop boot."""
        ok, msg = self.exclusive.remove_autoboot()
        return {"success": ok, "message": msg}

    async def get_autoboot_status(self) -> dict:
        """Check if auto-boot is configured and enabled."""
        return self.exclusive.get_autoboot_status()

    # ── Profiles RPC ────────────────────────────────────────────────────────

    async def get_profiles(self) -> list:
        """List all profiles."""
        return self.profiles.list_profiles()

    async def get_profile(self, profile_id: str) -> dict:
        """Get a specific profile."""
        return self.profiles.get_profile(profile_id) or {}

    async def save_profile(self, profile_id: str, data: dict) -> bool:
        """Save a custom profile."""
        return self.profiles.save_profile(profile_id, data)

    async def delete_profile(self, profile_id: str) -> bool:
        """Delete a custom profile."""
        return self.profiles.delete_profile(profile_id)

    async def reset_profile(self, profile_id: str) -> bool:
        """Reset a built-in profile to defaults."""
        return self.profiles.reset_profile(profile_id)

    async def apply_profile(self, profile_id: str) -> bool:
        """Apply a profile's settings to hardware."""
        prof = self.profiles.get_profile(profile_id)
        if not prof:
            return False

        results = self.oc.apply_profile(
            cpu_mhz=prof.get("cpu", 1020),
            gpu_mhz=prof.get("gpu", 307),
            ram_mhz=prof.get("ram", 1333),
            governor=prof.get("governor", "ondemand"),
            gpu_governor=prof.get("gpu_governor", "simple_ondemand"),
        )

        # Also apply display settings from profile
        if "fps_limit" in prof:
            self.display.set_fps_limit(prof["fps_limit"])
        if "steam_scale" in prof:
            self.display.set_steam_scale_factor(prof["steam_scale"])

        self.profiles.set_active_profile(profile_id)
        decky_plugin.logger.info(
            f"Applied profile '{profile_id}': "
            f"CPU={prof.get('cpu')} GPU={prof.get('gpu')} RAM={prof.get('ram')}"
        )
        return all(results.values())

    async def export_profiles(self) -> str:
        """Export all profiles as JSON."""
        return self.profiles.export_profiles()

    async def import_profiles(self, data: str) -> dict:
        """Import profiles from JSON. Returns {success, count}."""
        ok, count = self.profiles.import_profiles(data)
        return {"success": ok, "count": count}

    # ── Quick actions ───────────────────────────────────────────────────────

    async def quick_turbo(self) -> bool:
        """Quick-set turbo profile (for game launch shortcuts)."""
        return await self.apply_profile("turbo")

    async def quick_battery(self) -> bool:
        """Quick-set battery profile."""
        return await self.apply_profile("battery")

    async def launch_steam_gamescope(self) -> dict:
        """Generate launch script and return instructions."""
        path = self.gamescope.generate_launch_script()
        if not path:
            return {"success": False, "message": "Failed to create launch script"}
        return {
            "success": True,
            "script": path,
            "message": (
                "Launch script ready. Run from a TTY:\n"
                f"  {path}\n\n"
                "Or add to ~/.bashrc for auto-launch."
            ),
        }

"""
Performance profile management for SwitchDeck.

Provides save/load of clock+governor presets optimized
for Nintendo Switch Lite (Tegra X1+).
"""

import json
import logging
import os
from pathlib import Path
from typing import Optional

logger = logging.getLogger("switchdeck.profiles")

PROFILES_DIR = Path(os.path.expanduser("~/.config/switchdeck"))
PROFILES_FILE = PROFILES_DIR / "profiles.json"

# Built-in presets calibrated for Switch Lite
DEFAULT_PROFILES: dict[str, dict] = {
    "battery": {
        "name": "Battery Saver",
        "description": "Maximum battery life. Limits clocks to stock portable minimums.",
        "cpu": 1020,
        "gpu": 307,
        "ram": 1333,
        "governor": "powersave",
        "gpu_governor": "powersave",
        "fps_limit": 30,
        "steam_scale": 0.5,
    },
    "balanced": {
        "name": "Balanced",
        "description": "Good performance with reasonable battery life.",
        "cpu": 1428,
        "gpu": 460,
        "ram": 1600,
        "governor": "ondemand",
        "gpu_governor": "simple_ondemand",
        "fps_limit": 30,
        "steam_scale": 0.75,
    },
    "performance": {
        "name": "Performance",
        "description": "Higher clocks for demanding games. Stock docked GPU profile.",
        "cpu": 1785,
        "gpu": 768,
        "ram": 1866,
        "governor": "performance",
        "gpu_governor": "performance",
        "fps_limit": 60,
        "steam_scale": 0.85,
    },
    "turbo": {
        "name": "Turbo",
        "description": "Maximum overclock. Use with cooling. May reduce battery life significantly.",
        "cpu": 2091,
        "gpu": 921,
        "ram": 2133,
        "governor": "performance",
        "gpu_governor": "performance",
        "fps_limit": 60,
        "steam_scale": 1.0,
    },
}


class ProfileManager:
    """Manages performance profiles: load, save, apply."""

    def __init__(self):
        self._profiles: dict[str, dict] = {}
        self._active_profile: Optional[str] = None
        self._ensure_defaults()

    def _ensure_defaults(self) -> None:
        """Load profiles from disk, seeding defaults if missing."""
        PROFILES_DIR.mkdir(parents=True, exist_ok=True)

        if PROFILES_FILE.exists():
            try:
                self._profiles = json.loads(PROFILES_FILE.read_text())
            except (json.JSONDecodeError, OSError) as e:
                logger.warning(f"Failed to load profiles, using defaults: {e}")
                self._profiles = {}

        # Merge defaults (don't overwrite user customizations)
        changed = False
        for key, profile in DEFAULT_PROFILES.items():
            if key not in self._profiles:
                self._profiles[key] = dict(profile)
                changed = True

        if changed or not PROFILES_FILE.exists():
            self._save()

    def _save(self) -> None:
        """Persist profiles to disk."""
        PROFILES_DIR.mkdir(parents=True, exist_ok=True)
        try:
            PROFILES_FILE.write_text(json.dumps(self._profiles, indent=2))
        except OSError as e:
            logger.error(f"Failed to save profiles: {e}")

    # ── CRUD ────────────────────────────────────────────────────────────────

    def list_profiles(self) -> list[dict]:
        """Return all profile summaries."""
        result = []
        for key, prof in self._profiles.items():
            result.append({
                "id": key,
                "name": prof.get("name", key),
                "description": prof.get("description", ""),
                "cpu": prof.get("cpu"),
                "gpu": prof.get("gpu"),
                "ram": prof.get("ram"),
                "active": key == self._active_profile,
                "builtin": key in DEFAULT_PROFILES,
            })
        return sorted(result, key=lambda p: (
            p["builtin"],
            {"battery": 0, "balanced": 1, "performance": 2, "turbo": 3}.get(p["id"], 4),
            p["name"],
        ))

    def get_profile(self, profile_id: str) -> Optional[dict]:
        """Get full profile data by ID."""
        return self._profiles.get(profile_id)

    def save_profile(self, profile_id: str, data: dict) -> bool:
        """Save or create a custom profile."""
        self._profiles[profile_id] = data
        self._save()
        logger.info(f"Profile saved: {profile_id}")
        return True

    def delete_profile(self, profile_id: str) -> bool:
        """Delete a custom profile. Built-ins cannot be deleted."""
        if profile_id in DEFAULT_PROFILES:
            logger.warning(f"Cannot delete built-in profile: {profile_id}")
            return False
        if profile_id in self._profiles:
            del self._profiles[profile_id]
            if self._active_profile == profile_id:
                self._active_profile = None
            self._save()
            return True
        return False

    def reset_profile(self, profile_id: str) -> bool:
        """Reset a built-in profile to defaults."""
        if profile_id in DEFAULT_PROFILES:
            self._profiles[profile_id] = dict(DEFAULT_PROFILES[profile_id])
            self._save()
            return True
        return False

    # ── Active profile ──────────────────────────────────────────────────────

    def get_active_profile(self) -> Optional[str]:
        """Get the ID of the currently active profile."""
        return self._active_profile

    def set_active_profile(self, profile_id: str) -> bool:
        """Mark a profile as active (does NOT apply settings)."""
        if profile_id not in self._profiles:
            return False
        self._active_profile = profile_id
        return True

    def get_active_profile_data(self) -> Optional[dict]:
        """Get full data for the currently active profile."""
        if self._active_profile:
            return self.get_profile(self._active_profile)
        return None

    # ── Export/Import ───────────────────────────────────────────────────────

    def export_profiles(self) -> str:
        """Export all profiles as JSON string."""
        return json.dumps(self._profiles, indent=2)

    def import_profiles(self, data: str) -> tuple[bool, int]:
        """Import profiles from JSON string. Returns (success, count)."""
        try:
            imported = json.loads(data)
            count = 0
            for key, prof in imported.items():
                if key not in DEFAULT_PROFILES:  # Don't override built-ins
                    self._profiles[key] = prof
                    count += 1
            self._save()
            return True, count
        except (json.JSONDecodeError, TypeError) as e:
            logger.error(f"Failed to import profiles: {e}")
            return False, 0

    def get_custom_profiles(self) -> list[dict]:
        """List only user-created profiles (not built-ins)."""
        return [p for p in self.list_profiles() if not p.get("builtin")]

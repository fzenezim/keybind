"""Data model and configuration persistence for keybind."""

import json
import os
from dataclasses import dataclass, field, asdict
from typing import Optional


def _config_path() -> str:
    """Return the path to the config file, using a fixed name under %APPDATA%."""
    appdata = os.environ.get("APPDATA", os.path.expanduser("~"))
    return os.path.join(appdata, "keybind.json")


@dataclass
class KeyCombo:
    """A single hotkey combination: 2-5 keys."""
    keys: list  # list of key names in order, e.g. ["ctrl", "shift", "f"]

    def to_tuple(self) -> tuple:
        return tuple(self.keys)

    def to_str(self) -> str:
        return "+".join(self.keys)

    def to_pynput_str(self) -> str:
        """String for pynput GlobalHotKeys, e.g. '<ctrl>+<shift>+f'.

        Modifiers (ctrl/shift/alt/...) are wrapped in angle brackets. The
        literal ``+`` and ``-`` keys are encoded as their virtual-key codes
        (``<107>`` VK_ADD, ``<109>`` VK_SUBTRACT) because pynput **normalizes**
        non-modifier keys to their VK form on press — so a bare ``-`` in the
        hotkey string would never match the real ``-`` key (which arrives as
        ``<109>``). ``+`` must be bracketed anyway (pynput splits on ``+``).
        """
        _MODS = {
            "ctrl", "control", "shift", "alt", "altgr", "win", "windows",
            "super", "cmd", "meta", "menu", "fn", "caps", "caps_lock",
        }
        _VK = {"+": "107", "-": "109"}  # literal +/- -> VK codes
        parts = []
        for k in self.keys:
            kl = k.lower()
            if kl in _MODS:
                parts.append(f"<{kl}>")
            elif k in _VK:
                parts.append(f"<{_VK[k]}>")
            else:
                parts.append(k)
        return "+".join(parts)


@dataclass
class ShortcutAction:
    """The action to perform: type text or open a URL."""
    text: str = ""
    is_link: bool = False
    url: str = ""

    @property
    def is_valid(self) -> bool:
        if self.is_link:
            return bool(self.url.strip())
        return bool(self.text.strip())


@dataclass
class Shortcut:
    """A configurable shortcut: combo + action."""
    combo: KeyCombo
    action: ShortcutAction = field(default_factory=ShortcutAction)
    enabled: bool = True

    def to_dict(self) -> dict:
        return {
            "combo": self.combo.keys,
            "action": asdict(self.action),
            "enabled": self.enabled,
        }

    @classmethod
    def from_dict(cls, d: dict) -> "Shortcut":
        return cls(
            combo=KeyCombo(keys=d["combo"]),
            action=ShortcutAction(**d["action"]),
            enabled=d.get("enabled", True),
        )


@dataclass
class Config:
    """Top-level configuration: list of shortcuts."""
    shortcuts: list = field(default_factory=list)

    @classmethod
    def load(cls, path: Optional[str] = None) -> "Config":
        """Load config from JSON file, or return default config if missing."""
        p = path or _config_path()
        if not os.path.exists(p):
            return cls(shortcuts=[Shortcut(combo=KeyCombo(keys=["ctrl", "shift"]))])
        try:
            with open(p, "r", encoding="utf-8") as f:
                data = json.load(f)
            shortcuts = [Shortcut.from_dict(d) for d in data.get("shortcuts", [])]
            return cls(shortcuts=shortcuts)
        except (json.JSONDecodeError, KeyError, TypeError):
            return cls(shortcuts=[Shortcut(combo=KeyCombo(keys=["ctrl", "shift"]))])

    def save(self, path: Optional[str] = None) -> None:
        """Save config to JSON file."""
        p = path or _config_path()
        data = {"shortcuts": [s.to_dict() for s in self.shortcuts]}
        with open(p, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)

    def add_shortcut(self, shortcut: Shortcut) -> None:
        self.shortcuts.append(shortcut)

    def remove_shortcut(self, index: int) -> None:
        if 0 <= index < len(self.shortcuts):
            self.shortcuts.pop(index)

    def get_enabled_shortcuts(self) -> list:
        return [s for s in self.shortcuts if s.enabled]

    def find_combo_conflicts(self) -> list:
        """Find shortcuts that share the same key combo (among enabled ones).

        Returns a list of (combo_str, [indices]) for each conflicting combo.
        """
        from collections import defaultdict
        combo_map = defaultdict(list)
        for i, sc in enumerate(self.shortcuts):
            if sc.enabled:
                key = tuple(k.lower() for k in sc.combo.keys)
                combo_map[key].append(i)
        return [
            ("+".join(combo), idxs)
            for combo, idxs in combo_map.items()
            if len(idxs) > 1
        ]

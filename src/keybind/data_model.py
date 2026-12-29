"""Data model and configuration persistence for keybind."""

import json
import os
from dataclasses import dataclass, field, asdict
from typing import Optional


def _config_path() -> str:
    """Return the path to the config file, using a fixed name under %APPDATA%."""
    appdata = os.environ.get("APPDATA", os.path.expanduser("~"))
    return os.path.join(appdata, "keybind.json")


def _strip_wrapping_quotes(s: str) -> str:
    """Remove a single pair of wrapping quotes from a string, if present.

    Users often paste paths like ``"C:\\\\Program Files\\\\app.exe"`` with the
    surrounding quotes. ``os.path.exists`` treats those quotes as part of the
    filename and fails, so we strip them so the path resolves. A *bare* command
    like ``notepad`` (no quotes) is left untouched.
    """
    s = s.strip()
    if len(s) >= 2 and s[0] == s[-1] and s[0] in ('"', "'"):
        return s[1:-1].strip()
    return s


def _vk_for_char(ch: str):
    """Virtual-key code of the physical key that produces ``ch``, or None.

    Uses the OS layout (``VkKeyScanW``) so it is correct on any keyboard —
    e.g. on a PT-BR (ABNT) layout ```` `` is produced by the key with VK 186
    and ``;`` by VK 192, not the US positions. Returns None for characters
    that have no direct key (most shift-symbols like ``!``/``@`` on ABNT).

    ``argtypes``/``restype`` are pinned explicitly because **pynput mutates
    the global ctypes state** (it sets ``user32.VkKeyScanW.argtypes`` to take
    a string), which would otherwise make the ``int`` argument raise under
    some import orders.
    """
    if len(ch) != 1:
        return None
    try:
        import ctypes
        user32 = ctypes.windll.user32
        _vk = getattr(user32, "VkKeyScanW")
        _vk.argtypes = [ctypes.c_wchar]
        _vk.restype = ctypes.c_short
        r = _vk(ch)
        vk = r & 0xFF
        return vk or None
    except Exception:
        return None


# Special keys (no printable char) and their Windows virtual-key codes.
# Encoded as ``<VK>`` in hotkey strings — the pynput listener feeds
# ``KeyCode(VK)`` for these (their ``.char`` is None), so a bare name would
# never match.
_SPECIAL_VK = {
    "f1": 112, "f2": 113, "f3": 114, "f4": 115, "f5": 116, "f6": 117,
    "f7": 118, "f8": 119, "f9": 120, "f10": 121, "f11": 122, "f12": 123,
    "space": 32, "tab": 9, "enter": 13, "return": 13, "esc": 27, "escape": 27,
    "backspace": 8, "delete": 46, "del": 46, "insert": 45, "ins": 45,
    "home": 36, "end": 35, "pageup": 33, "pagedown": 34,
    "up": 38, "down": 40, "left": 37, "right": 39,
    "numlock": 144, "scrolllock": 145, "num": 144,
}


def _encode_key(k: str) -> str:
    """Encode ONE key name into a pynput hotkey token.

    pynput *normalizes* the key the user actually presses, and the hotkey
    string must contain the *same* form or ``key in self._keys`` never matches:

    - modifiers            -> ``<ctrl>`` etc. (pynput parses to ``Key.*``)
    - letters & digits     -> bare char (``a``, ``1``)  — matches ``KeyCode(char)``
    - symbols (incl. ``-`` ``+``) -> ``<VK>`` of the physical key — matches
      ``KeyCode(VK)`` (``+`` must be bracketed anyway: pynput splits on ``+``)
    - special keys (``f1``–``f12``, ``space``, arrows, ``enter``, ``tab`` ...)
      -> ``<VK>`` — these have no char, the listener feeds ``KeyCode(VK)``
    - shift-only symbols   -> bare char (``!``, ``@``) — no direct VK, and
      pressing them yields ``KeyCode(char)``

    The symbol VK is looked up with ``VkKeyScanW`` so it follows the user's
    keyboard layout.
    """
    kl = k.lower()
    _MODS = {
        "ctrl", "control", "shift", "alt", "altgr", "win", "windows",
        "super", "cmd", "meta", "menu", "fn", "caps", "caps_lock",
    }
    if kl in _MODS:
        return f"<{kl}>"
    # Special keys that have no character: encode by their VK so they match the
    # KeyCode(VK) the listener feeds. (F1–F12, space, arrows, enter, tab, ...)
    if kl in _SPECIAL_VK:
        return f"<{_SPECIAL_VK[kl]}>"
    if len(k) == 1 and k.isalnum():
        return k  # letter or digit
    if len(k) == 1:
        vk = _vk_for_char(k)
        if vk:
            return f"<{vk}>"
    return k  # fallback: leave as-is (rare / unknown)


@dataclass
class KeyCombo:
    """A single hotkey combination: 2-5 keys."""
    keys: list  # list of key names in order, e.g. ["ctrl", "shift", "f"]

    def to_tuple(self) -> tuple:
        return tuple(self.keys)

    def to_str(self) -> str:
        return "+".join(self.keys)

    def to_pynput_str(self) -> str:
        """String for pynput GlobalHotKeys, e.g. ``<ctrl>+<shift>+<107>``.

        Delegates each key to :func:`_encode_key` so the result matches what
        the pynput listener feeds on a real key press (see its docstring for
        the per-key rules). Example: ``["ctrl", "shift", "+"]`` ->
        ``<ctrl>+<shift>+<187>`` on US / ``<107>``-style VK on the layout.
        """
        return "+".join(_encode_key(k) for k in self.keys)


@dataclass
class ShortcutAction:
    """The action to perform: type text, open a URL, or launch a program."""
    text: str = ""
    is_link: bool = False
    url: str = ""       # URL to open in browser
    program: str = ""   # Program/file to launch (e.g. "notepad", "C:\\...\\app.exe")

    @property
    def is_valid(self) -> bool:
        if self.is_link:
            return bool(self.url.strip())
        if self.program.strip():
            return True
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
        # Strip stray wrapping quotes from program paths (the user may paste
        # "C:\\...\app.exe" with quotes, which breaks os.path.exists at launch).
        for sc in data["shortcuts"]:
            sc["action"]["program"] = _strip_wrapping_quotes(
                sc["action"].get("program", "")
            )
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

    def find_subset_conflicts(self) -> list:
        """Find pairs of enabled shortcuts where one combo is a SUBSET of the
        other, e.g. ``ctrl+shift`` vs ``ctrl+shift+a``.

        This is a distinct conflict from identical combos: the pynput
        ``GlobalHotKeys`` fires the *shortest* combo the instant its keys are
        all down, so the longer combo (``ctrl+shift+a``) is never reached —
        the shorter one eats it. (Verified: pressing ctrl+shift+a fired the
        ``ctrl+shift`` shortcut, not the 3-key one.)

        Returns a list of ``(shorter_combo_str, longer_combo_str, i, j)``.
        """
        import itertools
        out = []
        for i, j in itertools.combinations(range(len(self.shortcuts)), 2):
            a, b = self.shortcuts[i], self.shortcuts[j]
            if not (a.enabled and b.enabled):
                continue
            sa = {k.lower() for k in a.combo.keys}
            sb = {k.lower() for k in b.combo.keys}
            if sa < sb:      # strict subset
                out.append((a.combo.to_str(), b.combo.to_str(), i, j))
            elif sb < sa:
                out.append((b.combo.to_str(), a.combo.to_str(), j, i))
        return out

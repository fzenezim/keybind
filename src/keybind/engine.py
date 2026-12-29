"""Hotkey engine: monitors global key combos and fires actions."""

import sys
import threading
import webbrowser
from typing import Callable, Optional

from .data_model import Shortcut, ShortcutAction

# Keys that pynput treats as modifiers (must be wrapped in <> in hotkey strings)
_MODIFIER_KEYS = {
    "ctrl", "control", "shift", "alt", "win", "windows", "super",
    "cmd", "meta", "altgr", "menu", "fn", "caps",
}


def combo_to_hotkey_str(combo) -> str:
    """Convert a KeyCombo to pynput's GlobalHotKeys string format.

    Delegates to ``KeyCombo.to_pynput_str``: modifiers (ctrl/shift/alt) are
    wrapped in angle brackets, letters/digits stay as bare chars, and symbols
    are encoded as the virtual-key code of the physical key that produces
    them (``VkKeyScanW``), so the string matches what pynput feeds on a real
    key press — on any keyboard layout.
    """
    return combo.to_pynput_str()


class KeybindEngine:
    """Monitors global keyboard for configured combos and fires actions.

    The engine starts a background thread that uses pynput.GlobalHotKeys
    to listen for all enabled shortcuts. When a combo is pressed, the
    associated action is fired (type text or open URL).
    """

    def __init__(self, config_loader=None, action_handler: Optional[Callable] = None):
        self._config_loader = config_loader or _default_config_loader
        self._action_handler = action_handler or _default_action_handler
        self._listener = None
        self._lock = threading.Lock()
        self._running = False

    def start(self) -> None:
        """Start the hotkey listener. Idempotent."""
        with self._lock:
            if self._running:
                return
            self._running = True
            self._start_listener()

    def stop(self) -> None:
        """Stop the hotkey listener. Idempotent."""
        with self._lock:
            if not self._running:
                return
            self._running = False
            if self._listener is not None:
                try:
                    self._listener.stop()
                except Exception:
                    pass
                self._listener = None

    def reload(self) -> None:
        """Reload configuration and restart the listener with new shortcuts."""
        with self._lock:
            self._stop_listener_unlocked()
            self._running = True
            self._start_listener()

    def _stop_listener_unlocked(self):
        if self._listener is not None:
            try:
                self._listener.stop()
            except Exception:
                pass
            self._listener = None

    def _start_listener(self):
        from pynput import keyboard
        from pynput.keyboard import HotKey

        config = self._config_loader()
        shortcuts = config.get_enabled_shortcuts()
        if not shortcuts:
            self._listener = None
            return

        combo_map = {}
        for sc in shortcuts:
            combo_str = combo_to_hotkey_str(sc.combo)
            try:
                # Validate the hotkey string up-front so one bad shortcut
                # can't take the whole listener down (GlobalHotKeys would
                # raise and none of the shortcuts would fire).
                HotKey(HotKey.parse(combo_str), None)
            except Exception:
                continue  # skip this malformed shortcut
            combo_map[combo_str] = sc

        if not combo_map:
            self._listener = None
            return

        def make_handler(combo_str):
            def _activate():
                sc = combo_map.get(combo_str)
                if sc:
                    # Diagnostics: log every fire + the action that ran, so a
                    # "which shortcut fired?" bug is never invisible again.
                    act = sc.action
                    kind = ("link:" + (act.url or "")[:40]) if act.is_link else \
                           ("program:" + (act.program or "")[:40]) if act.program.strip() else \
                           ("text:" + (act.text or "")[:40])
                    print(f"[keybind] FIRED {combo_str!r} -> {kind}", file=sys.stderr)
                    self._action_handler(sc.action)
            return _activate

        handlers = {cs: make_handler(cs) for cs in combo_map}

        self._listener = keyboard.GlobalHotKeys(handlers)
        self._listener.daemon = True
        self._listener.start()

    @property
    def is_running(self) -> bool:
        return self._running


def _default_config_loader():
    from .data_model import Config
    return Config.load()


def _default_action_handler(action: ShortcutAction) -> None:
    """Built-in handler: type text (pyautogui), open a URL, or launch a program.

    Priority: URL (if ``is_link``) > program (if ``program`` set) > text.
    """
    if action.is_link:
        url = action.url.strip()
        if url:
            if not url.startswith(("http://", "https://")):
                url = "https://" + url
            webbrowser.open(url)
        return

    program = action.program.strip()
    if program:
        # Launch a program / open a file, like clicking a hardware macro key.
        # Strip wrapping quotes the user may have pasted, so os.path.exists
        # resolves the real path (otherwise it falls through to the shell and
        # opens a file-picker "Open" dialog instead of the program).
        from .data_model import _strip_wrapping_quotes
        program = _strip_wrapping_quotes(program)
        import os, subprocess, sys
        try:
            if os.path.exists(program):
                os.startfile(program)
            elif " " in program and not program.lower().endswith(".exe"):
                # Looks like a quoted path with spaces — try to find the .exe.
                base = os.path.basename(program)
                if base.lower().endswith(".exe"):
                    os.startfile(program)
                else:
                    raise FileNotFoundError(f"no .exe in {program!r}")
            else:
                # bare command name — let the shell resolve it (PATH, .exe, etc.)
                creation = 0x00000008  # DETACHED_PROCESS
                subprocess.Popen(program, shell=True, creationflags=creation)
        except Exception as exc:
            print(f"[keybind] failed to launch {program!r}: {exc}", file=sys.stderr)
        return

    text = action.text
    if text:
        _type_text_robust(text)


def _type_text_pyautogui(text: str) -> bool:
    """Fallback typer via pyautogui.write (ASCII-only; only used when the
    clipboard is unavailable)."""
    try:
        import pyautogui
        pyautogui.write(text)
        return True
    except Exception as e:
        print(f"[keybind] pyautogui.write failed: {e}", file=sys.stderr)
        return False


def _type_text_robust(text: str) -> bool:
    """Type ``text`` into the focused window, accented/unicode-safe.

    ``pyautogui.write()`` is NOT used for the common case: the installed build
    maps only ASCII chars (``range(32,128)``) via ``VkKeyScanA`` (US layout),
    so ``ã``/``õ``/``â``/``ê``/``ô`` (``ord > 127``) are silently dropped —
    "Arroz com Feijão" came out as "Arroz com Feijo". The clipboard (Ctrl+V)
    is layout- and encoding-independent and handles any unicode (accents,
    emoji, CJK). The previous clipboard content is restored afterwards.
    """
    try:
        import pyperclip
    except ImportError:
        return _type_text_pyautogui(text)
    try:
        previous = pyperclip.paste()
    except Exception:
        previous = ""
    try:
        pyperclip.copy(text)
        import pyautogui
        pyautogui.hotkey("ctrl", "v")
        return True
    except Exception:
        return _type_text_pyautogui(text)
    finally:
        try:
            if previous:
                pyperclip.copy(previous)
            else:
                pyperclip.copy("")
        except Exception:
            pass

"""Tests for keybind.engine."""

from unittest.mock import patch, MagicMock
import pytest
from keybind.data_model import Config, KeyCombo, Shortcut, ShortcutAction
from keybind.engine import KeybindEngine


def test_engine_start_stop_idempotent():
    cfg = Config(shortcuts=[
        Shortcut(combo=KeyCombo(keys=["ctrl", "shift"]), action=ShortcutAction(text="hi")),
    ])
    engine = KeybindEngine(config_loader=lambda: cfg)
    engine.start()
    engine.start()  # second call should be no-op
    engine.stop()
    engine.stop()  # second call should be no-op


def test_engine_no_shortcuts_no_listener():
    cfg = Config(shortcuts=[])
    engine = KeybindEngine(config_loader=lambda: cfg)
    engine.start()
    assert engine._listener is None
    engine.stop()


def test_engine_action_handler_called():
    """Verify the action handler is invoked when a combo is triggered."""
    cfg = Config(shortcuts=[
        Shortcut(combo=KeyCombo(keys=["ctrl", "shift", "f"]), action=ShortcutAction(text="test")),
    ])

    calls = []
    engine = KeybindEngine(
        config_loader=lambda: cfg,
        action_handler=lambda action: calls.append(action),
    )
    engine.start()

    # Simulate hotkey trigger by calling the handler directly
    engine._action_handler(ShortcutAction(text="direct"))
    engine.stop()
    assert len(calls) == 1
    assert calls[0].text == "direct"


def test_engine_reload():
    """Engine reload restarts the listener with fresh config."""
    cfg = Config(shortcuts=[
        Shortcut(combo=KeyCombo(keys=["ctrl", "shift"]), action=ShortcutAction(text="hi")),
    ])
    engine = KeybindEngine(config_loader=lambda: cfg)
    engine.start()
    engine.reload()
    assert engine.is_running
    engine.stop()
    assert not engine.is_running


def test_type_text_robust_uses_clipboard_for_accents():
    """_type_text_robust must deliver accented text via Ctrl+V (clipboard),
    NOT pyautogui.write — the installed pyautogui build maps only ASCII
    (VkKeyScanA, range 32-128) and silently drops ã/õ/â/ê/ô, so
    "Arroz com Feijão" came out as "Arroz com Feijo".

    We verify the observable behaviour: it issues a Ctrl+V hotkey (paste),
    and it does NOT call pyautogui.write for the accented string.
    """
    from keybind.engine import _type_text_robust
    with patch("pyautogui.hotkey") as fake_hotkey, \
         patch("pyautogui.write") as fake_write:
        ok = _type_text_robust("Arroz com Feijão")
    assert ok is True
    # Delivered by Ctrl+V (clipboard paste).
    fake_hotkey.assert_called_with("ctrl", "v")
    # NOT delivered per-key via write (that path drops the accents).
    fake_write.assert_not_called()


def test_type_text_robust_restores_previous_clipboard():
    """Whatever was in the clipboard before the shortcut must be restored."""
    from keybind.engine import _type_text_robust
    import pyperclip

    state = {"value": "previous-content"}
    with patch.object(pyperclip, "paste", side_effect=lambda: state["value"]), \
         patch.object(pyperclip, "copy", side_effect=lambda s: state.__setitem__("value", s)), \
         patch("pyautogui.hotkey"):
        _type_text_robust("typed")
    # After the finally-block, the clipboard is back to what it was.
    assert state["value"] == "previous-content"

"""Tests for keybind.data_model."""

import json
import os
import tempfile
import pytest
from keybind.data_model import Config, KeyCombo, Shortcut, ShortcutAction


def test_key_combo_to_str():
    kc = KeyCombo(keys=["ctrl", "shift", "f"])
    assert kc.to_str() == "ctrl+shift+f"


def test_key_combo_to_tuple():
    kc = KeyCombo(keys=["ctrl", "alt", "x"])
    assert kc.to_tuple() == ("ctrl", "alt", "x")


def test_to_pynput_str_modifiers_bracketed():
    kc = KeyCombo(keys=["ctrl", "shift", "f"])
    assert kc.to_pynput_str() == "<ctrl>+<shift>+f"


def test_to_pynput_str_plus_minus_vk_codes():
    # Regression: pynput normalizes non-modifier keys to their VK form on press,
    # so a bare '-' would never match the real '-' key. Both must be VK codes.
    assert KeyCombo(keys=["ctrl", "shift", "+"]).to_pynput_str() == "<ctrl>+<shift>+<107>"
    assert KeyCombo(keys=["ctrl", "shift", "-"]).to_pynput_str() == "<ctrl>+<shift>+<109>"
    # And both must actually parse + match pynput's canonical press of the key.
    from pynput.keyboard import HotKey, Key, KeyCode
    for combo_str, vk in (("<ctrl>+<shift>+<107>", 107), ("<ctrl>+<shift>+<109>", 109)):
        hk = HotKey(HotKey.parse(combo_str), None)
        assert Key.ctrl in hk._keys and Key.shift in hk._keys
        # canonical(KeyCode(vk)) is what the listener feeds in on press.
        gh_keys = hk._keys
        assert hk._keys == {Key.ctrl, Key.shift, _canonical(KeyCode(vk))}


def _canonical(key):
    """Mirror pynput's GlobalHotKeys.canonical for a KeyCode/Key."""
    from pynput.keyboard import Key
    if isinstance(key, Key):
        return key
    if key.vk == 16:
        return Key.shift
    if key.vk == 18:
        return Key.alt
    if key.vk in (160, 161):
        return Key.ctrl
    return key


def test_shortcut_action_text_valid():
    sa = ShortcutAction(text="hello")
    assert sa.is_valid


def test_shortcut_action_link_valid():
    sa = ShortcutAction(is_link=True, url="https://example.com")
    assert sa.is_valid


def test_shortcut_action_empty_text_invalid():
    sa = ShortcutAction(text="")
    assert not sa.is_valid


def test_shortcut_action_empty_url_invalid():
    sa = ShortcutAction(is_link=True, url="")
    assert not sa.is_valid


def test_shortcut_to_dict_roundtrip():
    sc = Shortcut(
        combo=KeyCombo(keys=["ctrl", "shift", "f"]),
        action=ShortcutAction(text="hello"),
        enabled=True,
    )
    d = sc.to_dict()
    sc2 = Shortcut.from_dict(d)
    assert sc2.combo.keys == ["ctrl", "shift", "f"]
    assert sc2.action.text == "hello"
    assert sc2.enabled is True


def test_config_save_and_load(tmp_path):
    p = str(tmp_path / "test_keybind.json")
    cfg = Config(shortcuts=[
        Shortcut(combo=KeyCombo(keys=["ctrl", "shift"]), action=ShortcutAction(text="hi")),
    ])
    cfg.save(p)

    cfg2 = Config.load(p)
    assert len(cfg2.shortcuts) == 1
    assert cfg2.shortcuts[0].action.text == "hi"


def test_config_load_missing_file():
    cfg = Config.load("/nonexistent/path/keybind.json")
    assert len(cfg.shortcuts) == 1  # default


def test_config_load_corrupt_file(tmp_path):
    p = str(tmp_path / "corrupt.json")
    with open(p, "w") as f:
        f.write("not valid json {{{")
    cfg = Config.load(p)
    assert len(cfg.shortcuts) == 1  # fallback to default


def test_config_add_remove_shortcut():
    cfg = Config(shortcuts=[])
    sc = Shortcut(combo=KeyCombo(keys=["ctrl", "shift"]))
    cfg.add_shortcut(sc)
    assert len(cfg.shortcuts) == 1
    cfg.remove_shortcut(0)
    assert len(cfg.shortcuts) == 0


def test_config_get_enabled_shortcuts():
    cfg = Config(shortcuts=[
        Shortcut(combo=KeyCombo(keys=["ctrl", "shift"]), enabled=True),
        Shortcut(combo=KeyCombo(keys=["alt", "f"]), enabled=False),
    ])
    enabled = cfg.get_enabled_shortcuts()
    assert len(enabled) == 1
    assert enabled[0].combo.keys == ["ctrl", "shift"]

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


def test_to_pynput_str_matches_real_key_press():
    """Regression: pynput normalizes a pressed key to VK (symbols) or char
    (letters/digits). The hotkey string must contain the *same* form, or
    ``key in self._keys`` never matches and the shortcut silently never fires.

    We verify, for each key type, that the encoded combo actually *matches*
    the canonical key the listener feeds for a real press — layout-independent.
    """
    from pynput.keyboard import HotKey, Key, KeyCode
    from keybind.data_model import _vk_for_char, _encode_key

    # '+' and '-' : encoded as the physical key's VK (layout-dependent),
    # and must match the KeyCode(VK) the listener feeds when that key is pressed.
    for ch in ("+", "-"):
        combo = KeyCombo(keys=["ctrl", "shift", ch])
        combo_str = combo.to_pynput_str()
        hk = HotKey(HotKey.parse(combo_str), None)  # must not raise
        assert Key.ctrl in hk._keys and Key.shift in hk._keys
        # the listener feeds KeyCode(VK) for a symbol press:
        vk = _vk_for_char(ch)
        assert vk is not None
        assert hk._keys == {Key.ctrl, Key.shift, KeyCode(vk)}

    # letters & digits : encoded as bare char, must match KeyCode(char).
    for ch in ("a", "1"):
        combo = KeyCombo(keys=["ctrl", ch])
        hk = HotKey(HotKey.parse(combo.to_pynput_str()), None)
        assert hk._keys == {Key.ctrl, KeyCode.from_char(ch)}


def test_to_pynput_str_function_and_special_keys():
    """Regression: F-keys and other non-character keys (space, arrows) must
    be encoded as their VK, because pynput feeds KeyCode(VK) for them (their
    .char is None) — a bare name like 'f1' would never match a real press."""
    from pynput.keyboard import HotKey, Key, KeyCode
    from keybind.data_model import _SPECIAL_VK

    # F1–F12
    for i in range(1, 13):
        name = f"f{i}"
        combo = KeyCombo(keys=["ctrl", name])
        s = combo.to_pynput_str()
        assert s == f"<ctrl>+<{_SPECIAL_VK[name]}>", s
        hk = HotKey(HotKey.parse(s), None)
        assert hk._keys == {Key.ctrl, KeyCode(_SPECIAL_VK[name])}

    # space / arrows / enter
    for name, vk in (("space", 32), ("down", 40), ("enter", 13)):
        combo = KeyCombo(keys=["ctrl", name])
        hk = HotKey(HotKey.parse(combo.to_pynput_str()), None)
        assert hk._keys == {Key.ctrl, KeyCode(vk)}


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


def test_strip_wrapping_quotes():
    from keybind.data_model import _strip_wrapping_quotes
    # double-quoted path
    assert _strip_wrapping_quotes('"C:\\\\Program Files\\\\app.exe"') == "C:\\\\Program Files\\\\app.exe"
    # single-quoted
    assert _strip_wrapping_quotes("'C:\\\\app.exe'") == "C:\\\\app.exe"
    # bare command untouched
    assert _strip_wrapping_quotes("notepad") == "notepad"
    # no wrapping quotes (leading/trailing whitespace stripped)
    assert _strip_wrapping_quotes("  notepad  ") == "notepad"
    # single char that is itself a quote
    assert _strip_wrapping_quotes('"') == '"'
    # empty
    assert _strip_wrapping_quotes("") == ""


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


def test_shortcut_action_program_valid():
    sa = ShortcutAction(program="notepad")
    assert sa.is_valid


def test_shortcut_action_program_empty_invalid():
    sa = ShortcutAction(program="")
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


def test_shortcut_to_dict_roundtrip_program():
    sc = Shortcut(
        combo=KeyCombo(keys=["ctrl", "alt", "p"]),
        action=ShortcutAction(program="C:\\\\Windows\\\\notepad.exe"),
        enabled=True,
    )
    d = sc.to_dict()
    assert d["action"]["program"] == "C:\\\\Windows\\\\notepad.exe"
    sc2 = Shortcut.from_dict(d)
    assert sc2.action.program == "C:\\\\Windows\\\\notepad.exe"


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


def test_find_subset_conflicts_detects_nested_combos():
    """ctrl+shift is a strict subset of ctrl+shift+a — pynput fires the
    shorter one first, so the longer one never runs."""
    cfg = Config(shortcuts=[
        Shortcut(combo=KeyCombo(keys=["ctrl", "shift"]), enabled=True),
        Shortcut(combo=KeyCombo(keys=["ctrl", "shift", "a"]), enabled=True),
        Shortcut(combo=KeyCombo(keys=["ctrl", "f3"]), enabled=True),
    ])
    conflicts = cfg.find_subset_conflicts()
    # Exactly one nested pair: ctrl+shift ⊂ ctrl+shift+a
    assert len(conflicts) == 1
    short, long, i, j = conflicts[0]
    assert short == "ctrl+shift"
    assert long == "ctrl+shift+a"
    assert i == 0 and j == 1


def test_find_subset_conflicts_ignores_disabled_and_unrelated():
    """Disabled shortcuts and disjoint combos must not be flagged."""
    cfg = Config(shortcuts=[
        Shortcut(combo=KeyCombo(keys=["ctrl", "shift"]), enabled=False),  # off
        Shortcut(combo=KeyCombo(keys=["ctrl", "shift", "a"]), enabled=True),
        Shortcut(combo=KeyCombo(keys=["alt", "f1"]), enabled=True),       # disjoint
    ])
    assert cfg.find_subset_conflicts() == []


def test_find_subset_conflicts_no_false_positive_on_distinct_mods():
    """ctrl+shift+a and ctrl+alt+a share only part of the set — not subsets."""
    cfg = Config(shortcuts=[
        Shortcut(combo=KeyCombo(keys=["ctrl", "shift", "a"]), enabled=True),
        Shortcut(combo=KeyCombo(keys=["ctrl", "alt", "a"]), enabled=True),
    ])
    assert cfg.find_subset_conflicts() == []

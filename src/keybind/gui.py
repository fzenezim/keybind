"""Tkinter GUI for configuring keybind shortcuts."""

import tkinter as tk
import tkinter.messagebox as messagebox
import threading
import os

from .data_model import Config, KeyCombo, Shortcut, ShortcutAction

# Keys the GUI accepts in a key-combo field. Anything not here is treated as a
# typo (or a stray word) and ignored instead of being written into the config.
VALID_KEYS = {
    # Modifiers
    "ctrl", "control", "shift", "alt", "altgr", "win", "windows", "super",
    "cmd", "meta", "menu", "fn", "caps", "caps_lock",
    # The literal +/- (pynput-ambiguous keys the user actually needs)
    "+", "-",
    # Function / navigation / misc
    "f1", "f2", "f3", "f4", "f5", "f6", "f7", "f8", "f9", "f10", "f11", "f12",
    "space", "tab", "enter", "return", "escape", "esc", "backspace", "delete",
    "del", "home", "end", "pageup", "pagedown", "insert",
    "up", "down", "left", "right",
    "num", "numlock", "scrolllock",
}
VALID_KEYS |= {chr(c) for c in range(ord("a"), ord("z") + 1)}   # a-z
VALID_KEYS |= {str(d) for d in range(10)}                        # 0-9
VALID_KEYS |= set("!@#$%^&*()=<>?/\\~[]{};':\",._- ")            # common symbols


def main():
    """Entry point for the keybind GUI."""
    root = tk.Tk()
    app = KeybindApp(root)
    root.mainloop()


class KeybindApp:
    """Main application window for managing keybind shortcuts."""

    def __init__(self, root: tk.Tk):
        self.root = root
        self.root.title("Keybind - Global Hotkeys")
        self.root.geometry("1000x480")
        self.root.minsize(840, 400)

        self.config = Config.load()
        self._engine = None
        self._row_widgets = []
        self._start_engine()
        self._build_ui()
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)

    def _start_engine(self):
        from .engine import KeybindEngine
        self._engine = KeybindEngine(config_loader=lambda: self.config)
        t = threading.Thread(target=self._engine.start, daemon=True)
        t.start()

    def _build_ui(self):
        # Title bar
        title_frame = tk.Frame(self.root)
        title_frame.pack(fill=tk.X, padx=10, pady=(10, 5))
        tk.Label(
            title_frame,
            text="Keybind",
            font=("Segoe UI", 16, "bold"),
        ).pack(side=tk.LEFT)
        self._status_label = tk.Label(
            title_frame,
            text="",
            fg="gray",
            font=("Segoe UI", 9),
        )
        self._status_label.pack(side=tk.RIGHT)

        # Shortcut rows container (scrollable)
        rows_frame = tk.Frame(self.root)
        rows_frame.pack(fill=tk.BOTH, expand=True, padx=10, pady=5)

        canvas = tk.Canvas(rows_frame, highlightthickness=0)
        scrollbar = tk.Scrollbar(rows_frame, orient=tk.VERTICAL, command=canvas.yview)
        self._rows_inner = tk.Frame(canvas)
        self._rows_inner.bind(
            "<Configure>",
            lambda e: canvas.configure(scrollregion=canvas.bbox("all")),
        )
        canvas.create_window((0, 0), window=self._rows_inner, anchor="nw")
        canvas.configure(yscrollcommand=scrollbar.set)
        canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)

        # Populate rows
        for i, sc in enumerate(self.config.shortcuts):
            self._add_row_widget(sc, index=i)

        # Add button
        btn_frame = tk.Frame(self.root)
        btn_frame.pack(fill=tk.X, padx=10, pady=(0, 10))
        tk.Button(
            btn_frame,
            text="+ Add shortcut",
            command=self._on_add_shortcut,
        ).pack(side=tk.LEFT)

        tk.Button(
            btn_frame,
            text="Save",
            command=self._on_save,
        ).pack(side=tk.RIGHT)

    def _add_row_widget(self, shortcut: Shortcut, index: int):
        """Add a visual row for a shortcut to the inner frame."""
        row = tk.Frame(self._rows_inner)
        row.pack(fill=tk.X, pady=3)

        # Enabled checkbox
        chk_var = tk.BooleanVar(value=shortcut.enabled)
        tk.Checkbutton(row, variable=chk_var, width=1).pack(side=tk.LEFT, padx=(2, 4))

        # Key combo widgets
        keys_frame = tk.Frame(row)
        keys_frame.pack(side=tk.LEFT, padx=(0, 6))

        key_entries = []
        for key_name in shortcut.combo.keys:
            entry = tk.Entry(keys_frame, width=6, font=("Consolas", 9))
            entry.insert(0, key_name)
            entry.pack(side=tk.LEFT, padx=1)
            # Allow editing ANY key field (including the first), by typing the
            # key name. <KeyRelease> fires for both plain chars and for
            # modifier key-presses (ctrl/shift/...), which we map to names.
            entry.bind("<KeyRelease>", lambda e, w=entry: self._on_keyentry(e, w))
            key_entries.append(entry)

        def add_key():
            if len(key_entries) < 5:
                e = tk.Entry(keys_frame, width=6, font=("Consolas", 9))
                e.bind("<KeyRelease>", lambda ev, w=e: self._on_keyentry(ev, w))
                # side=tk.LEFT is the fix: without it the new field pushes the
                # row down instead of lining up in the key-combo row.
                e.pack(side=tk.LEFT, padx=1)
                key_entries.append(e)
                e.focus_set()

        def remove_key():
            if len(key_entries) > 2:
                last = key_entries.pop()
                last.destroy()

        tk.Button(keys_frame, text="+", width=2, command=add_key).pack(side=tk.LEFT, padx=(2, 0))
        tk.Button(keys_frame, text="-", width=2, command=remove_key).pack(side=tk.LEFT, padx=(0, 4))

        # Action area — 3 fields in one row: [text] [URL ☐] [program] [Programa ☐]
        # The user checks a box to tell which field is the active action.
        # TEXT is the default (no box needed); URL and Programa each have a box.
        action_frame = tk.Frame(row)
        action_frame.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 4))

        is_link_var = tk.BooleanVar(value=shortcut.action.is_link)
        is_prog_var = tk.BooleanVar(value=bool(shortcut.action.program.strip()))
        text_var = tk.StringVar(value=shortcut.action.text)
        url_var = tk.StringVar(value=shortcut.action.url)
        prog_var = tk.StringVar(value=shortcut.action.program)

        # text field (default mode)
        text_entry = tk.Entry(action_frame, textvariable=text_var, width=18)
        text_entry.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 4))

        # URL field + its checkbox
        url_entry = tk.Entry(action_frame, textvariable=url_var, width=18)
        url_entry.pack(side=tk.LEFT, fill=tk.X, expand=True)
        link_chk = tk.Checkbutton(action_frame, text="URL", variable=is_link_var)
        link_chk.pack(side=tk.LEFT, padx=(2, 6))

        # program field + its checkbox
        prog_entry = tk.Entry(action_frame, textvariable=prog_var, width=24)
        prog_entry.pack(side=tk.LEFT, fill=tk.X, expand=True)
        prog_chk = tk.Checkbutton(action_frame, text="Prog", variable=is_prog_var)
        prog_chk.pack(side=tk.LEFT, padx=(2, 0))

        def refresh_mode():
            is_link = is_link_var.get()
            is_prog = is_prog_var.get()
            # Mutually exclusive: if both checked, the last-toggled wins.
            if is_link and is_prog:
                # keep both enabled for editing, but only one fires (URL wins).
                pass
            states = {
                "text": "normal" if not is_link and not is_prog else "disabled",
                "url": "normal" if is_link else "disabled",
                "prog": "normal" if is_prog else "disabled",
            }
            text_entry.config(state=states["text"])
            url_entry.config(state=states["url"])
            prog_entry.config(state=states["prog"])

        link_chk.config(command=refresh_mode)
        prog_chk.config(command=refresh_mode)
        refresh_mode()

        # Delete row button
        def delete_row():
            if len(self.config.shortcuts) <= 1:
                self._status_label.config(text="Cannot delete the last shortcut", fg="red")
                return
            self.config.remove_shortcut(index)
            self._refresh_rows()
            self._status_label.config(text="Shortcut deleted", fg="orange")

        tk.Button(row, text="Delete", width=6, command=delete_row).pack(side=tk.RIGHT, padx=(4, 0))

        self._row_widgets.append({
            "frame": row,
            "chk_var": chk_var,
            "key_entries": key_entries,
            "text_var": text_var,
            "url_var": url_var,
            "prog_var": prog_var,
            "is_link_var": is_link_var,
            "is_prog_var": is_prog_var,
            "shortcut": shortcut,
        })

    def _on_keyentry(self, event, entry):
        """Edit a key-combo field by typing.

        pynput/tkinter report modifier keys (ctrl/shift/alt/win/...) as special
        keys; tkinter fires <KeyRelease> for them too. We map the reported
        keysym to the name the engine expects and write it into the field, so
        you can (re)type e.g. ``ctrl`` or ``shift`` in the first field.
        """
        ks = event.keysym.lower()
        # Modifier / special keys -> their keybind name.
        if ks.startswith("control"):
            name = "ctrl"
        elif ks.startswith("shift"):
            name = "shift"
        elif ks.startswith("alt"):
            name = "altgr" if "gr" in ks else "alt"
        elif ks in ("win", "cmd", "super", "windows"):
            name = "win"
        elif ks.startswith("menu"):
            name = "menu"
        elif ks.startswith("caps"):
            name = "caps"
        elif ks in ("plus", "add", "equal"):
            name = "+"
        elif ks.startswith("f") and ks[1:].isdigit():
            name = ks  # f1..f12 (already lowercase)
        else:
            # Regular typed character (letter/digit/symbol).
            ch = event.char
            if ch and len(ch) == 1 and not ch.isspace():
                name = ch.lower()
            else:
                return
        entry.delete(0, tk.END)
        entry.insert(0, name)

    def _refresh_rows(self):
        """Rebuild all row widgets from config."""
        for w in self._row_widgets:
            w["frame"].destroy()
        self._row_widgets = []
        for i, sc in enumerate(self.config.shortcuts):
            self._add_row_widget(sc, index=i)

    def _collect_rows_to_config(self):
        """Read UI state back into config."""
        for i, w in enumerate(self._row_widgets):
            if i >= len(self.config.shortcuts):
                break
            sc = self.config.shortcuts[i]
            sc.enabled = w["chk_var"].get()
            sc.action.is_link = w["is_link_var"].get()
            sc.action.text = w["text_var"].get().strip()
            sc.action.url = w["url_var"].get().strip()
            sc.action.program = w["prog_var"].get().strip()
            # Only one action mode is meaningful: URL > program > text.
            # Clear the other fields so a saved row doesn't fire two things.
            if sc.action.is_link:
                sc.action.program = ""
            # Reflect the fields exactly as shown (no silent len>=2 gate, which
            # previously left the combo stale and masked empty/typed fields).
            keys = [
                e.get().strip().lower()
                for e in w["key_entries"]
                if e.get().strip() and e.get().strip().lower() in VALID_KEYS
            ]
            if keys:
                sc.combo = KeyCombo(keys=keys)

    def _on_add_shortcut(self):
        """Add a new shortcut row."""
        self.config.add_shortcut(Shortcut(combo=KeyCombo(keys=["ctrl", "shift"])))
        self._refresh_rows()
        self._status_label.config(text="Added new shortcut", fg="green")

    def _on_save(self):
        """Save config and reload engine, warning on combo conflicts."""
        self._collect_rows_to_config()
        conflicts = self.config.find_combo_conflicts()
        if conflicts:
            lines = [
                f"  {combo}  ->  shortcuts #{'+#'.join(str(i + 1) for i in idxs)}"
                for combo, idxs in conflicts
            ]
            msg = (
                "Duplicate key combos detected:\n\n"
                + "\n".join(lines)
                + "\n\n"
                "Only the FIRST shortcut in the list will fire.\n"
                "Continue and save anyway?"
            )
            if not messagebox.askokcancel("Keybind - Conflict", msg):
                self._status_label.config(text="Save cancelled (conflict)", fg="orange")
                return
        self.config.save()
        if self._engine:
            self._engine.reload()
        empty = self._count_empty_keyfields()
        if empty:
            self._status_label.config(
                text="Saved, but %d field(s) have no valid key" % empty, fg="orange"
            )
        else:
            self._status_label.config(text="Saved & applied", fg="green")

    def _count_empty_keyfields(self):
        """How many shortcut rows have fewer than 2 usable keys (a single key
        alone is a valid combo, but a row with <2 is almost certainly a mistake
        the user should notice)."""
        bad = 0
        for w in self._row_widgets:
            keys = [
                e.get().strip().lower()
                for e in w["key_entries"]
                if e.get().strip() and e.get().strip().lower() in VALID_KEYS
            ]
            if len(keys) < 2:
                bad += 1
        return bad

    def _on_close(self):
        """Cleanup on window close."""
        if self._engine:
            self._engine.stop()
        self._collect_rows_to_config()
        self.config.save()
        self.root.destroy()

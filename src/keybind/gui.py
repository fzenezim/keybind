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
        # Taller window: each shortcut now spans TWO rows (keys row + action
        # row), so more shortcuts fit comfortably before the scrollbar kicks in.
        self.root.geometry("720x640")
        self.root.minsize(620, 460)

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
        self._rows_canvas = canvas
        scrollbar = tk.Scrollbar(rows_frame, orient=tk.VERTICAL, command=canvas.yview)
        self._rows_inner = tk.Frame(canvas)
        # Tagged so _on_canvas_configure can resize it to the canvas width.
        self._canvas_win_id = canvas.create_window((0, 0), window=self._rows_inner, anchor="nw", tags="inner_win")
        canvas.configure(yscrollcommand=scrollbar.set)
        canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)

        # Keep the inner frame the same width as the canvas, otherwise the canvas
        # window item defaults to width=1 and every row is drawn in a 1-px strip
        # (invisible rows + a bogus scrollbar thumb). Re-sync the scrollregion
        # only AFTER the width is set, so bbox("all") measures real content.
        self._on_canvas_configure = lambda e: self._sync_canvas_width(e)
        canvas.bind("<Configure>", self._on_canvas_configure)
        self._rows_inner.bind("<Configure>", self._on_canvas_configure)

        # Populate rows
        for i, sc in enumerate(self.config.shortcuts):
            self._add_row_widget(sc, index=i)

        # Force the very first sync now (no event has fired yet at build time).
        self.root.update_idletasks()
        self._sync_canvas_width(None)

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
        """Add a visual block for a shortcut: TWO lines.

        Line 1 — [checkbox] [key chips .........]
        Line 2 — [action fields .................] [Delete]

        The two-line split means the key-combo row never fights the action
        row for horizontal space, so adding a 4th/5th key chip just grows the
        chip row in place instead of wrapping the whole shortcut onto extra
        lines (the layout that used to break when the user added keys).
        """
        outer = tk.Frame(self._rows_inner)
        outer.pack(fill=tk.X, pady=4, padx=2)
        outer.grid_columnconfigure(0, weight=1)

        # ── Line 1: enabled checkbox + key chips ────────────────────────
        line1 = tk.Frame(outer)
        line1.grid(row=0, column=0, sticky="ew", padx=(2, 2))
        line1.grid_columnconfigure(1, weight=1)

        chk_var = tk.BooleanVar(value=shortcut.enabled)
        tk.Checkbutton(line1, variable=chk_var, width=1).grid(row=0, column=0, padx=(2, 6))

        keys_frame = tk.Frame(line1)
        keys_frame.grid(row=0, column=1, sticky="ew")

        key_entries = []

        def _make_chip(parent):
            """Create one chip Entry (fixed width, key name in it).

            Packed ``side=tk.LEFT`` in the SAME order the buttons are packed
            before the chips, so every new chip lands in the line — between
            the last chip and the end of the row — never after the +/- buttons.
            """
            e = tk.Entry(parent, width=4, font=("Consolas", 10), justify="center",
                         relief="solid", bd=1)
            e.bind("<KeyRelease>", lambda ev, w=e: self._on_keyentry(ev, w))
            e.pack(side=tk.LEFT, padx=2)
            return e

        # ── +/- buttons FIRST (left edge), chips flow to their RIGHT ────
        def add_key():
            if len(key_entries) < 5:
                e = _make_chip(keys_frame)
                key_entries.append(e)
                e.focus_set()

        def remove_key():
            if len(key_entries) > 2:
                last = key_entries.pop()
                last.destroy()

        tk.Button(keys_frame, text=" + ", width=3, command=add_key).pack(
            side=tk.LEFT, padx=(0, 2))
        tk.Button(keys_frame, text=" − ", width=3, command=remove_key).pack(
            side=tk.LEFT, padx=(0, 4))

        for key_name in shortcut.combo.keys:
            e = _make_chip(keys_frame)
            e.insert(0, key_name)
            key_entries.append(e)

        # ── Line 2: action fields + delete button ───────────────────────
        line2 = tk.Frame(outer)
        line2.grid(row=1, column=0, sticky="ew", padx=(2, 2), pady=(2, 2))
        line2.grid_columnconfigure(0, weight=1)

        action_frame = tk.Frame(line2)
        action_frame.grid(row=0, column=0, sticky="ew", padx=(16, 4))
        action_frame.grid_columnconfigure(0, weight=1)
        action_frame.grid_columnconfigure(2, weight=1)
        action_frame.grid_columnconfigure(4, weight=1)

        is_link_var = tk.BooleanVar(value=shortcut.action.is_link)
        is_prog_var = tk.BooleanVar(value=bool(shortcut.action.program.strip()))
        text_var = tk.StringVar(value=shortcut.action.text)
        url_var = tk.StringVar(value=shortcut.action.url)
        prog_var = tk.StringVar(value=shortcut.action.program)

        # Text field (default mode) — column 0
        text_entry = tk.Entry(action_frame, textvariable=text_var, width=14)
        text_entry.grid(row=0, column=0, sticky="ew", padx=(0, 4))

        # URL field + checkbox — columns 1/2
        url_entry = tk.Entry(action_frame, textvariable=url_var, width=14)
        url_entry.grid(row=0, column=2, sticky="ew", padx=(0, 2))
        link_chk = tk.Checkbutton(action_frame, text="URL", variable=is_link_var)
        link_chk.grid(row=0, column=1, padx=(4, 2))

        # Program field + checkbox — columns 3/4
        prog_entry = tk.Entry(action_frame, textvariable=prog_var, width=18)
        prog_entry.grid(row=0, column=4, sticky="ew", padx=(0, 2))
        prog_chk = tk.Checkbutton(action_frame, text="Prog", variable=is_prog_var)
        prog_chk.grid(row=0, column=3, padx=(4, 2))

        def refresh_mode():
            is_link = is_link_var.get()
            is_prog = is_prog_var.get()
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

        # Delete button — right side of line 2
        def delete_row():
            if len(self.config.shortcuts) <= 1:
                self._status_label.config(text="Cannot delete the last shortcut", fg="red")
                return
            self.config.remove_shortcut(index)
            self._refresh_rows()
            self._status_label.config(text="Shortcut deleted", fg="orange")

        tk.Button(line2, text="Delete", width=7, command=delete_row).grid(
            row=0, column=1, padx=(4, 0))

        self._row_widgets.append({
            "frame": outer,
            "chk_var": chk_var,
            "key_entries": key_entries,
            "text_var": text_var,
            "url_var": url_var,
            "prog_var": prog_var,
            "is_link_var": is_link_var,
            "is_prog_var": is_prog_var,
            "shortcut": shortcut,
        })

    def _sync_canvas_width(self, event):
        """Keep the canvas window item the same width as the canvas.

        ``create_window`` defaults the item width to 1 px. Until we match the
        canvas, every row inside the inner frame is drawn in a 1-px strip —
        the classic "scrollbar shows but the list is invisible" bug. We also
        re-sync ``scrollregion`` only after the width is set, so
        ``bbox("all")`` measures real (full-width) content instead of a
        1-px-wide strip.
        """
        canvas = getattr(self, "_rows_canvas", None)
        if canvas is None:
            return
        try:
            target = canvas.winfo_width()
        except tk.TclError:
            return
        if target > 1:
            canvas.itemconfigure(self._canvas_win_id, width=target)
        canvas.configure(scrollregion=canvas.bbox("all") or (0, 0, 0, 0))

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

        # Subset conflict: one combo is a prefix of another (e.g. ctrl+shift vs
        # ctrl+shift+a). The shorter fires first and eats the longer, so the
        # longer shortcut would NEVER type its text — this is exactly the
        # "text shortcut opens a program instead of typing" symptom.
        subset = self.config.find_subset_conflicts()
        if subset:
            lines = [
                f"  '{short}' is a subset of '{long}'  (rows #{si + 1} and #{li + 1})"
                for short, long, si, li in subset
            ]
            msg = (
                "Key-combo nesting detected:\n\n"
                + "\n".join(lines)
                + "\n\n"
                "The SHORTER combo fires first, so the longer one will never "
                "run.\n"
                "Change the shorter combo to a different set of keys.\n\n"
                "Save anyway?"
            )
            if not messagebox.askokcancel("Keybind - Nested combos", msg):
                self._status_label.config(text="Save cancelled (nested combo)", fg="orange")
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

# -*- coding: utf-8 -*-
"""
Keybind — atalho de duplo-clique (GUI).

Abre a interface gráfica direto, SEM janela de console.
Uso:
  1. Dê duplo-clique neste arquivo (ou: python run.pyw)
  2. A GUI abre. Configure seus atalhos e pronto.

Requisito: as dependências instaladas. Rode ANTES `python instalar.py`
uma única vez (ele baixa tudo para a pasta `deps/` local — sem venv,
sem mexer no Python do sistema, sem .exe).

Por que .pyw e não .exe?  Um .pyw roda com o Python já instalado na
máquina (que o Defender já conhece e confia). Não é um executável
"desconhecido", então o SmartScreen não o bloqueia.
"""
import sys
from pathlib import Path

_SRC = Path(__file__).resolve().parent / "src"
if _SRC.is_dir():
    sys.path.insert(0, str(_SRC))

_DEPS = Path(__file__).resolve().parent / "deps"
if _DEPS.is_dir():
    sys.path.insert(0, str(_DEPS))


def main() -> int:
    try:
        from keybind.gui import main as gui_main
    except ImportError as exc:  # pragma: no cover
        import tkinter as tk
        from tkinter import messagebox

        root = tk.Tk()
        root.withdraw()
        messagebox.showerror(
            "Keybind — falta dependência",
            f"Não consegui importar o app:\n\n{exc}\n\n"
            "Rode ANTES (uma vez):\n    python instalar.py\n\n"
            "e depois dê duplo-clique em run.pyw de novo.",
        )
        return 1
    return int(gui_main() or 0)


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env bash
cd "$(dirname "$0")"

PYTHON=$(command -v python3 || command -v python)
if [ -z "$PYTHON" ]; then
    echo "Python 3 is required."
    echo "  Debian/Ubuntu: sudo apt install python3 python3-tk"
    echo "  Fedora/RHEL:   sudo dnf install python3 python3-tkinter"
    echo "  Arch Linux:    sudo pacman -S python tk"
    echo "  macOS:         brew install python-tk"
    exit 1
fi

if ! "$PYTHON" -c "import tkinter" 2>/dev/null; then
    echo "Python's tkinter module is missing. Install it and try again:"
    echo "  Debian/Ubuntu: sudo apt install python3-tk"
    echo "  Fedora/RHEL:   sudo dnf install python3-tkinter"
    echo "  Arch Linux:    sudo pacman -S tk"
    echo "  macOS:         brew install python-tk"
    exit 1
fi

if ! "$PYTHON" -c "import sv_ttk" 2>/dev/null; then
    "$PYTHON" -m pip install --user --quiet sv-ttk 2>/dev/null || true
fi

"$PYTHON" vbox_uuid_tool.py

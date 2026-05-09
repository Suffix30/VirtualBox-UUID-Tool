# VirtualBox UUID Tool

> A small desktop utility for Windows, Linux, and macOS that lets you reuse a single VirtualBox image archive to spin up as many independent VMs as you want — without re-downloading the archive, manually editing `.vbox` XML, or wrestling with VirtualBox's UUID collision errors.

<p align="center">
  <img src="docs/screenshots/tool-gui.png" alt="VirtualBox UUID Tool main window with confirmation summary" width="900">
</p>
<p align="center"><sub><em>The main window after a successful run, with the confirmation summary.</em></sub></p>

---

## Table of contents

1. [The story](#the-story)
2. [How it works](#how-it-works)
3. [What's in this repo](#whats-in-this-repo)
4. [Launchers](#launchers)
5. [The application](#the-application)
6. [Requirements](#requirements)
7. [Usage](#usage)
8. [License](#license)

---

## The story

Yes, VirtualBox already has a built-in clone option. The catch is that cloning happens *after* you've been using the VM — so the clone inherits everything you installed, configured, customized, and saved up to that point. If what you actually wanted was a clean second copy of the original image, the built-in clone is too late.

The natural next step is to grab the downloaded archive a second time and add it as a new VM. That means waiting for a multi-gigabyte download, then waiting again for the long unzip, only to be greeted by:

```text
Trying to open a VM config '...' which has the same UUID as an existing virtual machine.
Result Code: E_FAIL (0x80004005)
```

VirtualBox sees the Machine UUID inside that fresh `.vbox` file, recognizes it as the one already registered to your first install, and refuses to register a duplicate. To make it work you'd have to manually edit the `.vbox` XML to assign a fresh Machine UUID, run `VBoxManage internalcommands sethduuid` to give the `.vdi` a new disk UUID, clean up any stale registrations VirtualBox is still holding on to (those throw a separate `E_INVALIDARG` error if you don't), and only then try to register the VM.

This tool does all of that for you. Keep **one** copy of the downloaded archive, extract it whenever you want another VM, point the tool at the files, type a new name, and click Confirm. The UUIDs are regenerated, the files are moved into your standard VirtualBox VMs folder, the new VM is registered, and you can run as many clean copies of the same image as you like without re-downloading anything.

---

## How it works

```
   one downloaded.zip          (kept on disk; reused every time)
         |
         | extract anywhere temporary
         v
   staging folder
         |
         | run launcher  -->  pick .vbox / .vdi  -->  type new name  -->  Confirm
         v
   <VirtualBox VMs>/<NewName>/   (fresh UUIDs, registered, ready to run)
```

Repeat the bottom half as many times as you want. Each pass produces an independent VM under your VirtualBox VMs folder, with no UUID collisions and no extra downloads.

---

## What's in this repo

| File | Role | Platform |
| --- | --- | --- |
| `vbox_uuid_tool.py`      | The GUI application                | Windows, Linux, macOS |
| `run_vbox_uuid_tool.bat` | Windows convenience launcher       | Windows |
| `run_vbox_uuid_tool.sh`  | Linux / macOS convenience launcher | Linux, macOS |
| `README.md`              | This file                          | — |

---

## Launchers

The application is a single-file Python GUI. The launchers below take care of dependency setup (just `sv-ttk` for the modern theme) and start the GUI for you. Both are optional — you can also run `python vbox_uuid_tool.py` directly.

### Windows: `run_vbox_uuid_tool.bat`

Double-click it; the GUI opens.

- Switches to the script's own folder so paths resolve correctly.
- Installs `sv-ttk` (the modern Sun Valley theme used by the GUI) the first time only.
- Launches `vbox_uuid_tool.py` via the Python launcher (`py -3`), which works on stock Windows installs without `python` being on `PATH`.
- Pauses on failure with a friendly message so error output stays visible.

### Linux / macOS: `run_vbox_uuid_tool.sh`

Make it executable once with `chmod +x run_vbox_uuid_tool.sh`, then run with `./run_vbox_uuid_tool.sh`.

- Locates `python3` (or `python`) and bails out with per-distro install hints if neither is present.
- Verifies the `tkinter` module is available — it ships separately on most Linux distributions — and prints the right `apt` / `dnf` / `pacman` / `brew` command if it isn't.
- Tries to install `sv-ttk` via `pip install --user`. On a PEP 668 system where that's blocked, the tool still launches with the default Tk theme.
- Launches `vbox_uuid_tool.py`.

The Python tool itself auto-detects `VBoxManage` at the standard install path on Windows, the app-bundle path on macOS, and on `PATH` everywhere else.

---

## The application

A small Tkinter (ttk) GUI written in pure Python. No runtime dependencies besides Python and VirtualBox. The Sun Valley dark theme is applied automatically when `sv-ttk` is available.

### Step-by-step flow

When you click **Confirm: update UUIDs**, the tool:

1. **Validates** the inputs — paths exist, file extensions are right, UUIDs are well-formed, the new VM name is non-empty and different from the one already in the `.vbox`.
2. **Cleans up** any stale entries VirtualBox is holding for the same `.vbox` path (`unregistervm`) or the same `.vdi` path (`closemedium`). This is what stops `E_INVALIDARG` on repeat runs.
3. **Moves** the `.vbox` and `.vdi` into your VirtualBox default machine folder under a subfolder named after the new VM. Same-drive moves are a fast rename, so the multi-gigabyte `.vdi` isn't actually copied.
4. **Backs up** the `.vbox` as `<name>.vbox.bak-YYYYMMDD-HHMMSS`.
5. **Rewrites the disk UUID** inside the `.vdi` using `VBoxManage internalcommands sethduuid`.
6. **Patches the `.vbox` XML** — Machine UUID, the new VM name, and the disk UUID for the specific `.vdi` you picked (so multi-disk VMs aren't corrupted).
7. **Registers** the VM with VirtualBox so it appears in the manager.

### Features

| Feature | What it does |
| --- | --- |
| **Auto-detected default folder** | Reads VirtualBox's "Default machine folder" via `VBoxManage list systemproperties` so new VMs land in `<HomeDir>/VirtualBox VMs/<NewName>/` like every other VM you create. The "Save VM in" field updates live as you type the new name. |
| **Override-able destination**    | The **Change** button lets you pick a different parent folder (e.g., another drive). |
| **Forced rename**                | The new VM name must differ from the original stored in the `.vbox`. The original is shown right under the field for reference. |
| **Path-targeted disk UUID swap** | Only the `<HardDisk>` entry whose `location` matches the picked `.vdi` is rewritten. Multi-disk VMs and snapshots keep their other UUIDs intact. |
| **XML-entity-safe naming**       | VM names containing `&`, `<`, `>`, or `"` round-trip without double-escaping. |
| **Stale-registration cleanup**   | Re-running on the same `.vbox`/`.vdi` no longer fails with `E_INVALIDARG`; old VirtualBox records are removed first. |
| **Modern UI**                    | Sun Valley theme via `sv-ttk` (auto-installed by the launchers), grouped sections, accent button for the primary action. Falls back gracefully to the default ttk theme. |
| **Backup before changes**        | Timestamped `.bak-*` of the `.vbox` so manual rollback is always possible. |
| **Friendly error handling**      | Recoverable VirtualBox states (e.g. "VM already registered") are surfaced as notes rather than blocking errors. |
| **Standard library only**        | No third-party Python runtime dependencies beyond optional `sv-ttk`. |

---

## Requirements

|             | Windows                       | Linux                                   | macOS                          |
| ----------- | ----------------------------- | --------------------------------------- | ------------------------------ |
| Python      | 3.9+ (`py -3` recommended)    | 3.9+                                    | 3.9+                           |
| tkinter     | bundled with Python           | `python3-tk` / `python3-tkinter` / `tk` | `brew install python-tk`       |
| VirtualBox  | 7.x at default install path   | 7.x on `PATH`                           | 7.x in `/Applications`         |

The GUI's modern theme uses [`sv-ttk`](https://pypi.org/project/sv-ttk/), installed automatically by the launchers. If installation is blocked (offline machine, PEP 668 system, etc.), the GUI still works with the default Tk theme.

---

## Usage

1. Extract the VirtualBox image archive somewhere temporary — Downloads, Desktop, anywhere convenient. It's only a staging area.
2. Run the launcher for your OS:
   - **Windows** — double-click `run_vbox_uuid_tool.bat`.
   - **Linux / macOS** — `chmod +x run_vbox_uuid_tool.sh` once, then `./run_vbox_uuid_tool.sh`.
3. **Browse** to the `.vbox` file, then to the `.vdi` file.
4. Type a **new VM name** (must differ from the original shown under the field).
5. Click **Confirm: update UUIDs**.
6. Open VirtualBox — the new VM is in the list, in the standard VMs folder, ready to run.

To create another clone later, re-extract the same archive into a fresh staging folder and repeat with a different name. Each run produces an independent VM in its own folder under your VirtualBox VMs directory.

<p align="center">
  <img src="docs/screenshots/vm-running.png" alt="The cloned VM registered and running in VirtualBox Manager" width="900">
</p>
<p align="center"><sub><em>The cloned "Kali Krunk" VM registered in VirtualBox Manager and running.</em></sub></p>

---

## License

Released under the [MIT License](LICENSE). Use it, modify it, ship it — just keep the copyright notice in the file.

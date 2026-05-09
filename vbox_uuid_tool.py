import html
import os
import re
import shutil
import subprocess
import sys
import uuid
from datetime import datetime
from pathlib import Path
from tkinter import BooleanVar, StringVar, Tk, filedialog, messagebox, ttk

try:
    import sv_ttk
    _HAS_SV_TTK = True
except ImportError:
    _HAS_SV_TTK = False


def _default_vboxmanage_path() -> str:
    if os.name == "nt":
        return r"C:\Program Files\Oracle\VirtualBox\VBoxManage.exe"
    if sys.platform == "darwin":
        mac_path = "/Applications/VirtualBox.app/Contents/MacOS/VBoxManage"
        if Path(mac_path).is_file():
            return mac_path
    found = shutil.which("VBoxManage") or shutil.which("vboxmanage")
    return found or "VBoxManage"


DEFAULT_VBOXMANAGE = _default_vboxmanage_path()
UUID_RE = r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}"


def new_uuid() -> str:
    return str(uuid.uuid4())


def read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def write_text(path: Path, text: str) -> None:
    path.write_text(text, encoding="utf-8", newline="")


def backup_file(path: Path) -> Path:
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    backup = path.with_name(f"{path.name}.bak-{stamp}")
    shutil.copy2(path, backup)
    return backup


def replace_machine_uuid(vbox_text: str, machine_uuid: str) -> str:
    pattern = rf'(<Machine\b[^>]*\buuid=")\{{{UUID_RE}\}}(")'
    updated, count = re.subn(pattern, rf"\1{{{machine_uuid}}}\2", vbox_text, count=1)
    if count != 1:
        raise ValueError("Could not find the <Machine uuid=\"{...}\"> entry in the .vbox file.")
    return updated


def replace_machine_name(vbox_text: str, vm_name: str) -> str:
    if not vm_name.strip():
        return vbox_text
    safe_name = (
        vm_name.strip()
        .replace("&", "&amp;")
        .replace('"', "&quot;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
    )
    pattern = r'(<Machine\b[^>]*\bname=")[^"]*(")'
    updated, count = re.subn(pattern, rf"\1{safe_name}\2", vbox_text, count=1)
    if count != 1:
        raise ValueError("Could not find the VM name in the .vbox file.")
    return updated


def _same_path(a: Path, b: Path) -> bool:
    try:
        return os.path.normcase(str(a.resolve())) == os.path.normcase(str(b.resolve()))
    except OSError:
        return False


def replace_disk_uuid_for(vbox_text: str, vbox_dir: Path, vdi_path: Path, new_disk_uuid: str) -> str:
    old_uuid = None
    for match in re.finditer(r'<HardDisk\b([^>]*?)/?>', vbox_text):
        attrs = match.group(1)
        uuid_match = re.search(rf'\buuid="\{{({UUID_RE})\}}"', attrs)
        location_match = re.search(r'\blocation="([^"]*)"', attrs)
        if not uuid_match or not location_match:
            continue
        candidate = vbox_dir / location_match.group(1)
        if _same_path(candidate, vdi_path):
            old_uuid = uuid_match.group(1)
            break

    if old_uuid is None:
        raise ValueError("Could not find a <HardDisk> entry whose location matches the chosen .vdi file.")

    pattern = re.compile(rf'\{{{re.escape(old_uuid)}\}}')
    updated, count = pattern.subn(f"{{{new_disk_uuid}}}", vbox_text)
    if count < 1:
        raise ValueError("Failed to replace the old disk UUID in the .vbox file.")
    return updated


def run_vboxmanage(vboxmanage: Path, *args: str) -> str:
    result = subprocess.run(
        [str(vboxmanage), *args],
        text=True,
        capture_output=True,
        check=False,
        creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
    )
    output = "\n".join(part for part in [result.stdout.strip(), result.stderr.strip()] if part)
    if result.returncode != 0:
        raise RuntimeError(output or f"VBoxManage failed with exit code {result.returncode}.")
    return output


def list_registered_vms(vboxmanage: Path) -> list[tuple[str, str, Path]]:
    out = run_vboxmanage(vboxmanage, "list", "vms")
    results: list[tuple[str, str, Path]] = []
    for line in out.splitlines():
        line_match = re.match(r'^"([^"]+)"\s+\{([0-9a-fA-F-]+)\}', line)
        if not line_match:
            continue
        name = line_match.group(1)
        uuid_str = line_match.group(2)
        try:
            info = run_vboxmanage(vboxmanage, "showvminfo", uuid_str, "--machinereadable")
        except RuntimeError:
            continue
        cfg_match = re.search(r'^CfgFile="([^"]*)"', info, re.MULTILINE)
        if not cfg_match:
            continue
        cfg_path_str = cfg_match.group(1).replace("\\\\", "\\")
        results.append((name, uuid_str, Path(cfg_path_str)))
    return results


def list_registered_disks(vboxmanage: Path) -> list[tuple[str, Path]]:
    out = run_vboxmanage(vboxmanage, "list", "hdds")
    results: list[tuple[str, Path]] = []
    for block in re.split(r"\n\s*\n", out):
        uuid_match = re.search(r"^UUID:\s*([0-9a-fA-F-]+)", block, re.MULTILINE)
        loc_match = re.search(r"^Location:\s*(.+)$", block, re.MULTILINE)
        if uuid_match and loc_match:
            results.append((uuid_match.group(1), Path(loc_match.group(1).strip())))
    return results


def cleanup_stale_entries(vboxmanage: Path, vbox: Path, vdi: Path) -> list[str]:
    notes: list[str] = []
    try:
        for name, uuid_str, cfg_path in list_registered_vms(vboxmanage):
            if _same_path(cfg_path, vbox):
                try:
                    run_vboxmanage(vboxmanage, "unregistervm", f"{{{uuid_str}}}")
                    notes.append(f"Unregistered existing VM '{name}'.")
                except RuntimeError as exc:
                    notes.append(f"Could not unregister '{name}': {exc}")
    except RuntimeError:
        pass
    try:
        for _disk_uuid, loc in list_registered_disks(vboxmanage):
            if _same_path(loc, vdi):
                try:
                    run_vboxmanage(vboxmanage, "closemedium", "disk", str(vdi))
                    notes.append("Closed previous disk registration.")
                except RuntimeError as exc:
                    notes.append(f"Could not close previous disk registration: {exc}")
                break
    except RuntimeError:
        pass
    return notes


def get_default_machine_folder(vboxmanage: Path) -> Path:
    try:
        out = run_vboxmanage(vboxmanage, "list", "systemproperties")
        match = re.search(r"^Default machine folder:\s*(.+)$", out, re.MULTILINE)
        if match:
            return Path(match.group(1).strip())
    except (OSError, RuntimeError):
        pass
    return Path.home() / "VirtualBox VMs"


def move_to_destination(vbox: Path, vdi: Path, dest_folder: Path) -> tuple[Path, Path]:
    dest_folder.mkdir(parents=True, exist_ok=True)
    dest_vbox = dest_folder / vbox.name
    dest_vdi = dest_folder / vdi.name

    if _same_path(vbox, dest_vbox) and _same_path(vdi, dest_vdi):
        return vbox, vdi

    if not _same_path(vbox, dest_vbox) and dest_vbox.exists():
        raise FileExistsError(
            f"A .vbox file already exists in the destination:\n{dest_vbox}"
        )
    if not _same_path(vdi, dest_vdi) and dest_vdi.exists():
        raise FileExistsError(
            f"A .vdi file already exists in the destination:\n{dest_vdi}"
        )

    if not _same_path(vbox, dest_vbox):
        shutil.move(str(vbox), str(dest_vbox))
    if not _same_path(vdi, dest_vdi):
        shutil.move(str(vdi), str(dest_vdi))
    return dest_vbox, dest_vdi


class VBoxUuidTool:
    def __init__(self, root: Tk) -> None:
        self.root = root
        self.root.title("VirtualBox UUID Tool")
        self.root.geometry("940x760")
        self.root.minsize(880, 720)

        self.vbox_path = StringVar()
        self.vdi_path = StringVar()
        self.machine_uuid = StringVar(value=new_uuid())
        self.disk_uuid = StringVar(value=new_uuid())
        self.vm_name = StringVar()
        self.original_vm_name = ""
        self.original_name_hint = StringVar(value="")
        self.vboxmanage_path = StringVar(value=DEFAULT_VBOXMANAGE)
        self.register_vm = BooleanVar(value=True)
        self.status = StringVar(value="Pick a .vbox and .vdi, generate IDs, then confirm.")

        self._dest_base = get_default_machine_folder(Path(self.vboxmanage_path.get()))
        self.dest_folder = StringVar()
        self._update_dest_folder()
        self.vm_name.trace_add("write", self._on_vm_name_changed)

        self.build()

    def build(self) -> None:
        container = ttk.Frame(self.root, padding=24)
        container.pack(fill="both", expand=True)
        container.columnconfigure(0, weight=1)

        header = ttk.Frame(container)
        header.grid(row=0, column=0, sticky="ew", pady=(0, 18))
        ttk.Label(header, text="VirtualBox UUID Tool", font=("Segoe UI", 20, "bold")).pack(anchor="w")
        ttk.Label(
            header,
            text="Clone a VirtualBox VM with fresh UUIDs into your VMs folder.",
            font=("Segoe UI", 10),
        ).pack(anchor="w", pady=(2, 0))

        source = ttk.LabelFrame(container, text="  Source files  ", padding=16)
        source.grid(row=1, column=0, sticky="ew", pady=(0, 12))
        source.columnconfigure(1, weight=1)
        self._add_path_row(source, 0, ".vbox file", self.vbox_path, self.pick_vbox)
        self._add_path_row(source, 1, ".vdi file", self.vdi_path, self.pick_vdi)

        identity = ttk.LabelFrame(container, text="  New identity  ", padding=16)
        identity.grid(row=2, column=0, sticky="ew", pady=(0, 12))
        identity.columnconfigure(1, weight=1)

        ttk.Label(identity, text="VM name").grid(row=0, column=0, sticky="w", padx=(0, 14), pady=6)
        ttk.Entry(identity, textvariable=self.vm_name).grid(row=0, column=1, columnspan=2, sticky="ew", pady=6)
        ttk.Label(
            identity,
            textvariable=self.original_name_hint,
            font=("Segoe UI", 9, "italic"),
        ).grid(row=1, column=1, columnspan=2, sticky="w", pady=(0, 8))

        ttk.Label(identity, text="vbox UUID").grid(row=2, column=0, sticky="w", padx=(0, 14), pady=6)
        ttk.Entry(identity, textvariable=self.machine_uuid).grid(row=2, column=1, sticky="ew", pady=6)
        ttk.Button(
            identity, text="Generate", command=lambda: self.machine_uuid.set(new_uuid())
        ).grid(row=2, column=2, padx=(10, 0), pady=6, sticky="ew")

        ttk.Label(identity, text="vdi UUID").grid(row=3, column=0, sticky="w", padx=(0, 14), pady=6)
        ttk.Entry(identity, textvariable=self.disk_uuid).grid(row=3, column=1, sticky="ew", pady=6)
        ttk.Button(
            identity, text="Generate", command=lambda: self.disk_uuid.set(new_uuid())
        ).grid(row=3, column=2, padx=(10, 0), pady=6, sticky="ew")

        dest = ttk.LabelFrame(container, text="  Destination  ", padding=16)
        dest.grid(row=3, column=0, sticky="ew", pady=(0, 12))
        dest.columnconfigure(1, weight=1)
        ttk.Label(dest, text="Save VM in").grid(row=0, column=0, sticky="w", padx=(0, 14), pady=6)
        ttk.Entry(dest, textvariable=self.dest_folder, state="readonly").grid(
            row=0, column=1, sticky="ew", pady=6
        )
        ttk.Button(dest, text="Change", command=self.pick_dest_base).grid(
            row=0, column=2, padx=(10, 0), pady=6, sticky="ew"
        )

        advanced = ttk.LabelFrame(container, text="  VirtualBox  ", padding=16)
        advanced.grid(row=4, column=0, sticky="ew", pady=(0, 18))
        advanced.columnconfigure(1, weight=1)
        self._add_path_row(advanced, 0, "VBoxManage", self.vboxmanage_path, self.pick_vboxmanage)
        ttk.Checkbutton(
            advanced, text="Register VM after updating", variable=self.register_vm
        ).grid(row=1, column=1, columnspan=2, sticky="w", pady=(8, 0))

        actions = ttk.Frame(container)
        actions.grid(row=5, column=0, sticky="ew")
        actions.columnconfigure(0, weight=1)
        confirm_btn = ttk.Button(actions, text="Confirm: update UUIDs", command=self.confirm)
        if _HAS_SV_TTK:
            confirm_btn.configure(style="Accent.TButton")
        confirm_btn.grid(row=0, column=0, sticky="ew", ipady=6)

        ttk.Separator(container).grid(row=6, column=0, sticky="ew", pady=(18, 12))
        status_label = ttk.Label(
            container, textvariable=self.status, wraplength=860, font=("Segoe UI", 9)
        )
        status_label.grid(row=7, column=0, sticky="ew")

    def _add_path_row(self, parent, row: int, label: str, var: StringVar, browse_cmd) -> None:
        ttk.Label(parent, text=label).grid(row=row, column=0, sticky="w", padx=(0, 14), pady=6)
        ttk.Entry(parent, textvariable=var).grid(row=row, column=1, sticky="ew", pady=6)
        ttk.Button(parent, text="Browse", command=browse_cmd).grid(
            row=row, column=2, padx=(10, 0), pady=6, sticky="ew"
        )

    def pick_vbox(self) -> None:
        path = filedialog.askopenfilename(title="Choose .vbox file", filetypes=[("VirtualBox config", "*.vbox")])
        if path:
            self.vbox_path.set(path)
            try:
                text = read_text(Path(path))
                name_match = re.search(r'<Machine\b[^>]*\bname="([^"]*)"', text)
                if name_match:
                    self.original_vm_name = html.unescape(name_match.group(1))
                    self.original_name_hint.set(f"Original: {self.original_vm_name}")
                    if not self.vm_name.get().strip():
                        self.vm_name.set(self.original_vm_name)
                    self.status.set(
                        f"Loaded. Type a new VM name different from '{self.original_vm_name}'."
                    )
            except OSError:
                pass

    def pick_vdi(self) -> None:
        path = filedialog.askopenfilename(title="Choose .vdi file", filetypes=[("VirtualBox disk", "*.vdi")])
        if path:
            self.vdi_path.set(path)

    def pick_vboxmanage(self) -> None:
        if os.name == "nt":
            filetypes = [("VBoxManage", "VBoxManage.exe"), ("All files", "*.*")]
        else:
            filetypes = [("VBoxManage", "VBoxManage"), ("All files", "*")]
        path = filedialog.askopenfilename(title="Choose VBoxManage", filetypes=filetypes)
        if path:
            self.vboxmanage_path.set(path)

    def pick_dest_base(self) -> None:
        folder = filedialog.askdirectory(title="Choose the folder where all VMs are kept")
        if folder:
            self._dest_base = Path(folder)
            self._update_dest_folder()

    def _on_vm_name_changed(self, *_args) -> None:
        self._update_dest_folder()

    def _update_dest_folder(self) -> None:
        name = self.vm_name.get().strip() or "<NewName>"
        self.dest_folder.set(str(self._dest_base / name))

    def validate(self) -> tuple[Path, Path, Path, str, str]:
        vbox = Path(self.vbox_path.get().strip())
        vdi = Path(self.vdi_path.get().strip())
        vboxmanage = Path(self.vboxmanage_path.get().strip())
        machine_uuid = self.machine_uuid.get().strip()
        disk_uuid = self.disk_uuid.get().strip()
        new_name = self.vm_name.get().strip()

        if not vbox.is_file() or vbox.suffix.lower() != ".vbox":
            raise ValueError("Choose a valid .vbox file.")
        if not vdi.is_file() or vdi.suffix.lower() != ".vdi":
            raise ValueError("Choose a valid .vdi file.")
        if not vboxmanage.is_file():
            raise ValueError("VBoxManage was not found. Check the path.")
        if not re.fullmatch(UUID_RE, machine_uuid):
            raise ValueError("The .vbox UUID is not a valid UUID.")
        if not re.fullmatch(UUID_RE, disk_uuid):
            raise ValueError("The .vdi UUID is not a valid UUID.")
        if not new_name:
            raise ValueError("Enter a VM name.")
        if self.original_vm_name and new_name == self.original_vm_name:
            raise ValueError(
                f"Pick a VM name different from the original ('{self.original_vm_name}')."
            )
        return vbox, vdi, vboxmanage, machine_uuid, disk_uuid

    def confirm(self) -> None:
        try:
            vbox, vdi, vboxmanage, machine_uuid, disk_uuid = self.validate()
            dest_folder = Path(self.dest_folder.get().strip())
            if not str(dest_folder):
                raise ValueError("Destination folder is not set.")

            self.status.set("Cleaning up any previous registration...")
            self.root.update_idletasks()
            cleanup_notes = cleanup_stale_entries(vboxmanage, vbox, vdi)

            if not _same_path(vbox.parent, dest_folder):
                self.status.set(f"Moving files to {dest_folder}...")
                self.root.update_idletasks()
                vbox, vdi = move_to_destination(vbox, vdi, dest_folder)
                cleanup_notes.append(f"Moved files into {dest_folder}.")
                cleanup_notes.extend(cleanup_stale_entries(vboxmanage, vbox, vdi))

            backup = backup_file(vbox)

            self.status.set("Updating the .vdi UUID with VBoxManage...")
            self.root.update_idletasks()
            run_vboxmanage(vboxmanage, "internalcommands", "sethduuid", str(vdi), disk_uuid)

            text = read_text(vbox)
            text = replace_machine_uuid(text, machine_uuid)
            text = replace_disk_uuid_for(text, vbox.parent, vdi, disk_uuid)
            text = replace_machine_name(text, self.vm_name.get())
            write_text(vbox, text)

            register_output = ""
            register_note = ""
            if self.register_vm.get():
                self.status.set("Registering the VM...")
                self.root.update_idletasks()
                try:
                    register_output = run_vboxmanage(vboxmanage, "registervm", str(vbox))
                except RuntimeError as register_exc:
                    message = str(register_exc).lower()
                    if "already" in message or "vbox_e_object_in_use" in message:
                        register_note = "VM was already registered, skipped."
                    else:
                        raise

            done = (
                f"Done.\n\nBackup created:\n{backup}\n\n"
                f"Machine UUID:\n{machine_uuid}\n\nDisk UUID:\n{disk_uuid}"
            )
            if cleanup_notes:
                done += "\n\nCleanup:\n" + "\n".join(cleanup_notes)
            if register_output:
                done += f"\n\nVBoxManage:\n{register_output}"
            if register_note:
                done += f"\n\nNote: {register_note}"
            self.status.set("Done. Backup created and UUIDs updated.")
            messagebox.showinfo("VirtualBox UUID Tool", done)
        except Exception as exc:
            self.status.set(f"Error: {exc}")
            messagebox.showerror("VirtualBox UUID Tool", str(exc))


def main() -> int:
    root = Tk()
    if _HAS_SV_TTK:
        sv_ttk.set_theme("dark")
    VBoxUuidTool(root)
    root.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
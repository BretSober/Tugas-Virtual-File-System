"""
vfs_gui.py - GUI Tkinter untuk Virtual File System
===================================================
Membutuhkan vfs.py di folder yang sama.

Fitur:
  - Tree view folder/file
  - Buat folder & file, hapus, ganti nama, salin, pindah (drag & drop)
  - Editor teks bawaan (buka, ubah, simpan)
  - Cari file, info properti
  - Impor / ekspor dari/ke disk asli
  - Simpan / muat seluruh VFS

Jalankan:  python vfs_gui.py
Tidak butuh library tambahan (hanya Python 3.8+ dengan Tkinter).
"""

import os
import time
from typing import Dict, Optional

from vfs import VFS, VFSError, Node


# ======================================================================
#  BAGIAN 2: GUI TKINTER
# ======================================================================

def run_gui():
    import tkinter as tk
    from tkinter import ttk, messagebox, simpledialog, filedialog

    class VFSApp(tk.Tk):
        ICON_DIR = "📁"
        ICON_FILE = "📄"

        def __init__(self):
            super().__init__()
            self.title("Virtual File System")
            self.geometry("1050x650")
            self.minsize(760, 420)

            self.vfs = VFS()
            self.vfs_file: Optional[str] = None      # file .vfs.json aktif
            self.iid_to_path: Dict[str, str] = {}
            self.open_path: Optional[str] = None     # file yang sedang diedit
            self.clipboard: Optional[tuple] = None   # ("copy"|"cut", path)
            self.editor_dirty = False

            self._build_menu()
            self._build_toolbar()
            self._build_body()
            self._build_statusbar()
            self._bind_keys()

            self._seed_demo()
            self.refresh_tree()
            self.protocol("WM_DELETE_WINDOW", self.on_close)

        # ------------------------------------------------------------
        # UI
        # ------------------------------------------------------------
        def _build_menu(self):
            m = tk.Menu(self)
            f = tk.Menu(m, tearoff=0)
            f.add_command(label="VFS Baru", command=self.new_vfs, accelerator="Ctrl+N")
            f.add_command(label="Buka VFS...", command=self.open_vfs, accelerator="Ctrl+O")
            f.add_command(label="Simpan VFS", command=self.save_vfs, accelerator="Ctrl+S")
            f.add_command(label="Simpan VFS Sebagai...", command=self.save_vfs_as)
            f.add_separator()
            f.add_command(label="Impor dari Disk (File)...", command=self.import_file)
            f.add_command(label="Impor dari Disk (Folder)...", command=self.import_folder)
            f.add_command(label="Ekspor Pilihan ke Disk...", command=self.export_selected)
            f.add_separator()
            f.add_command(label="Keluar", command=self.on_close)
            m.add_cascade(label="File", menu=f)

            e = tk.Menu(m, tearoff=0)
            e.add_command(label="Folder Baru", command=self.new_folder, accelerator="Ctrl+Shift+N")
            e.add_command(label="File Baru", command=self.new_file, accelerator="Ctrl+T")
            e.add_separator()
            e.add_command(label="Salin", command=self.do_copy, accelerator="Ctrl+C")
            e.add_command(label="Potong", command=self.do_cut, accelerator="Ctrl+X")
            e.add_command(label="Tempel", command=self.do_paste, accelerator="Ctrl+V")
            e.add_separator()
            e.add_command(label="Ganti Nama", command=self.do_rename, accelerator="F2")
            e.add_command(label="Hapus", command=self.do_delete, accelerator="Del")
            e.add_separator()
            e.add_command(label="Cari...", command=self.do_search, accelerator="Ctrl+F")
            e.add_command(label="Properti", command=self.show_props, accelerator="Alt+Enter")
            m.add_cascade(label="Edit", menu=e)

            v = tk.Menu(m, tearoff=0)
            v.add_command(label="Segarkan", command=self.refresh_tree, accelerator="F5")
            v.add_command(label="Buka Semua Folder", command=lambda: self._expand_all(True))
            v.add_command(label="Tutup Semua Folder", command=lambda: self._expand_all(False))
            m.add_cascade(label="Tampilan", menu=v)

            h = tk.Menu(m, tearoff=0)
            h.add_command(label="Tentang", command=lambda: messagebox.showinfo(
                "Tentang", "Virtual File System + GUI\nPython / Tkinter\n\n"
                "Seluruh isi disimpan dalam satu file JSON."))
            m.add_cascade(label="Bantuan", menu=h)
            self.config(menu=m)

            # menu konteks klik kanan
            self.ctx = tk.Menu(self, tearoff=0)
            self.ctx.add_command(label="Folder Baru", command=self.new_folder)
            self.ctx.add_command(label="File Baru", command=self.new_file)
            self.ctx.add_separator()
            self.ctx.add_command(label="Salin", command=self.do_copy)
            self.ctx.add_command(label="Potong", command=self.do_cut)
            self.ctx.add_command(label="Tempel", command=self.do_paste)
            self.ctx.add_separator()
            self.ctx.add_command(label="Ganti Nama", command=self.do_rename)
            self.ctx.add_command(label="Hapus", command=self.do_delete)
            self.ctx.add_separator()
            self.ctx.add_command(label="Ekspor ke Disk...", command=self.export_selected)
            self.ctx.add_command(label="Properti", command=self.show_props)

        def _build_toolbar(self):
            tb = ttk.Frame(self, padding=(6, 4))
            tb.pack(side="top", fill="x")
            for text, cmd in [
                ("📁+ Folder", self.new_folder),
                ("📄+ File", self.new_file),
                ("Salin", self.do_copy),
                ("Potong", self.do_cut),
                ("Tempel", self.do_paste),
                ("Ganti Nama", self.do_rename),
                ("Hapus", self.do_delete),
                ("🔍 Cari", self.do_search),
            ]:
                ttk.Button(tb, text=text, command=cmd).pack(side="left", padx=2)

            ttk.Separator(tb, orient="vertical").pack(side="left", fill="y", padx=6)
            ttk.Label(tb, text="Path:").pack(side="left")
            self.path_var = tk.StringVar(value="/")
            ent = ttk.Entry(tb, textvariable=self.path_var)
            ent.pack(side="left", fill="x", expand=True, padx=4)
            ent.bind("<Return>", self._goto_path)

        def _build_body(self):
            pan = ttk.PanedWindow(self, orient="horizontal")
            pan.pack(fill="both", expand=True)

            # --- kiri: tree ---
            left = ttk.Frame(pan)
            cols = ("size", "modified")
            self.tree = ttk.Treeview(left, columns=cols, selectmode="browse")
            self.tree.heading("#0", text="Nama")
            self.tree.heading("size", text="Ukuran")
            self.tree.heading("modified", text="Diubah")
            self.tree.column("#0", width=260, stretch=True)
            self.tree.column("size", width=80, anchor="e")
            self.tree.column("modified", width=130)
            ys = ttk.Scrollbar(left, orient="vertical", command=self.tree.yview)
            self.tree.configure(yscrollcommand=ys.set)
            self.tree.pack(side="left", fill="both", expand=True)
            ys.pack(side="right", fill="y")
            pan.add(left, weight=1)

            self.tree.bind("<<TreeviewSelect>>", self._on_select)
            self.tree.bind("<Double-1>", self._on_double)
            self.tree.bind("<Button-3>", self._on_right_click)
            self.tree.bind("<Button-2>", self._on_right_click)   # macOS
            self.tree.bind("<ButtonPress-1>", self._drag_start, add="+")
            self.tree.bind("<ButtonRelease-1>", self._drag_end, add="+")
            self._drag_item = None

            # --- kanan: editor ---
            right = ttk.Frame(pan)
            top = ttk.Frame(right, padding=(6, 4))
            top.pack(fill="x")
            self.editor_title = ttk.Label(top, text="(tidak ada file dibuka)")
            self.editor_title.pack(side="left")
            ttk.Button(top, text="Simpan File (Ctrl+Enter)",
                       command=self.save_editor).pack(side="right")

            tf = ttk.Frame(right)
            tf.pack(fill="both", expand=True)
            self.text = tk.Text(tf, wrap="none", undo=True, font=("Courier", 11),
                                state="disabled")
            ty = ttk.Scrollbar(tf, orient="vertical", command=self.text.yview)
            tx = ttk.Scrollbar(right, orient="horizontal", command=self.text.xview)
            self.text.configure(yscrollcommand=ty.set, xscrollcommand=tx.set)
            self.text.pack(side="left", fill="both", expand=True)
            ty.pack(side="right", fill="y")
            tx.pack(fill="x")
            self.text.bind("<<Modified>>", self._on_text_modified)
            pan.add(right, weight=2)

        def _build_statusbar(self):
            self.status = tk.StringVar(value="Siap.")
            ttk.Label(self, textvariable=self.status, relief="sunken",
                      anchor="w", padding=(6, 2)).pack(side="bottom", fill="x")

        def _bind_keys(self):
            self.bind("<Control-n>", lambda e: self.new_vfs())
            self.bind("<Control-o>", lambda e: self.open_vfs())
            self.bind("<Control-s>", lambda e: self.save_vfs())
            self.bind("<Control-Shift-N>", lambda e: self.new_folder())
            self.bind("<Control-t>", lambda e: self.new_file())
            self.bind("<Control-f>", lambda e: self.do_search())
            self.bind("<F2>", lambda e: self.do_rename())
            self.bind("<F5>", lambda e: self.refresh_tree())
            self.bind("<Alt-Return>", lambda e: self.show_props())
            self.bind("<Control-Return>", lambda e: self.save_editor())
            self.tree.bind("<Delete>", lambda e: self.do_delete())
            self.tree.bind("<Control-c>", lambda e: self.do_copy())
            self.tree.bind("<Control-x>", lambda e: self.do_cut())
            self.tree.bind("<Control-v>", lambda e: self.do_paste())

        # ------------------------------------------------------------
        # Tree
        # ------------------------------------------------------------
        @staticmethod
        def _fmt_size(n: int) -> str:
            for unit in ("B", "KB", "MB", "GB"):
                if n < 1024 or unit == "GB":
                    return f"{n} {unit}" if unit == "B" else f"{n:.1f} {unit}"
                n /= 1024
            return str(n)

        @staticmethod
        def _fmt_time(t: float) -> str:
            return time.strftime("%Y-%m-%d %H:%M", time.localtime(t))

        def refresh_tree(self, select: Optional[str] = None):
            # simpan state expand
            expanded = {p for iid, p in self.iid_to_path.items()
                        if self.tree.exists(iid) and self.tree.item(iid, "open")}
            sel = select or self.selected_path()

            self.tree.delete(*self.tree.get_children())
            self.iid_to_path.clear()

            root_iid = self.tree.insert("", "end", text=f"{self.ICON_DIR} /  (root)",
                                        values=(self._fmt_size(self.vfs.root.size),
                                                self._fmt_time(self.vfs.root.modified)),
                                        open=True)
            self.iid_to_path[root_iid] = "/"
            self._populate(root_iid, self.vfs.root, expanded)

            if sel and self.vfs.exists(sel):
                self.select_path(sel)
            else:
                self.tree.selection_set(root_iid)
            self._update_status()

        def _populate(self, parent_iid: str, node: Node, expanded: set):
            for c in sorted(node.children.values(),
                            key=lambda n: (not n.is_dir, n.name.lower())):
                icon = self.ICON_DIR if c.is_dir else self.ICON_FILE
                iid = self.tree.insert(parent_iid, "end", text=f"{icon} {c.name}",
                                       values=(self._fmt_size(c.size),
                                               self._fmt_time(c.modified)),
                                       open=(c.path in expanded))
                self.iid_to_path[iid] = c.path
                if c.is_dir:
                    self._populate(iid, c, expanded)

        def _expand_all(self, state: bool):
            def rec(iid):
                self.tree.item(iid, open=state)
                for ch in self.tree.get_children(iid):
                    rec(ch)
            for r in self.tree.get_children():
                rec(r)
                self.tree.item(r, open=True)

        def selected_path(self) -> Optional[str]:
            sel = self.tree.selection()
            return self.iid_to_path.get(sel[0]) if sel else None

        def select_path(self, path: str):
            for iid, p in self.iid_to_path.items():
                if p == path:
                    # buka semua parent
                    parent = self.tree.parent(iid)
                    while parent:
                        self.tree.item(parent, open=True)
                        parent = self.tree.parent(parent)
                    self.tree.selection_set(iid)
                    self.tree.focus(iid)
                    self.tree.see(iid)
                    return

        def _target_dir(self) -> str:
            """Direktori tujuan untuk operasi 'baru'/'tempel'."""
            p = self.selected_path() or "/"
            try:
                n = self.vfs.get(p)
            except VFSError:
                return "/"
            if n.is_dir:
                return n.path
            return n.parent.path if n.parent else "/"

        # ------------------------------------------------------------
        # Event
        # ------------------------------------------------------------
        def _on_select(self, _e=None):
            p = self.selected_path()
            if p:
                self.path_var.set(p)
                self._update_status()

        def _on_double(self, _e=None):
            p = self.selected_path()
            if not p:
                return
            try:
                n = self.vfs.get(p)
            except VFSError:
                return
            if not n.is_dir:
                self.open_in_editor(p)

        def _on_right_click(self, e):
            iid = self.tree.identify_row(e.y)
            if iid:
                self.tree.selection_set(iid)
            self.ctx.tk_popup(e.x_root, e.y_root)

        def _goto_path(self, _e=None):
            try:
                p = self.vfs.normalize(self.path_var.get())
                self.vfs.get(p)
                self.select_path(p)
            except VFSError as ex:
                messagebox.showerror("Path", str(ex))

        # drag & drop (pindah)
        def _drag_start(self, e):
            self._drag_item = self.tree.identify_row(e.y) or None

        def _drag_end(self, e):
            src_iid, self._drag_item = self._drag_item, None
            dst_iid = self.tree.identify_row(e.y)
            if not src_iid or not dst_iid or src_iid == dst_iid:
                return
            src = self.iid_to_path.get(src_iid)
            dst = self.iid_to_path.get(dst_iid)
            if not src or not dst or src == "/":
                return
            try:
                dn = self.vfs.get(dst)
                dest_dir = dn.path if dn.is_dir else dn.parent.path
                if self.vfs.get(src).parent.path == dest_dir:
                    return
                if not messagebox.askyesno(
                        "Pindahkan", f"Pindahkan\n{src}\nke\n{dest_dir} ?"):
                    return
                self._close_editor_if_under(src)
                moved = self.vfs.move(src, dest_dir)
                self.refresh_tree(select=moved.path)
            except VFSError as ex:
                messagebox.showerror("Pindah", str(ex))

        # ------------------------------------------------------------
        # Operasi file/folder
        # ------------------------------------------------------------
        def new_folder(self):
            parent = self._target_dir()
            name = simpledialog.askstring("Folder Baru",
                                          f"Nama folder di {parent}:", parent=self)
            if not name:
                return
            try:
                n = self.vfs.mkdir(parent, name.strip())
                self.refresh_tree(select=n.path)
            except VFSError as ex:
                messagebox.showerror("Folder Baru", str(ex))

        def new_file(self):
            parent = self._target_dir()
            name = simpledialog.askstring("File Baru",
                                          f"Nama file di {parent}:", parent=self)
            if not name:
                return
            try:
                n = self.vfs.create_file(parent, name.strip())
                self.refresh_tree(select=n.path)
                self.open_in_editor(n.path)
            except VFSError as ex:
                messagebox.showerror("File Baru", str(ex))

        def do_rename(self):
            p = self.selected_path()
            if not p or p == "/":
                return
            old = self.vfs.get(p).name
            new = simpledialog.askstring("Ganti Nama", "Nama baru:",
                                         initialvalue=old, parent=self)
            if not new or new == old:
                return
            try:
                was_open = self.open_path
                n = self.vfs.rename(p, new.strip())
                if was_open and (was_open == p or was_open.startswith(p + "/")):
                    self.open_path = n.path + was_open[len(p):]
                    self._set_editor_title()
                self.refresh_tree(select=n.path)
            except VFSError as ex:
                messagebox.showerror("Ganti Nama", str(ex))

        def do_delete(self):
            p = self.selected_path()
            if not p or p == "/":
                return
            n = self.vfs.get(p)
            extra = f"\n(berisi {len(n.children)} item)" if n.is_dir and n.children else ""
            if not messagebox.askyesno("Hapus", f"Hapus '{p}'?{extra}"):
                return
            try:
                self._close_editor_if_under(p)
                parent = n.parent.path
                self.vfs.delete(p)
                self.refresh_tree(select=parent)
            except VFSError as ex:
                messagebox.showerror("Hapus", str(ex))

        def do_copy(self):
            p = self.selected_path()
            if p and p != "/":
                self.clipboard = ("copy", p)
                self.status.set(f"Disalin: {p}")

        def do_cut(self):
            p = self.selected_path()
            if p and p != "/":
                self.clipboard = ("cut", p)
                self.status.set(f"Dipotong: {p}")

        def do_paste(self):
            if not self.clipboard:
                return
            mode, src = self.clipboard
            dest = self._target_dir()
            try:
                if mode == "copy":
                    n = self.vfs.copy(src, dest)
                else:
                    self._close_editor_if_under(src)
                    n = self.vfs.move(src, dest)
                    self.clipboard = None
                self.refresh_tree(select=n.path)
            except VFSError as ex:
                messagebox.showerror("Tempel", str(ex))

        def show_props(self):
            p = self.selected_path()
            if not p:
                return
            n = self.vfs.get(p)
            info = [f"Nama     : {n.name or '/'}",
                    f"Path     : {n.path}",
                    f"Jenis    : {'Folder' if n.is_dir else 'File'}",
                    f"Ukuran   : {self._fmt_size(n.size)} ({n.size} byte)",
                    f"Dibuat   : {self._fmt_time(n.created)}",
                    f"Diubah   : {self._fmt_time(n.modified)}"]
            if n.is_dir:
                files = sum(1 for _ in self._iter_nodes(n) if not _.is_dir)
                dirs = sum(1 for _ in self._iter_nodes(n) if _.is_dir)
                info.append(f"Isi      : {files} file, {dirs} folder")
            else:
                info.append(f"Baris    : {n.content.count(chr(10)) + (1 if n.content else 0)}")
            messagebox.showinfo("Properti", "\n".join(info))

        @staticmethod
        def _iter_nodes(n: Node):
            for c in n.children.values():
                yield c
                if c.is_dir:
                    yield from VFSApp._iter_nodes(c)

        def do_search(self):
            q = simpledialog.askstring("Cari",
                                       "Nama (boleh wildcard, mis. *.txt):", parent=self)
            if not q:
                return
            res = self.vfs.find(q.strip())
            if not res:
                messagebox.showinfo("Cari", "Tidak ada hasil.")
                return
            win = tk.Toplevel(self)
            win.title(f"Hasil cari: {q}  ({len(res)})")
            win.geometry("460x320")
            lb = tk.Listbox(win)
            lb.pack(fill="both", expand=True)
            for n in res:
                lb.insert("end", ("📁 " if n.is_dir else "📄 ") + n.path)

            def go(_e=None):
                s = lb.curselection()
                if s:
                    self.select_path(res[s[0]].path)
                    win.destroy()
            lb.bind("<Double-1>", go)
            ttk.Button(win, text="Pilih", command=go).pack(pady=4)

        # ------------------------------------------------------------
        # Editor
        # ------------------------------------------------------------
        def _set_editor_title(self):
            if self.open_path:
                star = " *" if self.editor_dirty else ""
                self.editor_title.config(text=f"{self.open_path}{star}")
            else:
                self.editor_title.config(text="(tidak ada file dibuka)")

        def _confirm_discard_editor(self) -> bool:
            if not self.editor_dirty:
                return True
            r = messagebox.askyesnocancel(
                "Perubahan belum disimpan",
                f"Simpan perubahan pada {self.open_path}?")
            if r is None:
                return False
            if r:
                self.save_editor()
            return True

        def open_in_editor(self, path: str):
            if self.open_path == path:
                return
            if not self._confirm_discard_editor():
                return
            try:
                content = self.vfs.read_file(path)
            except VFSError as ex:
                messagebox.showerror("Buka", str(ex))
                return
            self.text.config(state="normal")
            self.text.delete("1.0", "end")
            self.text.insert("1.0", content)
            self.text.edit_reset()
            self.text.edit_modified(False)
            self.open_path = path
            self.editor_dirty = False
            self._set_editor_title()
            self.text.focus_set()

        def _on_text_modified(self, _e=None):
            if self.text.edit_modified():
                if self.open_path:
                    self.editor_dirty = True
                    self._set_editor_title()
                self.text.edit_modified(False)

        def save_editor(self):
            if not self.open_path:
                return
            try:
                content = self.text.get("1.0", "end-1c")
                self.vfs.write_file(self.open_path, content)
                self.editor_dirty = False
                self._set_editor_title()
                self.refresh_tree()
                self.status.set(f"Tersimpan: {self.open_path}")
            except VFSError as ex:
                messagebox.showerror("Simpan File", str(ex))

        def _clear_editor(self):
            self.text.config(state="normal")
            self.text.delete("1.0", "end")
            self.text.config(state="disabled")
            self.open_path = None
            self.editor_dirty = False
            self._set_editor_title()

        def _close_editor_if_under(self, path: str):
            if self.open_path and (self.open_path == path
                                   or self.open_path.startswith(path.rstrip("/") + "/")):
                self.editor_dirty = False
                self._clear_editor()

        # ------------------------------------------------------------
        # Simpan / muat VFS, impor / ekspor
        # ------------------------------------------------------------
        def new_vfs(self):
            if not self._confirm_quit_vfs():
                return
            self.vfs = VFS()
            self.vfs_file = None
            self._clear_editor()
            self.refresh_tree()

        def open_vfs(self):
            if not self._confirm_quit_vfs():
                return
            fn = filedialog.askopenfilename(
                title="Buka VFS",
                filetypes=[("VFS JSON", "*.vfs.json *.json"), ("Semua", "*.*")])
            if not fn:
                return
            try:
                v = VFS()
                v.load(fn)
            except Exception as ex:
                messagebox.showerror("Buka VFS", f"Gagal membuka: {ex}")
                return
            self.vfs = v
            self.vfs_file = fn
            self._clear_editor()
            self.refresh_tree()
            self.status.set(f"Dimuat: {fn}")

        def save_vfs(self):
            if self.editor_dirty:
                self.save_editor()
            if not self.vfs_file:
                return self.save_vfs_as()
            try:
                self.vfs.save(self.vfs_file)
                self.status.set(f"VFS disimpan: {self.vfs_file}")
            except Exception as ex:
                messagebox.showerror("Simpan VFS", str(ex))

        def save_vfs_as(self):
            fn = filedialog.asksaveasfilename(
                title="Simpan VFS", defaultextension=".vfs.json",
                filetypes=[("VFS JSON", "*.vfs.json"), ("JSON", "*.json")])
            if not fn:
                return
            self.vfs_file = fn
            self.save_vfs()

        def _confirm_quit_vfs(self) -> bool:
            if self.editor_dirty and not self._confirm_discard_editor():
                return False
            if self.vfs.dirty:
                r = messagebox.askyesnocancel(
                    "Belum disimpan", "VFS ada perubahan yang belum disimpan. Simpan?")
                if r is None:
                    return False
                if r:
                    self.save_vfs()
                    if self.vfs.dirty:      # batal di dialog simpan
                        return False
            return True

        def import_file(self):
            fns = filedialog.askopenfilenames(title="Impor file teks dari disk")
            if not fns:
                return
            dest = self._target_dir()
            errs = []
            for fn in fns:
                try:
                    self.vfs.import_from_disk(fn, dest)
                except VFSError as ex:
                    errs.append(f"{os.path.basename(fn)}: {ex}")
            self.refresh_tree()
            if errs:
                messagebox.showwarning("Impor", "\n".join(errs))

        def import_folder(self):
            d = filedialog.askdirectory(title="Impor folder dari disk")
            if not d:
                return
            try:
                n = self.vfs.import_from_disk(d, self._target_dir())
                self.refresh_tree(select=n.path)
                self.status.set("Folder diimpor (file biner dilewati).")
            except VFSError as ex:
                messagebox.showerror("Impor", str(ex))

        def export_selected(self):
            p = self.selected_path() or "/"
            d = filedialog.askdirectory(title=f"Ekspor '{p}' ke folder...")
            if not d:
                return
            try:
                self.vfs.export_to_disk(p, d)
                messagebox.showinfo("Ekspor", f"Berhasil diekspor ke:\n{d}")
            except Exception as ex:
                messagebox.showerror("Ekspor", str(ex))

        # ------------------------------------------------------------
        # Lain-lain
        # ------------------------------------------------------------
        def _update_status(self):
            c = self.vfs.count()
            where = os.path.basename(self.vfs_file) if self.vfs_file else "(belum disimpan)"
            clip = ""
            if self.clipboard:
                clip = f"  |  Clipboard: {self.clipboard[0]} {self.clipboard[1]}"
            self.status.set(f"{c['files']} file, {c['dirs']} folder, "
                            f"{self._fmt_size(c['bytes'])}  |  {where}{clip}")

        def _seed_demo(self):
            v = self.vfs
            v.makedirs("/dokumen/laporan")
            v.makedirs("/proyek/src")
            v.create_file("/", "README.txt",
                          "Selamat datang di Virtual File System!\n\n"
                          "- Klik dua kali file untuk mengedit.\n"
                          "- Klik kanan untuk menu.\n"
                          "- Seret item ke folder lain untuk memindahkan.\n"
                          "- Ctrl+S untuk menyimpan VFS ke file JSON.\n")
            v.create_file("/dokumen", "catatan.txt", "Catatan pertama.\n")
            v.create_file("/proyek/src", "main.py", "print('Halo dari VFS')\n")
            v.dirty = False

        def on_close(self):
            if self._confirm_quit_vfs():
                self.destroy()

    VFSApp().mainloop()


if __name__ == "__main__":
    run_gui()

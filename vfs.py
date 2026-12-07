#!/usr/bin/env python3
"""
vfs.py - Inti Virtual File System (tanpa GUI)
==============================================
Sistem file virtual di memori dengan path gaya POSIX ('/a/b.txt'),
bisa disimpan/dimuat dari satu file JSON (.vfs.json), plus impor/ekspor
dari/ke disk asli.

Contoh pemakaian:

    from vfs import VFS
    v = VFS()
    v.makedirs("/dokumen/laporan")
    v.create_file("/dokumen", "a.txt", "halo")
    print(v.read_file("/dokumen/a.txt"))
    v.save("data.vfs.json")

GUI-nya ada di vfs_gui.py (butuh file ini di folder yang sama).
"""

import json
import os
import posixpath
import time
import fnmatch
from typing import Dict, List, Optional, Union


# ======================================================================
#  BAGIAN 1: INTI VFS (tanpa GUI, bisa dipakai/diuji sendiri)
# ======================================================================

class VFSError(Exception):
    """Error umum untuk operasi VFS."""


class Node:
    """Satu entri di VFS: file atau direktori."""

    def __init__(self, name: str, is_dir: bool, parent: Optional["Node"] = None):
        self.name = name
        self.is_dir = is_dir
        self.parent = parent
        self.content: str = ""                      # untuk file
        self.children: Dict[str, "Node"] = {}       # untuk direktori
        now = time.time()
        self.created = now
        self.modified = now

    # ---- util ----
    @property
    def path(self) -> str:
        if self.parent is None:
            return "/"
        parts = []
        n: Optional[Node] = self
        while n is not None and n.parent is not None:
            parts.append(n.name)
            n = n.parent
        return "/" + "/".join(reversed(parts))

    @property
    def size(self) -> int:
        if self.is_dir:
            return sum(c.size for c in self.children.values())
        return len(self.content.encode("utf-8"))

    def to_dict(self) -> dict:
        d = {
            "name": self.name,
            "is_dir": self.is_dir,
            "created": self.created,
            "modified": self.modified,
        }
        if self.is_dir:
            d["children"] = [c.to_dict() for c in self.children.values()]
        else:
            d["content"] = self.content
        return d

    @staticmethod
    def from_dict(d: dict, parent: Optional["Node"] = None) -> "Node":
        n = Node(d["name"], d["is_dir"], parent)
        n.created = d.get("created", time.time())
        n.modified = d.get("modified", n.created)
        if n.is_dir:
            for cd in d.get("children", []):
                child = Node.from_dict(cd, n)
                n.children[child.name] = child
        else:
            n.content = d.get("content", "")
        return n


class VFS:
    """Virtual File System in-memory dengan path bergaya POSIX ('/a/b.txt')."""

    INVALID_CHARS = "/\0"

    def __init__(self):
        self.root = Node("", True, None)
        self.dirty = False   # ada perubahan yang belum disimpan?

    # ---------------- path helpers ----------------
    @staticmethod
    def normalize(path: str) -> str:
        if not path:
            raise VFSError("Path kosong.")
        if not path.startswith("/"):
            path = "/" + path
        p = posixpath.normpath(path)
        # normpath mempertahankan '//' di awal; rapikan
        if p.startswith("//"):
            p = "/" + p.lstrip("/")
        return p

    def _validate_name(self, name: str):
        if not name or name in (".", ".."):
            raise VFSError("Nama tidak valid.")
        if any(ch in name for ch in self.INVALID_CHARS):
            raise VFSError("Nama tidak boleh mengandung '/'.")

    def get(self, path: str) -> Node:
        path = self.normalize(path)
        node = self.root
        if path == "/":
            return node
        for part in path.strip("/").split("/"):
            if not node.is_dir or part not in node.children:
                raise VFSError(f"Tidak ditemukan: {path}")
            node = node.children[part]
        return node

    def exists(self, path: str) -> bool:
        try:
            self.get(path)
            return True
        except VFSError:
            return False

    def _touch(self, node: Optional[Node]):
        now = time.time()
        while node is not None:
            node.modified = now
            node = node.parent
        self.dirty = True

    def _get_dir(self, path: str) -> Node:
        n = self.get(path)
        if not n.is_dir:
            raise VFSError(f"Bukan direktori: {path}")
        return n

    def _unique_name(self, parent: Node, name: str) -> str:
        """Hasilkan nama unik di dalam parent: 'a.txt' -> 'a (2).txt'."""
        if name not in parent.children:
            return name
        base, ext = posixpath.splitext(name)
        i = 2
        while f"{base} ({i}){ext}" in parent.children:
            i += 1
        return f"{base} ({i}){ext}"

    # ---------------- operasi dasar ----------------
    def mkdir(self, parent_path: str, name: str) -> Node:
        self._validate_name(name)
        parent = self._get_dir(parent_path)
        if name in parent.children:
            raise VFSError(f"'{name}' sudah ada di {parent.path}")
        n = Node(name, True, parent)
        parent.children[name] = n
        self._touch(parent)
        return n

    def makedirs(self, path: str) -> Node:
        """Seperti `mkdir -p`."""
        path = self.normalize(path)
        node = self.root
        for part in [p for p in path.split("/") if p]:
            self._validate_name(part)
            if part in node.children:
                node = node.children[part]
                if not node.is_dir:
                    raise VFSError(f"'{node.path}' adalah file, bukan direktori.")
            else:
                child = Node(part, True, node)
                node.children[part] = child
                self._touch(node)
                node = child
        return node

    def create_file(self, parent_path: str, name: str, content: str = "") -> Node:
        self._validate_name(name)
        parent = self._get_dir(parent_path)
        if name in parent.children:
            raise VFSError(f"'{name}' sudah ada di {parent.path}")
        n = Node(name, False, parent)
        n.content = content
        parent.children[name] = n
        self._touch(parent)
        return n

    def write_file(self, path: str, content: str) -> Node:
        n = self.get(path)
        if n.is_dir:
            raise VFSError("Tidak bisa menulis ke direktori.")
        n.content = content
        self._touch(n)
        return n

    def read_file(self, path: str) -> str:
        n = self.get(path)
        if n.is_dir:
            raise VFSError("Tidak bisa membaca direktori sebagai file.")
        return n.content

    def listdir(self, path: str = "/") -> List[Node]:
        d = self._get_dir(path)
        return sorted(d.children.values(), key=lambda n: (not n.is_dir, n.name.lower()))

    def delete(self, path: str):
        n = self.get(path)
        if n.parent is None:
            raise VFSError("Root tidak bisa dihapus.")
        parent = n.parent
        del parent.children[n.name]
        n.parent = None
        self._touch(parent)

    def rename(self, path: str, new_name: str) -> Node:
        self._validate_name(new_name)
        n = self.get(path)
        if n.parent is None:
            raise VFSError("Root tidak bisa diganti namanya.")
        if new_name == n.name:
            return n
        if new_name in n.parent.children:
            raise VFSError(f"'{new_name}' sudah ada.")
        parent = n.parent
        del parent.children[n.name]
        n.name = new_name
        parent.children[new_name] = n
        self._touch(n)
        return n

    def _is_ancestor(self, anc: Node, node: Node) -> bool:
        n: Optional[Node] = node
        while n is not None:
            if n is anc:
                return True
            n = n.parent
        return False

    def move(self, src_path: str, dest_dir_path: str) -> Node:
        src = self.get(src_path)
        dest = self._get_dir(dest_dir_path)
        if src.parent is None:
            raise VFSError("Root tidak bisa dipindahkan.")
        if self._is_ancestor(src, dest):
            raise VFSError("Tidak bisa memindahkan folder ke dalam dirinya sendiri.")
        if src.parent is dest:
            return src
        if src.name in dest.children:
            raise VFSError(f"'{src.name}' sudah ada di {dest.path}")
        old_parent = src.parent
        del old_parent.children[src.name]
        src.parent = dest
        dest.children[src.name] = src
        self._touch(old_parent)
        self._touch(dest)
        return src

    def copy(self, src_path: str, dest_dir_path: str) -> Node:
        src = self.get(src_path)
        dest = self._get_dir(dest_dir_path)
        if src.parent is None:
            raise VFSError("Root tidak bisa disalin.")
        if src.is_dir and self._is_ancestor(src, dest):
            raise VFSError("Tidak bisa menyalin folder ke dalam dirinya sendiri.")
        new_name = self._unique_name(dest, src.name)
        clone = Node.from_dict(src.to_dict(), dest)
        clone.name = new_name
        now = time.time()
        clone.created = clone.modified = now
        dest.children[new_name] = clone
        self._touch(dest)
        return clone

    # ---------------- pencarian ----------------
    def find(self, pattern: str, start: str = "/") -> List[Node]:
        """Cari nama yang cocok dengan pola wildcard (case-insensitive)."""
        pattern = pattern.lower()
        if not any(c in pattern for c in "*?["):
            pattern = f"*{pattern}*"
        results: List[Node] = []

        def walk(n: Node):
            for c in n.children.values():
                if fnmatch.fnmatch(c.name.lower(), pattern):
                    results.append(c)
                if c.is_dir:
                    walk(c)

        walk(self._get_dir(start))
        return sorted(results, key=lambda n: n.path.lower())

    def count(self) -> Dict[str, int]:
        files = dirs = 0
        stack = [self.root]
        while stack:
            n = stack.pop()
            for c in n.children.values():
                if c.is_dir:
                    dirs += 1
                    stack.append(c)
                else:
                    files += 1
        return {"files": files, "dirs": dirs, "bytes": self.root.size}

    # ---------------- persistensi ----------------
    def save(self, filename: str):
        with open(filename, "w", encoding="utf-8") as f:
            json.dump({"version": 1, "root": self.root.to_dict()}, f,
                      ensure_ascii=False, indent=2)
        self.dirty = False

    def load(self, filename: str):
        with open(filename, "r", encoding="utf-8") as f:
            data = json.load(f)
        if "root" not in data:
            raise VFSError("File VFS tidak valid.")
        self.root = Node.from_dict(data["root"], None)
        self.root.name = ""
        self.dirty = False

    # ---------------- impor / ekspor disk asli ----------------
    def import_from_disk(self, real_path: str, dest_dir_path: str = "/") -> Node:
        """Impor file/folder dari disk asli. File non-teks diabaikan (dilewati)."""
        dest = self._get_dir(dest_dir_path)
        name = self._unique_name(dest, os.path.basename(real_path.rstrip(os.sep)))

        def _import(rp: str, parent: Node, nm: str) -> Optional[Node]:
            if os.path.isdir(rp):
                d = Node(nm, True, parent)
                parent.children[nm] = d
                for entry in sorted(os.listdir(rp)):
                    _import(os.path.join(rp, entry), d, entry)
                return d
            try:
                with open(rp, "r", encoding="utf-8") as f:
                    text = f.read()
            except (UnicodeDecodeError, OSError):
                return None  # lewati file biner / tak terbaca
            fnode = Node(nm, False, parent)
            fnode.content = text
            parent.children[nm] = fnode
            return fnode

        node = _import(real_path, dest, name)
        if node is None:
            raise VFSError("File bukan teks UTF-8 sehingga tidak bisa diimpor.")
        self._touch(dest)
        return node

    def export_to_disk(self, path: str, real_dest_dir: str):
        n = self.get(path)
        if not os.path.isdir(real_dest_dir):
            raise VFSError("Folder tujuan di disk tidak ada.")

        def _export(node: Node, target_dir: str):
            target = os.path.join(target_dir, node.name or "root")
            if node.is_dir:
                os.makedirs(target, exist_ok=True)
                for c in node.children.values():
                    _export(c, target)
            else:
                with open(target, "w", encoding="utf-8") as f:
                    f.write(node.content)

        _export(n, real_dest_dir)

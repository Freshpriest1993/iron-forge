"""Local project boundaries shared by the indexer and Windows transaction writer."""
from contextlib import ExitStack, contextmanager
import ctypes
from ctypes import wintypes
import os
import ntpath
from pathlib import Path, PureWindowsPath
import stat


STATE = ".rotworks"
SKIP = {STATE, ".git", ".venv", ".work", "__pycache__", ".hg", ".svn"}
TEXT = {".txt", ".gui", ".gfx", ".asset", ".mod", ".yml", ".lua", ".csv"}
MAX_SOURCE = 8 * 1024 * 1024


def reparse(path):
    info = path.lstat()
    return stat.S_ISLNK(info.st_mode) or bool(
        getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT)


def relative_parts(name):
    path = PureWindowsPath(name)
    if not path.parts or path.anchor or any(
        part in (".", "..") or part.rstrip(" .") != part or ":" in part
        or any(ord(c) < 32 or c in '<>"|?*' for c in part)
        or (ntpath.isreserved(part) if hasattr(ntpath, "isreserved") else PureWindowsPath(part).is_reserved()) for part in path.parts
    ):
        raise ValueError(f"Unsafe project-relative path: {name}")
    return path.parts


def project_root(folder):
    path = Path(folder).absolute()
    if ".." in path.parts or path.drive.startswith("\\\\"):
        raise ValueError("Select a local project directory.")
    for entry in (*reversed(path.parents), path):
        if reparse(entry):
            raise ValueError(f"Linked project directory: {entry}")
    if not path.is_dir():
        raise ValueError("Select a project directory.")
    return path


def checked(root, name, *, internal=False):
    parts = relative_parts(name)
    if any(p.casefold() in SKIP for p in parts) and not (
        internal and parts[0] == STATE and all(p.casefold() not in SKIP for p in parts[1:])
    ):
        raise ValueError("Reserved project path.")
    path = project_root(root)
    for part in parts:
        path /= part
        if os.path.lexists(path) and reparse(path):
            raise ValueError(f"Linked path is outside the supported project boundary: {name}")
    return path


def read_source(root, name):
    path = checked(root, name)
    if not path.is_file() or path.suffix.lower() not in TEXT:
        raise ValueError("Select an indexed text source.")
    with path.open("rb") as stream:
        data = stream.read(MAX_SOURCE + 1)
    if len(data) > MAX_SOURCE:
        raise ValueError("Text inspection limit is 8 MiB per file.")
    return data


def source_text(data):
    import codecs
    for mark, codec in ((codecs.BOM_UTF32_LE, "utf-32"), (codecs.BOM_UTF32_BE, "utf-32"),
                        (codecs.BOM_UTF16_LE, "utf-16"), (codecs.BOM_UTF16_BE, "utf-16")):
        if data.startswith(mark):
            return data.decode(codec)
    if b"\x00" in data:
        raise ValueError("Unmarked text contains NUL bytes. Verify its encoding.")
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("cp1252")


@contextmanager
def windows_handle(path, *, lock=False):
    """Open the entry itself. Deny directory renames and write access during a commit."""
    if os.name != "nt":
        raise ValueError("Repair writes require the Windows filesystem guard.")
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    create = kernel.CreateFileW
    create.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p,
                       wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
    create.restype = wintypes.HANDLE
    # OPEN_REPARSE_POINT prevents a last-component link from redirecting this open.
    access, share, disposition = (0x80000000, 0, 4) if lock else (0x80, 1, 3)
    handle = create(str(path), access, share, None, disposition, 0x02200000, None)
    if handle == ctypes.c_void_p(-1).value:
        raise OSError(ctypes.get_last_error(), f"Cannot lock {path} for repair.")
    try:
        if not lock and reparse(path):
            raise ValueError(f"Linked directory: {path}")
        yield
    finally:
        kernel.CloseHandle.argtypes = [wintypes.HANDLE]
        kernel.CloseHandle(handle)


@contextmanager
def pinned(folder):
    """Hold every ancestor until the backup, replacement and validation finish."""
    with ExitStack() as stack:
        for directory in (*reversed(folder.parents), folder):
            stack.enter_context(windows_handle(directory))
        yield

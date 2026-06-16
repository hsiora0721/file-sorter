import tkinter as tk
from tkinter import ttk, filedialog, simpledialog, messagebox
import os
import json
import sys
import subprocess
import shutil
import threading
import time
import queue
import zipfile
from collections import OrderedDict

APP_BUILD = "thumb-preview-2026-05-17"

# ── 文件类型图标 ──
FILE_ICONS = {
    "📝": {".txt", ".md", ".json", ".xml", ".yml", ".yaml", ".toml",
           ".ini", ".cfg", ".conf", ".log", ".csv", ".py", ".js", ".ts",
           ".jsx", ".tsx", ".html", ".css", ".vue", ".java", ".c", ".cpp",
           ".h", ".hpp", ".rs", ".go", ".lua", ".sql", ".rb", ".php",
           ".swift", ".kt", ".gradle", ".properties", ".env", ".gitignore",
           ".dockerfile", ".bat", ".ps1", ".sh", ".bash", ".zsh"},
    "🖼️": {".png", ".jpg", ".jpeg", ".gif", ".bmp", ".ico", ".webp", ".svg"},
    "🎵": {".mp3", ".wav", ".flac", ".aac", ".ogg", ".wma", ".m4a"},
    "🎬": {".mp4", ".avi", ".mkv", ".mov", ".wmv", ".flv", ".webm"},
    "📕": {".pdf"},
    "📊": {".xls", ".xlsx", ".ods", ".csv"},
    "📽️": {".ppt", ".pptx", ".odp"},
    "📘": {".doc", ".docx", ".odt"},
    "📦": {".zip", ".rar", ".7z", ".tar", ".gz", ".bz2", ".xz", ".zst"},
    "⚙️": {".exe", ".dll", ".msi", ".bin", ".apk"},
}

def get_file_icon(name):
    ext = os.path.splitext(name)[1].lower()
    for icon, exts in FILE_ICONS.items():
        if ext in exts:
            return icon
    return "📄"

def truncate_name(name, max_chars=12):
    if len(name) <= max_chars:
        return name
    return name[:max_chars-2] + "…"

RESIZE_MARGIN = 6
MIN_CARD_W = 80
MIN_CARD_H = 50
DEFAULT_CARD_W = 160
DEFAULT_CARD_H = 75
CARD_GAP = 8
THUMB_CACHE_LIMIT = 500
THUMB_RESULT_BATCH = 24
THUMB_WORKER_IDLE_TIMEOUT = 3.0
FAST_THUMB_INLINE_MAX_BYTES = 8 * 1024 * 1024
PREVIEW_ITEM_W = 132
PREVIEW_ITEM_H = 150
PREVIEW_NAME_H = 30
THUMB_FAILED = object()

RAW_IMG_EXTS = {".raw", ".dng", ".cr2", ".cr3", ".nef", ".arw", ".orf",
                ".rw2", ".raf", ".sr2", ".pef"}
IMG_EXTS = {".png", ".jpg", ".jpeg", ".jpe", ".jfif", ".gif", ".bmp",
            ".ico", ".webp", ".svg", ".tiff", ".tif", ".psd", ".xcf",
            ".heic", ".heif", ".avif", ".tga", ".ppm", ".pgm", ".pnm"} | RAW_IMG_EXTS
FAST_IMG_EXTS = {".png", ".jpg", ".jpeg", ".jpe", ".jfif", ".gif", ".bmp",
                 ".ico", ".webp", ".tiff", ".tif", ".tga", ".ppm", ".pgm",
                 ".pnm"}
VID_EXTS = {".mp4", ".avi", ".mkv", ".mov", ".wmv", ".flv", ".webm", ".m4v",
            ".mts", ".m2ts", ".ts", ".mpg", ".mpeg", ".3gp", ".ogv"}
PDF_EXTS = {".pdf"}
DOC_EXTS = {".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx", ".odt", ".ods", ".odp"}
OOXML_EXTS = {".docx", ".xlsx", ".pptx"}
ODF_EXTS = {".odt", ".ods", ".odp"}
SHELL_THUMB_EXTS = IMG_EXTS | PDF_EXTS | VID_EXTS | DOC_EXTS
THUMBNAIL_EXTS = SHELL_THUMB_EXTS
TEXT_FILTER_EXTS = FILE_ICONS["📝"]
DOC_FILTER_EXTS = DOC_EXTS | PDF_EXTS | TEXT_FILTER_EXTS
AUDIO_EXTS = FILE_ICONS["🎵"]
FILTER_LABELS = {
    "all": "全部",
    "folders": "文件夹",
    "images": "图片",
    "videos": "视频",
    "docs": "文档",
    "audio": "音频",
}
CONFLICT_LABELS = {
    "ask": "每次询问",
    "rename": "自动重命名",
    "skip": "跳过",
    "overwrite": "覆盖",
}

# emoji -> PhotoImage cache
_emoji_cache = {}
def get_emoji_image(emoji, size):
    """将 emoji 渲染为 PIL Image，用于 Canvas create_image"""
    key = (emoji, size)
    if key in _emoji_cache:
        return _emoji_cache[key]
    try:
        from PIL import Image, ImageDraw, ImageFont
        # 尝试加载 Segoe UI Emoji 字体
        font = None
        for fp in [
            "C:/Windows/Fonts/seguiemj.ttf",
            "/usr/share/fonts/truetype/noto/NotoEmoji-Regular.ttf",
        ]:
            if os.path.exists(fp):
                font = ImageFont.truetype(fp, size)
                break
        if font is None:
            font = ImageFont.load_default()
        bbox = font.getbbox(emoji)
        if bbox:
            iw, ih = bbox[2]-bbox[0]+8, bbox[3]-bbox[1]+8
        else:
            iw = ih = size
            bbox = (0, 0, 0, 0)
        img = Image.new("RGBA", (iw, ih), (0, 0, 0, 0))
        draw = ImageDraw.Draw(img)
        draw.text((4-bbox[0], 4-bbox[1]), emoji, font=font, fill=(0, 0, 0))
        from PIL import ImageTk
        photo = ImageTk.PhotoImage(img)
        _emoji_cache[key] = photo
        return photo
    except:
        return None

def _fit_thumbnail(img, max_w, max_h):
    from PIL import Image

    img.thumbnail((max(1, int(max_w)), max(1, int(max_h))), Image.LANCZOS)
    if img.mode not in ("RGB", "RGBA"):
        img = img.convert("RGBA")
    if img.mode == "RGBA":
        bg = Image.new("RGBA", img.size, (255, 255, 255, 255))
        bg.alpha_composite(img)
        img = bg.convert("RGB")
    return img.copy()

def _register_extra_pillow_decoders():
    for module_name, register_name in (
            ("pillow_heif", "register_heif_opener"),
            ("pillow_avif", "register_avif_opener")):
        try:
            module = __import__(module_name)
            register = getattr(module, register_name, None)
            if register:
                register()
        except Exception:
            pass

def make_pillow_thumbnail(path, max_w, max_h):
    try:
        from PIL import Image, ImageOps, ImageSequence
        _register_extra_pillow_decoders()

        with Image.open(path) as img:
            try:
                img = next(ImageSequence.Iterator(img)).copy()
            except Exception:
                img = img.copy()
            try:
                img = ImageOps.exif_transpose(img)
            except Exception:
                pass
            return _fit_thumbnail(img, max_w, max_h)
    except Exception:
        return None

def make_pdf_thumbnail(path, max_w, max_h):
    try:
        import fitz
        from PIL import Image

        with fitz.open(path) as doc:
            if not doc.page_count:
                return None
            page = doc.load_page(0)
            rect = page.rect
            scale = min(max_w / rect.width, max_h / rect.height, 2.0)
            scale = max(scale, 0.1)
            pix = page.get_pixmap(matrix=fitz.Matrix(scale, scale),
                                  alpha=False)
            img = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
            return _fit_thumbnail(img, max_w, max_h)
    except Exception:
        return None

def make_svg_thumbnail(path, max_w, max_h):
    try:
        import fitz
        from PIL import Image

        with open(path, "rb") as f:
            data = f.read()
        with fitz.open(stream=data, filetype="svg") as doc:
            if not doc.page_count:
                return None
            page = doc.load_page(0)
            rect = page.rect
            scale = min(max_w / rect.width, max_h / rect.height, 4.0)
            scale = max(scale, 0.1)
            pix = page.get_pixmap(matrix=fitz.Matrix(scale, scale),
                                  alpha=False)
            img = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
            return _fit_thumbnail(img, max_w, max_h)
    except Exception:
        return None

def make_document_embedded_thumbnail(path, max_w, max_h):
    try:
        with zipfile.ZipFile(path) as zf:
            names = zf.namelist()
            candidates = [
                name for name in names
                if name.lower().startswith("docprops/thumbnail.")
            ]
            candidates.extend(
                name for name in names
                if name.lower() in {
                    "thumbnails/thumbnail.png",
                    "thumbnails/thumbnail.jpg",
                    "thumbnails/thumbnail.jpeg",
                }
            )
            for name in candidates:
                try:
                    from PIL import Image
                    import io

                    with zf.open(name) as f:
                        img = Image.open(io.BytesIO(f.read()))
                        img.load()
                    return _fit_thumbnail(img, max_w, max_h)
                except Exception:
                    continue
    except Exception:
        return None
    return None

def make_video_thumbnail(path, max_w, max_h):
    try:
        import cv2
        from PIL import Image

        cap = cv2.VideoCapture(path)
        if not cap.isOpened():
            return None
        try:
            frame_count = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
            if frame_count > 10:
                cap.set(cv2.CAP_PROP_POS_FRAMES, min(10, frame_count - 1))
            ok, frame = cap.read()
        finally:
            cap.release()
        if not ok or frame is None:
            return None
        frame = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        img = Image.fromarray(frame)
        return _fit_thumbnail(img, max_w, max_h)
    except Exception:
        return None

def make_imageio_thumbnail(path, max_w, max_h):
    try:
        import imageio.v3 as iio
        from PIL import Image

        frame = iio.imread(path, index=0)
        img = Image.fromarray(frame)
        return _fit_thumbnail(img, max_w, max_h)
    except Exception:
        return None

def make_windows_shell_thumbnail(path, max_w, max_h):
    if os.name != "nt":
        return None
    ps = f"""
Add-Type -TypeDefinition @"
using System;
using System.Drawing;
using System.Drawing.Imaging;
using System.Runtime.InteropServices;

[ComImport]
[InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
[Guid("bcc18b79-ba16-442f-80c4-8a59c30c463b")]
interface IShellItemImageFactory {{
    void GetImage(SIZE size, SIIGBF flags, out IntPtr phbm);
}}

[StructLayout(LayoutKind.Sequential)]
struct SIZE {{
    public int cx;
    public int cy;
}}

[Flags]
enum SIIGBF {{
    RESIZETOFIT = 0x00000000,
    BIGGERSIZEOK = 0x00000001,
    MEMORYONLY = 0x00000002,
    ICONONLY = 0x00000004,
    THUMBNAILONLY = 0x00000008,
    INCACHEONLY = 0x00000010,
}}

public static class ShellThumb {{
    [DllImport("shell32.dll", CharSet=CharSet.Unicode, PreserveSig=false)]
    static extern void SHCreateItemFromParsingName(
        [MarshalAs(UnmanagedType.LPWStr)] string pszPath,
        IntPtr pbc,
        [MarshalAs(UnmanagedType.LPStruct)] Guid riid,
        [MarshalAs(UnmanagedType.Interface)] out IShellItemImageFactory ppv);

    [DllImport("gdi32.dll")]
    static extern bool DeleteObject(IntPtr hObject);

    public static void Save(string path, string outPath, int width, int height) {{
        IShellItemImageFactory factory;
        Guid iid = new Guid("bcc18b79-ba16-442f-80c4-8a59c30c463b");
        SHCreateItemFromParsingName(path, IntPtr.Zero, iid, out factory);
        SIZE size;
        size.cx = width;
        size.cy = height;
        IntPtr hbitmap;
        factory.GetImage(size, SIIGBF.THUMBNAILONLY | SIIGBF.BIGGERSIZEOK, out hbitmap);
        try {{
            using (Bitmap bmp = Image.FromHbitmap(hbitmap)) {{
                bmp.Save(outPath, ImageFormat.Png);
            }}
        }} finally {{
            if (hbitmap != IntPtr.Zero) DeleteObject(hbitmap);
            if (factory != null) Marshal.ReleaseComObject(factory);
        }}
    }}
}}
"@ -ReferencedAssemblies System.Drawing
$path = @'
{path}
'@
$out = [System.IO.Path]::GetTempFileName() + '.png'
[ShellThumb]::Save($path, $out, {max(1, int(max_w))}, {max(1, int(max_h))})
if (Test-Path -LiteralPath $out) {{ Write-Output $out }}
"""
    tmp = None
    try:
        cp = subprocess.run(
            ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass",
             "-Command", ps],
            capture_output=True, text=True, timeout=5,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        tmp = (cp.stdout or "").strip().splitlines()[-1] if cp.stdout.strip() else None
        if not tmp or not os.path.exists(tmp):
            return None
        from PIL import Image
        with Image.open(tmp) as img:
            img.load()
            return _fit_thumbnail(img, max_w, max_h)
    except Exception:
        return None
    finally:
        if tmp:
            try:
                os.remove(tmp)
            except OSError:
                pass

def make_thumbnail_image(path, max_w, max_h):
    ext = os.path.splitext(path)[1].lower()
    makers = []
    if ext in PDF_EXTS:
        makers = [make_pdf_thumbnail, make_windows_shell_thumbnail]
    elif ext in VID_EXTS:
        makers = [make_video_thumbnail, make_imageio_thumbnail,
                  make_windows_shell_thumbnail]
    elif ext == ".svg":
        makers = [make_pillow_thumbnail, make_svg_thumbnail,
                  make_windows_shell_thumbnail]
    elif ext in OOXML_EXTS or ext in ODF_EXTS:
        makers = [make_document_embedded_thumbnail, make_windows_shell_thumbnail]
    else:
        makers = [make_pillow_thumbnail, make_imageio_thumbnail,
                  make_windows_shell_thumbnail]
    for maker in makers:
        img = maker(path, max_w, max_h)
        if img is not None:
            return img
    return None

def make_image_thumbnail(path, max_w, max_h):
    img = make_thumbnail_image(path, max_w, max_h)
    if img is None:
        return None
    try:
        from PIL import ImageTk
        return ImageTk.PhotoImage(img)
    except Exception:
        return None

def safe_scandir(path):
    dirs, files = [], []
    with os.scandir(path) as entries:
        for entry in entries:
            try:
                is_dir = entry.is_dir(follow_symlinks=False)
            except OSError:
                is_dir = False
            (dirs if is_dir else files).append(entry.name)
    return dirs, files

def list_drives():
    return [f"{d}:\\" for d in "ABCDEFGHIJKLMNOPQRSTUVWXYZ" if os.path.exists(f"{d}:\\")]

def sort_names(path, names, sort_by="name", ascending=True):
    reverse = not ascending
    if sort_by == "name":
        names.sort(key=str.lower, reverse=reverse)
    elif sort_by == "date":
        def date_key(name):
            try:
                return os.stat(os.path.join(path, name)).st_mtime
            except OSError:
                return 0
        names.sort(key=date_key, reverse=reverse)
    elif sort_by == "type":
        names.sort(key=lambda name: (os.path.splitext(name)[1].lower(), name.lower()),
                   reverse=reverse)
    elif sort_by == "size":
        def size_key(name):
            try:
                return os.stat(os.path.join(path, name)).st_size
            except OSError:
                return 0
        names.sort(key=size_key, reverse=reverse)
    return names

def display_icon_name(text):
    if text.startswith("📁") or text.startswith("📄"):
        return text[2:]
    return text

def unique_dest_path(dst_dir, name):
    dest = os.path.join(dst_dir, name)
    if not os.path.exists(dest):
        return dest
    base, ext = os.path.splitext(name)
    i = 1
    while True:
        suffix = "_副本" if i == 1 else f"_副本{i}"
        candidate = os.path.join(dst_dir, f"{base}{suffix}{ext}")
        if not os.path.exists(candidate):
            return candidate
        i += 1

def open_with_dialog(path):
    if not path:
        return False
    try:
        subprocess.Popen(
            ["rundll32.exe", "shell32.dll,OpenAs_RunDLL", os.path.normpath(path)],
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return True
    except Exception:
        return False

def show_windows_properties(path):
    if not path:
        return False
    try:
        import ctypes

        SEE_MASK_INVOKEIDLIST = 0x0000000C
        SW_SHOWNORMAL = 1

        class SHELLEXECUTEINFO(ctypes.Structure):
            _fields_ = [
                ("cbSize", ctypes.c_ulong),
                ("fMask", ctypes.c_ulong),
                ("hwnd", ctypes.c_void_p),
                ("lpVerb", ctypes.c_wchar_p),
                ("lpFile", ctypes.c_wchar_p),
                ("lpParameters", ctypes.c_wchar_p),
                ("lpDirectory", ctypes.c_wchar_p),
                ("nShow", ctypes.c_int),
                ("hInstApp", ctypes.c_void_p),
                ("lpIDList", ctypes.c_void_p),
                ("lpClass", ctypes.c_wchar_p),
                ("hkeyClass", ctypes.c_void_p),
                ("dwHotKey", ctypes.c_ulong),
                ("hIcon", ctypes.c_void_p),
                ("hProcess", ctypes.c_void_p),
            ]

        info = SHELLEXECUTEINFO()
        info.cbSize = ctypes.sizeof(SHELLEXECUTEINFO)
        info.fMask = SEE_MASK_INVOKEIDLIST
        info.hwnd = None
        info.lpVerb = "properties"
        info.lpFile = os.path.normpath(path)
        info.lpParameters = None
        info.lpDirectory = None
        info.nShow = SW_SHOWNORMAL
        return bool(ctypes.windll.shell32.ShellExecuteExW(ctypes.byref(info)))
    except Exception:
        return False

def app_base_dir():
    return os.path.dirname(sys.executable) if getattr(sys, "frozen", False) else os.path.dirname(__file__)

class TransferCancelled(Exception):
    pass

def _check_transfer_cancel(cancel_event):
    if cancel_event is not None and cancel_event.is_set():
        raise TransferCancelled()

def remove_path_best_effort(path):
    if not path or not os.path.exists(path):
        return True
    for _ in range(3):
        try:
            if os.path.isdir(path) and not os.path.islink(path):
                shutil.rmtree(path)
            else:
                try:
                    os.chmod(path, 0o666)
                except OSError:
                    pass
                os.remove(path)
            return True
        except PermissionError:
            time.sleep(0.15)
        except OSError:
            break
    return not os.path.exists(path)

def copy_file_cancellable(src, dest, cancel_event=None, chunk_size=4 * 1024 * 1024):
    _check_transfer_cancel(cancel_event)
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    try:
        with open(src, "rb") as rf, open(dest, "wb") as wf:
            while True:
                _check_transfer_cancel(cancel_event)
                chunk = rf.read(chunk_size)
                if not chunk:
                    break
                wf.write(chunk)
        shutil.copymode(src, dest, follow_symlinks=False)
    except Exception:
        remove_path_best_effort(dest)
        raise

def copy_path_cancellable(src, dest, cancel_event=None):
    _check_transfer_cancel(cancel_event)
    if os.path.isdir(src) and not os.path.islink(src):
        if os.path.exists(dest):
            raise FileExistsError(dest)
        os.makedirs(dest)
        try:
            with os.scandir(src) as entries:
                for entry in entries:
                    _check_transfer_cancel(cancel_event)
                    copy_path_cancellable(entry.path, os.path.join(dest, entry.name), cancel_event)
            shutil.copystat(src, dest, follow_symlinks=False)
        except Exception:
            try:
                shutil.rmtree(dest, ignore_errors=True)
            except OSError:
                pass
            raise
    elif os.path.islink(src):
        try:
            os.symlink(os.readlink(src), dest)
        except (OSError, NotImplementedError):
            copy_file_cancellable(src, dest, cancel_event)
    else:
        copy_file_cancellable(src, dest, cancel_event)

def move_path_cancellable(src, dest, cancel_event=None):
    _check_transfer_cancel(cancel_event)
    try:
        os.rename(src, dest)
        return
    except OSError:
        pass
    copy_path_cancellable(src, dest, cancel_event)
    _check_transfer_cancel(cancel_event)
    try:
        if not remove_path_best_effort(src):
            raise PermissionError(src)
    except Exception:
        remove_path_best_effort(dest)
        raise

def send_to_recycle_bin(path):
    if not path or not os.path.exists(path):
        return False
    if os.name != "nt":
        return False
    try:
        import ctypes

        class SHFILEOPSTRUCTW(ctypes.Structure):
            _fields_ = [
                ("hwnd", ctypes.c_void_p),
                ("wFunc", ctypes.c_uint),
                ("pFrom", ctypes.c_wchar_p),
                ("pTo", ctypes.c_wchar_p),
                ("fFlags", ctypes.c_ushort),
                ("fAnyOperationsAborted", ctypes.c_bool),
                ("hNameMappings", ctypes.c_void_p),
                ("lpszProgressTitle", ctypes.c_wchar_p),
            ]

        FO_DELETE = 3
        FOF_ALLOWUNDO = 0x0040
        FOF_NOCONFIRMATION = 0x0010
        FOF_SILENT = 0x0004
        op = SHFILEOPSTRUCTW()
        op.wFunc = FO_DELETE
        op.pFrom = os.path.normpath(path) + "\0\0"
        op.fFlags = FOF_ALLOWUNDO | FOF_NOCONFIRMATION | FOF_SILENT
        return ctypes.windll.shell32.SHFileOperationW(ctypes.byref(op)) == 0 and not op.fAnyOperationsAborted
    except Exception:
        return False

def normalize_folder_list(paths, must_exist=True):
    result = []
    seen = set()
    for path in paths or []:
        if not isinstance(path, str) or not path.strip():
            continue
        folder = os.path.normpath(path)
        norm_key = os.path.normcase(folder)
        if norm_key in seen:
            continue
        if must_exist and not os.path.isdir(folder):
            continue
        seen.add(norm_key)
        result.append(folder)
    return result

def format_size(size):
    value = float(size)
    for unit in ("B", "KB", "MB", "GB"):
        if value < 1024:
            return f"{value:.1f} {unit}"
        value /= 1024
    return f"{value:.1f} TB"

def file_info(path):
    stat = os.stat(path)
    modified = time.strftime("%Y-%m-%d %H:%M", time.localtime(stat.st_mtime))
    return modified, format_size(stat.st_size)

THEMES = {
    "white": {"bg": "white", "panel": "#f0f0f0", "path": "#e0e0e0",
              "list": "white", "fg": "black", "sel": "#e8f0fe",
              "mid_bg": "white", "tb_bg": "#e8e8e8"},
    "gray":  {"bg": "#e8e8e8", "panel": "#d0d0d0", "path": "#c0c0c0",
              "list": "#e0e0e0", "fg": "black", "sel": "#c8d8e8",
              "mid_bg": "#e0e0e0", "tb_bg": "#d0d0d0"},
    "black": {"bg": "#1e1e1e", "panel": "#2d2d2d", "path": "#383838",
              "list": "#252525", "fg": "#e0e0e0", "sel": "#264f78",
              "mid_bg": "#252525", "tb_bg": "#383838"},
}


# ────────── 自定义多选文件夹对话框 ──────────

class AddFoldersDialog(tk.Toplevel):
    """多选文件夹对话框，上方显示左侧当前目录的子文件夹"""

    def __init__(self, parent, existing_folders, current_path):
        super().__init__(parent)
        self.title("选择目标文件夹")
        self.geometry("560x480")
        self.minsize(400, 350)
        self.transient(parent)
        self.grab_set()

        self.result = None

        # ── 当前目录子文件夹快速选择（固定高度，不抢空间） ──
        path_label = ttk.Label(self, text=f"当前目录: {current_path}")
        path_label.pack(fill=tk.X, padx=10, pady=(10, 0))

        ttk.Label(self, text="当前目录子文件夹（多选后点 >> 添加）：").pack(
            fill=tk.X, padx=10, pady=(8, 2))

        top_frame = ttk.Frame(self)
        top_frame.pack(fill=tk.X, padx=10)
        top_frame.pack_propagate(False)
        top_frame.configure(height=130)

        sb = ttk.Scrollbar(top_frame, orient=tk.VERTICAL)
        self.sub_listbox = tk.Listbox(
            top_frame, font=("Microsoft YaHei UI", 10),
            selectmode=tk.EXTENDED, yscrollcommand=sb.set)
        sb.config(command=self.sub_listbox.yview)
        sb.pack(side=tk.RIGHT, fill=tk.Y)
        self.sub_listbox.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        # 填充子文件夹
        self._subfolder_index = {}  # idx -> full path
        try:
            for item in sorted(os.listdir(current_path), key=str.lower):
                full = os.path.join(current_path, item)
                if os.path.isdir(full):
                    self.sub_listbox.insert(tk.END, f"📁 {item}")
                    self._subfolder_index[self.sub_listbox.size() - 1] = full
        except PermissionError:
            pass

        # ── 添加按钮 ──
        add_btn = ttk.Button(top_frame, text=">> 添加到下方 >>",
                             command=self._add_selected)
        add_btn.pack(pady=5)

        # ── 已选列表 ──
        ttk.Label(self, text="已选中的目标文件夹：").pack(
            fill=tk.X, padx=10, pady=(8, 2))

        list_frame = ttk.Frame(self)
        list_frame.pack(fill=tk.BOTH, expand=True, padx=10)

        sb2 = ttk.Scrollbar(list_frame, orient=tk.VERTICAL)
        self.folder_listbox = tk.Listbox(
            list_frame, font=("Microsoft YaHei UI", 10),
            selectmode=tk.EXTENDED, yscrollcommand=sb2.set)
        sb2.config(command=self.folder_listbox.yview)
        sb2.pack(side=tk.RIGHT, fill=tk.Y)
        self.folder_listbox.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        for f in existing_folders:
            self.folder_listbox.insert(tk.END, f)

        # ── 操作按钮 ──
        btn_row = ttk.Frame(self)
        btn_row.pack(fill=tk.X, padx=10, pady=6)
        ttk.Button(btn_row, text="浏览添加文件夹",
                   command=self._add_browse).pack(side=tk.LEFT, padx=(0, 5))
        ttk.Button(btn_row, text="移除选中",
                   command=self._remove_selected).pack(side=tk.LEFT)

        # ── 确定 / 取消 ──
        bottom_row = ttk.Frame(self)
        bottom_row.pack(fill=tk.X, padx=10, pady=(0, 10))
        ttk.Button(bottom_row, text="确定", command=self._confirm).pack(
            side=tk.RIGHT, padx=(5, 0))
        ttk.Button(bottom_row, text="取消", command=self.destroy).pack(
            side=tk.RIGHT)

        self.wait_window()

    # ── dialog helpers ──

    def _add_selected(self):
        sel = self.sub_listbox.curselection()
        existing = list(self.folder_listbox.get(0, tk.END))
        for i in sel:
            path = self._subfolder_index.get(i)
            if path and path not in existing:
                self.folder_listbox.insert(tk.END, path)
                existing.append(path)

    def _add_browse(self):
        folder = filedialog.askdirectory(title="选择文件夹")
        if folder:
            folder = os.path.normpath(folder)
            existing = list(self.folder_listbox.get(0, tk.END))
            if folder not in existing:
                self.folder_listbox.insert(tk.END, folder)

    def _remove_selected(self):
        sel = self.folder_listbox.curselection()
        for i in reversed(sel):
            self.folder_listbox.delete(i)

    def _confirm(self):
        self.result = list(self.folder_listbox.get(0, tk.END))
        self.destroy()


class FavoriteFoldersDialog(tk.Toplevel):
    """管理并应用常用的来源/目标文件夹收藏。"""

    def __init__(self, parent, move_favorites, bottom_favorites,
                 current_path, current_bottom_folders):
        super().__init__(parent)
        self.title("收藏文件夹")
        self.geometry("760x520")
        self.minsize(620, 420)
        self.transient(parent)
        self.grab_set()

        self.result = None
        self.move_favorites = normalize_folder_list(move_favorites)
        self.bottom_favorites = normalize_folder_list(bottom_favorites)
        self.current_path = current_path if current_path and os.path.isdir(current_path) else os.getcwd()
        self.current_bottom_folders = normalize_folder_list(current_bottom_folders)

        root = ttk.Frame(self)
        root.pack(fill=tk.BOTH, expand=True, padx=10, pady=10)
        root.columnconfigure(0, weight=1)
        root.columnconfigure(1, weight=1)
        root.rowconfigure(1, weight=1)

        ttk.Label(root, text="被移动文件夹收藏（单选后打开到中间栏）").grid(
            row=0, column=0, sticky="w", padx=(0, 8), pady=(0, 4))
        ttk.Label(root, text="底部目标文件夹收藏（可多选应用到底部栏）").grid(
            row=0, column=1, sticky="w", padx=(8, 0), pady=(0, 4))

        self.move_list = self._make_list(root, 0, tk.BROWSE)
        self.bottom_list = self._make_list(root, 1, tk.EXTENDED)
        self._reload_lists()

        left_btns = ttk.Frame(root)
        left_btns.grid(row=2, column=0, sticky="ew", padx=(0, 8), pady=(8, 0))
        ttk.Button(left_btns, text="添加当前中间栏",
                   command=self._add_current_move).pack(side=tk.LEFT, padx=(0, 4))
        ttk.Button(left_btns, text="浏览添加",
                   command=lambda: self._browse_add("move")).pack(side=tk.LEFT, padx=4)
        ttk.Button(left_btns, text="移除选中",
                   command=lambda: self._remove_selected("move")).pack(side=tk.LEFT, padx=4)

        right_btns = ttk.Frame(root)
        right_btns.grid(row=2, column=1, sticky="ew", padx=(8, 0), pady=(8, 0))
        ttk.Button(right_btns, text="从当前底部栏加入收藏",
                   command=self._add_current_bottom).pack(side=tk.LEFT, padx=(0, 4))
        ttk.Button(right_btns, text="浏览添加",
                   command=lambda: self._browse_add("bottom")).pack(side=tk.LEFT, padx=4)
        ttk.Button(right_btns, text="移除选中",
                   command=lambda: self._remove_selected("bottom")).pack(side=tk.LEFT, padx=4)

        hint = ttk.Label(
            root,
            text="应用时：被移动文件夹只取一个；底部目标文件夹按右侧多选结果替换到底部栏。",
            foreground="gray")
        hint.grid(row=3, column=0, columnspan=2, sticky="w", pady=(10, 0))

        bottom = ttk.Frame(root)
        bottom.grid(row=4, column=0, columnspan=2, sticky="e", pady=(10, 0))
        ttk.Button(bottom, text="仅保存收藏", command=self._save_only).pack(side=tk.RIGHT, padx=(5, 0))
        ttk.Button(bottom, text="应用选中", command=self._apply).pack(side=tk.RIGHT, padx=(5, 0))
        ttk.Button(bottom, text="取消", command=self.destroy).pack(side=tk.RIGHT)

        self.wait_window()

    def _make_list(self, parent, column, selectmode):
        frame = ttk.Frame(parent)
        frame.grid(row=1, column=column, sticky="nsew",
                   padx=(0, 8) if column == 0 else (8, 0))
        frame.rowconfigure(0, weight=1)
        frame.columnconfigure(0, weight=1)
        sb = ttk.Scrollbar(frame, orient=tk.VERTICAL)
        lb = tk.Listbox(frame, font=("Microsoft YaHei UI", 10),
                        selectmode=selectmode, yscrollcommand=sb.set)
        sb.config(command=lb.yview)
        lb.grid(row=0, column=0, sticky="nsew")
        sb.grid(row=0, column=1, sticky="ns")
        return lb

    def _reload_lists(self):
        self.move_list.delete(0, tk.END)
        for folder in self.move_favorites:
            self.move_list.insert(tk.END, folder)
        self.bottom_list.delete(0, tk.END)
        for folder in self.bottom_favorites:
            self.bottom_list.insert(tk.END, folder)
        current_bottom = {os.path.normcase(p) for p in self.current_bottom_folders}
        for i, folder in enumerate(self.bottom_favorites):
            if os.path.normcase(folder) in current_bottom:
                self.bottom_list.selection_set(i)

    def _append_unique(self, target, folders):
        current = self.move_favorites if target == "move" else self.bottom_favorites
        updated = normalize_folder_list([*current, *folders])
        if target == "move":
            self.move_favorites = updated
        else:
            self.bottom_favorites = updated
        self._reload_lists()

    def _add_current_move(self):
        self._append_unique("move", [self.current_path])

    def _add_current_bottom(self):
        self._append_unique("bottom", self.current_bottom_folders)

    def _browse_add(self, target):
        folder = filedialog.askdirectory(title="选择要收藏的文件夹")
        if folder:
            self._append_unique(target, [folder])

    def _remove_selected(self, target):
        lb = self.move_list if target == "move" else self.bottom_list
        selected = set(lb.curselection())
        folders = self.move_favorites if target == "move" else self.bottom_favorites
        kept = [folder for i, folder in enumerate(folders) if i not in selected]
        if target == "move":
            self.move_favorites = kept
        else:
            self.bottom_favorites = kept
        self._reload_lists()

    def _selected_move_folder(self):
        sel = self.move_list.curselection()
        if not sel:
            return None
        return self.move_favorites[sel[0]]

    def _selected_bottom_folders(self):
        return [self.bottom_favorites[i] for i in self.bottom_list.curselection()]

    def _save_only(self):
        self.result = {
            "move_favorites": normalize_folder_list(self.move_favorites),
            "bottom_favorites": normalize_folder_list(self.bottom_favorites),
            "apply": False,
            "move_folder": None,
            "bottom_folders": None,
        }
        self.destroy()

    def _apply(self):
        selected_bottom = normalize_folder_list(self._selected_bottom_folders())
        self.result = {
            "move_favorites": normalize_folder_list(self.move_favorites),
            "bottom_favorites": normalize_folder_list(self.bottom_favorites),
            "apply": True,
            "move_folder": self._selected_move_folder(),
            "bottom_folders": selected_bottom if selected_bottom else None,
        }
        self.destroy()


# ────────── 可拖拽调整大小 / 移动的文件夹卡片 ──────────

class FolderCard:
    """在 Canvas 上可 resize / move 的文件夹卡片"""

    (MODE_NONE, MODE_LEFT, MODE_RIGHT, MODE_TOP, MODE_BOTTOM, MODE_MOVE) = range(6)

    def __init__(self, canvas, folder_path, x, y, w, h, on_delete=None):
        self.canvas = canvas
        self.folder_path = folder_path
        self.x, self.y = x, y
        self.w, self.h = w, h
        self.on_delete = on_delete

        self.mode = self.MODE_NONE
        self._drag_sx = 0
        self._drag_sy = 0
        self._drag_sw = 0
        self._drag_sh = 0
        self._drag_spx = 0
        self._drag_spy = 0

        # frame — 灰色边框包裹
        self.frame = tk.Frame(canvas, highlightbackground="#b0b0b0",
                              highlightthickness=2, bg="white")
        name = os.path.basename(folder_path) or folder_path
        self.name_lbl = tk.Label(self.frame, text=f"📂 {name}", bg="white",
                                 font=("Microsoft YaHei UI", 10))
        self.name_lbl.pack(padx=6, pady=(4, 0))
        self.path_lbl = tk.Label(self.frame, text=folder_path, bg="white",
                                 font=("Microsoft YaHei UI", 7), foreground="gray")
        self.path_lbl.pack(padx=6, pady=(0, 4))

        # 事件绑定到 frame 和所有子控件
        for widget in (self.frame, self.name_lbl, self.path_lbl):
            widget.bind("<Enter>", self._on_enter)
            widget.bind("<Leave>", self._on_leave)
            widget.bind("<Motion>", self._on_motion)
            widget.bind("<ButtonPress-1>", self._on_press)
            widget.bind("<B1-Motion>", self._on_drag)
            widget.bind("<ButtonRelease-1>", self._on_release)
            widget.bind("<Button-3>", self._on_right_click)

        self._cid = canvas.create_window(x, y, window=self.frame, anchor=tk.NW)
        self._apply_geometry()

    # ── 公开方法 ──

    def raise_to_top(self):
        self.canvas.tag_raise(self._cid)

    def destroy(self):
        self.canvas.delete(self._cid)
        self.frame.destroy()

    def _on_right_click(self, e):
        if self.on_delete:
            menu = tk.Menu(self.frame, tearoff=0)
            menu.add_command(label="移除这个文件夹",
                             command=lambda: self.on_delete(self.folder_path))
            menu.post(e.x_root, e.y_root)

    # ── 内部 ──

    def _apply_geometry(self):
        self.canvas.itemconfig(self._cid, width=self.w, height=self.h)
        self.canvas.coords(self._cid, self.x, self.y)

    def _detect_mode(self, ex, ey):
        w, h, m = self.w, self.h, RESIZE_MARGIN
        left = ex <= m
        right = ex >= w - m
        top = ey <= m
        bottom = ey >= h - m
        corner = (left or right) and (top or bottom)

        if corner or not (left or right or top or bottom):
            return self.MODE_MOVE
        if left:
            return self.MODE_LEFT
        if right:
            return self.MODE_RIGHT
        if top:
            return self.MODE_TOP
        if bottom:
            return self.MODE_BOTTOM
        return self.MODE_MOVE

    @staticmethod
    def _cursor_for(mode):
        return {
            FolderCard.MODE_LEFT: "sb_h_double_arrow",
            FolderCard.MODE_RIGHT: "sb_h_double_arrow",
            FolderCard.MODE_TOP: "sb_v_double_arrow",
            FolderCard.MODE_BOTTOM: "sb_v_double_arrow",
            FolderCard.MODE_MOVE: "fleur",
        }.get(mode, "")

    def _clamp(self, nx, ny, nw, nh):
        cw = self.canvas.winfo_width()
        ch = self.canvas.winfo_height()
        nw = max(nw, MIN_CARD_W)
        nh = max(nh, MIN_CARD_H)
        if cw > 10:
            nx = max(0, min(nx, cw - nw))
        else:
            nx = max(0, nx)
        if ch > 10:
            ny = max(0, min(ny, ch - nh))
        else:
            ny = max(0, ny)
        others = [c for c in self.canvas.folder_cards if c is not self]
        for o in others:
            if (nx < o.x + o.w and nx + nw > o.x and
                    ny < o.y + o.h and ny + nh > o.y):
                return self.x, self.y, self.w, self.h
        return nx, ny, nw, nh

    def _on_enter(self, e):
        pass

    def _on_leave(self, e):
        if self.mode == self.MODE_NONE:
            self.frame.config(cursor="")

    def _on_motion(self, e):
        if self.mode == self.MODE_NONE:
            self.frame.config(cursor=self._cursor_for(self._detect_mode(e.x, e.y)))

    def _on_press(self, e):
        self.mode = self._detect_mode(e.x, e.y)
        self._drag_sx, self._drag_sy = e.x_root, e.y_root
        self._drag_sw, self._drag_sh = self.w, self.h
        self._drag_spx, self._drag_spy = self.x, self.y
        self.raise_to_top()

    def _on_drag(self, e):
        if self.mode == self.MODE_NONE:
            return
        dx = e.x_root - self._drag_sx
        dy = e.y_root - self._drag_sy
        nx, ny, nw, nh = self.x, self.y, self.w, self.h

        if self.mode == self.MODE_RIGHT:
            nw = max(MIN_CARD_W, self._drag_sw + dx)
        elif self.mode == self.MODE_LEFT:
            nw = max(MIN_CARD_W, self._drag_sw - dx)
            nx = self._drag_spx + self._drag_sw - nw
        elif self.mode == self.MODE_BOTTOM:
            nh = max(MIN_CARD_H, self._drag_sh + dy)
        elif self.mode == self.MODE_TOP:
            nh = max(MIN_CARD_H, self._drag_sh - dy)
            ny = self._drag_spy + self._drag_sh - nh
        elif self.mode == self.MODE_MOVE:
            nx = self._drag_spx + dx
            ny = self._drag_spy + dy

        nx, ny, nw, nh = self._clamp(nx, ny, nw, nh)
        self.x, self.y, self.w, self.h = nx, ny, nw, nh
        self._apply_geometry()

    def _on_release(self, e):
        self.mode = self.MODE_NONE
        self.canvas._update_scrollregion()


# ────────── 全局搜索面板 ──────────

class SearchPanel(tk.Frame):
    """全局文件搜索界面"""
    def __init__(self, parent, app):
        super().__init__(parent, bg="white")
        self.app = app
        self._search_thread = None
        self._stop_search = False
        self._search_token = 0
        self._setup_ui()

    def _setup_ui(self):
        # 顶部：路径选择 + 搜索输入
        top = tk.Frame(self, bg="#f0f0f0")
        top.pack(fill=tk.X, padx=8, pady=8)

        tk.Label(top, text="搜索路径:", bg="#f0f0f0").pack(side=tk.LEFT)
        self.path_var = tk.StringVar(value="C:\\")
        self.path_entry = ttk.Entry(top, textvariable=self.path_var, width=30)
        self.path_entry.pack(side=tk.LEFT, padx=4)
        ttk.Button(top, text="浏览", command=self._browse_root).pack(side=tk.LEFT, padx=2)

        tk.Label(top, text="  关键字:", bg="#f0f0f0").pack(side=tk.LEFT)
        self.query_var = tk.StringVar()
        self.query_entry = ttk.Entry(top, textvariable=self.query_var, width=20)
        self.query_entry.pack(side=tk.LEFT, padx=4)
        self.query_entry.bind("<Return>", lambda e: self._start_search())

        self.search_btn = ttk.Button(top, text="🔍 搜索", command=self._start_search)
        self.search_btn.pack(side=tk.LEFT, padx=4)

        # 状态
        self.status_var = tk.StringVar(value="输入关键字开始搜索")
        tk.Label(self, textvariable=self.status_var, bg="white",
                 foreground="gray").pack(anchor=tk.W, padx=12, pady=2)

        # 结果列表
        list_frame = tk.Frame(self, bg="white")
        list_frame.pack(fill=tk.BOTH, expand=True, padx=8, pady=(0, 8))

        self.result_list = tk.Listbox(list_frame, font=("Microsoft YaHei UI", 10),
                                      selectmode=tk.SINGLE)
        sb = ttk.Scrollbar(list_frame, orient=tk.VERTICAL, command=self.result_list.yview)
        self.result_list.configure(yscrollcommand=sb.set)
        sb.pack(side=tk.RIGHT, fill=tk.Y)
        self.result_list.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        self.result_list.bind("<Double-Button-1>", self._on_result_open)

    def _browse_root(self):
        folder = filedialog.askdirectory(title="选择搜索根目录")
        if folder:
            self.path_var.set(folder)

    def _start_search(self):
        root_path = self.path_var.get().strip()
        query = self.query_var.get().strip().lower()
        if not root_path or not os.path.isdir(root_path):
            self.status_var.set("❌ 无效的搜索路径")
            return
        if not query:
            self.status_var.set("⚠️ 请输入搜索关键字")
            return

        # 让旧搜索自然退出，避免在界面线程里等待磁盘扫描。
        self._stop_search = True
        self._search_token += 1
        token = self._search_token
        self._stop_search = False
        self.result_list.delete(0, tk.END)
        self.status_var.set(f"🔍 正在搜索 {root_path} ...")
        self.search_btn.config(state=tk.DISABLED)

        self._search_thread = threading.Thread(
            target=self._do_search, args=(root_path, query, token), daemon=True)
        self._search_thread.start()

    def _do_search(self, root_path, query, token):
        count = 0
        batch = []
        try:
            for dirpath, dirnames, filenames in os.walk(root_path):
                if token != self._search_token or self._stop_search:
                    break
                for name in filenames:
                    if token != self._search_token or self._stop_search:
                        break
                    if query in name.lower():
                        full = os.path.join(dirpath, name)
                        batch.append(full)
                        count += 1
                        if len(batch) >= 100:
                            self.app.root.after_idle(self._add_results, token, batch)
                            batch = []
                for name in dirnames:
                    if token != self._search_token or self._stop_search:
                        break
                    if query in name.lower():
                        full = os.path.join(dirpath, name)
                        batch.append(full)
                        count += 1
                        if len(batch) >= 100:
                            self.app.root.after_idle(self._add_results, token, batch)
                            batch = []
        except PermissionError:
            pass
        except Exception:
            pass
        if batch:
            self.app.root.after_idle(self._add_results, token, batch)
        if token == self._search_token and not self._stop_search:
            self.app.root.after_idle(self._search_done, token, count)

    def _add_results(self, token, paths):
        if token != self._search_token:
            return
        if paths:
            self.result_list.insert(tk.END, *paths)
            self.result_list.see(tk.END)

    def _search_done(self, token, count):
        if token != self._search_token:
            return
        self.status_var.set(f"✅ 搜索完成，共找到 {count} 个结果")
        self.search_btn.config(state=tk.NORMAL)

    def _on_result_open(self, e):
        sel = self.result_list.curselection()
        if not sel:
            return
        path = self.result_list.get(sel[0])
        if os.path.exists(path):
            parent = os.path.dirname(path) if os.path.isfile(path) else path
            while parent and not os.path.isdir(parent):
                parent = os.path.dirname(parent)
            if parent:
                self.app.load_directory(parent)
                self.app._open_path_from_double_click(path, "left")


# ────────── 视频播放器窗口 ──────────


class FileSorterApp:
    def __init__(self):
        self.root = tk.Tk()
        self.root.title(f"分拣程序 - {APP_BUILD}")
        self.root.geometry("1000x700")

        self.bottom_folders = []
        self.move_favorites = []
        self.bottom_favorites = []
        self._card_states = {}
        self._mid_scroll_pos = {}
        self._left_scroll_pos = {}
        self._right_scroll_pos = {}
        self._mid_name_font_scale = 100
        self._mid_fix_positions = False
        self._mid_fixed_layout = {}  # path -> {name: (row, col)}
        self._mid_thumb_cache = OrderedDict()
        self._mid_thumb_pending = set()
        self._thumb_queue = queue.Queue()
        self._thumb_result_queue = queue.Queue()
        self._thumb_worker = None
        self._thumb_generation = 0
        self._mid_icon_canvas = None
        self._mid_draw_func = None
        self._mid_redraw_after = None
        self._mid_thumb_after = None
        self._middle_building = False
        self._pending_middle_request = None
        self._theme = "white"
        self._preview_mode = True
        self._search_query = ""
        self._search_after = None
        self._filter_kind = "all"
        self._undo_stack = []
        self._history = []
        self._history_limit = 300
        self._conflict_mode = "rename"
        self._transfer_status_var = tk.StringVar(value="")
        self._transfer_progress_var = tk.DoubleVar(value=0)
        self._transfer_thread = None
        self._transfer_cancel = threading.Event()
        self._transfer_running = False
        self._transfer_total = 0
        self._transfer_done = 0

        self._setup_toolbar()
        self._setup_main_area()

        self._load_settings()
        # 应用已保存的设置到UI控件
        self.zoom_lbl.config(text=f"{self._mid_zoom}%")
        self.gap_lbl.config(text=f"间距 {self._mid_gap}")
        self.order_btn.config(text="⬆" if self._mid_sort_asc else "⬇")
        self.preview_var.set(self._preview_mode)
        self._update_filter_label()
        self.rebuild_bottom()

        self.current_path = os.getcwd()
        self.load_directory(self.current_path)

        self.root.after_idle(self._apply_theme)
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)

    # ══════════ 工具栏 ══════════

    def _setup_toolbar(self):
        tb = ttk.Frame(self.root, height=40)
        tb.pack(side=tk.TOP, fill=tk.X)
        tb.pack_propagate(False)

        self.folder_btn = ttk.Menubutton(tb, text="设置底部文件夹", direction="below")
        menu = tk.Menu(self.folder_btn, tearoff=0)
        menu.add_command(label="设置", command=self._open_settings)
        self.folder_btn["menu"] = menu
        self.folder_btn.pack(side=tk.LEFT, padx=4, pady=4)

        ttk.Separator(tb, orient=tk.VERTICAL).pack(side=tk.LEFT, fill=tk.Y, padx=4, pady=4)

        self.favorite_btn = ttk.Menubutton(tb, text="收藏文件夹", direction="below")
        fav_menu = tk.Menu(self.favorite_btn, tearoff=0)
        fav_menu.add_command(label="打开收藏管理", command=self._open_favorite_folders)
        fav_menu.add_separator()
        fav_menu.add_command(label="收藏当前中间栏为被移动文件夹",
                             command=self._favorite_current_middle)
        fav_menu.add_command(label="收藏当前底部栏为目标文件夹",
                             command=self._favorite_current_bottom)
        self.favorite_btn["menu"] = fav_menu
        self.favorite_btn.pack(side=tk.LEFT, padx=4, pady=4)

        ttk.Separator(tb, orient=tk.VERTICAL).pack(side=tk.LEFT, fill=tk.Y, padx=4, pady=4)

        self.settings_btn = ttk.Button(tb, text="设置", command=self._open_app_settings)
        self.settings_btn.pack(side=tk.LEFT, padx=4, pady=4)

        self.undo_btn = ttk.Button(tb, text="撤销", command=self._undo_last_operation,
                                   state=tk.DISABLED)
        self.undo_btn.pack(side=tk.LEFT, padx=4, pady=4)

        self.history_btn = ttk.Button(tb, text="历史记录", command=self._open_history_window)
        self.history_btn.pack(side=tk.LEFT, padx=4, pady=4)

        ttk.Separator(tb, orient=tk.VERTICAL).pack(side=tk.LEFT, fill=tk.Y, padx=4, pady=4)

        self.theme_btn = ttk.Menubutton(tb, text="主题 ▼", direction="below")
        tm = tk.Menu(self.theme_btn, tearoff=0)
        tm.add_command(label="白色", command=lambda: self._set_theme("white"))
        tm.add_command(label="灰色", command=lambda: self._set_theme("gray"))
        tm.add_command(label="黑色", command=lambda: self._set_theme("black"))
        tm.add_separator()
        tm.add_command(label="自定义...", command=self._set_custom_theme)
        self.theme_btn["menu"] = tm
        self.theme_btn.pack(side=tk.LEFT, padx=4, pady=4)

        ttk.Separator(tb, orient=tk.VERTICAL).pack(side=tk.LEFT, fill=tk.Y, padx=4, pady=4)

        self.preview_var = tk.BooleanVar(value=True)
        self.preview_cb = ttk.Checkbutton(tb, text="缩略图", variable=self.preview_var,
                                          command=self._toggle_preview)
        self.preview_cb.pack(side=tk.LEFT, padx=4, pady=4)

        self._drag_copy_mode = False

    # ══════════ 主区域 ══════════

    def _setup_main_area(self):
        self.v_paned = ttk.PanedWindow(self.root, orient=tk.VERTICAL)
        self.v_paned.pack(fill=tk.BOTH, expand=True)

        upper = ttk.Frame(self.v_paned)
        self.v_paned.add(upper, weight=2)

        self.h_frame = tk.Frame(upper, bg="#f0f0f0")
        self.h_frame.pack(fill=tk.BOTH, expand=True)

        self._left_w = 250
        self._right_w = 250
        self._sash_w = 6
        self._min_panel = 10
        self._min_middle = 30

        self._setup_left()
        self._setup_middle()
        self._setup_right()
        self._add_left_sync_btn()

        self._relayout()
        self.h_frame.bind("<Configure>", lambda e: self._relayout())

        self._setup_bottom()

    def _relayout(self, *_):
        total = self.h_frame.winfo_width()
        if total < 20:
            total = 900
        self._left_w = max(self._min_panel, self._left_w)
        self._right_w = max(self._min_panel, self._right_w)
        middle_w = total - self._left_w - self._right_w - self._sash_w * 2
        if middle_w < self._min_middle:
            self._right_w = max(self._min_panel,
                                total - self._left_w - self._min_middle - self._sash_w * 2)
            middle_w = total - self._left_w - self._right_w - self._sash_w * 2
        lw, rw = self._left_w, self._right_w
        sw = self._sash_w
        self.left_frame.place(x=0, y=0, width=lw, relheight=1.0)
        self.sash1.place(x=lw, y=0, width=sw, relheight=1.0)
        self.middle_frame.place(x=lw + sw, y=0, width=middle_w, relheight=1.0)
        self.sash2.place(x=lw + sw + middle_w, y=0, width=sw, relheight=1.0)
        self.right_frame.place(x=lw + sw + middle_w + sw, y=0, width=rw, relheight=1.0)
        self._adjust_mid_toolbar()

    # ── 左侧面板 ──

    def _setup_left(self):
        outer = tk.Frame(self.h_frame)
        self.left_frame = outer
        pf = tk.Frame(outer, bg="#e0e0e0")
        pf.pack(fill=tk.X)
        self.path_var = tk.StringVar()
        self.path_entry = ttk.Entry(pf, textvariable=self.path_var)
        self.path_entry.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(4, 2), pady=4)
        self.browse_btn = ttk.Button(pf, text="浏览", command=self._browse)
        self.browse_btn.pack(side=tk.RIGHT, padx=(2, 4), pady=4)
        lf = ttk.Frame(outer)
        lf.pack(fill=tk.BOTH, expand=True)
        sb = ttk.Scrollbar(lf, orient=tk.VERTICAL)
        self.file_list = tk.Listbox(
            lf, font=("Microsoft YaHei UI", 10),
            selectmode=tk.SINGLE, yscrollcommand=sb.set)
        sb.config(command=self.file_list.yview)
        sb.pack(side=tk.RIGHT, fill=tk.Y)
        self.file_list.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        self.file_list.bind("<Double-Button-1>", self._on_double)
        self.file_list.bind("<Button-3>", self._on_right_click)
        self.file_list.bind("<<ListboxSelect>>", self._on_select_left)

    # ── 中间面板 ──

    def _setup_middle(self):
        self.middle_frame = tk.Frame(self.h_frame, bg="#d8d8d8")

        self.mid_status = tk.Label(self.middle_frame, text="", anchor=tk.W,
                                   font=("Microsoft YaHei UI", 9), bg="#f0f0f0",
                                   fg="gray", padx=8)
        self.mid_status.pack(side=tk.BOTTOM, fill=tk.X)

        self.transfer_panel = tk.Frame(self.middle_frame, bg="#eef4ff")
        self.transfer_label = tk.Label(
            self.transfer_panel, textvariable=self._transfer_status_var,
            anchor=tk.W, bg="#eef4ff", fg="#174ea6",
            font=("Microsoft YaHei UI", 9), padx=8)
        self.transfer_label.pack(side=tk.LEFT, fill=tk.X, expand=True)
        self.transfer_bar = ttk.Progressbar(
            self.transfer_panel, variable=self._transfer_progress_var,
            maximum=100, length=130)
        self.transfer_bar.pack(side=tk.LEFT, padx=6, pady=4)
        ttk.Button(self.transfer_panel, text="取消",
                   command=self._cancel_transfer).pack(side=tk.RIGHT, padx=6, pady=3)

        self.mid_tb = tk.Frame(self.middle_frame, bg="#e8e8e8", height=34)
        self.mid_tb.pack(fill=tk.X)
        self.mid_tb.pack_propagate(False)

        # 返回上级
        self.mid_back_btn = ttk.Button(self.mid_tb, text="⬆ 返回", width=6,
                                       command=self._mid_go_up)
        self.mid_back_btn.pack(side=tk.LEFT, padx=2, pady=3)

        self.mid_search_btn = ttk.Button(self.mid_tb, text="🔍 全局搜索",
                                         command=self._open_global_search)
        self.mid_search_btn.pack(side=tk.LEFT, padx=2, pady=3)

        self.view_btn = ttk.Menubutton(self.mid_tb, text="查看 ▼", direction="below")
        vm = tk.Menu(self.view_btn, tearoff=0)
        vm.add_command(label="中图标", command=lambda: self._mid_set_view("icons"))
        vm.add_command(label="列表", command=lambda: self._mid_set_view("list"))
        vm.add_command(label="详细信息", command=lambda: self._mid_set_view("details"))
        vm.add_command(label="大图标", command=lambda: self._mid_set_view("large_icon"))
        self.view_btn["menu"] = vm
        self.view_btn.pack(side=tk.LEFT, padx=2, pady=3)

        self.sort_btn = ttk.Menubutton(self.mid_tb, text="排序方式 ▼", direction="below")
        sm = tk.Menu(self.sort_btn, tearoff=0)
        sm.add_command(label="名称", command=lambda: self._mid_set_sort("name"))
        sm.add_command(label="修改日期", command=lambda: self._mid_set_sort("date"))
        sm.add_command(label="类型", command=lambda: self._mid_set_sort("type"))
        sm.add_command(label="大小", command=lambda: self._mid_set_sort("size"))
        self.sort_btn["menu"] = sm
        self.sort_btn.pack(side=tk.LEFT, padx=2, pady=3)

        self.order_btn = ttk.Button(self.mid_tb, text="⬆", width=3,
                                    command=self._mid_toggle_order)
        self.order_btn.pack(side=tk.LEFT, padx=2, pady=3)

        # ── 搜索 ──
        ttk.Separator(self.mid_tb, orient=tk.VERTICAL).pack(side=tk.LEFT, fill=tk.Y, padx=4, pady=4)
        self.mid_search_var = tk.StringVar()
        self.mid_search_var.trace_add("write", self._on_search_changed)
        self.mid_search_entry = ttk.Entry(self.mid_tb, textvariable=self.mid_search_var,
                                          width=12, font=("Microsoft YaHei UI", 9))
        self.mid_search_entry.pack(side=tk.LEFT, padx=2, pady=3)
        self.mid_search_entry.bind("<Escape>", lambda e: self._clear_search())
        self.mid_search_clear = ttk.Button(self.mid_tb, text="✕", width=2,
                                           command=self._clear_search)
        self.mid_search_clear.pack(side=tk.LEFT, padx=1, pady=3)

        self.filter_btn = ttk.Menubutton(self.mid_tb, text="筛选: 全部", direction="below")
        fm = tk.Menu(self.filter_btn, tearoff=0)
        fm.add_command(label="全部", command=lambda: self._set_filter_kind("all"))
        fm.add_command(label="文件夹", command=lambda: self._set_filter_kind("folders"))
        fm.add_command(label="图片", command=lambda: self._set_filter_kind("images"))
        fm.add_command(label="视频", command=lambda: self._set_filter_kind("videos"))
        fm.add_command(label="文档", command=lambda: self._set_filter_kind("docs"))
        fm.add_command(label="音频", command=lambda: self._set_filter_kind("audio"))
        self.filter_btn["menu"] = fm
        self.filter_btn.pack(side=tk.LEFT, padx=2, pady=3)

        # ── 缩放 ──
        self.zoom_out_btn = ttk.Button(self.mid_tb, text="−", width=2,
                                       command=self._mid_zoom_out)
        self.zoom_out_btn.pack(side=tk.RIGHT, padx=1, pady=3)

        self.zoom_lbl = ttk.Label(self.mid_tb, text="100%", width=5)
        self.zoom_lbl.pack(side=tk.RIGHT, padx=1, pady=3)
        self.zoom_lbl.bind("<Button-1>", lambda e: self._mid_set_zoom_custom())

        self.zoom_in_btn = ttk.Button(self.mid_tb, text="+", width=2,
                                      command=self._mid_zoom_in)
        self.zoom_in_btn.pack(side=tk.RIGHT, padx=1, pady=3)

        # ── 间距 ──
        self.gap_out_btn = ttk.Button(self.mid_tb, text="−", width=2,
                                      command=self._mid_gap_down)
        self.gap_out_btn.pack(side=tk.RIGHT, padx=1, pady=3)

        self.gap_lbl = ttk.Label(self.mid_tb, text="间距 8", width=6)
        self.gap_lbl.pack(side=tk.RIGHT, padx=1, pady=3)
        self.gap_lbl.bind("<Button-1>", lambda e: self._mid_set_gap_custom())

        self.gap_in_btn = ttk.Button(self.mid_tb, text="+", width=2,
                                     command=self._mid_gap_up)
        self.gap_in_btn.pack(side=tk.RIGHT, padx=1, pady=3)

        self._mid_zoom = 100
        self._mid_gap = 8

        self._mid_view_mode = "icons"
        self._mid_sort_by = "name"
        self._mid_sort_asc = True

        self.mid_content = tk.Frame(self.middle_frame, bg="white")
        self.mid_content.pack(fill=tk.BOTH, expand=True)
        tk.Label(self.mid_content, text="点击左侧或右侧的\n文件/文件夹在此预览",
                 font=("Microsoft YaHei UI", 12), foreground="gray", bg="white").pack(expand=True)

        self.sash1 = tk.Frame(self.h_frame, bg="#b0b0b0", cursor="sb_h_double_arrow")
        tk.Frame(self.sash1, bg="#d0d0d0").pack(fill=tk.Y, expand=True, padx=1)
        self.sash1.bind("<ButtonPress-1>", self._sash1_press)
        self.sash1.bind("<B1-Motion>", self._sash1_drag)
        self.sash1.bind("<ButtonRelease-1>", self._sash1_release)

        self.sash2 = tk.Frame(self.h_frame, bg="#b0b0b0", cursor="sb_h_double_arrow")
        tk.Frame(self.sash2, bg="#d0d0d0").pack(fill=tk.Y, expand=True, padx=1)
        self.sash2.bind("<ButtonPress-1>", self._sash2_press)
        self.sash2.bind("<B1-Motion>", self._sash2_drag)
        self.sash2.bind("<ButtonRelease-1>", self._sash2_release)

        self._middle_path = None
        self._middle_source = None
        self._clip_path = None
        self._clip_is_cut = False

    def _adjust_mid_toolbar(self):
        w = self.mid_tb.winfo_width()
        if w < 500:
            for b in (self.mid_back_btn, self.mid_search_btn, self.view_btn,
                      self.sort_btn, self.order_btn,
                      self.zoom_out_btn, self.zoom_lbl, self.zoom_in_btn,
                      self.gap_out_btn, self.gap_lbl, self.gap_in_btn,
                      self.mid_search_entry, self.mid_search_clear,
                      self.filter_btn):
                b.pack_forget()
        else:
            for b in (self.gap_out_btn, self.gap_lbl, self.gap_in_btn):
                if not b.winfo_manager():
                    b.pack(side=tk.RIGHT, padx=1, pady=3)
            for b in (self.zoom_out_btn, self.zoom_lbl, self.zoom_in_btn):
                if not b.winfo_manager():
                    b.pack(side=tk.RIGHT, padx=1, pady=3)
            for b in (self.mid_back_btn, self.mid_search_btn, self.view_btn,
                      self.sort_btn, self.order_btn,
                      self.mid_search_entry, self.mid_search_clear,
                      self.filter_btn):
                if not b.winfo_manager():
                    b.pack(side=tk.LEFT, padx=2, pady=3)
            if w < 580:
                self.mid_back_btn.config(text="⬆")
                self.mid_search_btn.config(text="🔍")
                self.view_btn.config(text="查看")
                self.sort_btn.config(text="排序")
                self.filter_btn.config(text="筛选")
                self.mid_search_entry.config(width=8)
            else:
                self.mid_back_btn.config(text="⬆ 返回")
                self.mid_search_btn.config(text="🔍 全局搜索")
                self.view_btn.config(text="查看 ▼")
                self.sort_btn.config(text="排序方式 ▼")
                self._update_filter_label()
                self.mid_search_entry.config(width=12)

    def _mid_zoom_in(self):
        self._mid_zoom = min(1000, self._mid_zoom + 5)
        self.zoom_lbl.config(text=f"{self._mid_zoom}%")
        self._save_settings()
        if self._middle_path:
            self._show_in_middle(self._middle_path, self._middle_source or "left")

    def _mid_zoom_out(self):
        self._mid_zoom = max(25, self._mid_zoom - 5)
        self.zoom_lbl.config(text=f"{self._mid_zoom}%")
        self._save_settings()
        if self._middle_path:
            self._show_in_middle(self._middle_path, self._middle_source or "left")

    def _mid_set_zoom_custom(self):
        v = simpledialog.askinteger("缩放", "输入缩放比例 (25–1000):",
                                    initialvalue=self._mid_zoom,
                                    minvalue=25, maxvalue=1000,
                                    parent=self.middle_frame)
        if v is not None:
            self._mid_zoom = v
            self.zoom_lbl.config(text=f"{v}%")
            self._save_settings()
            if self._middle_path:
                self._show_in_middle(self._middle_path, self._middle_source or "left")

    def _mid_gap_up(self):
        self._mid_gap = min(200, self._mid_gap + 2)
        self.gap_lbl.config(text=f"间距 {self._mid_gap}")
        self._save_settings()
        if self._middle_path:
            self._show_in_middle(self._middle_path, self._middle_source or "left")

    def _mid_gap_down(self):
        self._mid_gap = max(0, self._mid_gap - 2)
        self.gap_lbl.config(text=f"间距 {self._mid_gap}")
        self._save_settings()
        if self._middle_path:
            self._show_in_middle(self._middle_path, self._middle_source or "left")

    def _mid_set_gap_custom(self):
        v = simpledialog.askinteger("间距", "输入间距像素 (0–200):",
                                    initialvalue=self._mid_gap,
                                    minvalue=0, maxvalue=200,
                                    parent=self.middle_frame)
        if v is not None:
            self._mid_gap = v
            self.gap_lbl.config(text=f"间距 {v}")
            self._save_settings()
            if self._middle_path:
                self._show_in_middle(self._middle_path, self._middle_source or "left")

    def _mid_go_up(self):
        if not self._middle_path:
            return
        parent = os.path.dirname(self._middle_path)
        if parent and parent != self._middle_path and os.path.exists(parent):
            self._show_in_middle(parent, self._middle_source or "left")

    def _open_global_search(self):
        """打开全局搜索面板"""
        self._reset_mid_icon_view()
        for w in self.mid_content.winfo_children():
            w.destroy()
        SearchPanel(self.mid_content, self).pack(fill=tk.BOTH, expand=True)

    def _mid_set_view(self, mode):
        self._mid_view_mode = mode
        self._save_settings()
        if self._middle_path and os.path.isdir(self._middle_path):
            self._show_in_middle(self._middle_path, self._middle_source or "left")

    def _mid_set_sort(self, by):
        self._mid_sort_by = by
        self._save_settings()
        if self._middle_path and os.path.isdir(self._middle_path):
            self._show_in_middle(self._middle_path, self._middle_source or "left")

    def _mid_toggle_order(self):
        self._mid_sort_asc = not self._mid_sort_asc
        self.order_btn.config(text="⬆" if self._mid_sort_asc else "⬇")
        self._save_settings()
        if self._middle_path and os.path.isdir(self._middle_path):
            self._show_in_middle(self._middle_path, self._middle_source or "left")

    def _sort_items(self, path, items):
        return sort_names(path, items, self._mid_sort_by, self._mid_sort_asc)

    def _cache_get_thumb(self, key):
        thumb = self._mid_thumb_cache.get(key)
        if thumb is not None or key in self._mid_thumb_cache:
            self._mid_thumb_cache.move_to_end(key)
        return thumb

    def _cache_put_thumb(self, key, thumb):
        self._mid_thumb_cache[key] = thumb
        self._mid_thumb_cache.move_to_end(key)
        while len(self._mid_thumb_cache) > THUMB_CACHE_LIMIT:
            self._mid_thumb_cache.popitem(last=False)

    def _schedule_thumb(self, key, fp, thumb_size):
        if key in self._mid_thumb_cache or key in self._mid_thumb_pending:
            return
        self._mid_thumb_pending.add(key)
        self._thumb_queue.put((self._thumb_generation, key, fp, thumb_size))
        if self._thumb_worker is None or not self._thumb_worker.is_alive():
            self._thumb_worker = threading.Thread(
                target=self._thumb_worker_loop, daemon=True)
            self._thumb_worker.start()
        if self._mid_thumb_after is None:
            self._mid_thumb_after = self.root.after(80, self._process_thumb_results)

    def _thumb_worker_loop(self):
        while True:
            try:
                generation, key, fp, thumb_size = self._thumb_queue.get(
                    timeout=THUMB_WORKER_IDLE_TIMEOUT)
            except queue.Empty:
                return
            img = None
            if generation == self._thumb_generation:
                img = make_thumbnail_image(fp, thumb_size[0], thumb_size[1])
            self._thumb_result_queue.put((generation, key, img))

    def _process_thumb_results(self):
        self._mid_thumb_after = None
        changed = False
        processed = 0
        while True:
            if processed >= THUMB_RESULT_BATCH:
                break
            try:
                generation, key, img = self._thumb_result_queue.get_nowait()
            except queue.Empty:
                break
            processed += 1
            self._mid_thumb_pending.discard(key)
            if generation != self._thumb_generation:
                continue
            if img is None:
                self._cache_put_thumb(key, THUMB_FAILED)
                changed = True
                continue
            try:
                from PIL import ImageTk
                self._cache_put_thumb(key, ImageTk.PhotoImage(img))
                changed = True
            except Exception:
                self._cache_put_thumb(key, THUMB_FAILED)
                changed = True
        if changed and self._mid_icon_canvas and self._mid_icon_canvas.winfo_exists():
            self._schedule_mid_draw()
        if (not self._thumb_result_queue.empty() or self._mid_thumb_pending or
                (self._thumb_worker is not None and self._thumb_worker.is_alive())):
            delay = 1 if not self._thumb_result_queue.empty() else 120
            self._mid_thumb_after = self.root.after(delay, self._process_thumb_results)

    def _schedule_mid_draw(self, delay=16):
        if self._mid_redraw_after is None and self._mid_icon_canvas:
            self._mid_redraw_after = self.root.after(delay, self._draw_mid_icons)

    def _draw_mid_icons(self):
        draw = getattr(self, "_mid_draw_func", None)
        if draw:
            draw()

    def _reset_mid_icon_view(self):
        if self._mid_redraw_after is not None:
            try:
                self.root.after_cancel(self._mid_redraw_after)
            except tk.TclError:
                pass
            self._mid_redraw_after = None
        if self._mid_thumb_after is not None:
            try:
                self.root.after_cancel(self._mid_thumb_after)
            except tk.TclError:
                pass
            self._mid_thumb_after = None
        if getattr(self, "_mid_rubber_active", False):
            try:
                self.root.unbind_all("<B1-Motion>")
                self.root.unbind_all("<ButtonRelease-1>")
            except tk.TclError:
                pass
            self._mid_rubber_active = False
        self._mid_draw_func = None
        self._thumb_generation += 1
        self._mid_thumb_pending.clear()
        while True:
            try:
                self._thumb_queue.get_nowait()
            except queue.Empty:
                break
        while True:
            try:
                self._thumb_result_queue.get_nowait()
            except queue.Empty:
                break
        if self._mid_icon_canvas:
            try:
                self._mid_icon_canvas.unbind_all("<MouseWheel>")
            except tk.TclError:
                pass
            self._mid_icon_canvas = None

    # ── 搜索 ──

    def _on_search_changed(self, *_):
        q = self.mid_search_var.get().strip().lower()
        if q == self._search_query:
            return
        self._search_query = q
        if self._search_after is not None:
            self.root.after_cancel(self._search_after)
            self._search_after = None
        self._search_after = self.root.after(180, self._apply_middle_search)

    def _apply_middle_search(self):
        self._search_after = None
        if self._middle_path and os.path.isdir(self._middle_path):
            self._show_in_middle(self._middle_path, self._middle_source or "left")

    def _clear_search(self):
        self.mid_search_var.set("")
        self.mid_search_entry.focus_set()

    def _filter_items(self, names):
        if not self._search_query:
            return names
        return [n for n in names if self._search_query in n.lower()]

    def _set_filter_kind(self, kind):
        self._filter_kind = kind if kind in FILTER_LABELS else "all"
        self._update_filter_label()
        if self._middle_path and os.path.isdir(self._middle_path):
            self._show_in_middle(self._middle_path, self._middle_source or "left")

    def _update_filter_label(self):
        if hasattr(self, "filter_btn"):
            self.filter_btn.config(text=f"筛选: {FILTER_LABELS.get(self._filter_kind, '全部')}")

    def _apply_type_filter(self, dirs, files):
        kind = getattr(self, "_filter_kind", "all")
        if kind == "all":
            return dirs, files
        if kind == "folders":
            return dirs, []
        ext_map = {
            "images": IMG_EXTS,
            "videos": VID_EXTS,
            "docs": DOC_FILTER_EXTS,
            "audio": AUDIO_EXTS,
        }
        exts = ext_map.get(kind)
        if not exts:
            return dirs, files
        return [], [n for n in files if os.path.splitext(n)[1].lower() in exts]

    # ── 把手1：调整左面板宽度 ──

    def _sash1_press(self, e):
        self._s1_start_x = e.x_root
        self._s1_start_lw = self._left_w
        self.sash1.grab_set()

    def _sash1_drag(self, e):
        dx = e.x_root - self._s1_start_x
        self._left_w = max(self._min_panel, self._s1_start_lw + dx)
        self._relayout()

    def _sash1_release(self, e):
        try:
            self.sash1.grab_release()
        except:
            pass

    # ── 把手2：调整右面板宽度 ──

    def _sash2_press(self, e):
        self._s2_start_x = e.x_root
        self._s2_start_rw = self._right_w
        self.sash2.grab_set()

    def _sash2_drag(self, e):
        dx = e.x_root - self._s2_start_x
        self._right_w = max(self._min_panel, self._s2_start_rw - dx)
        self._relayout()

    def _sash2_release(self, e):
        try:
            self.sash2.grab_release()
        except:
            pass

    # ══════════ 中间面板交互 ══════════

    def _resolve_path(self, text, src_current_path):
        name = display_icon_name(text)
        if name in ("..", "所有磁盘"):
            return None
        return name if src_current_path is None else os.path.join(src_current_path, name)

    def _on_select_left(self, e):
        sel = self.file_list.curselection()
        if not sel:
            return
        path = self._resolve_path(self.file_list.get(sel[0]), self.current_path)
        if path:
            self._show_in_middle(path, "left")

    def _on_select_right(self, e):
        sel = self.right_file_list.curselection()
        if not sel:
            return
        path = self._resolve_path(self.right_file_list.get(sel[0]), self.right_current_path)
        if path:
            self._show_in_middle(path, "right")

    def _open_path_from_double_click(self, path, source):
        if not path or not os.path.exists(path):
            return
        if os.path.isfile(path) and os.path.splitext(path)[1].lower() in VID_EXTS:
            self._open_internal_video(path)
            return
        self._show_in_middle(path, source)

    def _show_in_middle(self, path, source):
        if getattr(self, "_middle_building", False):
            self._pending_middle_request = (path, source)
            return
        self._middle_building = True
        # 保存当前位置
        try:
            if self._middle_path and self._mid_icon_canvas:
                try:
                    self._mid_scroll_pos[self._middle_path] = self._mid_icon_canvas.yview()
                except:
                    pass
            self._reset_mid_icon_view()
            self._middle_path = path
            self._middle_source = source
            for w in self.mid_content.winfo_children():
                w.destroy()
            if os.path.isdir(path):
                self._show_mid_folder(path)
            else:
                self._show_mid_file(path)
        finally:
            self._middle_building = False
            pending = self._pending_middle_request
            self._pending_middle_request = None
            if pending and pending != (path, source):
                self.root.after_idle(lambda p=pending: self._show_in_middle(p[0], p[1]))

    def _show_mid_folder(self, path):
        try:
            dirs, files = safe_scandir(path)
        except Exception:
            err_lb = tk.Listbox(self.mid_content, font=("Microsoft YaHei UI", 10))
            err_lb.insert(tk.END, "[无法访问]")
            err_lb.pack(fill=tk.BOTH, expand=True)
            return
        dirs = self._sort_items(path, dirs)
        files = self._sort_items(path, files)
        # 搜索过滤
        if self._search_query:
            dirs = self._filter_items(dirs)
            files = self._filter_items(files)
        dirs, files = self._apply_type_filter(dirs, files)
        self.mid_status.config(text=f"  {len(dirs)} 个文件夹  |  {len(files)} 个文件")
        if self._preview_mode:
            self._show_mid_icons(path, dirs, files)
        elif self._mid_view_mode == "details":
            self._show_mid_detail(path, dirs, files)
        elif self._mid_view_mode == "large_icon":
            self._show_mid_large_icon(path, dirs, files)
        elif self._mid_view_mode == "icons":
            self._show_mid_icons(path, dirs, files)
        else:
            self._show_mid_list(path, dirs, files)

    def _log_history(self, action, detail, paths=None):
        entry = {
            "time": time.strftime("%Y-%m-%d %H:%M:%S"),
            "action": action,
            "detail": detail,
            "paths": paths or [],
        }
        self._history.append(entry)
        if len(self._history) > self._history_limit:
            self._history = self._history[-self._history_limit:]

    def _push_undo(self, label, moves, undo_kind="move"):
        valid_moves = [(src, dst) for src, dst in moves if src and dst]
        if not valid_moves:
            return
        self._undo_stack.append({"label": label, "moves": valid_moves, "kind": undo_kind})
        self._undo_stack = self._undo_stack[-20:]
        if hasattr(self, "undo_btn"):
            self.undo_btn.config(state=tk.NORMAL)

    def _undo_last_operation(self):
        if self._transfer_running:
            messagebox.showinfo("正在处理", "文件正在移动或复制，完成后再撤销。")
            return
        if not self._undo_stack:
            messagebox.showinfo("撤销", "没有可撤销的操作。")
            return
        record = self._undo_stack.pop()
        failed = []
        undone = []
        undo_kind = record.get("kind", "move")
        for src, dst in reversed(record["moves"]):
            try:
                if undo_kind == "delete":
                    if os.path.exists(dst):
                        if not remove_path_best_effort(dst):
                            raise PermissionError(dst)
                        undone.append(dst)
                    else:
                        failed.append(dst)
                elif os.path.exists(dst):
                    dest = src if not os.path.exists(src) else unique_dest_path(os.path.dirname(src), os.path.basename(src))
                    shutil.move(dst, dest)
                    undone.append(dest)
                else:
                    failed.append(dst)
            except Exception:
                failed.append(dst)
        if not self._undo_stack and hasattr(self, "undo_btn"):
            self.undo_btn.config(state=tk.DISABLED)
        if undone:
            self._log_history("撤销", f"撤销「{record['label']}」{len(undone)} 项", undone)
            self._show_toast(f"已撤销 {len(undone)} 项")
            self._refresh_after_paths(undone)
        if failed:
            messagebox.showwarning("撤销未完全成功", "以下项目无法撤销：\n" + "\n".join(os.path.basename(p) for p in failed[:10]))

    def _open_history_window(self):
        win = tk.Toplevel(self.root)
        win.title("操作历史")
        win.geometry("720x420")
        win.transient(self.root)
        top = ttk.Frame(win)
        top.pack(fill=tk.X, padx=8, pady=6)
        ttk.Button(top, text="清空历史", command=lambda: self._clear_history_window(tree)).pack(side=tk.RIGHT)
        tree = ttk.Treeview(win, columns=("time", "action", "detail"), show="headings")
        tree.heading("time", text="时间")
        tree.heading("action", text="操作")
        tree.heading("detail", text="详情")
        tree.column("time", width=145, anchor=tk.W)
        tree.column("action", width=80, anchor=tk.W)
        tree.column("detail", width=470, anchor=tk.W)
        sb = ttk.Scrollbar(win, orient=tk.VERTICAL, command=tree.yview)
        tree.configure(yscrollcommand=sb.set)
        sb.pack(side=tk.RIGHT, fill=tk.Y)
        tree.pack(fill=tk.BOTH, expand=True, padx=(8, 0), pady=(0, 8))
        for entry in reversed(self._history):
            tree.insert("", tk.END, values=(entry["time"], entry["action"], entry["detail"]))

    def _clear_history_window(self, tree):
        self._history.clear()
        for item in tree.get_children():
            tree.delete(item)

    def _refresh_after_paths(self, paths):
        folders = {p if os.path.isdir(p) else os.path.dirname(p) for p in paths if p}
        if self._middle_path and os.path.isdir(self._middle_path):
            self._show_in_middle(self._middle_path, self._middle_source or "left")
        if self.current_path in folders:
            self.load_directory(self.current_path)
        if self.right_current_path in folders:
            self._load_right_directory(self.right_current_path)

    def _show_mid_list(self, path, dirs, files):
        lb = tk.Listbox(self.mid_content, font=("Microsoft YaHei UI", 10),
                        selectmode=tk.SINGLE)
        sb = ttk.Scrollbar(self.mid_content, orient=tk.VERTICAL, command=lb.yview)
        lb.configure(yscrollcommand=sb.set)
        sb.pack(side=tk.RIGHT, fill=tk.Y)
        lb.pack(fill=tk.BOTH, expand=True)
        lb.bind("<Button-3>", self._on_mid_folder_right_click)
        lb.bind("<Double-Button-1>", self._on_mid_folder_double_click)
        rows = [f"📁 {d}" for d in dirs] + [f"📄 {f}" for f in files]
        if rows:
            lb.insert(tk.END, *rows)

    def _show_mid_detail(self, path, dirs, files):
        tree = ttk.Treeview(self.mid_content,
                            columns=("date", "type", "size"),
                            show="tree headings")
        tree.heading("#0", text="名称")
        tree.heading("date", text="修改日期")
        tree.heading("type", text="类型")
        tree.heading("size", text="大小")
        tree.column("#0", minwidth=100)
        tree.column("date", width=140)
        tree.column("type", width=80)
        tree.column("size", width=80)
        vsb = ttk.Scrollbar(self.mid_content, orient=tk.VERTICAL, command=tree.yview)
        tree.configure(yscrollcommand=vsb.set)
        vsb.pack(side=tk.RIGHT, fill=tk.Y)
        tree.pack(fill=tk.BOTH, expand=True)

        for name in dirs:
            fp = os.path.join(path, name)
            try:
                mt, _ = file_info(fp)
            except:
                mt = ""
            tree.insert("", tk.END, text=f"📁 {name}", values=(mt, "文件夹", ""))
        for name in files:
            fp = os.path.join(path, name)
            ext = os.path.splitext(name)[1].upper() or "文件"
            try:
                mt, sz = file_info(fp)
            except:
                mt, sz = "", ""
            tree.insert("", tk.END, text=f"📄 {name}", values=(mt, ext, sz))
        tree.bind("<Button-3>", lambda e: self._on_mid_tree_right_click(e, tree, path))
        tree.bind("<Double-Button-1>", lambda e: self._on_mid_tree_double_click(e, tree, path))

    def _show_mid_large_icon(self, path, dirs, files):
        lb = tk.Listbox(self.mid_content, font=("Segoe UI", 18),
                        selectmode=tk.SINGLE)
        sb = ttk.Scrollbar(self.mid_content, orient=tk.VERTICAL, command=lb.yview)
        lb.configure(yscrollcommand=sb.set)
        sb.pack(side=tk.RIGHT, fill=tk.Y)
        lb.pack(fill=tk.BOTH, expand=True)
        lb.bind("<Button-3>", self._on_mid_folder_right_click)
        lb.bind("<Double-Button-1>", self._on_mid_folder_double_click)
        rows = [f"📁 {d}" for d in dirs] + [f"📄 {f}" for f in files]
        if rows:
            lb.insert(tk.END, *rows)

    def _show_mid_icons(self, path, dirs, files):
        z = self._mid_zoom / 100.0
        preview = self._preview_mode
        if preview:
            ITEM_W = max(90, int(PREVIEW_ITEM_W * z))
            ITEM_H = max(110, int(PREVIEW_ITEM_H * z))
            ICON_FONT = max(20, int(38 * z))
            NAME_FONT = max(7, int(8 * z * self._mid_name_font_scale / 100))
            NAME_H = max(24, int(PREVIEW_NAME_H * z))
        else:
            ITEM_W = max(40, int(80 * z))
            ITEM_H = max(50, int(90 * z))
            ICON_FONT = max(10, int(26 * z))
            NAME_FONT = max(6, int(8 * z * self._mid_name_font_scale / 100))
            NAME_H = 22
        GAP = self._mid_gap
        self._mid_selected = set()
        self._mid_icon_data = []
        self._mid_icon_lookup = {}
        all_items = [(n, os.path.join(path, n), True) for n in dirs] + [(n, os.path.join(path, n), False) for n in files]
        canvas = tk.Canvas(self.mid_content, highlightthickness=0, bg=THEMES.get(self._theme, THEMES["white"])["mid_bg"], cursor="arrow")
        vsb = ttk.Scrollbar(self.mid_content, orient=tk.VERTICAL, command=canvas.yview)
        canvas.configure(yscrollcommand=vsb.set)
        vsb.pack(side=tk.RIGHT, fill=tk.Y)
        canvas.pack(fill=tk.BOTH, expand=True)
        thumb_area_h = max(24, ITEM_H - NAME_H - 8)
        thumb_size = (max(1, ITEM_W - 10), max(1, thumb_area_h))
        layout_cols = [1]

        self._mid_icon_data = []
        self._mid_rubber_active = False
        self._mid_rubber_start = None
        self._mid_rubber_rect = None
        self._hovered_path = None
        self._mid_redraw_after = None

        self.mid_content.update_idletasks()
        def _layout():
            try:
                if not canvas.winfo_exists():
                    return
                cw = canvas.winfo_width()
            except tk.TclError:
                return
            if cw < 20:
                try:
                    canvas.update_idletasks()
                    if not canvas.winfo_exists():
                        return
                    cw = canvas.winfo_width()
                except tk.TclError:
                    return
                if cw < 20:
                    self.root.after(100, _layout)
                    return
            cols = max(1, (cw - GAP) // (ITEM_W + GAP))
            layout_cols[0] = cols
            fix = self._mid_fixed_layout.get(path) if self._mid_fix_positions else None
            items = []
            if fix:
                occ = set()
                for name, fp, is_dir in all_items:
                    saved = tuple(fix.get(name, ()))
                    if (len(saved) == 2 and saved not in occ and
                            0 <= saved[1] < cols):
                        r, c = saved
                        occ.add((r, c))
                    else:
                        found = False
                        max_rows = max(100, (len(all_items) // cols) + len(all_items) + 1)
                        for rn in range(max_rows):
                            for cn in range(cols):
                                if (rn, cn) not in occ: r, c = rn, cn; occ.add((r, c)); found = True; break
                            if found: break
                        if not found: r, c = 0, 0
                    fix[name] = (r, c)
                    items.append((name, fp, is_dir, GAP+c*(ITEM_W+GAP), GAP+r*(ITEM_H+GAP)))
                rows = max((r for r,c in occ), default=0)+1 if occ else 0
            else:
                for i, (n, fp, d) in enumerate(all_items):
                    items.append((n, fp, d, GAP+(i%cols)*(ITEM_W+GAP), GAP+(i//cols)*(ITEM_H+GAP)))
                rows = (len(all_items)+cols-1)//cols if all_items else 0
                if self._mid_fix_positions and path not in self._mid_fixed_layout:
                    self._mid_fixed_layout[path] = {n: (i//cols, i%cols) for i,(n,_,_) in enumerate(all_items)}
            self._mid_icon_data = items
            self._mid_icon_lookup = {
                (int((iy - GAP) // (ITEM_H + GAP)), int((ix - GAP) // (ITEM_W + GAP))): item
                for item in items
                for ix, iy in [(item[3], item[4])]
            }
            canvas.configure(scrollregion=(0, 0, cw, rows*(ITEM_H+GAP)+GAP if rows else 100))
            _draw()

        def _visible_items(pad_rows=2):
            top = canvas.canvasy(0)
            bottom = canvas.canvasy(canvas.winfo_height() or 400)
            pad = pad_rows * (ITEM_H + GAP)
            row_h = ITEM_H + GAP
            first_row = max(0, int((top - pad - GAP) // row_h))
            last_row = max(first_row, int((bottom + pad - GAP) // row_h) + 1)
            items = []
            for row in range(first_row, last_row + 1):
                for col in range(layout_cols[0]):
                    item = self._mid_icon_lookup.get((row, col))
                    if item:
                        items.append(item)
            return items

        def _get_thumb(fp, ext):
            try:
                stat = os.stat(fp)
                key = (fp, stat.st_mtime_ns, stat.st_size, thumb_size)
            except OSError:
                return None
            cached = self._cache_get_thumb(key)
            if cached is not None or key in self._mid_thumb_cache:
                return cached
            if ext in FAST_IMG_EXTS and stat.st_size <= FAST_THUMB_INLINE_MAX_BYTES:
                img = make_pillow_thumbnail(fp, thumb_size[0], thumb_size[1])
                if img is not None:
                    try:
                        from PIL import ImageTk
                        photo = ImageTk.PhotoImage(img)
                        self._cache_put_thumb(key, photo)
                        return photo
                    except Exception:
                        self._cache_put_thumb(key, THUMB_FAILED)
                        return THUMB_FAILED
            self._schedule_thumb(key, fp, thumb_size)
            return None

        def _draw():
            self._mid_redraw_after = None
            canvas.delete("all")
            visible_items = _visible_items()
            for name, fp, is_dir, ix, iy in visible_items:
                sel = fp in self._mid_selected; hov = fp == self._hovered_path
                bg = ""
                outline = "#ddd"
                width = 1
                if sel:
                    bg = "#e8f0fe"
                    outline = "#2d7ff9"
                    width = 2
                elif hov:
                    bg = "#f5f5f5"
                    outline = "#ccc"
                canvas.create_rectangle(ix, iy, ix+ITEM_W, iy+ITEM_H,
                                        fill=bg, outline=outline, width=width)
                thumb = None
                ext = os.path.splitext(name)[1].lower()
                can_preview = preview and not is_dir and ext in THUMBNAIL_EXTS
                if can_preview:
                    thumb = _get_thumb(fp, ext)
                media_top = iy + 5
                media_bottom = iy + ITEM_H - NAME_H - 3
                media_mid_y = (media_top + media_bottom) // 2
                if thumb and thumb is not THUMB_FAILED:
                    canvas.create_rectangle(ix+5, media_top, ix+ITEM_W-5, media_bottom,
                                            fill="#ffffff", outline="#e0e0e0")
                    canvas.create_image(ix+ITEM_W//2, media_mid_y,
                                        image=thumb, anchor=tk.CENTER)
                else:
                    if can_preview and thumb is not THUMB_FAILED:
                        canvas.create_rectangle(ix+5, media_top, ix+ITEM_W-5, media_bottom,
                                                fill="#f3f6f8", outline="#d5dde5")
                        canvas.create_text(ix+ITEM_W//2, media_mid_y,
                                           text="加载中",
                                           font=("Microsoft YaHei UI", max(7, NAME_FONT)),
                                           fill="#7a8793")
                    else:
                        icon = "📁" if is_dir else get_file_icon(name)
                        ei = get_emoji_image(icon, ICON_FONT)
                        if ei:
                            canvas.create_image(ix+ITEM_W//2, media_mid_y,
                                                image=ei, anchor=tk.CENTER)
                        else:
                            canvas.create_text(ix+ITEM_W//2, media_mid_y, text=icon,
                                               font=("Segoe UI Emoji", ICON_FONT), fill="black")
                max_name = max(8, ITEM_W // 7)
                display = name if len(name) <= max_name else name[:max(4, max_name-3)] + "..."
                canvas.create_text(ix+ITEM_W//2, iy+ITEM_H-6, anchor=tk.S,
                                   text=display, font=("Microsoft YaHei UI", NAME_FONT),
                                   width=ITEM_W-6, fill="black")
            if not self._mid_icon_data:
                msg = "没有匹配项" if self._search_query else "此文件夹为空"
                canvas.create_text((canvas.winfo_width() or 400)//2, 60, text=msg,
                                   font=("Microsoft YaHei UI", 11), fill="gray")
            if self._mid_rubber_rect:
                rx,ry,rw,rh = self._mid_rubber_rect
                canvas.create_rectangle(rx,ry,rx+rw,ry+rh,outline="#1a73e8",width=2,fill="#d0e8ff",stipple="gray12")
        self._mid_draw_func = _draw

        def _redraw_on_scroll(*args):
            canvas.yview(*args)
            self._schedule_mid_draw(1)

        vsb.config(command=_redraw_on_scroll)

        def _schedule_draw(delay=16):
            self._schedule_mid_draw(delay)

        def _find_item(x,y):
            cx=canvas.canvasx(x); cy=canvas.canvasy(y)
            col = int((cx - GAP) // (ITEM_W + GAP))
            row = int((cy - GAP) // (ITEM_H + GAP))
            item = self._mid_icon_lookup.get((row, col))
            if item:
                n,fp,d,ix,iy = item
                if ix<=cx<=ix+ITEM_W and iy<=cy<=iy+ITEM_H:
                    return (n,fp,d)
            return None

        # Mouse wheel
        def _on_enter_wheel(_):
            canvas.bind_all("<MouseWheel>", _on_mousewheel)
        def _on_leave_wheel(_):
            canvas.unbind_all("<MouseWheel>")
        def _on_mousewheel(e):
            canvas.yview_scroll(int(-1*(e.delta/120)), "units")
            self._schedule_mid_draw(1)
        canvas.bind("<Enter>", _on_enter_wheel)
        canvas.bind("<Leave>", _on_leave_wheel)
        canvas.bind("<Configure>", lambda e: _layout())

        # Motion / hover
        def _on_motion(e):
            item = _find_item(e.x, e.y)
            fp = item[1] if item else None
            if fp != self._hovered_path:
                self._hovered_path = fp
                if fp:
                    name,_,isd = item
                    if isd: self.mid_status.config(text="  📁 "+name)
                    else:
                        try:
                            mt, sz = file_info(fp)
                            self.mid_status.config(text=f"  {get_file_icon(name)} {name}  |  {sz}  |  {mt}")
                        except: self.mid_status.config(text=f"  {get_file_icon(name)} {name}")
                else: self.mid_status.config(text="")
                _schedule_draw()
        canvas.bind("<Motion>", _on_motion)

        # Double-click to open
        def _on_double(e):
            item = _find_item(e.x, e.y)
            if item:
                n,fp,isd = item
                self._open_path_from_double_click(fp, self._middle_source or "left")
        canvas.bind("<Double-Button-1>", lambda e: _on_double(e))

        # Right-click context menu
        def _on_right(e):
            item = _find_item(e.x, e.y)
            if item:
                self._show_context_menu(e, item[1], self._middle_source or "left")
            elif self._middle_path:
                self._show_folder_empty_menu(e, self._middle_path, self._middle_source or "left")
        canvas.bind("<Button-3>", lambda e: _on_right(e))

        def _select_item_for_click(e):
            item = _find_item(e.x, e.y)
            if not item:
                return None
            fp = item[1]
            if e.state & 0x0004:
                if fp in self._mid_selected:
                    self._mid_selected.remove(fp)
                else:
                    self._mid_selected.add(fp)
            elif fp not in self._mid_selected:
                self._mid_selected = {fp}
            _draw()
            return item

        # Rubber band selection
        def _rb_press(e):
            if _find_item(e.x, e.y):
                _select_item_for_click(e)
                return  # 点在图标上，不启动框选
            self._mid_rubber_start = (canvas.canvasx(e.x), canvas.canvasy(e.y))
            self._mid_rubber_rect = None; self._mid_rubber_active = True
            self.root.bind_all("<B1-Motion>", _rb_drag_all)
            self.root.bind_all("<ButtonRelease-1>", _rb_release_all)
            if not (e.state & 0x0004): self._mid_selected.clear()
        def _rb_drag_all(e):
            if not self._mid_rubber_active or self._mid_rubber_start is None: return
            ox,oy = self._mid_rubber_start
            cx = canvas.canvasx(e.x_root - canvas.winfo_rootx())
            cy = canvas.canvasy(e.y_root - canvas.winfo_rooty())
            rx,ry = min(ox,cx), min(oy,cy); rw,rh = abs(cx-ox), abs(cy-oy)
            self._mid_rubber_rect = (rx,ry,rw,rh)
            sel = set()
            for n,fp,d,ix,iy in _visible_items(pad_rows=1):
                if not (ix+ITEM_W<rx or ix>rx+rw or iy+ITEM_H<ry or iy>ry+rh): sel.add(fp)
            self._mid_selected = sel; _schedule_draw()
        def _rb_release_all(e):
            self._mid_rubber_active=False; self._mid_rubber_start=None; self._mid_rubber_rect=None
            self.root.unbind_all("<B1-Motion>"); self.root.unbind_all("<ButtonRelease-1>"); _draw()
        canvas.bind("<ButtonPress-1>", _rb_press)

        # Drag from icons to bottom
        _mid_drag_data = [None]
        canvas.bind("<ButtonPress-1>", lambda e: _drag_start(e), "+")
        canvas.bind("<B1-Motion>", lambda e: _drag_move(e), "+")
        canvas.bind("<ButtonRelease-1>", lambda e: _drag_end(e), "+")
        def _drag_start(e):
            _mid_drag_data[0] = (e.x_root, e.y_root)
        def _drag_move(e):
            if _mid_drag_data[0] is None or self._mid_rubber_active or not self._mid_selected: return
            sx,sy = _mid_drag_data[0]
            if abs(e.x_root-sx)<8 and abs(e.y_root-sy)<8: return
            if hasattr(self,'_mid_drag_label') and self._mid_drag_label:
                self._mid_drag_label.destroy()
            target = self._find_bottom_target(e.x_root, e.y_root)
            action = "复制" if self._drag_copy_mode else "移动"
            text = f"📂 {len(self._mid_selected)}\n{action}" if target else f"📂 {len(self._mid_selected)}"
            self._mid_drag_label = tk.Label(
                self.root, text=text, bg="#2d7ff9", fg="white",
                font=("Microsoft YaHei UI", 9), relief=tk.RAISED,
                borderwidth=2, justify=tk.CENTER)
            self._mid_drag_label.place(x=e.x_root-self.root.winfo_rootx()+10,y=e.y_root-self.root.winfo_rooty()+10)
        def _drag_end(e):
            if hasattr(self,'_mid_drag_label') and self._mid_drag_label:
                self._mid_drag_label.place_forget(); self._mid_drag_label = None
            _mid_drag_data[0] = None
            if self._mid_rubber_active or not self._mid_selected: return
            target = self._find_bottom_target(e.x_root, e.y_root)
            if target:
                self._start_bottom_transfer(list(self._mid_selected), target)

        _layout()
        sv = self._mid_scroll_pos.get(path)
        if sv: self.root.after_idle(lambda: canvas.yview_moveto(sv[0]))
        self._mid_icon_canvas = canvas
    def _mid_set_selection(self, paths):
        self._mid_selected = set(paths)
    def _mid_clear_selection(self):
        self._mid_selected.clear()

    def _find_bottom_target(self, root_x, root_y):
        """找出 (root_x, root_y) 落在哪个底部卡片上"""
        cards = getattr(self.bottom_canvas, "folder_cards", [])
        if not cards:
            return None
        bc = self.bottom_canvas
        # 获取底部 canvas 的根坐标
        cx = bc.winfo_rootx()
        cy = bc.winfo_rooty()
        cw = bc.winfo_width()
        ch = bc.winfo_height()
        if not (cx <= root_x <= cx + cw and cy <= root_y <= cy + ch):
            return None
        # 计算在 canvas 内的坐标（考虑滚动偏移）
        scroll_x = bc.canvasx(0)
        lx = root_x - cx + scroll_x
        ly = root_y - cy
        for card in cards:
            if card.x <= lx <= card.x + card.w and card.y <= ly <= card.y + card.h:
                return card.folder_path
        return None

    # ══════════ 主题 ══════════

    def _set_theme(self, name):
        self._theme = name
        self.theme_btn.config(text={"white": "主题 ▼", "gray": "主题 ▼",
                                     "black": "主题 ▼"}.get(name, "主题 ▼"))
        self._apply_theme()
        self._save_settings()

    def _set_custom_theme(self):
        from tkinter import colorchooser
        c = colorchooser.askcolor(title="选择主背景色", parent=self.root)
        if c and c[1]:
            THEMES["custom"] = {
                "bg": c[1], "panel": c[1], "path": c[1],
                "list": c[1], "fg": "black", "sel": "#e8f0fe",
                "mid_bg": c[1], "tb_bg": c[1],
            }
            self._set_theme("custom")

    def _toggle_preview(self):
        self._preview_mode = self.preview_var.get()
        target = self._middle_path
        source = self._middle_source or "left"
        if not target or not os.path.isdir(target):
            if self.current_path and os.path.isdir(self.current_path):
                target = self.current_path
                source = "left"
            elif self.right_current_path and os.path.isdir(self.right_current_path):
                target = self.right_current_path
                source = "right"
        if target and os.path.isdir(target):
            self._show_in_middle(target, source)
        self._save_settings()

    def _apply_theme(self):
        t = THEMES.get(self._theme, THEMES["white"])
        self.root.config(bg=t["bg"])
        for frame_id in ("h_frame", "middle_frame", "left_frame", "right_frame"):
            f = getattr(self, frame_id, None)
            if f and f.winfo_exists():
                f.config(bg=t["panel"])
        # 递归更新所有子控件
        def _recolor(w):
            try:
                if isinstance(w, tk.Listbox):
                    w.config(bg=t["list"], fg=t["fg"])
                elif isinstance(w, tk.Frame):
                    cur = w.cget("bg")
                    if cur != "white" or self._theme != "white":
                        w.config(bg=t["panel"])
                elif isinstance(w, tk.Label):
                    cur = w.cget("bg")
                    if cur and cur != "white" or self._theme != "white":
                        w.config(bg=t["panel"], fg=t["fg"])
                elif isinstance(w, tk.Canvas):
                    w.config(bg=t["bg"])
            except:
                pass
            for c in w.winfo_children():
                _recolor(c)
        try:
            _recolor(self.root)
        except:
            pass
        if hasattr(self, "mid_tb") and self.mid_tb:
            self.mid_tb.config(bg=t["tb_bg"])
        if hasattr(self, "mid_content") and self.mid_content:
            self.mid_content.config(bg=t["mid_bg"])
        # 路径栏
        for name in ("left_frame", "right_frame"):
            f = getattr(self, name, None)
            if f:
                for child in f.winfo_children():
                    if isinstance(child, tk.Frame):
                        child.config(bg=t["path"])
        if self._middle_path:
            self._show_in_middle(self._middle_path, self._middle_source or "left")

    def _save_settings(self):
        data = {
            "zoom": self._mid_zoom, "gap": self._mid_gap,
            "name_font_scale": self._mid_name_font_scale,
            "sort_by": self._mid_sort_by, "sort_asc": self._mid_sort_asc,
            "drag_copy": self._drag_copy_mode, "fix_positions": self._mid_fix_positions,
            "theme": self._theme, "preview": self._preview_mode,
            "filter_kind": self._filter_kind,
            "conflict_mode": self._conflict_mode,
            "bottom_folders": self.bottom_folders,
            "move_favorites": self.move_favorites,
            "bottom_favorites": self.bottom_favorites,
            "card_states": self._card_states,
        }
        try:
            with open(os.path.join(app_base_dir(), "settings.json"),
                      "w", encoding="utf-8") as f:
                json.dump(data, f, indent=2, ensure_ascii=False)
        except OSError:
            pass

    def _load_settings(self):
        try:
            p = os.path.join(app_base_dir(), "settings.json")
            with open(p, encoding="utf-8") as f:
                data = json.load(f)
            self._mid_zoom = data.get("zoom", 100)
            self._mid_gap = data.get("gap", 8)
            self._mid_name_font_scale = data.get("name_font_scale", 100)
            self._mid_sort_by = data.get("sort_by", "name")
            self._mid_sort_asc = data.get("sort_asc", True)
            self._drag_copy_mode = data.get("drag_copy", False)
            self._mid_fix_positions = data.get("fix_positions", False)
            self._theme = data.get("theme", "white")
            self._preview_mode = True
            self._filter_kind = data.get("filter_kind", "all")
            if self._filter_kind not in FILTER_LABELS:
                self._filter_kind = "all"
            self._conflict_mode = data.get("conflict_mode", "rename")
            if self._conflict_mode not in CONFLICT_LABELS:
                self._conflict_mode = "rename"
            self.bottom_folders = [
                p for p in data.get("bottom_folders", [])
                if isinstance(p, str) and os.path.isdir(p)
            ]
            self.move_favorites = normalize_folder_list(data.get("move_favorites", []))
            self.bottom_favorites = normalize_folder_list(data.get("bottom_favorites", []))
            self._card_states = data.get("card_states", {})
        except (OSError, json.JSONDecodeError):
            pass

    def _open_app_settings(self):
        """软件设置对话框"""
        win = tk.Toplevel(self.root)
        win.title("软件设置")
        win.geometry("420x380")
        win.resizable(False, False)
        win.transient(self.root)
        win.grab_set()

        # ── 拖拽模式 ──
        cb_var = tk.BooleanVar(value=self._drag_copy_mode)
        ttk.Checkbutton(win, text="拖拽到底部时改为复制（否则为移动）",
                        variable=cb_var).pack(anchor=tk.W, padx=20, pady=(15, 2))

        fix_var = tk.BooleanVar(value=self._mid_fix_positions)
        ttk.Checkbutton(win, text="移动文件后保持位置固定（不自动补齐）",
                        variable=fix_var).pack(anchor=tk.W, padx=20, pady=(2, 5))

        conflict_frame = ttk.Frame(win)
        conflict_frame.pack(anchor=tk.W, padx=20, pady=(4, 5))
        ttk.Label(conflict_frame, text="重名冲突:").pack(side=tk.LEFT)
        conflict_var = tk.StringVar(value=self._conflict_mode)
        conflict_box = ttk.Combobox(
            conflict_frame, textvariable=conflict_var, state="readonly", width=12,
            values=list(CONFLICT_LABELS.values()))
        conflict_box.set(CONFLICT_LABELS.get(self._conflict_mode, "自动重命名"))
        conflict_box.pack(side=tk.LEFT, padx=6)

        ttk.Separator(win, orient=tk.HORIZONTAL).pack(fill=tk.X, padx=20, pady=8)

        # ── 缩放 ──
        zoom_frame = ttk.Frame(win)
        zoom_frame.pack(anchor=tk.W, padx=20, pady=3)
        ttk.Label(zoom_frame, text="图标缩放 (25–1000%):").pack(side=tk.LEFT)

        zoom_entry = ttk.Entry(zoom_frame, width=6)
        zoom_entry.insert(0, str(self._mid_zoom))
        zoom_entry.pack(side=tk.LEFT, padx=6)

        def _zoom_apply():
            try:
                v = max(25, min(1000, int(zoom_entry.get())))
            except: v = 100
            self._mid_zoom = v
            self.zoom_lbl.config(text=f"{v}%")
            if self._middle_path and os.path.isdir(self._middle_path):
                self._show_in_middle(self._middle_path, self._middle_source or "left")
            zoom_entry.delete(0, tk.END)
            zoom_entry.insert(0, str(v))

        ttk.Button(zoom_frame, text="应用", command=_zoom_apply).pack(side=tk.LEFT)

        # ── 间距 ──
        gap_frame = ttk.Frame(win)
        gap_frame.pack(anchor=tk.W, padx=20, pady=3)
        ttk.Label(gap_frame, text="图标间距 (0–200px):").pack(side=tk.LEFT)

        gap_entry = ttk.Entry(gap_frame, width=6)
        gap_entry.insert(0, str(self._mid_gap))
        gap_entry.pack(side=tk.LEFT, padx=6)

        def _gap_apply():
            try:
                v = max(0, min(200, int(gap_entry.get())))
            except: v = 8
            self._mid_gap = v
            self.gap_lbl.config(text=f"间距 {v}")
            if self._middle_path and os.path.isdir(self._middle_path):
                self._show_in_middle(self._middle_path, self._middle_source or "left")
            gap_entry.delete(0, tk.END)
            gap_entry.insert(0, str(v))

        ttk.Button(gap_frame, text="应用", command=_gap_apply).pack(side=tk.LEFT)

        # ── 文件名字体大小 ──
        ttk.Separator(win, orient=tk.HORIZONTAL).pack(fill=tk.X, padx=20, pady=8)

        name_frame = ttk.Frame(win)
        name_frame.pack(anchor=tk.W, padx=20, pady=3)
        ttk.Label(name_frame, text="文件名大小 (25–300%):").pack(side=tk.LEFT)

        name_entry = ttk.Entry(name_frame, width=6)
        name_entry.insert(0, str(self._mid_name_font_scale))
        name_entry.pack(side=tk.LEFT, padx=6)

        def _name_apply():
            try:
                v = max(25, min(300, int(name_entry.get())))
            except: v = 100
            self._mid_name_font_scale = v
            if self._middle_path and os.path.isdir(self._middle_path):
                self._show_in_middle(self._middle_path, self._middle_source or "left")
            name_entry.delete(0, tk.END)
            name_entry.insert(0, str(v))

        ttk.Button(name_frame, text="应用", command=_name_apply).pack(side=tk.LEFT)

        # ── 按钮 ──
        ttk.Separator(win, orient=tk.HORIZONTAL).pack(fill=tk.X, padx=20, pady=10)

        def _save():
            self._drag_copy_mode = cb_var.get()
            old_fix = self._mid_fix_positions
            self._mid_fix_positions = fix_var.get()
            label_to_mode = {v: k for k, v in CONFLICT_LABELS.items()}
            self._conflict_mode = label_to_mode.get(conflict_var.get(), "rename")
            if old_fix and not self._mid_fix_positions:
                self._mid_fixed_layout.clear()
                if self._middle_path and os.path.isdir(self._middle_path):
                    self._show_in_middle(self._middle_path, self._middle_source or "left")
            self._save_settings()
            win.destroy()

        def _reset_default():
            self._mid_zoom = 100; self._mid_gap = 8; self._mid_name_font_scale = 100
            self._save_settings()
            self.zoom_lbl.config(text="100%")
            self.gap_lbl.config(text="间距 8")
            zoom_entry.delete(0, tk.END); zoom_entry.insert(0, "100")
            gap_entry.delete(0, tk.END); gap_entry.insert(0, "8")
            name_entry.delete(0, tk.END); name_entry.insert(0, "100")
            if self._middle_path and os.path.isdir(self._middle_path):
                self._show_in_middle(self._middle_path, self._middle_source or "left")

        btn_row = tk.Frame(win)
        btn_row.pack(pady=(5, 10))
        ttk.Button(btn_row, text="重置为默认", command=_reset_default).pack(side=tk.LEFT, padx=5)
        ttk.Button(btn_row, text="保存", command=_save).pack(side=tk.LEFT, padx=5)

    def _resolve_conflict_dest(self, dest, mode):
        if not os.path.exists(dest):
            return dest
        if mode == "skip":
            return None
        if mode == "rename":
            return unique_dest_path(os.path.dirname(dest), os.path.basename(dest))
        if mode == "overwrite":
            return dest
        return unique_dest_path(os.path.dirname(dest), os.path.basename(dest))

    def _move_to_bottom(self, src_path, dst_folder, copy_mode=None, conflict_mode=None):
        if not os.path.exists(src_path) or not os.path.isdir(dst_folder):
            return None
        name = os.path.basename(src_path)
        dest = os.path.join(dst_folder, name)
        if copy_mode is None:
            copy_mode = self._drag_copy_mode
        if conflict_mode is None:
            conflict_mode = self._conflict_mode
        if os.path.normcase(os.path.abspath(src_path)) == os.path.normcase(os.path.abspath(dest)):
            if copy_mode and conflict_mode == "overwrite":
                conflict_mode = "rename"
            elif not copy_mode:
                return "skipped"
        dest = self._resolve_conflict_dest(dest, conflict_mode)
        if not dest:
            return "skipped"
        try:
            if os.path.exists(dest) and conflict_mode == "overwrite":
                if os.path.isdir(dest):
                    shutil.rmtree(dest)
                else:
                    os.remove(dest)
            if copy_mode:
                copy_path_cancellable(src_path, dest, self._transfer_cancel)
            else:
                move_path_cancellable(src_path, dest, self._transfer_cancel)
            return dest
        except (Exception, TransferCancelled):
            return None

    def _start_bottom_transfer(self, paths, target):
        if self._transfer_running:
            messagebox.showinfo("正在处理", "已有文件正在移动或复制，请等当前任务完成后再操作。")
            return
        valid_paths = [p for p in paths if os.path.exists(p)]
        if not valid_paths or not os.path.isdir(target):
            return
        source_folder = self._middle_path
        fixed_positions = self._mid_fix_positions
        is_copy = self._drag_copy_mode
        conflict_mode = self._conflict_mode
        if conflict_mode == "ask":
            conflict_mode = self._ask_conflict_mode(valid_paths, target)
            if not conflict_mode:
                return
        self._transfer_running = True
        self._transfer_cancel = threading.Event()
        self._transfer_total = len(valid_paths)
        self._transfer_done = 0
        self._transfer_status_var.set(f"正在{'复制' if is_copy else '移动'} 0/{len(valid_paths)}")
        self._transfer_progress_var.set(0)
        self.transfer_panel.pack(side=tk.BOTTOM, fill=tk.X, before=self.mid_status)
        self._show_toast(f"正在{'复制' if is_copy else '移动'} {len(valid_paths)} 项...", duration=1800)

        def _worker():
            failed = []
            done = []
            skipped = []
            cancelled = False
            for index, path in enumerate(valid_paths, 1):
                if self._transfer_cancel.is_set():
                    cancelled = True
                    break
                try:
                    self.root.after_idle(
                        self._update_transfer_status,
                        index - 1, len(valid_paths), os.path.basename(path), is_copy)
                except tk.TclError:
                    pass
                result = self._move_to_bottom(path, target, is_copy, conflict_mode)
                if result and result != "skipped":
                    done.append((path, result))
                elif result == "skipped":
                    skipped.append(path)
                elif self._transfer_cancel.is_set():
                    cancelled = True
                    break
                else:
                    failed.append(path)
            try:
                self.root.after_idle(
                    self._finish_bottom_transfer,
                    done, failed, skipped, len(valid_paths), source_folder, fixed_positions, is_copy, cancelled)
            except tk.TclError:
                pass

        self._transfer_thread = threading.Thread(target=_worker, daemon=True)
        self._transfer_thread.start()

    def _ask_conflict_mode(self, paths, target):
        conflicts = [
            os.path.basename(path) for path in paths
            if os.path.exists(os.path.join(target, os.path.basename(path)))
        ]
        if not conflicts:
            return "rename"
        win = tk.Toplevel(self.root)
        win.title("重名冲突")
        win.geometry("360x210")
        win.resizable(False, False)
        win.transient(self.root)
        win.grab_set()
        result = {"mode": None}
        text = f"有 {len(conflicts)} 个项目重名，怎么处理？"
        ttk.Label(win, text=text).pack(anchor=tk.W, padx=18, pady=(16, 8))
        sample = "\n".join(conflicts[:4])
        if len(conflicts) > 4:
            sample += f"\n...及另外 {len(conflicts)-4} 个"
        ttk.Label(win, text=sample, foreground="gray").pack(anchor=tk.W, padx=18, pady=(0, 8))
        row = ttk.Frame(win)
        row.pack(pady=10)

        def choose(mode):
            result["mode"] = mode
            win.destroy()

        ttk.Button(row, text="自动重命名", command=lambda: choose("rename")).pack(side=tk.LEFT, padx=4)
        ttk.Button(row, text="跳过", command=lambda: choose("skip")).pack(side=tk.LEFT, padx=4)
        ttk.Button(row, text="覆盖", command=lambda: choose("overwrite")).pack(side=tk.LEFT, padx=4)
        ttk.Button(win, text="取消", command=lambda: choose(None)).pack(pady=(4, 0))
        self.root.wait_window(win)
        return result["mode"]

    def _update_transfer_status(self, done, total, name, is_copy):
        self._transfer_done = done
        self._transfer_total = total
        action = "复制" if is_copy else "移动"
        self._transfer_status_var.set(f"正在{action} {done}/{total}  {name}")
        if total:
            self._transfer_progress_var.set(done * 100 / total)

    def _finish_bottom_transfer(self, done, failed, skipped, total, source_folder, fixed_positions, is_copy, cancelled):
        self._transfer_running = False
        self._transfer_thread = None
        self._transfer_cancel.clear()
        self._transfer_status_var.set("")
        self._transfer_progress_var.set(0)
        self.transfer_panel.pack_forget()
        moved = [src for src, _ in done]
        ok = len(done)
        if fixed_positions and not is_copy:
            moved_set = set(moved)
            if source_folder and source_folder in self._mid_fixed_layout:
                for path in moved:
                    self._mid_fixed_layout[source_folder].pop(os.path.basename(path), None)
            self._mid_icon_data = [item for item in getattr(self, "_mid_icon_data", [])
                                   if item[1] not in moved_set]
            self._mid_selected.clear()
            if self._mid_draw_func:
                self._mid_draw_func()
        elif fixed_positions:
            self._mid_selected.clear()
            if self._mid_draw_func:
                self._mid_draw_func()
        else:
            self._mid_selected.clear()
            if source_folder and os.path.isdir(source_folder):
                self._show_in_middle(source_folder, self._middle_source or "left")
        if done:
            action = "复制" if is_copy else "移动"
            target_folder = os.path.dirname(done[0][1])
            self._log_history(action, f"{action} {ok} 项到 {target_folder}", [dst for _, dst in done])
            self._push_undo(
                action, [(src, dst) for src, dst in done],
                undo_kind="delete" if is_copy else "move")
        if cancelled:
            self._show_toast(f"已中断，完成 {ok}/{total} 项")
        elif ok:
            self._show_toast(f"✅ 成功{'复制' if is_copy else '移动'} {ok} 项")
        if skipped:
            self._show_toast(f"已跳过 {len(skipped)} 个重名项目", duration=2200)
        if failed:
            names = "\n".join(os.path.basename(p) for p in failed[:10])
            if len(failed) > 10:
                names += f"\n...及另外 {len(failed)-10}"
            messagebox.showerror("失败", "以下文件操作失败：\n" + names)

    def _cancel_transfer(self):
        if self._transfer_running:
            self._transfer_cancel.set()
            self._transfer_status_var.set("正在中断当前任务...")

    def _on_close(self):
        if self._transfer_running:
            if not messagebox.askyesno(
                    "文件正在移动",
                    "还有文件正在移动或复制，确定要中断并退出吗？\n\n选择“否”会继续等待当前任务完成。"):
                return
            self._transfer_cancel.set()
        self.root.destroy()

    def _show_toast(self, message, duration=2000):
        """在底部显示一个短暂的通知"""
        lbl = tk.Label(self.mid_content, text=message,
                       font=("Microsoft YaHei UI", 10),
                       bg="#323232", fg="white", padx=16, pady=8)
        lbl.place(relx=0.5, rely=0.95, anchor=tk.S)
        self.root.after(duration, lbl.destroy)

    def _on_mid_tree_right_click(self, e, tree, folder_path):
        iid = tree.identify_row(e.y)
        if iid:
            text = tree.item(iid, "text")
            name = display_icon_name(text)
            fp = os.path.join(folder_path, name)
            if os.path.exists(fp):
                self._show_context_menu(e, fp, self._middle_source or "left")
                return
        if self._middle_path:
            self._show_folder_empty_menu(e, self._middle_path, self._middle_source or "left")

    def _on_mid_tree_double_click(self, e, tree, folder_path):
        iid = tree.identify_row(e.y)
        if not iid:
            return
        text = tree.item(iid, "text")
        name = display_icon_name(text)
        fp = os.path.join(folder_path, name)
        if not os.path.exists(fp):
            return
        self._open_path_from_double_click(fp, self._middle_source or "left")

    def _show_mid_file(self, path):
        ext = os.path.splitext(path)[1].lower()
        text_exts = {'.txt', '.py', '.md', '.json', '.xml', '.html', '.css', '.js',
                     '.ini', '.cfg', '.log', '.csv', '.yaml', '.yml', '.toml',
                     '.conf', '.bat', '.cmd', '.ps1', '.sh', '.rb', '.java',
                     '.c', '.cpp', '.h', '.hpp', '.rs', '.go', '.vue', '.ts',
                     '.jsx', '.tsx', '.lua', '.sql', '.r', '.m', '.swift',
                     '.kt', '.gradle', '.properties', '.env', '.gitignore',
                     '.dockerfile'}
        if ext in text_exts:
            self._show_mid_text(path)
        elif ext in VID_EXTS:
            self._show_mid_video_preview(path)
        elif ext in IMG_EXTS:
            self._show_mid_image(path)
        elif ext in THUMBNAIL_EXTS:
            self._show_mid_thumbnail_file(path)
        else:
            self._show_mid_icon(path)

    def _show_mid_text(self, path):
        f_top = tk.Frame(self.mid_content, bg="white")
        f_top.pack(fill=tk.BOTH, expand=True)
        text_w = tk.Text(f_top, font=("Consolas", 10), wrap=tk.NONE, bg="white")
        vsb = ttk.Scrollbar(f_top, orient=tk.VERTICAL, command=text_w.yview)
        hsb = ttk.Scrollbar(f_top, orient=tk.HORIZONTAL, command=text_w.xview)
        text_w.configure(yscrollcommand=vsb.set, xscrollcommand=hsb.set)
        vsb.pack(side=tk.RIGHT, fill=tk.Y)
        hsb.pack(side=tk.BOTTOM, fill=tk.X)
        text_w.pack(fill=tk.BOTH, expand=True)
        try:
            with open(path, 'r', encoding='utf-8') as f:
                text_w.insert(tk.END, f.read())
        except UnicodeDecodeError:
            try:
                with open(path, 'r', encoding='gbk') as f:
                    text_w.insert(tk.END, f.read())
            except Exception:
                text_w.insert(tk.END, "[无法解码此文件]")
        except Exception:
            text_w.insert(tk.END, "[无法读取文件]")
        text_w.config(state=tk.DISABLED)
        tk.Label(self.mid_content, text=os.path.basename(path),
                 font=("Microsoft YaHei UI", 9), bg="#f0f0f0",
                 anchor=tk.W).pack(fill=tk.X, before=f_top)

    def _show_mid_video_preview(self, path):
        img = make_thumbnail_image(path, 720, 420)
        wrap = tk.Frame(self.mid_content, bg="white")
        wrap.pack(fill=tk.BOTH, expand=True)

        holder = tk.Frame(wrap, bg="white")
        holder.place(relx=0.5, rely=0.48, anchor=tk.CENTER)

        if img is not None:
            from PIL import ImageTk
            photo = ImageTk.PhotoImage(img)
            thumb = tk.Label(holder, image=photo, bg="white", cursor="hand2")
            thumb.image = photo
            thumb.pack(pady=(0, 10))
            thumb.bind("<Double-Button-1>", lambda e: self._open_internal_video(path))
        else:
            icon = tk.Label(holder, text="🎬", font=("Segoe UI Emoji", 72),
                            bg="white", cursor="hand2")
            icon.pack(pady=(0, 10))
            icon.bind("<Double-Button-1>", lambda e: self._open_internal_video(path))

        tk.Label(holder, text=os.path.basename(path),
                 font=("Microsoft YaHei UI", 11), bg="white",
                 wraplength=520).pack(pady=(0, 8))
        ttk.Button(holder, text="播放", command=lambda: self._open_internal_video(path)).pack()
        tk.Label(self.mid_content, text=os.path.basename(path),
                 font=("Microsoft YaHei UI", 9), bg="#f0f0f0",
                 anchor=tk.W).pack(fill=tk.X, side=tk.BOTTOM)

    def _open_internal_video(self, path):
        if not path or not os.path.exists(path):
            return
        base_dir = app_base_dir()
        player_exe = os.path.join(base_dir, "video_player_qt.exe")
        player_py = os.path.join(os.path.dirname(__file__), "video_player_qt.py")
        if os.path.exists(player_exe):
            cmd = [player_exe, path]
            cwd = base_dir
        elif os.path.exists(player_py):
            cmd = [sys.executable, player_py, path]
            cwd = os.path.dirname(__file__)
        else:
            messagebox.showerror("视频播放失败", "找不到内置视频播放器文件。")
            return
        try:
            subprocess.Popen(
                cmd,
                cwd=cwd,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except Exception as ex:
            messagebox.showerror("视频播放失败", str(ex))

    def _show_mid_image(self, path):
        try:
            from PIL import Image, ImageOps, ImageSequence
            _register_extra_pillow_decoders()
            with Image.open(path) as img:
                try:
                    img = next(ImageSequence.Iterator(img)).copy()
                except Exception:
                    img = img.copy()
                try:
                    img = ImageOps.exif_transpose(img)
                except Exception:
                    pass
                if img.mode not in ("RGB", "RGBA"):
                    img = img.convert("RGBA")
        except Exception:
            self._show_mid_thumbnail_file(path)
            return

        self._setup_mid_image_viewer(path, img)

    def _show_mid_thumbnail_file(self, path):
        self.mid_content.update_idletasks()
        max_w = max(300, self.mid_content.winfo_width() - 40)
        max_h = max(240, self.mid_content.winfo_height() - 80)
        img = make_thumbnail_image(path, max_w, max_h)
        if img is None:
            self._show_mid_icon(path, "没有可用的缩略图解码器")
            return

        self._setup_mid_image_viewer(path, img)

    def _setup_mid_image_viewer(self, path, img):
        old_after = getattr(self, "_img_render_after", None)
        if old_after is not None:
            try:
                self.root.after_cancel(old_after)
            except tk.TclError:
                pass
        self._img_orig = img
        self._img_zoom = 100
        self._img_fit = True
        self._img_pan_x = 0
        self._img_pan_y = 0
        self._img_drag_start = None
        self._img_photo = None
        self._img_item = None
        self._img_display_size = None
        self._img_render_key = None
        self._img_render_after = None

        tk.Label(self.mid_content, text=os.path.basename(path),
                 font=("Microsoft YaHei UI", 9), bg="#f0f0f0",
                 anchor=tk.W).pack(fill=tk.X, side=tk.BOTTOM)

        ctrl = tk.Frame(self.mid_content, bg="#e8e8e8", height=30)
        ctrl.pack(fill=tk.X, side=tk.BOTTOM)
        self._img_zoom_lbl = tk.Label(ctrl, text="100%", bg="#e8e8e8", width=6)
        tk.Button(ctrl, text="−", width=2, bg="#ddd", relief=tk.FLAT,
                  command=self._img_zoom_out).pack(side=tk.LEFT, padx=4, pady=2)
        self._img_zoom_lbl.pack(side=tk.LEFT, padx=2)
        tk.Button(ctrl, text="+", width=2, bg="#ddd", relief=tk.FLAT,
                  command=self._img_zoom_in).pack(side=tk.LEFT, padx=2, pady=2)
        tk.Button(ctrl, text="适合窗口", bg="#ddd", relief=tk.FLAT,
                  command=self._img_zoom_fit).pack(side=tk.LEFT, padx=6, pady=2)
        self._img_zoom_lbl.bind("<Button-1>", lambda e: self._img_zoom_custom())

        self._img_canvas = tk.Canvas(self.mid_content, bg="white", highlightthickness=0)
        self._img_canvas.pack(fill=tk.BOTH, expand=True)
        self._img_canvas.bind("<MouseWheel>", self._img_on_wheel)
        self._img_canvas.bind("<Double-Button-1>", lambda e: self._img_zoom_fit())
        self._img_canvas.bind("<ButtonPress-1>", self._img_press)
        self._img_canvas.bind("<B1-Motion>", self._img_drag)
        self._img_canvas.bind("<ButtonRelease-1>", self._img_release)
        self._img_canvas.bind("<Configure>", self._img_on_canvas_configure)

        self._schedule_img_render()

    def _schedule_img_render(self, delay=10):
        if not getattr(self, "_img_canvas", None):
            return
        if getattr(self, "_img_render_after", None) is None:
            self._img_render_after = self.root.after(delay, self._img_render)

    def _img_on_canvas_configure(self, _):
        if getattr(self, "_img_fit", False):
            self._schedule_img_render()
        else:
            self._img_update_position()

    def _img_render(self):
        self._img_render_after = None
        if not getattr(self, "_img_canvas", None):
            return
        try:
            if not self._img_canvas.winfo_exists():
                return
        except tk.TclError:
            return
        from PIL import Image, ImageTk
        orig = self._img_orig
        cw = self._img_canvas.winfo_width()
        ch = self._img_canvas.winfo_height()
        if cw < 20 or ch < 20:
            self._schedule_img_render(30)
            return
        zoom = self._img_zoom / 100.0
        if self._img_fit:
            scale = min(cw / max(1, orig.width), ch / max(1, orig.height))
            scale = max(0.01, scale)
            nw = max(1, int(orig.width * scale))
            nh = max(1, int(orig.height * scale))
            self._img_pan_x = 0
            self._img_pan_y = 0
            self._img_zoom = max(1, int(round(scale * 100)))
        else:
            nw = max(10, int(orig.width * zoom))
            nh = max(10, int(orig.height * zoom))
        render_key = (id(orig), nw, nh)
        if self._img_render_key != render_key:
            img = orig.resize((nw, nh), Image.LANCZOS)
            if img.mode == "RGBA":
                bg = Image.new("RGBA", img.size, (255, 255, 255, 255))
                bg.alpha_composite(img)
                img = bg.convert("RGB")
            photo = ImageTk.PhotoImage(img)
            self._img_canvas.delete("all")
            self._img_photo = photo
            self._img_display_size = (nw, nh)
            self._img_render_key = render_key
            self._img_item = self._img_canvas.create_image(0, 0, image=photo, anchor=tk.CENTER)
            self._img_canvas.image = photo
        self._img_update_position()
        self._img_zoom_lbl.config(text=f"{self._img_zoom}%")

    def _img_update_position(self):
        if not getattr(self, "_img_canvas", None) or not getattr(self, "_img_item", None):
            return
        try:
            if not self._img_canvas.winfo_exists():
                return
            cw = self._img_canvas.winfo_width()
            ch = self._img_canvas.winfo_height()
            self._img_canvas.coords(
                self._img_item,
                cw // 2 + self._img_pan_x,
                ch // 2 + self._img_pan_y)
        except tk.TclError:
            pass

    def _img_zoom_in(self):
        self._img_fit = False
        self._img_zoom = min(500, self._img_zoom + 10)
        self._schedule_img_render()

    def _img_zoom_out(self):
        self._img_fit = False
        self._img_zoom = max(10, self._img_zoom - 10)
        self._schedule_img_render()

    def _img_zoom_fit(self):
        self._img_fit = True
        self._img_pan_x = 0
        self._img_pan_y = 0
        self._schedule_img_render()

    def _img_zoom_custom(self):
        from tkinter import simpledialog
        v = simpledialog.askinteger("缩放", "缩放比例 (10–500):",
                                    initialvalue=self._img_zoom, minvalue=10, maxvalue=500)
        if v is not None:
            self._img_fit = False
            self._img_zoom = v
            self._schedule_img_render()

    def _img_on_wheel(self, e):
        old_zoom = self._img_zoom
        old_scale = self._img_zoom / 100.0
        if self._img_display_size:
            old_scale = self._img_display_size[0] / max(1, self._img_orig.width)
        cw = self._img_canvas.winfo_width()
        ch = self._img_canvas.winfo_height()
        rel_x = e.x - (cw // 2 + self._img_pan_x)
        rel_y = e.y - (ch // 2 + self._img_pan_y)
        if e.delta > 0:
            self._img_zoom = min(500, self._img_zoom + 10)
        else:
            self._img_zoom = max(10, self._img_zoom - 10)
        if old_zoom != self._img_zoom:
            self._img_fit = False
            new_scale = self._img_zoom / 100.0
            ratio = new_scale / max(0.01, old_scale)
            self._img_pan_x = int(e.x - cw // 2 - rel_x * ratio)
            self._img_pan_y = int(e.y - ch // 2 - rel_y * ratio)
            self._schedule_img_render()

    def _img_press(self, e):
        if not self._img_fit and getattr(self, "_img_item", None):
            self._img_drag_start = (e.x, e.y)
            self._img_canvas.config(cursor="fleur")

    def _img_drag(self, e):
        if self._img_drag_start:
            dx = e.x - self._img_drag_start[0]
            dy = e.y - self._img_drag_start[1]
            self._img_pan_x += dx
            self._img_pan_y += dy
            self._img_drag_start = (e.x, e.y)
            self._img_update_position()

    def _img_release(self, e):
        self._img_drag_start = None
        if getattr(self, "_img_canvas", None):
            try:
                self._img_canvas.config(cursor="")
            except tk.TclError:
                pass

    def _show_mid_icon(self, path, reason="无法预览此文件"):
        name = os.path.basename(path)
        ext = os.path.splitext(name)[1].upper() or "(无扩展名)"
        tk.Label(self.mid_content, text="📄", font=("Segoe UI", 64),
                 bg="white").pack(expand=True, pady=(20, 0))
        tk.Label(self.mid_content, text=name,
                 font=("Microsoft YaHei UI", 11), bg="white",
                 wraplength=300).pack()
        tk.Label(self.mid_content,
                 text=f"类型: {ext}   |   {reason}",
                 font=("Microsoft YaHei UI", 9), foreground="gray",
                 bg="white").pack()

    # ── 统一右键菜单 ──

    def _show_context_menu(self, e, path, source):
        if not path or not os.path.exists(path):
            return
        menu = tk.Menu(self.root, tearoff=0)
        is_dir = os.path.isdir(path)
        menu.add_command(label="打开(O)", command=lambda: os.startfile(path))
        menu.add_command(label="打开方式(H)...",
                         command=lambda: self._ctx_open_with(path))
        menu.add_separator()
        menu.add_command(label="复制(C)", command=lambda: self._ctx_copy(path))
        menu.add_command(label="剪切(T)", command=lambda: self._ctx_cut(path))
        menu.add_separator()
        menu.add_command(label="删除(D)", command=lambda: self._ctx_delete(path, source))
        menu.add_command(label="重命名(M)", command=lambda: self._ctx_rename(path, source))
        menu.add_separator()
        menu.add_command(label="属性(R)", command=lambda: self._ctx_properties(path))
        if is_dir:
            menu.add_separator()
            menu.add_command(label="收藏为被移动文件夹",
                             command=lambda p=path: self._add_move_favorite(p))
            menu.add_command(label="收藏为底部目标文件夹",
                             command=lambda p=path: self._add_bottom_favorite(p))
            menu.add_command(label="设置底部文件夹",
                             command=lambda p=path: self._add_to_bottom(p))
        menu.post(e.x_root, e.y_root)

    def _show_folder_empty_menu(self, e, folder_path, source):
        menu = tk.Menu(self.root, tearoff=0)
        menu.add_command(label="新建文件夹",
                         command=lambda: self._ctx_new_folder(folder_path, source))
        menu.add_separator()
        if self._clip_path and os.path.exists(self._clip_path):
            menu.add_command(label="粘贴(P)",
                             command=lambda: self._ctx_paste(folder_path))
        else:
            menu.add_command(label="粘贴(P)", state=tk.DISABLED)
        menu.add_separator()
        menu.add_command(label="属性(R)",
                         command=lambda: self._ctx_properties(folder_path))
        menu.add_separator()
        menu.add_command(label="收藏为被移动文件夹",
                         command=lambda p=folder_path: self._add_move_favorite(p))
        menu.add_command(label="收藏为底部目标文件夹",
                         command=lambda p=folder_path: self._add_bottom_favorite(p))
        menu.post(e.x_root, e.y_root)

    def _ctx_new_folder(self, parent, source):
        if not parent or not os.path.isdir(parent):
            return
        name = simpledialog.askstring("新建文件夹", "文件夹名称:", parent=self.root)
        if not name:
            return
        try:
            path = os.path.join(parent, name)
            if os.path.exists(path):
                messagebox.showerror("错误", "该名称已存在")
                return
            os.mkdir(path)
            # 刷新对应的视图
            self._refresh_source_view(source)
            if self._middle_path and os.path.isdir(self._middle_path):
                self._show_in_middle(self._middle_path, self._middle_source or "left")
        except Exception as ex:
            messagebox.showerror("创建失败", str(ex))

    def _refresh_source_view(self, source):
        if source == "left" and self.current_path:
            self.load_directory(self.current_path)
        elif source == "right" and self.right_current_path:
            self._load_right_directory(self.right_current_path)

    def _ctx_copy(self, path):
        self._clip_path = path
        self._clip_is_cut = False

    def _ctx_cut(self, path):
        self._clip_path = path
        self._clip_is_cut = True

    def _ctx_open_with(self, path):
        if not open_with_dialog(path):
            messagebox.showerror("打开方式失败", "无法打开 Windows 打开方式对话框。")

    def _ctx_paste(self, target):
        if not self._clip_path or not os.path.exists(self._clip_path):
            return
        dst_dir = target if os.path.isdir(target) else os.path.dirname(target)
        if not dst_dir or not os.path.isdir(dst_dir):
            return
        name = os.path.basename(self._clip_path)
        dest = os.path.join(dst_dir, name)
        mode = self._conflict_mode
        same_path = os.path.normcase(os.path.abspath(self._clip_path)) == os.path.normcase(os.path.abspath(dest))
        if same_path and self._clip_is_cut:
            self._show_toast("已跳过：源文件和目标位置相同")
            return
        if same_path and not self._clip_is_cut and mode == "overwrite":
            mode = "rename"
        if mode == "ask" and os.path.exists(dest):
            mode = self._ask_conflict_mode([self._clip_path], dst_dir)
            if not mode:
                return
        dest = self._resolve_conflict_dest(dest, mode)
        if not dest:
            self._show_toast("已跳过重名项目")
            return
        try:
            if os.path.exists(dest) and mode == "overwrite":
                if os.path.isdir(dest):
                    shutil.rmtree(dest)
                else:
                    os.remove(dest)
            if self._clip_is_cut:
                src = self._clip_path
                shutil.move(src, dest)
                self._clip_path = None
                self._push_undo("剪切粘贴", [(src, dest)])
                self._log_history("移动", f"移动到 {dst_dir}", [dest])
            else:
                if os.path.isdir(self._clip_path):
                    shutil.copytree(self._clip_path, dest)
                else:
                    shutil.copy2(self._clip_path, dest)
                self._push_undo("复制粘贴", [(self._clip_path, dest)], undo_kind="delete")
                self._log_history("复制", f"复制到 {dst_dir}", [dest])
            self._refresh_middle(dst_dir, source="left")
        except Exception as ex:
            messagebox.showerror("粘贴失败", str(ex))

    def _ctx_delete(self, path, source):
        name = os.path.basename(path)
        if not messagebox.askyesno("确认删除", f"确定要将「{name}」移入回收站吗？"):
            return
        try:
            parent = os.path.dirname(path)
            if not send_to_recycle_bin(path):
                raise RuntimeError("无法移入回收站")
            self._log_history("删除", f"移入回收站: {name}", [path])
            self._refresh_middle(parent, source)
        except Exception as ex:
            messagebox.showerror("删除失败", str(ex))

    def _ctx_rename(self, path, source):
        name = os.path.basename(path)
        new_name = simpledialog.askstring("重命名", "新名称:", initialvalue=name)
        if not new_name or new_name == name:
            return
        parent = os.path.dirname(path)
        try:
            new_path = os.path.join(parent, new_name)
            os.rename(path, new_path)
            self._push_undo("重命名", [(path, new_path)])
            self._log_history("重命名", f"{name} -> {new_name}", [new_path])
            self._show_in_middle(new_path if os.path.isdir(new_path) else parent, source)
        except Exception as ex:
            messagebox.showerror("重命名失败", str(ex))

    def _ctx_properties(self, path):
        if not show_windows_properties(path):
            messagebox.showerror("属性失败", "无法打开 Windows 属性窗口。")

    def _refresh_middle(self, path, source="left"):
        if path and os.path.isdir(path):
            self._show_in_middle(path, source)

    def _on_mid_folder_right_click(self, e):
        lb = e.widget
        idx = lb.nearest(e.y)
        if idx >= 0:
            bbox = lb.bbox(idx)
            if bbox and bbox[1] <= e.y < bbox[1] + bbox[3]:
                text = lb.get(idx)
                path = self._resolve_path(text, self._middle_path)
                if path:
                    self._show_context_menu(e, path, self._middle_source or "left")
                return
        if self._middle_path:
            self._show_folder_empty_menu(e, self._middle_path, self._middle_source or "left")

    def _on_mid_folder_double_click(self, e):
        lb = e.widget
        sel = lb.curselection()
        if not sel:
            return
        text = lb.get(sel[0])
        path = self._resolve_path(text, self._middle_path)
        if not path:
            return
        self._open_path_from_double_click(path, self._middle_source or "left")

    # ── 右侧面板 ──

    def _setup_right(self):
        outer = tk.Frame(self.h_frame)
        self.right_frame = outer
        pf = tk.Frame(outer, bg="#e0e0e0")
        pf.pack(fill=tk.X)

        ttk.Button(pf, text="↹", width=3, command=self._sync_right_to_left).pack(
            side=tk.LEFT, padx=(4, 2), pady=4)

        self.right_path_var = tk.StringVar()
        self.right_entry = ttk.Entry(pf, textvariable=self.right_path_var)
        self.right_entry.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(2, 2), pady=4)
        ttk.Button(pf, text="浏览", command=self._browse_right).pack(
            side=tk.RIGHT, padx=(2, 4), pady=4)

        lf = ttk.Frame(outer)
        lf.pack(fill=tk.BOTH, expand=True)
        sb = ttk.Scrollbar(lf, orient=tk.VERTICAL)
        self.right_file_list = tk.Listbox(
            lf, font=("Microsoft YaHei UI", 10),
            selectmode=tk.SINGLE, yscrollcommand=sb.set)
        sb.config(command=self.right_file_list.yview)
        sb.pack(side=tk.RIGHT, fill=tk.Y)
        self.right_file_list.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        self.right_file_list.bind("<Double-Button-1>", self._on_double_right)
        self.right_file_list.bind("<Button-3>", self._on_right_click_right)
        self.right_file_list.bind("<<ListboxSelect>>", self._on_select_right)

        self.right_current_path = None
        self._show_drives_right()

    def _add_left_sync_btn(self):
        for child in self.left_frame.winfo_children():
            if isinstance(child, tk.Frame):
                pf = child
                break
        else:
            return
        ttk.Button(pf, text="↹", width=3, command=self._sync_left_to_right).pack(
            side=tk.RIGHT, padx=(2, 0), pady=4, before=self.browse_btn)
        self.browse_btn.pack_forget()
        self.browse_btn.pack(side=tk.RIGHT, padx=(2, 4), pady=4)

    # ── 同步 ──

    def _sync_left_to_right(self):
        if self.current_path is None:
            self._show_drives_right()
        else:
            self._load_right_directory(self.current_path)

    def _sync_right_to_left(self):
        if self.right_current_path is None:
            self._show_drives_left()
        else:
            self.load_directory(self.right_current_path)

    def _load_directory_into(self, path, listbox, path_var,
                             current_attr, scroll_positions):
        path = os.path.normpath(path)
        current = getattr(self, current_attr, None)
        if current:
            try:
                scroll_positions[current] = listbox.yview()
            except tk.TclError:
                pass

        setattr(self, current_attr, path)
        path_var.set(path)
        listbox.delete(0, tk.END)
        try:
            dirs, files = safe_scandir(path)
        except PermissionError:
            listbox.insert(tk.END, "[权限不足]")
            return
        except OSError:
            listbox.insert(tk.END, "[无法访问]")
            return

        parent = os.path.dirname(path)
        listbox.insert(tk.END, ".." if parent != path else "📁 所有磁盘")
        sort_names(path, dirs)
        sort_names(path, files)
        rows = [f"📁 {d}" for d in dirs] + [f"📄 {f}" for f in files]
        if rows:
            listbox.insert(tk.END, *rows)

        saved = scroll_positions.get(path)
        if saved:
            def restore_scroll():
                if (getattr(self, current_attr, None) == path and
                        listbox.winfo_exists()):
                    listbox.yview_moveto(saved[0])
            self.root.after_idle(restore_scroll)

    def _show_drives(self, listbox, path_var, current_attr):
        setattr(self, current_attr, None)
        path_var.set("所有磁盘")
        listbox.delete(0, tk.END)
        rows = [f"📁 {drive}" for drive in list_drives()]
        if rows:
            listbox.insert(tk.END, *rows)

    # ── 右侧目录浏览（含磁盘列表） ──

    def _load_right_directory(self, path):
        self._load_directory_into(path, self.right_file_list, self.right_path_var,
                                  "right_current_path", self._right_scroll_pos)
        if self._preview_mode and path and os.path.isdir(path):
            self._show_in_middle(path, "right")

    def _show_drives_right(self):
        self._show_drives(self.right_file_list, self.right_path_var,
                          "right_current_path")

    def _browse_right(self):
        initial = self.right_current_path if self.right_current_path else os.getcwd()
        folder = filedialog.askdirectory(initialdir=initial)
        if folder:
            self._load_right_directory(folder)

    def _on_double_right(self, e):
        sel = self.right_file_list.curselection()
        if not sel:
            return
        text = self.right_file_list.get(sel[0])
        name = display_icon_name(text)
        if name == "..":
            self._load_right_directory(os.path.dirname(self.right_current_path))
        elif name == "所有磁盘":
            self._show_drives_right()
        else:
            fp = name if self.right_current_path is None else os.path.join(self.right_current_path, name)
            if os.path.isdir(fp):
                self._load_right_directory(fp)
            elif os.path.exists(fp):
                self._open_path_from_double_click(fp, "right")

    def _on_right_click_right(self, e):
        idx = self.right_file_list.nearest(e.y)
        if idx >= 0:
            bbox = self.right_file_list.bbox(idx)
            if bbox and bbox[1] <= e.y < bbox[1] + bbox[3]:
                text = self.right_file_list.get(idx)
                if text == "..":
                    return
                name = display_icon_name(text)
                if name == "所有磁盘":
                    return
                full = name if self.right_current_path is None else os.path.join(self.right_current_path, name)
                self._show_context_menu(e, full, "right")
                return
        if self.right_current_path:
            self._show_folder_empty_menu(e, self.right_current_path, "right")

    # ── 底部文件夹栏 ──

    def _setup_bottom(self):
        bf = ttk.Frame(self.v_paned, relief=tk.SUNKEN, borderwidth=1)
        self.v_paned.add(bf, weight=1)

        self.bottom_canvas = tk.Canvas(bf, height=80, highlightthickness=0)
        hs = ttk.Scrollbar(bf, orient=tk.HORIZONTAL,
                           command=self.bottom_canvas.xview)
        self.bottom_canvas.configure(xscrollcommand=hs.set)
        hs.pack(side=tk.BOTTOM, fill=tk.X)
        self.bottom_canvas.pack(fill=tk.BOTH, expand=True)

        self.bottom_canvas.folder_cards = []
        self.bottom_canvas._update_scrollregion = self._update_bottom_scroll

        self.bottom_canvas.bind("<Configure>", self._on_canvas_resize)

        def bind_wheel(_):
            self.bottom_canvas.bind_all("<MouseWheel>", self._on_bottom_wheel)

        def unbind_wheel(_):
            self.bottom_canvas.unbind_all("<MouseWheel>")

        self.bottom_canvas.bind("<Enter>", bind_wheel)
        self.bottom_canvas.bind("<Leave>", unbind_wheel)

    def _update_bottom_scroll(self):
        cards = getattr(self.bottom_canvas, "folder_cards", [])
        if not cards:
            self.bottom_canvas.configure(scrollregion="0 0 100 100")
            return
        max_r = max(c.x + c.w for c in cards) + 20
        max_b = max(c.y + c.h for c in cards) + 20
        self.bottom_canvas.configure(scrollregion=f"0 0 {max_r} {max_b}")

    def _on_canvas_resize(self, e):
        changed = False
        for card in self.bottom_canvas.folder_cards:
            nx, ny, nw, nh = card._clamp(card.x, card.y, card.w, card.h)
            if (nx, ny, nw, nh) != (card.x, card.y, card.w, card.h):
                card.x, card.y, card.w, card.h = nx, ny, nw, nh
                card._apply_geometry()
                changed = True
        if changed:
            self._update_bottom_scroll()

    def _on_bottom_wheel(self, e):
        self.bottom_canvas.xview_scroll(int(-1 * (e.delta / 120)), "units")

    def rebuild_bottom(self):
        for c in getattr(self.bottom_canvas, "folder_cards", []):
            if c.folder_path in self.bottom_folders:
                self._card_states[c.folder_path] = {
                    "x": c.x, "y": c.y, "w": c.w, "h": c.h}
        for p in list(self._card_states.keys()):
            if p not in self.bottom_folders:
                del self._card_states[p]
        for c in getattr(self.bottom_canvas, "folder_cards", []):
            c.destroy()
        self.bottom_canvas.folder_cards = []
        if not self.bottom_folders:
            self.bottom_canvas.configure(scrollregion="0 0 100 100")
            return
        new_cards = []
        next_x = CARD_GAP
        for folder in self.bottom_folders:
            state = self._card_states.get(folder)
            if state and state["w"] > 0 and state["h"] > 0:
                x, y, w, h = state["x"], state["y"], state["w"], state["h"]
            else:
                x, y = next_x, CARD_GAP
                w, h = DEFAULT_CARD_W, DEFAULT_CARD_H
                self._card_states[folder] = {"x": x, "y": y, "w": w, "h": h}
                next_x = x + w + CARD_GAP
            card = FolderCard(self.bottom_canvas, folder, x, y, w, h,
                              on_delete=self._remove_one)
            new_cards.append(card)
        self.bottom_canvas.folder_cards = new_cards
        self._update_bottom_scroll()

    def _remove_one(self, path):
        if path in self.bottom_folders:
            self.bottom_folders.remove(path)
            if path in self._card_states:
                del self._card_states[path]
            self.rebuild_bottom()
            self._save_settings()

    # ══════════ 工具栏动作 ══════════

    def _open_settings(self):
        cur = self.current_path if self.current_path else os.getcwd()
        dlg = AddFoldersDialog(self.root, self.bottom_folders, cur)
        if dlg.result is not None:
            self.bottom_folders = dlg.result
            self._save_card_states()
            self.rebuild_bottom()
            self._save_settings()

    def _open_favorite_folders(self):
        cur = self._middle_path if self._middle_path and os.path.isdir(self._middle_path) else self.current_path
        dlg = FavoriteFoldersDialog(
            self.root,
            self.move_favorites,
            self.bottom_favorites,
            cur,
            self.bottom_folders)
        if dlg.result is None:
            return
        self.move_favorites = dlg.result["move_favorites"]
        self.bottom_favorites = dlg.result["bottom_favorites"]
        if dlg.result["apply"]:
            move_folder = dlg.result.get("move_folder")
            bottom_folders = dlg.result.get("bottom_folders")
            if move_folder:
                self._show_in_middle(move_folder, "left")
            if bottom_folders is not None:
                self._save_card_states()
                self.bottom_folders = bottom_folders
                self.rebuild_bottom()
        self._save_settings()

    def _add_move_favorite(self, path):
        folders = normalize_folder_list([*self.move_favorites, path])
        if folders != self.move_favorites:
            self.move_favorites = folders
            self._save_settings()
            self._show_toast("已收藏为被移动文件夹")

    def _add_bottom_favorite(self, path):
        folders = normalize_folder_list([*self.bottom_favorites, path])
        if folders != self.bottom_favorites:
            self.bottom_favorites = folders
            self._save_settings()
            self._show_toast("已收藏为底部目标文件夹")

    def _favorite_current_middle(self):
        path = self._middle_path if self._middle_path and os.path.isdir(self._middle_path) else self.current_path
        if path and os.path.isdir(path):
            self._add_move_favorite(path)

    def _favorite_current_bottom(self):
        before = list(self.bottom_favorites)
        self.bottom_favorites = normalize_folder_list([*self.bottom_favorites, *self.bottom_folders])
        if self.bottom_favorites != before:
            self._save_settings()
            self._show_toast("已收藏当前底部栏")

    def _save_card_states(self):
        for c in getattr(self.bottom_canvas, "folder_cards", []):
            self._card_states[c.folder_path] = {
                "x": c.x, "y": c.y, "w": c.w, "h": c.h}

    # ══════════ 左侧目录浏览（含磁盘列表） ══════════

    def load_directory(self, path):
        self._load_directory_into(path, self.file_list, self.path_var,
                                  "current_path", self._left_scroll_pos)
        if self._preview_mode and path and os.path.isdir(path):
            self._show_in_middle(path, "left")

    def _show_drives_left(self):
        self._show_drives(self.file_list, self.path_var, "current_path")

    def _browse(self):
        initial = self.current_path if self.current_path else os.getcwd()
        folder = filedialog.askdirectory(initialdir=initial)
        if folder:
            self.load_directory(folder)

    def _on_double(self, e):
        sel = self.file_list.curselection()
        if not sel:
            return
        text = self.file_list.get(sel[0])
        name = display_icon_name(text)
        if name == "..":
            self.load_directory(os.path.dirname(self.current_path))
        elif name == "所有磁盘":
            self._show_drives_left()
        else:
            fp = name if self.current_path is None else os.path.join(self.current_path, name)
            if os.path.isdir(fp):
                self.load_directory(fp)
            elif os.path.exists(fp):
                self._open_path_from_double_click(fp, "left")

    def _on_right_click(self, e):
        idx = self.file_list.nearest(e.y)
        if idx >= 0:
            bbox = self.file_list.bbox(idx)
            if bbox and bbox[1] <= e.y < bbox[1] + bbox[3]:
                text = self.file_list.get(idx)
                if text == "..":
                    return
                name = display_icon_name(text)
                if name == "所有磁盘":
                    return
                full = name if self.current_path is None else os.path.join(self.current_path, name)
                self._show_context_menu(e, full, "left")
                return
        if self.current_path:
            self._show_folder_empty_menu(e, self.current_path, "left")

    def _add_to_bottom(self, path):
        if path not in self.bottom_folders:
            self.bottom_folders.append(path)
            self.rebuild_bottom()
            self._save_settings()

    def run(self):
        self.root.mainloop()


if __name__ == "__main__":
    app = FileSorterApp()
    app.run()

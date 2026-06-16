import sys, os, shutil, time, math, subprocess, io, json
from collections import OrderedDict
from PySide6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
    QSplitter, QToolBar, QPushButton, QMenu, QFileSystemModel,
    QTreeView, QListView, QListWidget, QListWidgetItem,
    QLabel, QScrollArea, QFrame, QDialog, QCheckBox,
    QButtonGroup, QRadioButton, QDialogButtonBox, QLineEdit,
    QProgressBar, QStatusBar, QAbstractItemView, QMenuBar,
    QSizePolicy, QGridLayout, QComboBox, QStyleFactory,
    QInputDialog, QMessageBox, QColorDialog, QToolButton,
    QApplication, QStyle, QSpacerItem, QSlider, QGroupBox,
    QFileIconProvider, QStackedWidget, QTreeWidget, QTreeWidgetItem,
    QPlainTextEdit, QHeaderView, QWidgetAction,
)
from PySide6.QtCore import (
    Qt, QDir, QSize, QPoint, QRect, QMimeData, QUrl,
    Signal, Slot, QTimer, QThread, QModelIndex, QFileInfo,
    QByteArray, QDataStream, QIODevice, QRectF,
)
from PySide6.QtGui import (
    QDrag, QPainter, QPen, QBrush, QColor, QFont,
    QPixmap, QIcon, QAction, QKeySequence, QPalette,
    QFontMetrics, QTextDocument, QStandardItemModel,
    QStandardItem, QDropEvent, QDragEnterEvent, QDragMoveEvent,
    QMouseEvent, QWheelEvent, QPaintEvent, QShowEvent,
    QDesktopServices, QClipboard, QMovie, QTextOption,
)

APP_BUILD = "thumb-preview-2026-05-17"
__version__ = "1.0.1"

# ── 文件类型图标 ──
FILE_ICON_MAP = {
    "📝": {".txt",".md",".json",".xml",".yml",".yaml",".toml",".ini",".cfg",
           ".conf",".log",".csv",".py",".js",".ts",".jsx",".tsx",".html",
           ".css",".vue",".java",".c",".cpp",".h",".hpp",".rs",".go",
           ".lua",".sql",".rb",".php",".swift",".kt",".gradle",
           ".properties",".env",".gitignore",".dockerfile",".bat",
           ".ps1",".sh",".bash",".zsh"},
    "🖼️": {".png",".jpg",".jpeg",".gif",".bmp",".ico",".webp",".svg"},
    "🎵": {".mp3",".wav",".flac",".aac",".ogg",".wma",".m4a"},
    "🎬": {".mp4",".avi",".mkv",".mov",".wmv",".flv",".webm"},
    "📦": {".zip",".rar",".7z",".tar",".gz",".bz2",".xz",".zst"},
    "⚙️": {".exe",".dll",".msi",".bin",".apk"},
}

def file_icon(name):
    ext = os.path.splitext(name)[1].lower()
    for icon, exts in FILE_ICON_MAP.items():
        if ext in exts:
            return icon
    return "📄"

TEXT_EXTS = {".txt",".md",".json",".xml",".yml",".yaml",".toml",".ini",".cfg",
             ".conf",".log",".csv",".py",".js",".ts",".jsx",".tsx",".html",
             ".css",".vue",".java",".c",".cpp",".h",".hpp",".rs",".go",
             ".lua",".sql",".rb",".php",".swift",".kt",".gradle",
             ".properties",".env",".gitignore",".dockerfile",".bat",
             ".ps1",".sh",".bash",".zsh",".cnf"}
IMG_EXTS = {".png",".jpg",".jpeg",".jpe",".jfif",".gif",".bmp",".ico",
            ".webp",".svg",".tiff",".tif",".psd",".xcf",".heic",".heif",
            ".avif",".tga",".ppm",".pgm",".pnm",".raw",".dng",".cr2",
            ".cr3",".nef",".arw",".orf",".rw2",".raf",".sr2",".pef"}
PDF_EXTS = {".pdf"}
VID_EXTS = {".mp4",".avi",".mkv",".mov",".wmv",".flv",".webm",".m4v",
            ".mts",".m2ts",".ts",".mpg",".mpeg",".3gp",".ogv"}
THUMBNAIL_EXTS = IMG_EXTS | PDF_EXTS | VID_EXTS

def size_fmt(s):
    for u in ('B','KB','MB','GB'):
        if s < 1024: return f"{s:.1f} {u}"
        s /= 1024
    return f"{s:.1f} TB"

THUMB_CACHE_LIMIT = 500
PREVIEW_RESIZE_DEBOUNCE_MS = 80
_thumb_cache = OrderedDict()

def normalize_folder_list(paths, must_exist=True):
    result = []
    seen = set()
    for path in paths or []:
        if not isinstance(path, str) or not path.strip():
            continue
        folder = os.path.normpath(path)
        key = os.path.normcase(folder)
        if key in seen:
            continue
        if must_exist and not os.path.isdir(folder):
            continue
        seen.add(key)
        result.append(folder)
    return result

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

def make_thumb_pixmap(path, max_w, max_h):
    try:
        stat = os.stat(path)
        key = (path, stat.st_mtime_ns, stat.st_size, int(max_w), int(max_h))
    except OSError:
        return QPixmap()
    cached = _thumb_cache.get(key)
    if cached is not None:
        _thumb_cache.move_to_end(key)
        return QPixmap(cached)

    ext = os.path.splitext(path)[1].lower()
    pix = QPixmap()
    if ext in IMG_EXTS:
        pix = QPixmap(path)
    if pix.isNull() and ext in PDF_EXTS:
        pix = _pdf_thumb_pixmap(path, max_w, max_h)
    if pix.isNull() and ext in VID_EXTS:
        pix = _video_thumb_pixmap(path, max_w, max_h)
    if pix.isNull():
        pix = _pillow_thumb_pixmap(path, max_w, max_h)

    if not pix.isNull():
        pix = pix.scaled(int(max_w), int(max_h), Qt.KeepAspectRatio,
                         Qt.SmoothTransformation)
        _thumb_cache[key] = QPixmap(pix)
        _thumb_cache.move_to_end(key)
        while len(_thumb_cache) > THUMB_CACHE_LIMIT:
            _thumb_cache.popitem(last=False)
    return pix

def _pillow_thumb_pixmap(path, max_w, max_h):
    try:
        from PIL import Image, ImageOps, ImageSequence
        try:
            import pillow_heif
            pillow_heif.register_heif_opener()
        except Exception:
            pass
        try:
            import pillow_avif
            pillow_avif.register_avif_opener()
        except Exception:
            pass
        with Image.open(path) as img:
            try:
                img = next(ImageSequence.Iterator(img)).copy()
            except Exception:
                img = img.copy()
            try:
                img = ImageOps.exif_transpose(img)
            except Exception:
                pass
            img.thumbnail((int(max_w), int(max_h)), Image.LANCZOS)
            if img.mode not in ("RGB", "RGBA"):
                img = img.convert("RGBA")
            buf = io.BytesIO()
            img.save(buf, format="PNG")
        pix = QPixmap()
        pix.loadFromData(buf.getvalue(), "PNG")
        return pix
    except Exception:
        return QPixmap()

def _pdf_thumb_pixmap(path, max_w, max_h):
    try:
        import fitz
        with fitz.open(path) as doc:
            if not doc.page_count:
                return QPixmap()
            page = doc.load_page(0)
            rect = page.rect
            scale = min(max_w / rect.width, max_h / rect.height, 2.0)
            scale = max(scale, 0.1)
            pm = page.get_pixmap(matrix=fitz.Matrix(scale, scale), alpha=False)
            pix = QPixmap()
            pix.loadFromData(pm.tobytes("png"), "PNG")
            return pix
    except Exception:
        return QPixmap()

def _video_thumb_pixmap(path, max_w, max_h):
    try:
        import cv2
        cap = cv2.VideoCapture(path)
        if not cap.isOpened():
            return QPixmap()
        frames = cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0
        if frames > 10:
            cap.set(cv2.CAP_PROP_POS_FRAMES, min(frames - 1, max(1, frames * 0.1)))
        ok, frame = cap.read()
        cap.release()
        if not ok or frame is None:
            return QPixmap()
        frame = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        from PIL import Image
        img = Image.fromarray(frame)
        img.thumbnail((int(max_w), int(max_h)), Image.LANCZOS)
        buf = io.BytesIO()
        img.save(buf, format="PNG")
        pix = QPixmap()
        pix.loadFromData(buf.getvalue(), "PNG")
        return pix
    except Exception:
        return QPixmap()


# ═══════════════════════════════════════════
#  中间面板（工具栏 + 内容区）
# ═══════════════════════════════════════════

class MiddlePanel(QWidget):
    file_dropped = Signal(str, list)
    go_up_signal = Signal()
    path_changed = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._current_path = None
        self._source = "left"
        self._view_mode = "icons"
        self._sort_by = "name"
        self._sort_asc = True
        self._zoom = 100
        self._gap = 8
        self._name_scale = 100
        self._fix_positions = False
        self._fixed_layout = {}
        self._scroll_pos = {}
        self._selected = set()
        self._clip_path = None
        self._clip_is_cut = False
        self._thumbnail_mode = True
        self._setup_ui()

    def _setup_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        # ── 工具栏 ──
        tb = QWidget()
        tb.setFixedHeight(36)
        tb.setStyleSheet("background:#e8e8e8;")
        tlay = QHBoxLayout(tb)
        tlay.setContentsMargins(4, 0, 4, 0)
        tlay.setSpacing(2)

        self.back_btn = QPushButton("⬆ 返回")
        self.back_btn.setFixedWidth(70)
        self.back_btn.clicked.connect(self._go_up)
        tlay.addWidget(self.back_btn)

        tlay.addWidget(QLabel("查看"))
        self.view_cb = QComboBox()
        self.view_cb.addItems(["中图标", "列表", "详细信息", "大图标"])
        self.view_cb.currentIndexChanged.connect(self._on_view_change)
        tlay.addWidget(self.view_cb)

        tlay.addWidget(QLabel("排序"))
        self.sort_cb = QComboBox()
        self.sort_cb.addItems(["名称", "修改日期", "类型", "大小"])
        self.sort_cb.currentIndexChanged.connect(self._on_sort_change)
        tlay.addWidget(self.sort_cb)

        self.order_btn = QPushButton("⬆")
        self.order_btn.setFixedWidth(26)
        self.order_btn.clicked.connect(self._toggle_order)
        tlay.addWidget(self.order_btn)

        tlay.addSpacing(10)
        self.zoom_lbl = QLabel("100%")
        self.gap_lbl = QLabel("间距 8")
        self._add_label(tlay, "缩放")
        self._make_control(tlay, "−", self._zoom_out, self.zoom_lbl, "+", self._zoom_in)
        self.zoom_lbl.mousePressEvent = lambda e: self._edit_zoom()

        tlay.addSpacing(6)
        self._add_label(tlay, "间距")
        self._make_control(tlay, "−", self._gap_down, self.gap_lbl, "+", self._gap_up)
        self.gap_lbl.mousePressEvent = lambda e: self._edit_gap()

        layout.addWidget(tb)

        # ── 状态栏 ──
        self.status_bar = QLabel("")
        self.status_bar.setFixedHeight(22)
        self.status_bar.setStyleSheet("background:#f0f0f0; color:gray; padding:0 8px; font-size:11px;")
        layout.addWidget(self.status_bar)

        # ── 内容区 ──
        self.stack = QStackedWidget()
        layout.addWidget(self.stack)

        # Page 0: 图标视图
        self.icon_view = IconViewWidget(self)
        self.stack.addWidget(self.icon_view)

        # Page 1: 列表视图
        self.list_widget = QListWidget()
        self.list_widget.itemDoubleClicked.connect(self._on_list_double)
        self.list_widget.setContextMenuPolicy(Qt.CustomContextMenu)
        self.list_widget.customContextMenuRequested.connect(self._on_list_context)
        self.stack.addWidget(self.list_widget)

        # Page 2: 详细信息
        self.detail_tree = QTreeWidget()
        self.detail_tree.setHeaderLabels(["名称", "修改日期", "类型", "大小"])
        self.detail_tree.setRootIsDecorated(False)
        self.detail_tree.setContextMenuPolicy(Qt.CustomContextMenu)
        self.detail_tree.customContextMenuRequested.connect(self._on_detail_context)
        self.detail_tree.itemDoubleClicked.connect(self._on_detail_double)
        self.stack.addWidget(self.detail_tree)

        # Page 3: 预览
        self.preview_widget = PreviewWidget(self)
        self.stack.addWidget(self.preview_widget)

    def _add_label(self, lay, text):
        lbl = QLabel(text)
        lbl.setStyleSheet("font-size:11px; color:#555;")
        lay.addWidget(lbl)

    def _make_control(self, lay, minus_cmd, minus_fn, lbl, plus_cmd, plus_fn):
        btn_m = QPushButton(minus_cmd)
        btn_m.setFixedWidth(22)
        btn_m.clicked.connect(minus_fn)
        lay.addWidget(btn_m)
        lay.addWidget(lbl)
        btn_p = QPushButton(plus_cmd)
        btn_p.setFixedWidth(22)
        btn_p.clicked.connect(plus_fn)
        lay.addWidget(btn_p)

    # ── 核心接口 ──

    def show_path(self, path, source="left"):
        if not path or not os.path.exists(path):
            return
        # Save scroll for prev path
        self._save_scroll()
        self._current_path = path
        self._source = source
        self._selected.clear()
        self._reload()

    def open_path_from_double_click(self, path, source="left"):
        if not path or not os.path.exists(path):
            return
        if os.path.isfile(path) and os.path.splitext(path)[1].lower() in VID_EXTS:
            self._open_internal_video(path)
            return
        self.show_path(path, source)

    def _open_internal_video(self, path):
        player = os.path.join(os.path.dirname(__file__), "video_player_qt.py")
        if not os.path.exists(player):
            QMessageBox.warning(self, "视频播放失败", "找不到内置视频播放器文件。")
            return
        try:
            subprocess.Popen(
                [sys.executable, player, path],
                cwd=os.path.dirname(__file__),
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except Exception as ex:
            QMessageBox.warning(self, "视频播放失败", str(ex))

    def _reload(self):
        path = self._current_path
        if not path:
            return
        if os.path.isdir(path):
            self._show_folder(path)
        else:
            self._show_preview(path)

    def _save_scroll(self):
        if not self._current_path:
            return
        w = self.stack.currentWidget()
        if w == self.icon_view:
            self._scroll_pos[self._current_path] = self.icon_view.scroll_pos()
        elif w == self.list_widget:
            self._scroll_pos[self._current_path] = self.list_widget.verticalScrollBar().value()
        elif w == self.detail_tree:
            self._scroll_pos[self._current_path] = self.detail_tree.verticalScrollBar().value()

    def _restore_scroll(self):
        saved = self._scroll_pos.get(self._current_path, 0)
        if saved:
            QTimer.singleShot(50, lambda: self._do_restore(saved))

    def _do_restore(self, val):
        w = self.stack.currentWidget()
        if w == self.icon_view:
            self.icon_view.set_scroll(val)
        elif w == self.list_widget:
            self.list_widget.verticalScrollBar().setValue(val)
        elif w == self.detail_tree:
            self.detail_tree.verticalScrollBar().setValue(val)

    # ── 文件夹显示 ──

    def _show_folder(self, path):
        self.icon_view.set_thumbnail_mode(self._thumbnail_mode)
        if self._view_mode == "icons":
            self.stack.setCurrentIndex(0)
            self.icon_view.load_path(path, self)
            self._restore_scroll()
        elif self._view_mode == "list":
            self.stack.setCurrentIndex(1)
            self._populate_list(path)
            self._restore_scroll()
        elif self._view_mode == "details":
            self.stack.setCurrentIndex(2)
            self._populate_detail(path)
            self._restore_scroll()
        elif self._view_mode == "large_icon":
            self.stack.setCurrentIndex(0)
            self.icon_view.set_large_mode(True)
            self.icon_view.load_path(path, self)
            self._restore_scroll()

    def _populate_list(self, path):
        self.list_widget.clear()
        try:
            items = os.listdir(path)
        except:
            return
        dirs = sorted([i for i in items if os.path.isdir(os.path.join(path, i))], key=str.lower)
        files = sorted([i for i in items if not os.path.isdir(os.path.join(path, i))], key=str.lower)
        for name in dirs:
            item = QListWidgetItem(f"📁 {name}")
            item.setData(Qt.UserRole, os.path.join(path, name))
            self.list_widget.addItem(item)
        for name in files:
            item = QListWidgetItem(f"{file_icon(name)} {name}")
            item.setData(Qt.UserRole, os.path.join(path, name))
            self.list_widget.addItem(item)

    def _populate_detail(self, path):
        self.detail_tree.clear()
        try:
            items = os.listdir(path)
        except:
            return
        dirs = sorted([i for i in items if os.path.isdir(os.path.join(path, i))], key=str.lower)
        files = sorted([i for i in items if not os.path.isdir(os.path.join(path, i))], key=str.lower)
        for name in dirs:
            fp = os.path.join(path, name)
            item = QTreeWidgetItem([f"📁 {name}", "", "文件夹", ""])
            item.setData(0, Qt.UserRole, fp)
            self.detail_tree.addTopLevelItem(item)
        for name in files:
            fp = os.path.join(path, name)
            try:
                mt = time.strftime("%Y-%m-%d %H:%M", time.localtime(os.path.getmtime(fp)))
                sz = size_fmt(os.path.getsize(fp))
            except:
                mt, sz = "", ""
            ext = os.path.splitext(name)[1].upper() or "文件"
            item = QTreeWidgetItem([f"{file_icon(name)} {name}", mt, ext, sz])
            item.setData(0, Qt.UserRole, fp)
            self.detail_tree.addTopLevelItem(item)
        self.detail_tree.resizeColumnToContents(0)

    # ── 文件预览 ──

    def _show_preview(self, path):
        self.stack.setCurrentIndex(3)
        self.preview_widget.show_file(path)

    # ── 工具栏操作 ──

    def _go_up(self):
        if self._current_path:
            p = os.path.dirname(self._current_path)
            if p and p != self._current_path:
                self.show_path(p, self._source)

    def _on_view_change(self, idx):
        mapping = {0: "icons", 1: "list", 2: "details", 3: "large_icon"}
        self._view_mode = mapping.get(idx, "icons")
        if self._current_path:
            self._reload()

    def _on_sort_change(self, idx):
        mapping = {0: "name", 1: "date", 2: "type", 3: "size"}
        self._sort_by = mapping.get(idx, "name")
        if self._current_path and os.path.isdir(self._current_path):
            self._reload()

    def _toggle_order(self):
        self._sort_asc = not self._sort_asc
        self.order_btn.setText("⬆" if self._sort_asc else "⬇")
        if self._current_path and os.path.isdir(self._current_path):
            self._reload()

    def _zoom_in(self):
        self._zoom = min(1000, self._zoom + 5)
        self.zoom_lbl.setText(f"{self._zoom}%")
        self.icon_view.set_zoom(self._zoom)

    def _zoom_out(self):
        self._zoom = max(25, self._zoom - 5)
        self.zoom_lbl.setText(f"{self._zoom}%")
        self.icon_view.set_zoom(self._zoom)

    def _edit_zoom(self):
        v, ok = QInputDialog.getInt(self, "缩放", "缩放比例 (25–1000):", self._zoom, 25, 1000)
        if ok:
            self._zoom = v
            self.zoom_lbl.setText(f"{v}%")
            self.icon_view.set_zoom(v)

    def _gap_up(self):
        self._gap = min(200, self._gap + 2)
        self.gap_lbl.setText(f"间距 {self._gap}")
        self.icon_view.set_gap(self._gap)

    def _gap_down(self):
        self._gap = max(0, self._gap - 2)
        self.gap_lbl.setText(f"间距 {self._gap}")
        self.icon_view.set_gap(self._gap)

    def _edit_gap(self):
        v, ok = QInputDialog.getInt(self, "间距", "间距像素 (0–200):", self._gap, 0, 200)
        if ok:
            self._gap = v
            self.gap_lbl.setText(f"间距 {v}")
            self.icon_view.set_gap(v)

    # ── 右键菜单 ──

    def _show_item_menu(self, path, global_pos):
        if not path or not os.path.exists(path):
            return
        menu = QMenu(self)
        is_dir = os.path.isdir(path)
        menu.addAction("打开(O)", lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(path)))
        menu.addAction("打开方式(H)...", lambda: open_with_dialog(path))
        menu.addSeparator()
        menu.addAction("复制(C)", lambda: self._ctx_copy(path))
        menu.addAction("剪切(T)", lambda: self._ctx_cut(path))
        menu.addSeparator()
        menu.addAction("删除(D)", lambda: self._ctx_delete(path))
        menu.addAction("重命名(M)", lambda: self._ctx_rename(path))
        menu.addSeparator()
        menu.addAction("属性(R)", lambda: show_windows_properties(path))
        if is_dir:
            menu.addSeparator()
            menu.addAction("收藏为被移动文件夹", lambda: self.parent()._add_move_favorite(path))
            menu.addAction("收藏为底部目标文件夹", lambda: self.parent()._add_bottom_favorite(path))
            menu.addAction("设置底部文件夹", lambda: self._add_to_bottom(path))
        menu.exec(global_pos)

    def _show_empty_menu(self, global_pos):
        menu = QMenu(self)
        if self._current_path:
            menu.addAction("新建文件夹", lambda: self._ctx_new_folder(self._current_path))
            menu.addSeparator()
        if self._clip_path and os.path.exists(self._clip_path):
            menu.addAction("粘贴(P)", lambda: self._ctx_paste(self._current_path))
        else:
            action = menu.addAction("粘贴(P)")
            action.setEnabled(False)
        menu.addSeparator()
        if self._current_path:
            menu.addAction("属性(R)", lambda: show_windows_properties(self._current_path))
        menu.exec(global_pos)

    def _ctx_copy(self, path):
        self._clip_path = path
        self._clip_is_cut = False

    def _ctx_cut(self, path):
        self._clip_path = path
        self._clip_is_cut = True

    def _ctx_new_folder(self, parent):
        if not parent or not os.path.isdir(parent):
            return
        name, ok = QInputDialog.getText(self, "新建文件夹", "文件夹名称:")
        if not ok or not name:
            return
        try:
            os.mkdir(os.path.join(parent, name))
            self._reload()
        except Exception as ex:
            QMessageBox.warning(self, "创建失败", str(ex))

    def _ctx_paste(self, target_dir):
        if not self._clip_path or not os.path.exists(self._clip_path):
            return
        dst = target_dir if os.path.isdir(target_dir) else os.path.dirname(target_dir)
        name = os.path.basename(self._clip_path)
        dest = os.path.join(dst, name)
        if os.path.exists(dest):
            base, ext = os.path.splitext(name)
            dest = os.path.join(dst, f"{base}_副本{ext}")
        try:
            if self._clip_is_cut:
                shutil.move(self._clip_path, dest)
                self._clip_path = None
            else:
                shutil.copytree(self._clip_path, dest) if os.path.isdir(self._clip_path) else shutil.copy2(self._clip_path, dest)
        except Exception as ex:
            QMessageBox.warning(self, "粘贴失败", str(ex))
        if self._current_path:
            self._reload()

    def _ctx_delete(self, path):
        ret = QMessageBox.question(self, "确认删除", f"确定要删除「{os.path.basename(path)}」吗？",
                                   QMessageBox.Yes | QMessageBox.No)
        if ret == QMessageBox.Yes:
            try:
                if os.path.isdir(path): shutil.rmtree(path)
                else: os.remove(path)
                if self._current_path: self._reload()
            except Exception as ex:
                QMessageBox.warning(self, "删除失败", str(ex))

    def _ctx_rename(self, path):
        name, ok = QInputDialog.getText(self, "重命名", "新名称:", text=os.path.basename(path))
        if ok and name:
            try:
                os.rename(path, os.path.join(os.path.dirname(path), name))
                if self._current_path: self._reload()
            except Exception as ex:
                QMessageBox.warning(self, "重命名失败", str(ex))

    def _add_to_bottom(self, path):
        if hasattr(self.parent(), '_add_to_bottom'):
            self.parent()._add_to_bottom(path)

    # ── List/Detail 交互 ──

    def _on_list_double(self, item):
        path = item.data(Qt.UserRole)
        if path:
            self.open_path_from_double_click(path, self._source)

    def _on_list_context(self, pos):
        item = self.list_widget.itemAt(pos)
        if item:
            self._show_item_menu(item.data(Qt.UserRole), self.list_widget.mapToGlobal(pos))
        elif self._current_path:
            self._show_empty_menu(self.list_widget.mapToGlobal(pos))

    def _on_detail_double(self, item, col):
        path = item.data(0, Qt.UserRole)
        if path:
            self.open_path_from_double_click(path, self._source)

    def _on_detail_context(self, pos):
        item = self.detail_tree.itemAt(pos)
        if item:
            self._show_item_menu(item.data(0, Qt.UserRole), self.detail_tree.mapToGlobal(pos))
        elif self._current_path:
            self._show_empty_menu(self.detail_tree.mapToGlobal(pos))


# ═══════════════════════════════════════════
#  图标视图（自定义绘制）
# ═══════════════════════════════════════════

class IconViewWidget(QWidget):
    def __init__(self, panel):
        super().__init__()
        self._panel = panel
        self._items = []       # (name, path, is_dir, x, y, w, h)
        self._layout_valid = False
        self._large_mode = False
        self._zoom = 100
        self._gap = 8
        self._selected = set()
        self._hovered = None
        self._rubber_start = None
        self._rubber_rect = None
        self._rubber_active = False
        self._drag_start = None
        self._current_path = None
        self._thumbnail_mode = True
        self.setMouseTracking(True)
        self.setMinimumSize(100, 100)
        self.setAcceptDrops(True)

    def set_zoom(self, v):
        self._zoom = v
        self._layout_valid = False
        self.update()

    def set_gap(self, v):
        self._gap = v
        self._layout_valid = False
        self.update()

    def set_large_mode(self, v):
        self._large_mode = v
        self._layout_valid = False
        self.update()

    def set_thumbnail_mode(self, v):
        self._thumbnail_mode = v
        self._layout_valid = False
        self.update()

    def scroll_pos(self):
        try:
            return self.parent().findChildren(QScrollArea)[0].verticalScrollBar().value() if False else 0
        except:
            return 0

    def set_scroll(self, v):
        pass  # handled by panel

    def load_path(self, path, panel):
        self._panel = panel
        self._current_path = path
        self._selected.clear()
        self._items.clear()
        self._layout_valid = False
        try:
            items = os.listdir(path)
        except:
            self.update()
            return
        dirs = sorted([i for i in items if os.path.isdir(os.path.join(path, i))], key=str.lower)
        files = sorted([i for i in items if not os.path.isdir(os.path.join(path, i))], key=str.lower)
        # Sort
        rev = not panel._sort_asc if hasattr(panel, '_sort_asc') else False
        if hasattr(panel, '_sort_by'):
            sb = panel._sort_by
            try:
                if sb == "date":
                    dirs.sort(key=lambda n: os.path.getmtime(os.path.join(path, n)), reverse=rev)
                    files.sort(key=lambda n: os.path.getmtime(os.path.join(path, n)), reverse=rev)
                elif sb == "size":
                    files.sort(key=lambda n: os.path.getsize(os.path.join(path, n)), reverse=rev)
                elif sb == "type":
                    files.sort(key=lambda n: os.path.splitext(n)[1].lower(), reverse=rev)
            except:
                pass
        for name in dirs:
            self._items.append((name, os.path.join(path, name), True))
        for name in files:
            self._items.append((name, os.path.join(path, name), False))
        self.update()

    def paintEvent(self, e):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.fillRect(self.rect(), QColor("white"))

        if not self._items:
            painter.setPen(QColor("gray"))
            painter.setFont(QFont("Microsoft YaHei UI", 12))
            painter.drawText(self.rect(), Qt.AlignCenter, "点击左侧或右侧的项目在此显示")
            return

        if not self._layout_valid:
            self._do_layout()

        z = self._zoom / 100.0
        icon_fs = max(10, int((32 if self._large_mode else 26) * z))
        name_fs = max(6, int(8 * z * self._panel._name_scale / 100)) if hasattr(self._panel, '_name_scale') else max(6, int(8 * z))

        for name, fp, is_dir, x, y, iw, ih in self._items:
            painter.save()
            painter.translate(x, y)
            sel = fp in self._selected
            hov = fp == self._hovered
            if sel:
                painter.setBrush(QColor("#e8f0fe"))
                painter.setPen(QPen(QColor("#2d7ff9"), 2))
            elif hov:
                painter.setBrush(QColor("#f5f5f5"))
                painter.setPen(QPen(QColor("#ccc"), 1))
            else:
                painter.setBrush(QColor("white"))
                painter.setPen(QPen(QColor("#ddd"), 1))
            painter.drawRoundedRect(1, 1, iw - 2, ih - 2, 4, 4)

            media_rect = QRect(5, 5, iw - 10, max(24, ih - 34))
            thumb_drawn = False
            if self._thumbnail_mode and not is_dir and os.path.splitext(name)[1].lower() in THUMBNAIL_EXTS:
                pix = make_thumb_pixmap(fp, media_rect.width(), media_rect.height())
                if not pix.isNull():
                    painter.setBrush(QColor("#ffffff"))
                    painter.setPen(QPen(QColor("#e0e0e0"), 1))
                    painter.drawRect(media_rect)
                    tx = media_rect.x() + (media_rect.width() - pix.width()) // 2
                    ty = media_rect.y() + (media_rect.height() - pix.height()) // 2
                    painter.drawPixmap(tx, ty, pix)
                    thumb_drawn = True
            if not thumb_drawn:
                painter.setPen(QColor("black"))
                painter.setFont(QFont("Segoe UI", icon_fs))
                painter.drawText(media_rect, Qt.AlignCenter, "📁" if is_dir else file_icon(name))

            display = name if is_dir else (name[:max(4, iw//8-2)]+"…" if len(name) > max(6, iw//8) else name)
            painter.setFont(QFont("Microsoft YaHei UI", name_fs))
            painter.setPen(QColor("#333"))
            painter.drawText(QRect(2, ih - 20 - 4, iw - 4, 20), Qt.AlignCenter | Qt.TextWordWrap, display)
            painter.restore()

        # Rubber band
        if self._rubber_rect:
            rx, ry, rw, rh = self._rubber_rect
            painter.setPen(QPen(QColor("#1a73e8"), 2))
            painter.setBrush(QColor(208, 232, 255, 80))
            painter.drawRect(rx, ry, rw, rh)

    def _do_layout(self):
        w = self.width() - 4
        if w < 20:
            return
        z = self._zoom / 100.0
        if self._thumbnail_mode:
            base_w, base_h = (140, 152) if self._large_mode else (132, 150)
        else:
            base_w, base_h = (120, 110) if self._large_mode else (80, 90)
        iw = max(40, int(base_w * z))
        ih = max(50, int(base_h * z))
        gap = self._gap
        cols = max(1, (w - gap) // (iw + gap))

        fixed = self._panel._fix_positions and self._current_path and self._panel._fixed_layout.get(self._current_path) if hasattr(self._panel, '_fix_positions') else None
        self._items_pos = []

        if fixed:
            occupied = set(fixed.values())
            for name, fp, is_dir in [(n,fp,isd) for n,fp,isd in self._items]:
                if name in fixed and tuple(fixed[name]) not in occupied:
                    row, col = fixed[name]
                    occupied.add((row, col))
                else:
                    found = False
                    for r in range(100):
                        for c in range(cols):
                            if (r, c) not in occupied:
                                row, col = r, c
                                occupied.add((r, c))
                                found = True
                                break
                        if found:
                            break
                x = gap + col * (iw + gap)
                y = gap + row * (ih + gap)
                self._items_pos.append((name, fp, is_dir, x, y, iw, ih))
            rows = max((r for r, c in occupied), default=0) + 1 if occupied else 0
        else:
            for i, (name, fp, is_dir) in enumerate([(n,fp,isd) for n,fp,isd in self._items]):
                row = i // cols
                col = i % cols
                x = gap + col * (iw + gap)
                y = gap + row * (ih + gap)
                self._items_pos.append((name, fp, is_dir, x, y, iw, ih))
            rows = (len(self._items) + cols - 1) // cols if self._items else 0
            if (hasattr(self._panel, '_fix_positions') and self._panel._fix_positions and
                self._current_path and self._current_path not in self._panel._fixed_layout):
                layout = {}
                for i, (name, _, _) in enumerate([(n,fp,isd) for n,fp,isd in self._items]):
                    layout[name] = (i // cols, i % cols)
                self._panel._fixed_layout[self._current_path] = layout

        self._items = self._items_pos
        total_h = rows * (ih + gap) + gap if rows > 0 else 100
        self.setMinimumHeight(total_h)
        self.setMaximumHeight(total_h)
        self._layout_valid = True

    def _item_at(self, pos):
        for name, fp, is_dir, x, y, iw, ih in reversed(self._items):
            if x <= pos.x() <= x + iw and y <= pos.y() <= y + ih:
                return (name, fp, is_dir)
        return None

    def mousePressEvent(self, e):
        if e.button() == Qt.RightButton:
            item = self._item_at(e.position().toPoint())
            global_pos = e.globalPosition().toPoint() if hasattr(e, "globalPosition") else e.globalPos()
            if item:
                self._panel._show_item_menu(item[1], global_pos)
            elif self._panel._current_path:
                self._panel._show_empty_menu(global_pos)
            return
        if e.button() == Qt.LeftButton:
            item = self._item_at(e.position().toPoint())
            self._drag_start = e.position().toPoint()
            if item:
                if item[1] not in self._selected:
                    if e.modifiers() == Qt.ControlModifier:
                        self._selected.add(item[1])
                    else:
                        self._selected = {item[1]}
                    self._panel._selected = self._selected
                    self._panel.status_bar.setText(f"  {file_icon(item[0])} {item[0]}")
                self.update()
            else:
                self._rubber_start = e.position().toPoint()
                self._rubber_rect = None
                self._rubber_active = True
                if e.modifiers() != Qt.ControlModifier:
                    self._selected.clear()
                    self._panel._selected = self._selected
                self.update()

    def mouseMoveEvent(self, e):
        item = self._item_at(e.position().toPoint())
        if (item and item[1] != self._hovered) or (not item and self._hovered):
            self._hovered = item[1] if item else None
            if item:
                name, fp, is_dir = item
                if is_dir:
                    self._panel.status_bar.setText(f"  📁 {name}")
                else:
                    try:
                        sz = os.path.getsize(fp)
                        mt = time.strftime("%Y-%m-%d %H:%M", time.localtime(os.path.getmtime(fp)))
                        self._panel.status_bar.setText(f"  {file_icon(name)} {name}  |  {size_fmt(sz)}  |  {mt}")
                    except:
                        self._panel.status_bar.setText(f"  {file_icon(name)} {name}")
            else:
                self._panel.status_bar.setText("")
            self.update()

        # Drag
        if self._drag_start and e.buttons() == Qt.LeftButton and self._selected:
            if (e.position().toPoint() - self._drag_start).manhattanLength() > 10:
                self._start_drag()

        # Rubber band
        if self._rubber_active and e.buttons() == Qt.LeftButton:
            p1, p2 = self._rubber_start, e.position().toPoint()
            rx, ry = min(p1.x(), p2.x()), min(p1.y(), p2.y())
            rw, rh = abs(p2.x() - p1.x()), abs(p2.y() - p1.y())
            self._rubber_rect = (rx, ry, rw, rh)
            sel = set()
            for name, fp, is_dir, x, y, iw, ih in self._items:
                if not (x + iw < rx or x > rx + rw or y + ih < ry or y > ry + rh):
                    sel.add(fp)
            self._selected = sel
            self._panel._selected = sel
            self.update()

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.LeftButton:
            if self._rubber_active:
                self._rubber_active = False
                self._rubber_start = None
                self._rubber_rect = None
                self.update()
            self._drag_start = None

    def mouseDoubleClickEvent(self, e):
        item = self._item_at(e.position().toPoint())
        if item:
            name, fp, is_dir = item
            if os.path.exists(fp):
                self._panel.open_path_from_double_click(fp, self._panel._source)

    def _start_drag(self):
        if not self._selected:
            return
        paths = list(self._selected)
        drag = QDrag(self)
        data = QMimeData()
        data.setUrls([QUrl.fromLocalFile(p) for p in paths])
        drag.setMimeData(data)
        pix = QPixmap(120, 24)
        pix.fill(Qt.transparent)
        p = QPainter(pix)
        p.setBrush(QColor("#2d7ff9"))
        p.setPen(Qt.NoPen)
        p.drawRoundedRect(0, 0, 120, 24, 4, 4)
        p.setPen(QColor("white"))
        p.setFont(QFont("Microsoft YaHei UI", 9))
        p.drawText(pix.rect(), Qt.AlignCenter, f"📂 {len(paths)} 项")
        p.end()
        drag.setPixmap(pix)
        drag.exec(Qt.MoveAction)


# ═══════════════════════════════════════════
#  文件预览控件
# ═══════════════════════════════════════════

class PreviewWidget(QWidget):
    def __init__(self, panel):
        super().__init__()
        self._panel = panel
        self._current_media_path = None
        self._last_media_size = None
        self._resize_timer = QTimer(self)
        self._resize_timer.setSingleShot(True)
        self._resize_timer.timeout.connect(self._refresh_media_after_resize)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.stack = QStackedWidget()
        layout.addWidget(self.stack)

        # Page 0: text
        self.text_view = QPlainTextEdit()
        self.text_view.setReadOnly(True)
        self.text_view.setFont(QFont("Consolas", 10))
        self.stack.addWidget(self.text_view)

        # Page 1: image
        self.image_label = QLabel()
        self.image_label.setAlignment(Qt.AlignCenter)
        self.image_label.setMinimumSize(120, 90)
        self.stack.addWidget(self.image_label)

        # Page 2: icon
        self.icon_widget = QWidget()
        ilay = QVBoxLayout(self.icon_widget)
        ilay.setAlignment(Qt.AlignCenter)
        self.icon_lbl = QLabel()
        self.icon_lbl.setAlignment(Qt.AlignCenter)
        self.icon_lbl.setFont(QFont("Segoe UI", 64))
        self.name_lbl = QLabel()
        self.name_lbl.setAlignment(Qt.AlignCenter)
        self.name_lbl.setFont(QFont("Microsoft YaHei UI", 11))
        self.info_lbl = QLabel()
        self.info_lbl.setAlignment(Qt.AlignCenter)
        self.info_lbl.setStyleSheet("color:gray;")
        ilay.addWidget(self.icon_lbl)
        ilay.addWidget(self.name_lbl)
        ilay.addWidget(self.info_lbl)
        self.stack.addWidget(self.icon_widget)

        # Filename bar
        self.filename_bar = QLabel()
        self.filename_bar.setStyleSheet("background:#f0f0f0; padding:4px 8px; font-size:12px;")
        layout.addWidget(self.filename_bar)

    def show_file(self, path):
        ext = os.path.splitext(path)[1].lower()
        name = os.path.basename(path)
        self.filename_bar.setText(f"  {file_icon(name)} {name}")
        self._current_media_path = None
        self._last_media_size = None

        if ext in TEXT_EXTS:
            self.stack.setCurrentIndex(0)
            try:
                with open(path, 'r', encoding='utf-8') as f:
                    self.text_view.setPlainText(f.read())
            except:
                try:
                    with open(path, 'r', encoding='gbk') as f:
                        self.text_view.setPlainText(f.read())
                except:
                    self.text_view.setPlainText("[无法读取文件]")
        elif ext in IMG_EXTS:
            self.stack.setCurrentIndex(1)
            self._show_media(path)
        elif ext in PDF_EXTS or ext in VID_EXTS:
            self.stack.setCurrentIndex(1)
            self._show_media(path)
        else:
            self._show_icon(path)

    def _show_media(self, path):
        self._current_media_path = path
        width = max(120, self.image_label.width() - 16)
        height = max(90, self.image_label.height() - 16)
        size_key = (path, int(width), int(height))
        if size_key == self._last_media_size:
            return
        pix = make_thumb_pixmap(path, width, height)
        if not pix.isNull():
            self._last_media_size = size_key
            self.image_label.setPixmap(pix)
        else:
            self._last_media_size = None
            self._show_icon(path)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self._current_media_path and self.stack.currentWidget() == self.image_label:
            self._resize_timer.start(PREVIEW_RESIZE_DEBOUNCE_MS)

    def _refresh_media_after_resize(self):
        if self._current_media_path and self.stack.currentWidget() == self.image_label:
            self._show_media(self._current_media_path)

    def _show_icon(self, path):
        self._current_media_path = None
        self._last_media_size = None
        self.stack.setCurrentIndex(2)
        name = os.path.basename(path)
        ext = os.path.splitext(name)[1].upper() or "(无扩展名)"
        self.icon_lbl.setText(file_icon(name))
        self.name_lbl.setText(name)
        self.info_lbl.setText(f"类型: {ext}  |  无法预览此文件")


# ═══════════════════════════════════════════
#  主窗口
# ═══════════════════════════════════════════

class MainWindow(QMainWindow):
    file_dropped = Signal(str, list)

    def __init__(self):
        super().__init__()
        self.setWindowTitle(f"分拣程序 - {APP_BUILD}")
        self.resize(1200, 800)
        self._bottom_folders = []
        self._move_favorites = []
        self._bottom_favorites = []
        self._drag_copy_mode = False
        self._theme_name = "white"
        self._clip_path = None
        self._clip_is_cut = False
        self._load_shared_favorites()
        self._setup_toolbar()
        self._setup_central()

    def _setup_toolbar(self):
        tb = QToolBar()
        tb.setMovable(False)
        self.addToolBar(tb)

        self.folder_btn = QToolButton()
        self.folder_btn.setText("设置底部文件夹")
        self.folder_btn.setPopupMode(QToolButton.InstantPopup)
        fm = QMenu()
        fm.addAction("设置", self._open_bottom_settings)
        self.folder_btn.setMenu(fm)
        tb.addWidget(self.folder_btn)
        tb.addSeparator()

        self.favorite_btn = QToolButton()
        self.favorite_btn.setText("收藏文件夹")
        self.favorite_btn.setPopupMode(QToolButton.InstantPopup)
        fav = QMenu()
        fav.addAction("打开收藏管理", self._open_favorite_folders)
        fav.addSeparator()
        fav.addAction("收藏当前中间栏为被移动文件夹", self._favorite_current_middle)
        fav.addAction("收藏当前底部栏为目标文件夹", self._favorite_current_bottom)
        self.favorite_btn.setMenu(fav)
        tb.addWidget(self.favorite_btn)
        tb.addSeparator()

        self.settings_btn = QPushButton("设置")
        self.settings_btn.clicked.connect(self._open_app_settings)
        tb.addWidget(self.settings_btn)
        tb.addSeparator()

        self.theme_btn = QToolButton()
        self.theme_btn.setText("主题 ▼")
        self.theme_btn.setPopupMode(QToolButton.InstantPopup)
        tm = QMenu()
        tm.addAction("白色", lambda: self._set_theme("white"))
        tm.addAction("灰色", lambda: self._set_theme("gray"))
        tm.addAction("黑色", lambda: self._set_theme("black"))
        tm.addSeparator()
        tm.addAction("自定义...", self._set_custom_theme)
        self.theme_btn.setMenu(tm)
        tb.addWidget(self.theme_btn)

    def _setup_central(self):
        central = QWidget()
        self.setCentralWidget(central)
        layout = QVBoxLayout(central)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        self.main_splitter = QSplitter(Qt.Vertical)
        layout.addWidget(self.main_splitter)

        self.h_splitter = QSplitter(Qt.Horizontal)
        self.main_splitter.addWidget(self.h_splitter)

        self._setup_left_panel()
        self._setup_middle_panel()
        self._setup_right_panel()
        self._setup_bottom_dock()

    def _setup_left_panel(self):
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)

        pf = QWidget()
        pf.setStyleSheet("background:#e0e0e0;")
        pfl = QHBoxLayout(pf)
        pfl.setContentsMargins(4, 2, 4, 2)
        self.left_path_edit = QLineEdit()
        self.left_path_edit.setReadOnly(True)
        self.left_path_edit.setStyleSheet("background:white; border:1px solid #ccc; padding:2px 4px;")
        pfl.addWidget(self.left_path_edit)
        self.left_browse_btn = QPushButton("浏览")
        self.left_browse_btn.setFixedWidth(50)
        self.left_browse_btn.clicked.connect(self._left_browse)
        pfl.addWidget(self.left_browse_btn)
        lay.addWidget(pf)

        self.left_list = QListWidget()
        self.left_list.setFont(QFont("Microsoft YaHei UI", 10))
        self.left_list.itemClicked.connect(self._on_left_clicked)
        self.left_list.itemDoubleClicked.connect(self._on_left_double)
        self.left_list.setContextMenuPolicy(Qt.CustomContextMenu)
        self.left_list.customContextMenuRequested.connect(self._on_left_context)
        lay.addWidget(self.left_list)
        self.h_splitter.addWidget(w)
        self.left_current_path = os.getcwd()
        self._left_scroll_pos = {}
        self._load_left_dir(self.left_current_path)

    def _setup_middle_panel(self):
        self.mid_panel = MiddlePanel(self)
        self.h_splitter.addWidget(self.mid_panel)

    def _setup_right_panel(self):
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)

        pf = QWidget()
        pf.setStyleSheet("background:#e0e0e0;")
        pfl = QHBoxLayout(pf)
        pfl.setContentsMargins(4, 2, 4, 2)
        self.right_path_edit = QLineEdit()
        self.right_path_edit.setReadOnly(True)
        self.right_path_edit.setStyleSheet("background:white; border:1px solid #ccc; padding:2px 4px;")
        pfl.addWidget(self.right_path_edit)
        self.right_browse_btn = QPushButton("浏览")
        self.right_browse_btn.setFixedWidth(50)
        self.right_browse_btn.clicked.connect(self._right_browse)
        pfl.addWidget(self.right_browse_btn)
        lay.addWidget(pf)

        self.right_list = QListWidget()
        self.right_list.setFont(QFont("Microsoft YaHei UI", 10))
        self.right_list.itemClicked.connect(self._on_right_clicked)
        self.right_list.itemDoubleClicked.connect(self._on_right_double)
        self.right_list.setContextMenuPolicy(Qt.CustomContextMenu)
        self.right_list.customContextMenuRequested.connect(self._on_right_context)
        lay.addWidget(self.right_list)
        self.h_splitter.addWidget(w)
        self.right_current_path = None
        self._right_scroll_pos = {}
        self._load_right_dir(None)

    def _setup_bottom_dock(self):
        self.bottom_scroll = QScrollArea()
        self.bottom_scroll.setWidgetResizable(True)
        self.bottom_scroll.setFixedHeight(100)
        self.bottom_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.bottom_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)

        self.bottom_widget = QWidget()
        self.bottom_widget.setAcceptDrops(True)
        self.bottom_layout = QHBoxLayout(self.bottom_widget)
        self.bottom_layout.setContentsMargins(4, 4, 4, 4)
        self.bottom_scroll.setWidget(self.bottom_widget)

        placeholder = QLabel("（尚未设置目标文件夹，拖拽文件到底部进行移动/复制）")
        placeholder.setStyleSheet("color:gray; padding:20px;")
        self.bottom_layout.addWidget(placeholder)

        wrapper = QWidget()
        blay = QVBoxLayout(wrapper)
        blay.setContentsMargins(0, 0, 0, 0)
        blay.addWidget(self.bottom_scroll)
        self.main_splitter.addWidget(wrapper)

        # Bottom drag-drop
        self.bottom_widget.dragEnterEvent = lambda e: (e.acceptProposedAction() if e.mimeData().hasUrls() else None)
        self.bottom_widget.dragMoveEvent = lambda e: (e.acceptProposedAction() if e.mimeData().hasUrls() else None)
        self.bottom_widget.dropEvent = self._bottom_drop

    # ── 左侧 ──

    def _load_left_dir(self, path):
        self._left_save_scroll()
        full = os.path.normpath(path) if path else None
        self.left_current_path = full
        self.left_path_edit.setText(full or "所有磁盘")
        self.left_list.clear()
        if full is None:
            for d in 'ABCDEFGHIJKLMNOPQRSTUVWXYZ':
                if os.path.exists(f'{d}:\\'):
                    self.left_list.addItem(f"\U0001f4c1 {d}:\\")
            self._left_restore_scroll()
            return
        try: items = os.listdir(full)
        except:
            self.left_list.addItem("[权限不足]"); return
        parent = os.path.dirname(full)
        if parent != full:
            self.left_list.addItem("..")
        else:
            self.left_list.addItem("\U0001f4c1 所有磁盘")
        dirs = sorted([i for i in items if os.path.isdir(os.path.join(full, i))], key=str.lower)
        files = sorted([i for i in items if not os.path.isdir(os.path.join(full, i))], key=str.lower)
        for d in dirs:
            self.left_list.addItem(f"\U0001f4c1 {d}")
        for f in files:
            icon = file_icon(f)
            self.left_list.addItem(f"{icon} {f}")
        self._left_restore_scroll()

    def _left_save_scroll(self):
        if self.left_current_path:
            self._left_scroll_pos[self.left_current_path] = self.left_list.verticalScrollBar().value()

    def _left_restore_scroll(self):
        v = self._left_scroll_pos.get(self.left_current_path, 0)
        if v: QTimer.singleShot(50, lambda: self.left_list.verticalScrollBar().setValue(v))

    def _left_browse(self):
        from PySide6.QtWidgets import QFileDialog
        folder = QFileDialog.getExistingDirectory(self, "选择目录", self.left_current_path or os.getcwd())
        if folder: self._load_left_dir(folder)

    def _on_left_clicked(self, item):
        text = item.text()
        if text == "..": return
        name = text[2:] if text.startswith("\U0001f4c1") or text.startswith("\U0001f4c4") else text
        if name == "所有磁盘": return
        fp = name if self.left_current_path is None else os.path.join(self.left_current_path, name)
        if os.path.exists(fp):
            self.mid_panel.show_path(fp, "left")

    def _on_left_double(self, item):
        text = item.text()
        if text == "..":
            p = os.path.dirname(self.left_current_path)
            if p and p != self.left_current_path: self._load_left_dir(p)
            return
        name = text[2:] if text.startswith("\U0001f4c1") or text.startswith("\U0001f4c4") else text
        if name == "所有磁盘":
            self.left_current_path = None; self._load_left_dir(None); return
        fp = name if self.left_current_path is None else os.path.join(self.left_current_path, name)
        if os.path.isdir(fp):
            self._load_left_dir(fp)
        elif os.path.exists(fp):
            self.mid_panel.open_path_from_double_click(fp, "left")

    def _on_left_context(self, pos):
        item = self.left_list.itemAt(pos)
        if not item:
            if self.left_current_path: self._show_side_empty_menu(self.left_current_path, self.left_list.mapToGlobal(pos))
            return
        text = item.text()
        if text == "..": return
        name = text[2:] if text.startswith("\U0001f4c1") or text.startswith("\U0001f4c4") else text
        if name == "所有磁盘": return
        fp = name if self.left_current_path is None else os.path.join(self.left_current_path, name)
        if os.path.exists(fp): self._show_side_context(fp, self.left_list.mapToGlobal(pos))

    # ── 右侧 ──

    def _load_right_dir(self, path):
        self._right_save_scroll()
        full = os.path.normpath(path) if path else None
        self.right_current_path = full
        self.right_path_edit.setText(full or "所有磁盘")
        self.right_list.clear()
        if full is None:
            for d in 'ABCDEFGHIJKLMNOPQRSTUVWXYZ':
                if os.path.exists(f'{d}:\\'):
                    self.right_list.addItem(f"\U0001f4c1 {d}:\\")
            self._right_restore_scroll()
            return
        try: items = os.listdir(full)
        except:
            self.right_list.addItem("[权限不足]"); return
        parent = os.path.dirname(full)
        if parent != full:
            self.right_list.addItem("..")
        else:
            self.right_list.addItem("\U0001f4c1 所有磁盘")
        dirs = sorted([i for i in items if os.path.isdir(os.path.join(full, i))], key=str.lower)
        files = sorted([i for i in items if not os.path.isdir(os.path.join(full, i))], key=str.lower)
        for d in dirs:
            self.right_list.addItem(f"\U0001f4c1 {d}")
        for f in files:
            self.right_list.addItem(f"{file_icon(f)} {f}")
        self._right_restore_scroll()

    def _right_save_scroll(self):
        if self.right_current_path:
            self._right_scroll_pos[self.right_current_path] = self.right_list.verticalScrollBar().value()

    def _right_restore_scroll(self):
        v = self._right_scroll_pos.get(self.right_current_path, 0)
        if v: QTimer.singleShot(50, lambda: self.right_list.verticalScrollBar().setValue(v))

    def _right_browse(self):
        from PySide6.QtWidgets import QFileDialog
        folder = QFileDialog.getExistingDirectory(self, "选择目录", self.right_current_path or os.getcwd())
        if folder: self._load_right_dir(folder)

    def _on_right_clicked(self, item):
        text = item.text()
        if text == "..": return
        name = text[2:] if text.startswith("\U0001f4c1") or text.startswith("\U0001f4c4") else text
        if name == "所有磁盘": return
        fp = name if self.right_current_path is None else os.path.join(self.right_current_path, name)
        if os.path.exists(fp):
            self.mid_panel.show_path(fp, "right")

    def _on_right_double(self, item):
        text = item.text()
        if text == "..":
            p = os.path.dirname(self.right_current_path)
            if p and p != self.right_current_path: self._load_right_dir(p)
            return
        name = text[2:] if text.startswith("\U0001f4c1") or text.startswith("\U0001f4c4") else text
        if name == "所有磁盘":
            self.right_current_path = None; self._load_right_dir(None); return
        fp = name if self.right_current_path is None else os.path.join(self.right_current_path, name)
        if os.path.isdir(fp):
            self._load_right_dir(fp)
        elif os.path.exists(fp):
            self.mid_panel.open_path_from_double_click(fp, "right")

    def _on_right_context(self, pos):
        item = self.right_list.itemAt(pos)
        if not item:
            if self.right_current_path: self._show_side_empty_menu(self.right_current_path, self.right_list.mapToGlobal(pos))
            return
        text = item.text()
        if text == "..": return
        name = text[2:] if text.startswith("\U0001f4c1") or text.startswith("\U0001f4c4") else text
        if name == "所有磁盘": return
        fp = name if self.right_current_path is None else os.path.join(self.right_current_path, name)
        if os.path.exists(fp): self._show_side_context(fp, self.right_list.mapToGlobal(pos))

    # ── 侧栏右键 ──

    def _show_side_context(self, path, global_pos):
        menu = QMenu(self)
        is_dir = os.path.isdir(path)
        menu.addAction("打开(O)", lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(path)))
        menu.addAction("打开方式(H)...", lambda: open_with_dialog(path))
        menu.addSeparator()
        menu.addAction("复制(C)", lambda: self._ctx_copy_side(path))
        menu.addAction("剪切(T)", lambda: self._ctx_cut_side(path))
        menu.addSeparator()
        if self._clip_path and os.path.exists(self._clip_path):
            menu.addAction("粘贴(P)", lambda: self._ctx_paste_side(path))
        menu.addSeparator()
        menu.addAction("删除(D)", lambda: self._ctx_delete_side(path))
        menu.addAction("重命名(M)", lambda: self._ctx_rename_side(path))
        menu.addSeparator()
        menu.addAction("属性(R)", lambda: show_windows_properties(path))
        if is_dir:
            menu.addSeparator()
            menu.addAction("收藏为被移动文件夹", lambda: self._add_move_favorite(path))
            menu.addAction("收藏为底部目标文件夹", lambda: self._add_bottom_favorite(path))
            menu.addAction("设置底部文件夹", lambda: self._add_to_bottom(path))
        menu.exec(global_pos)

    def _ctx_copy_side(self, path):
        self._clip_path = path; self._clip_is_cut = False
    def _ctx_cut_side(self, path):
        self._clip_path = path; self._clip_is_cut = True
    def _ctx_new_folder_side(self, parent):
        if not parent or not os.path.isdir(parent): return
        name, ok = QInputDialog.getText(self, "新建文件夹", "文件夹名称:")
        if not ok or not name: return
        try:
            os.mkdir(os.path.join(parent, name))
            if self.left_current_path == parent: self._load_left_dir(parent)
            if self.right_current_path == parent: self._load_right_dir(parent)
        except Exception as ex: QMessageBox.warning(self, "创建失败", str(ex))
    def _ctx_paste_side(self, target):
        if not self._clip_path or not os.path.exists(self._clip_path): return
        dst = target if os.path.isdir(target) else os.path.dirname(target)
        name = os.path.basename(self._clip_path); dest = os.path.join(dst, name)
        if os.path.exists(dest):
            base, ext = os.path.splitext(name); dest = os.path.join(dst, f"{base}_副本{ext}")
        try:
            if self._clip_is_cut: shutil.move(self._clip_path, dest); self._clip_path = None
            else: shutil.copytree(self._clip_path, dest) if os.path.isdir(self._clip_path) else shutil.copy2(self._clip_path, dest)
        except Exception as ex: QMessageBox.warning(self, "粘贴失败", str(ex))
    def _ctx_delete_side(self, path):
        if QMessageBox.question(self, "确认", f"删除「{os.path.basename(path)}」？", QMessageBox.Yes|QMessageBox.No) == QMessageBox.Yes:
            try:
                if os.path.isdir(path): shutil.rmtree(path)
                else: os.remove(path)
            except Exception as ex: QMessageBox.warning(self, "删除失败", str(ex))
    def _ctx_rename_side(self, path):
        name, ok = QInputDialog.getText(self, "重命名", "新名称:", text=os.path.basename(path))
        if ok and name:
            try: os.rename(path, os.path.join(os.path.dirname(path), name))
            except Exception as ex: QMessageBox.warning(self, "重命名失败", str(ex))

    def _show_side_empty_menu(self, path, global_pos):
        menu = QMenu(self)
        menu.addAction("新建文件夹", lambda: self._ctx_new_folder_side(path))
        menu.addSeparator()
        if self._clip_path and os.path.exists(self._clip_path):
            menu.addAction("粘贴(P)", lambda: self._ctx_paste_side(path))
        else:
            action = menu.addAction("粘贴(P)")
            action.setEnabled(False)
        menu.addSeparator()
        menu.addAction("属性(R)", lambda: show_windows_properties(path))
        menu.exec(global_pos)

    # ── 底部文件夹 ──

    def _settings_path(self):
        return os.path.join(os.path.dirname(__file__), "settings.json")

    def _load_shared_favorites(self):
        try:
            with open(self._settings_path(), encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, json.JSONDecodeError):
            return
        self._move_favorites = normalize_folder_list(data.get("move_favorites", []))
        self._bottom_favorites = normalize_folder_list(data.get("bottom_favorites", []))
        self._bottom_folders = normalize_folder_list(data.get("bottom_folders", []))

    def _save_shared_favorites(self):
        path = self._settings_path()
        try:
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, json.JSONDecodeError):
            data = {}
        data["move_favorites"] = self._move_favorites
        data["bottom_favorites"] = self._bottom_favorites
        data["bottom_folders"] = self._bottom_folders
        try:
            with open(path, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=2, ensure_ascii=False)
        except OSError:
            pass

    def _add_to_bottom(self, path):
        if path not in self._bottom_folders:
            self._bottom_folders.append(path)
            self._rebuild_bottom()
            self._save_shared_favorites()

    def _add_move_favorite(self, path):
        folders = normalize_folder_list([*self._move_favorites, path])
        if folders != self._move_favorites:
            self._move_favorites = folders
            self._save_shared_favorites()
            self._show_toast("已收藏为被移动文件夹")

    def _add_bottom_favorite(self, path):
        folders = normalize_folder_list([*self._bottom_favorites, path])
        if folders != self._bottom_favorites:
            self._bottom_favorites = folders
            self._save_shared_favorites()
            self._show_toast("已收藏为底部目标文件夹")

    def _favorite_current_middle(self):
        path = self.mid_panel._current_path or self.left_current_path
        if path and os.path.isdir(path):
            self._add_move_favorite(path)

    def _favorite_current_bottom(self):
        before = list(self._bottom_favorites)
        self._bottom_favorites = normalize_folder_list([*self._bottom_favorites, *self._bottom_folders])
        if self._bottom_favorites != before:
            self._save_shared_favorites()
            self._show_toast("已收藏当前底部栏")

    def _open_favorite_folders(self):
        dlg = QDialog(self)
        dlg.setWindowTitle("收藏文件夹")
        dlg.resize(760, 520)
        root = QVBoxLayout(dlg)

        body = QHBoxLayout()
        root.addLayout(body, 1)

        left_box = QVBoxLayout()
        body.addLayout(left_box, 1)
        left_box.addWidget(QLabel("被移动文件夹收藏（单选）"))
        move_list = QListWidget()
        move_list.setSelectionMode(QAbstractItemView.SingleSelection)
        for folder in self._move_favorites:
            move_list.addItem(folder)
        left_box.addWidget(move_list, 1)

        right_box = QVBoxLayout()
        body.addLayout(right_box, 1)
        right_box.addWidget(QLabel("底部目标文件夹收藏（可多选）"))
        bottom_list = QListWidget()
        bottom_list.setSelectionMode(QAbstractItemView.ExtendedSelection)
        current_bottom = {os.path.normcase(p) for p in self._bottom_folders}
        for folder in self._bottom_favorites:
            bottom_list.addItem(folder)
            if os.path.normcase(folder) in current_bottom:
                bottom_list.item(bottom_list.count() - 1).setSelected(True)
        right_box.addWidget(bottom_list, 1)

        def list_values(widget):
            return [widget.item(i).text() for i in range(widget.count())]

        def add_folder(widget):
            from PySide6.QtWidgets import QFileDialog
            folder = QFileDialog.getExistingDirectory(dlg, "选择要收藏的文件夹")
            if folder and os.path.isdir(folder):
                existing = {os.path.normcase(widget.item(i).text()) for i in range(widget.count())}
                if os.path.normcase(folder) not in existing:
                    widget.addItem(os.path.normpath(folder))

        def remove_selected(widget):
            for item in widget.selectedItems():
                widget.takeItem(widget.row(item))

        left_btns = QHBoxLayout()
        left_box.addLayout(left_btns)
        b = QPushButton("添加当前中间栏"); b.clicked.connect(lambda: self._dialog_add_current(move_list))
        left_btns.addWidget(b)
        b = QPushButton("浏览添加"); b.clicked.connect(lambda: add_folder(move_list))
        left_btns.addWidget(b)
        b = QPushButton("移除选中"); b.clicked.connect(lambda: remove_selected(move_list))
        left_btns.addWidget(b)

        right_btns = QHBoxLayout()
        right_box.addLayout(right_btns)
        b = QPushButton("从当前底部栏加入收藏"); b.clicked.connect(lambda: self._dialog_add_bottom_current(bottom_list))
        right_btns.addWidget(b)
        b = QPushButton("浏览添加"); b.clicked.connect(lambda: add_folder(bottom_list))
        right_btns.addWidget(b)
        b = QPushButton("移除选中"); b.clicked.connect(lambda: remove_selected(bottom_list))
        right_btns.addWidget(b)

        actions = QHBoxLayout()
        root.addLayout(actions)
        actions.addStretch(1)
        cancel = QPushButton("取消"); cancel.clicked.connect(dlg.reject); actions.addWidget(cancel)
        save = QPushButton("仅保存收藏"); actions.addWidget(save)
        apply = QPushButton("应用选中"); actions.addWidget(apply)

        def commit(apply_selection):
            self._move_favorites = normalize_folder_list(list_values(move_list))
            self._bottom_favorites = normalize_folder_list(list_values(bottom_list))
            if apply_selection:
                selected_move = move_list.selectedItems()
                if selected_move:
                    self.mid_panel.show_path(selected_move[0].text(), "left")
                selected_bottom = normalize_folder_list([item.text() for item in bottom_list.selectedItems()])
                if selected_bottom:
                    self._bottom_folders = selected_bottom
                    self._rebuild_bottom()
            self._save_shared_favorites()
            dlg.accept()

        save.clicked.connect(lambda: commit(False))
        apply.clicked.connect(lambda: commit(True))
        dlg.exec()

    def _dialog_add_current(self, widget):
        folder = self.mid_panel._current_path or self.left_current_path
        if not folder or not os.path.isdir(folder):
            return
        existing = {os.path.normcase(widget.item(i).text()) for i in range(widget.count())}
        if os.path.normcase(folder) not in existing:
            widget.addItem(os.path.normpath(folder))

    def _dialog_add_bottom_current(self, widget):
        existing = {os.path.normcase(widget.item(i).text()) for i in range(widget.count())}
        for folder in self._bottom_folders:
            if os.path.normcase(folder) not in existing:
                widget.addItem(folder)
                existing.add(os.path.normcase(folder))

    def _rebuild_bottom(self):
        for i in reversed(range(self.bottom_layout.count())):
            w = self.bottom_layout.itemAt(i).widget()
            if w: w.deleteLater()
        if not self._bottom_folders:
            pl = QLabel("（尚未设置目标文件夹，拖拽文件到底部进行移动/复制）")
            pl.setStyleSheet("color:gray; padding:20px;")
            self.bottom_layout.addWidget(pl)
            return
        for folder in self._bottom_folders:
            btn = QPushButton(f"📂 {os.path.basename(folder)}")
            btn.setToolTip(folder)
            btn.setStyleSheet("""
                QPushButton { border:2px solid #b0b0b0; border-radius:4px;
                    padding:6px 12px; background:white; min-width:100px; }
                QPushButton:hover { background:#f0f0f0; }
            """)
            btn.setContextMenuPolicy(Qt.CustomContextMenu)
            btn.customContextMenuRequested.connect(lambda pos, f=folder: self._show_card_menu(f, pos, btn))
            btn.setAcceptDrops(True)
            btn.dragEnterEvent = lambda e: (e.acceptProposedAction() if e.mimeData().hasUrls() else None)
            btn.dropEvent = lambda e, f=folder: self._card_drop(e, f)
            self.bottom_layout.addWidget(btn)

    def _show_card_menu(self, folder, pos, btn):
        menu = QMenu(self)
        menu.addAction("移除这个文件夹", lambda: self._remove_bottom(folder))
        menu.exec(btn.mapToGlobal(pos))

    def _remove_bottom(self, folder):
        if folder in self._bottom_folders:
            self._bottom_folders.remove(folder)
            self._rebuild_bottom()

    def _card_drop(self, e, target):
        if not e.mimeData().hasUrls(): return
        files = [u.toLocalFile() for u in e.mimeData().urls() if os.path.exists(u.toLocalFile())]
        if not files: return
        ok = 0; failed = []
        for f in files:
            try:
                name = os.path.basename(f); dest = os.path.join(target, name)
                if os.path.exists(dest):
                    base, ext = os.path.splitext(name); dest = os.path.join(target, f"{base}_副本{ext}")
                if self._drag_copy_mode:
                    shutil.copytree(f, dest) if os.path.isdir(f) else shutil.copy2(f, dest)
                else: shutil.move(f, dest)
                ok += 1
            except: failed.append(os.path.basename(f))
        # Refresh middle panel
        if self.mid_panel._current_path:
            self.mid_panel._reload()
        # Toast
        self._show_toast(f"✅ 成功{'复制' if self._drag_copy_mode else '移动'} {ok} 项" if ok else "")
        if failed:
            QMessageBox.warning(self, "操作失败", "以下文件失败:\n" + "\n".join(failed[:10]))
        e.acceptProposedAction()

    def _bottom_drop(self, e):
        if e.mimeData().hasUrls() and self._bottom_folders:
            self._card_drop(e, self._bottom_folders[0])

    def _show_toast(self, msg, duration=2000):
        if not msg: return
        lbl = QLabel(msg)
        lbl.setStyleSheet("background:#323232; color:white; padding:8px 16px; border-radius:4px; font-size:12px;")
        lbl.setWindowFlags(Qt.FramelessWindowHint | Qt.Tool)
        lbl.setAttribute(Qt.WA_TranslucentBackground, False)
        lbl.adjustSize()
        lbl.move(self.mapToGlobal(QPoint(self.width()//2 - lbl.width()//2, self.height() - 60)))
        lbl.show()
        QTimer.singleShot(duration, lbl.close)

    # ── 底部文件夹设置 ──

    def _open_bottom_settings(self):
        dlg = QDialog(self)
        dlg.setWindowTitle("选择目标文件夹")
        dlg.resize(500, 400)
        lay = QVBoxLayout(dlg)
        listbox = QListWidget()
        for f in self._bottom_folders: listbox.addItem(f)
        lay.addWidget(listbox)

        cur = self.mid_panel._current_path or os.getcwd()
        def add_cur():
            try:
                for item in os.listdir(cur):
                    full = os.path.join(cur, item)
                    if os.path.isdir(full) and full not in [listbox.item(i).text() for i in range(listbox.count())]:
                        listbox.addItem(full)
            except: pass
        def add_br():
            from PySide6.QtWidgets import QFileDialog
            folder = QFileDialog.getExistingDirectory(dlg)
            if folder and folder not in [listbox.item(i).text() for i in range(listbox.count())]:
                listbox.addItem(folder)
        def rm_sel():
            for item in listbox.selectedItems(): listbox.takeItem(listbox.row(item))
        def ok():
            self._bottom_folders = [listbox.item(i).text() for i in range(listbox.count())]
            self._rebuild_bottom(); dlg.accept()

        btn_lay = QHBoxLayout()
        for text, fn in [("从当前目录添加", add_cur), ("浏览添加", add_br), ("移除选中", rm_sel)]:
            b = QPushButton(text); b.clicked.connect(fn); btn_lay.addWidget(b)
        lay.addLayout(btn_lay)
        b = QPushButton("确定"); b.clicked.connect(ok); lay.addWidget(b)
        dlg.exec()

    # ── 应用设置 ──

    def _open_app_settings(self):
        dlg = QDialog(self)
        dlg.setWindowTitle("软件设置"); dlg.resize(420, 280)
        lay = QVBoxLayout(dlg)

        cb = QCheckBox("拖拽到底部时改为复制（否则为移动）")
        cb.setChecked(self._drag_copy_mode); lay.addWidget(cb)

        cb2 = QCheckBox("移动文件后保持位置固定（不自动补齐）")
        cb2.setChecked(self.mid_panel._fix_positions); lay.addWidget(cb2)

        lay.addSpacing(8)
        nl = QHBoxLayout(); nl.addWidget(QLabel("文件名大小:"))
        sl = QSlider(Qt.Horizontal); sl.setRange(25, 300); sl.setValue(self.mid_panel._name_scale)
        sv = QLabel(f"{sl.value()}%")
        sl.valueChanged.connect(lambda v: (sv.setText(f"{v}%"), self.mid_panel.icon_view.update() or setattr(self.mid_panel, '_name_scale', v)))
        nl.addWidget(sl); nl.addWidget(sv); lay.addLayout(nl)

        def save():
            self._drag_copy_mode = cb.isChecked()
            old = self.mid_panel._fix_positions
            self.mid_panel._fix_positions = cb2.isChecked()
            self.mid_panel._name_scale = sl.value()
            if old and not self.mid_panel._fix_positions:
                self.mid_panel._fixed_layout.clear()
            if self.mid_panel._current_path:
                self.mid_panel._reload()
            dlg.accept()

        b = QPushButton("确定"); b.clicked.connect(save); lay.addWidget(b)
        dlg.exec()

    # ── 主题 ──

    def _set_theme(self, name):
        self._theme_name = name
        colors = {"white": {"bg":"#f0f0f0","path":"#e0e0e0","mid":"white","tb":"#e8e8e8"},
                  "gray":  {"bg":"#d0d0d0","path":"#c0c0c0","mid":"#e0e0e0","tb":"#d0d0d0"},
                  "black": {"bg":"#2d2d2d","path":"#383838","mid":"#252525","tb":"#383838"}}
        c = colors.get(name, colors["white"])
        self.setStyleSheet(f"""
            QMainWindow {{ background: {c['bg']}; }}
            QListView {{ background: {c['mid']}; border:none; }}
            QLineEdit {{ background: {c['path']}; border:none; padding:4px; }}
        """)
        for p in (getattr(self, 'left_path_edit', None), getattr(self, 'right_path_edit', None)):
            if p: p.setStyleSheet(f"background:{c['path']}; border:1px solid #ccc; padding:2px 4px;")


    def _set_custom_theme(self):
        color = QColorDialog.getColor()
        if color.isValid():
            name = color.name()
            self._theme_name = "custom"
            self.setStyleSheet(f"""
                QMainWindow {{ background: {name}; }}
                QListView {{ background: {name}; border:none; }}
                QLineEdit {{ background: {name}; border:none; padding:4px; }}
            """)


if __name__ == "__main__":
    app = QApplication(sys.argv)
    app.setStyle(QStyleFactory.create("Fusion"))
    win = MainWindow()
    win.show()
    sys.exit(app.exec())

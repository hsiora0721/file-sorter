# 文件分拣程序

桌面式文件分拣工具：把多个目标文件夹做成可自由摆放的卡片，拖文件进卡片就移动/复制过去。带缩略图预览、视频/PDF/图片即时查看、收藏、批量重命名等。

适合整理大量素材：图片归类、视频归档、文件去重等。

## 两个版本

- `main.py` — Tkinter 版（启动快，依赖少）
- `main_pyside6.py` — PySide6 版（界面更现代，缩略图、动效更顺）

`分拣程序.exe` 是 PySide6 版的打包产物。

## 安装

PySide6 版：

```bash
pip install PySide6 pillow
```

Tkinter 版只需 Pillow：

```bash
pip install pillow
```

## 启动

```bash
python main_pyside6.py
# 或
python main.py
```

或双击 `start_new.cmd`。

## 用法

1. 第一次启动会让你选根目录，自动把根目录下的子文件夹作为可分拣卡片摆出来。
2. 从根目录列表（左侧）拖文件 / 文件夹到右侧任意卡片，默认是**移动**；勾选顶部"复制模式"则是复制。
3. 卡片可拖动、缩放、改色、改名、收藏置顶、设为底部固定栏。
4. 双击图片/视频/PDF 卡片里的文件可直接预览（视频走内置 Qt 播放器 `video_player_qt.exe`）。
5. 重名冲突可选：**重命名 / 覆盖 / 跳过**（顶部菜单"冲突模式"切换）。

## 设置文件

布局、卡片位置、收藏列表存在 `settings.json`（与 exe 同目录）。删掉就回到默认状态。

## 打包成 exe

```bash
pyinstaller video_player_qt.spec
# 主程序自己写 spec 或：
pyinstaller --onedir --windowed main_pyside6.py
```

## 下载

预编译的 Windows 版在 [Releases](../../releases) 里下载。

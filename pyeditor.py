import sys
import os
import re
import json
import keyword
import builtins
import subprocess
import tempfile

from PyQt5.QtCore import Qt, QUrl, QSettings, QTimer, pyqtSignal
from PyQt5.QtGui import (QColor, QFont, QFontDatabase, QFontMetrics, QFontMetricsF,
                         QIcon, QPainter, QPixmap, QSyntaxHighlighter,
                         QTextCharFormat, QTextCursor, QTextFormat)
from PyQt5.QtMultimedia import QMediaPlayer, QMediaPlaylist, QMediaContent
from PyQt5.QtWidgets import (QApplication, QMainWindow, QPlainTextEdit, QTextEdit,
                             QWidget, QVBoxLayout, QHBoxLayout, QStackedLayout,
                             QFileDialog, QMessageBox, QFontDialog, QColorDialog,
                             QAction, QLabel, QInputDialog, QSlider, QWidgetAction)

# 动态 HTML 背景依赖 QtWebEngine（pip install PyQtWebEngine），没有也能运行，只是不能用 HTML 背景
try:
    from PyQt5.QtWebEngineWidgets import QWebEngineView
except ImportError:
    QWebEngineView = None


# ======================= 路径 / 图标 / 模板 =======================
def app_dir():
    """程序所在目录：打包成 exe 后是 exe 所在目录，开发时是脚本所在目录"""
    if getattr(sys, "frozen", False):
        return os.path.dirname(sys.executable)
    return os.path.dirname(os.path.abspath(__file__))


def find_icon():
    """依次查找 ico.ico / ico.png / ico.jpg，找到哪个用哪个"""
    for name in ("ico.ico", "ico.png", "ico.jpg"):
        p = os.path.join(app_dir(), name)
        if os.path.isfile(p):
            return p
    return None


TEMPLATE_NAME = "background_template.html"


def write_template():
    """把模板写到程序目录，已存在则覆盖"""
    try:
        with open(os.path.join(app_dir(), TEMPLATE_NAME), "w", encoding="utf-8") as f:
            f.write(HTML_TEMPLATE)
    except OSError:
        pass


# ======================= 主题配置 =======================
THEMES = {
    "dark": dict(bg=(30, 30, 30, 200), text="#d4d4d4", keyword="#569cd6",
                 builtin="#4ec9b0", string="#ce9178", comment="#6a9955",
                 number="#b5cea8", func="#dcdcaa", deco="#c586c0",
                 self_="#9cdcfe", curline=(255, 255, 255, 25)),
    "light": dict(bg=(255, 255, 255, 200), text="#1e1e1e", keyword="#0000ff",
                  builtin="#267f99", string="#a31515", comment="#008000",
                  number="#098658", func="#795e26", deco="#af00db",
                  self_="#001080", curline=(0, 0, 0, 20)),
}


# ======================= Python 语法高亮 =======================
def make_fmt(color, bold=False, italic=False):
    f = QTextCharFormat()
    f.setForeground(QColor(color))
    if bold:
        f.setFontWeight(QFont.Bold)
    if italic:
        f.setFontItalic(True)
    return f


# 依次匹配：注释 / 三引号开头 / 普通字符串（用于覆盖前面的规则，避免字符串里的 # 被当注释）
TOKEN_RE = re.compile(
    r"(?P<comment>#.*)"
    r"|(?P<tri>(?<!\w)[rRbBuUfF]{0,2}(?:'''|\"\"\"))"
    r"|(?P<str>(?<!\w)[rRbBuUfF]{0,2}(?:'(?:\\.|[^'\\])*'?|\"(?:\\.|[^\"\\])*\"?))"
)


class PythonHighlighter(QSyntaxHighlighter):
    def __init__(self, document, theme="dark"):
        super().__init__(document)
        self.set_theme(theme)

    def set_theme(self, theme):
        t = THEMES[theme]
        self.f_string = make_fmt(t["string"])
        self.f_comment = make_fmt(t["comment"], italic=True)
        f_kw = make_fmt(t["keyword"], bold=True)
        f_builtin = make_fmt(t["builtin"])
        f_num = make_fmt(t["number"])
        f_func = make_fmt(t["func"])
        f_deco = make_fmt(t["deco"])
        f_self = make_fmt(t["self_"], italic=True)

        kw = r"\b(?:%s)\b" % "|".join(keyword.kwlist)
        bi = r"\b(?:%s)\b" % "|".join(
            n for n in dir(builtins) if n.islower() and not n.startswith("_"))
        num = (r"\b(?:0[xX][0-9a-fA-F_]+|0[bB][01_]+|0[oO][0-7_]+"
               r"|\d[\d_]*(?:\.\d*)?(?:[eE][+-]?\d+)?)\b")

        # (正则, 捕获组, 格式)，后面的规则会覆盖前面的
        self.rules = [
            (re.compile(num), 0, f_num),
            (re.compile(r"\b(\w+)(?=\()"), 1, f_func),
            (re.compile(bi), 0, f_builtin),
            (re.compile(kw), 0, f_kw),
            (re.compile(r"\b(?:self|cls)\b"), 0, f_self),
            (re.compile(r"\b(?:def|class)\s+(\w+)"), 1, f_func),
            (re.compile(r"^\s*@[\w.]+"), 0, f_deco),
        ]
        if self.document():
            self.rehighlight()

    def highlightBlock(self, text):
        # 1. 普通规则
        for pattern, group, fmt in self.rules:
            for m in pattern.finditer(text):
                self.setFormat(m.start(group), m.end(group) - m.start(group), fmt)

        # 2. 字符串 / 注释（覆盖前面的结果），状态：0 无，1 在 ''' 中，2 在 """ 中
        pos = 0
        prev = self.previousBlockState()
        if prev in (1, 2):
            delim = "'''" if prev == 1 else '"""'
            idx = text.find(delim)
            if idx == -1:
                self.setFormat(0, len(text), self.f_string)
                self.setCurrentBlockState(prev)
                return
            self.setFormat(0, idx + 3, self.f_string)
            pos = idx + 3
        self.setCurrentBlockState(0)

        while pos < len(text):
            m = TOKEN_RE.search(text, pos)
            if not m:
                break
            if m.group("comment"):
                self.setFormat(m.start(), len(text) - m.start(), self.f_comment)
                break
            if m.group("tri"):
                delim = m.group("tri")[-3:]
                idx = text.find(delim, m.end())
                if idx == -1:
                    self.setFormat(m.start(), len(text) - m.start(), self.f_string)
                    self.setCurrentBlockState(1 if delim == "'''" else 2)
                    return
                self.setFormat(m.start(), idx + 3 - m.start(), self.f_string)
                pos = idx + 3
            else:
                self.setFormat(m.start(), m.end() - m.start(), self.f_string)
                pos = m.end()


# ======================= 编辑器 =======================
MODIFIER_KEYS = (Qt.Key_Shift, Qt.Key_Control, Qt.Key_Alt, Qt.Key_Meta,
                 Qt.Key_AltGr, Qt.Key_CapsLock)
INDENT = "    "
MIN_FONT, MAX_FONT = 6, 72


class CodeEditor(QPlainTextEdit):
    fontSizeChanged = pyqtSignal()      # Ctrl+滚轮改变字号后发出，主窗口据此保存设置

    def __init__(self):
        super().__init__()
        self.setLineWrapMode(QPlainTextEdit.NoWrap)
        font = QFontDatabase.systemFont(QFontDatabase.FixedFont)
        font.setPointSize(12)
        self.apply_font(font)
        self._curline_color = (255, 255, 255, 25)
        self._reset_tab()
        self.cursorPositionChanged.connect(self.highlight_line)

    # ---------- 样式 ----------
    def apply_font(self, font):
        self.setFont(font)
        self.setTabStopDistance(4 * QFontMetricsF(font).horizontalAdvance(" "))

    def apply_style(self, theme, bg_rgba, text_color):
        r, g, b, a = bg_rgba
        self.setStyleSheet(
            "QPlainTextEdit {"
            f"background-color: rgba({r},{g},{b},{a});"
            f"color: {text_color};"
            "border: none;"
            "selection-background-color: rgba(38,79,120,180);"
            "}")
        self._curline_color = theme["curline"]
        self.highlight_line()

    def highlight_line(self):
        sel = QTextEdit.ExtraSelection()
        sel.format.setBackground(QColor(*self._curline_color))
        sel.format.setProperty(QTextFormat.FullWidthSelection, True)
        sel.cursor = self.textCursor()
        sel.cursor.clearSelection()
        self.setExtraSelections([sel])

    # ---------- Ctrl + 滚轮 调字号 ----------
    def wheelEvent(self, e):
        if e.modifiers() & Qt.ControlModifier:
            dy = e.angleDelta().y()
            if dy != 0:
                font = self.font()
                size = font.pointSizeF()
                if size <= 0:
                    size = 12.0
                size += 1 if dy > 0 else -1
                size = max(MIN_FONT, min(MAX_FONT, size))
                font.setPointSizeF(size)
                self.apply_font(font)
                self.fontSizeChanged.emit()
            e.accept()
            return
        super().wheelEvent(e)

    # ---------- 按键处理 ----------
    def keyPressEvent(self, e):
        key = e.key()
        mods = e.modifiers()

        if key == Qt.Key_Tab and not (mods & (Qt.ControlModifier | Qt.AltModifier)):
            self.handle_tab()
            return
        if key == Qt.Key_Backtab:
            self._reset_tab()
            self._shift_lines(indent=False)
            return

        if key not in MODIFIER_KEYS:
            self._reset_tab()

        if key in (Qt.Key_Return, Qt.Key_Enter):
            self.auto_indent_newline()
            return
        super().keyPressEvent(e)

    # ---------- Tab：补全已出现过的单词 ----------
    def _reset_tab(self):
        self._cands = []
        self._idx = 0
        self._start = 0
        self._end = None

    def _replace_completion(self, word):
        cur = self.textCursor()
        end = self._end if self._end is not None else cur.position()
        cur.setPosition(self._start)
        cur.setPosition(end, QTextCursor.KeepAnchor)
        cur.insertText(word)
        self._end = cur.position()
        self.setTextCursor(cur)

    def handle_tab(self):
        cur = self.textCursor()

        if cur.hasSelection():          # 选中多行：整体缩进
            self._shift_lines(indent=True)
            return

        # 连续按 Tab：循环切换候选
        if self._cands and cur.position() == self._end:
            self._idx = (self._idx + 1) % len(self._cands)
            self._replace_completion(self._cands[self._idx])
            return

        col = cur.positionInBlock()
        before = cur.block().text()[:col]
        m = re.search(r"\w+$", before)
        if m:
            prefix = m.group()
            words = set(re.findall(r"\w+", self.toPlainText()))
            cands = sorted((w for w in words if w.startswith(prefix) and w != prefix),
                           key=lambda w: (len(w), w))
            if cands:
                self._cands = cands
                self._idx = 0
                self._start = cur.position() - len(prefix)
                self._end = cur.position()
                self._replace_completion(cands[0])
                return

        # 没有可补全内容：插入空格对齐到下一个 4 的倍数
        cur.insertText(" " * (4 - col % 4))

    # ---------- 缩进 / 反缩进选中行 ----------
    def _block_range(self):
        cur = self.textCursor()
        doc = self.document()
        first = doc.findBlock(cur.selectionStart()).blockNumber()
        end_pos = cur.selectionEnd()
        end_block = doc.findBlock(end_pos)
        last = end_block.blockNumber()
        if cur.hasSelection() and last > first and end_pos == end_block.position():
            last -= 1
        return first, last

    def _shift_lines(self, indent):
        first, last = self._block_range()
        doc = self.document()
        edit = QTextCursor(doc)
        edit.beginEditBlock()
        for n in range(first, last + 1):
            block = doc.findBlockByNumber(n)
            c = QTextCursor(block)
            if indent:
                c.insertText(INDENT)
            else:
                text = block.text()
                k = len(text) - len(text.lstrip(" "))
                remove = min(4, k)
                if remove == 0 and text.startswith("\t"):
                    remove = 1
                if remove:
                    c.movePosition(QTextCursor.Right, QTextCursor.KeepAnchor, remove)
                    c.removeSelectedText()
        edit.endEditBlock()

    # ---------- 回车自动缩进 ----------
    def auto_indent_newline(self):
        cur = self.textCursor()
        cur.beginEditBlock()
        cur.removeSelectedText()

        before = cur.block().text()[:cur.positionInBlock()]
        indent = re.match(r"[ \t]*", before).group()
        code = re.sub(r"\s*#[^'\"]*$", "", before).strip()   # 去掉行尾注释

        if code.endswith(":") or code.endswith(("(", "[", "{")):
            indent += INDENT
        elif re.match(r"(return|pass|break|continue|raise)\b", code):
            if indent.endswith(INDENT):
                indent = indent[:-4]
            elif indent.endswith("\t"):
                indent = indent[:-1]

        cur.insertBlock()
        cur.insertText(indent)
        cur.endEditBlock()
        self.setTextCursor(cur)
        self.ensureCursorVisible()


# ======================= 背景层（图片 / 动态 HTML） =======================
class BackgroundWidget(QWidget):
    def __init__(self):
        super().__init__()
        self._pix = None
        self._scaled = None
        self._web = None
        self._lay = QVBoxLayout(self)
        self._lay.setContentsMargins(0, 0, 0, 0)

    def _clear_web(self):
        if self._web is not None:
            self._lay.removeWidget(self._web)
            self._web.setParent(None)
            self._web.deleteLater()
            self._web = None

    def _rescale(self):
        if self._pix is not None and self.width() > 0:
            self._scaled = self._pix.scaled(self.size(), Qt.KeepAspectRatioByExpanding,
                                            Qt.SmoothTransformation)
        else:
            self._scaled = None

    def set_image(self, path):
        pix = QPixmap(path)
        if pix.isNull():
            return False
        self._clear_web()
        self._pix = pix
        self._rescale()
        self.update()
        return True

    def set_html(self, path):
        self._pix = None
        self._scaled = None
        if self._web is None:
            self._web = QWebEngineView(self)
            self._lay.addWidget(self._web)
        # 用 fromLocalFile 加载，HTML 里的相对路径资源（图片/js/css）也能正常读取
        self._web.load(QUrl.fromLocalFile(os.path.abspath(path)))
        self.update()

    def clear(self):
        self._pix = None
        self._scaled = None
        self._clear_web()
        self.update()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._rescale()

    def paintEvent(self, e):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(24, 24, 24))
        if self._scaled is not None:
            x = (self.width() - self._scaled.width()) // 2
            y = (self.height() - self._scaled.height()) // 2
            p.drawPixmap(x, y, self._scaled)


# ======================= 主窗口 =======================
def fmt_time(ms):
    s = max(0, int(ms // 1000))
    return f"{s // 60:02d}:{s % 60:02d}"


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.path = None
        self.settings = QSettings("PyEditor", "PyEditor")

        self.editor = CodeEditor()
        self.bg = BackgroundWidget()

        # 背景在下，编辑器（半透明）叠在上面
        central = QWidget()
        stack = QStackedLayout(central)
        stack.setContentsMargins(0, 0, 0, 0)
        stack.setStackingMode(QStackedLayout.StackAll)
        stack.addWidget(self.bg)
        stack.addWidget(self.editor)
        stack.setCurrentWidget(self.editor)
        self.setCentralWidget(central)

        self.highlighter = PythonHighlighter(self.editor.document(), "dark")

        self.pos_label = QLabel()
        self.statusBar().addPermanentWidget(self.pos_label)
        self.editor.cursorPositionChanged.connect(self.update_pos)
        self.editor.document().modificationChanged.connect(self.setWindowModified)
        self.editor.fontSizeChanged.connect(self.save_settings)

        # 音乐播放器（先创建，菜单要用到）
        self.music_paths = []
        self.player = QMediaPlayer(self)
        self.playlist = QMediaPlaylist(self)
        self.playlist.setPlaybackMode(QMediaPlaylist.Loop)   # 列表循环，上一首/下一首可首尾衔接
        self.player.setPlaylist(self.playlist)

        self.build_menus()
        self.build_music_bar()
        self.load_settings()
        self.load_music()
        self.update_title()
        self.update_pos()
        self.resize(1000, 700)

    # ---------- 菜单 ----------
    def add_action(self, menu, text, slot, shortcut=None, checkable=False):
        act = QAction(text, self)
        if shortcut:
            act.setShortcut(shortcut)
        act.setCheckable(checkable)
        if checkable:
            act.toggled.connect(slot)
        else:
            act.triggered.connect(slot)
        menu.addAction(act)
        return act

    def build_menus(self):
        m = self.menuBar().addMenu("文件")
        self.add_action(m, "新建", self.new_file, "Ctrl+N")
        self.add_action(m, "导入/打开...", self.open_file, "Ctrl+O")
        self.add_action(m, "保存", self.save_file, "Ctrl+S")
        self.add_action(m, "导出/另存为...", self.save_as, "Ctrl+Shift+S")
        m.addSeparator()
        self.add_action(m, "退出", self.close, "Ctrl+Q")

        s = self.menuBar().addMenu("设置")
        self.add_action(s, "字体...", self.choose_font)
        self.add_action(s, "文字颜色...", self.choose_text_color)
        self.add_action(s, "编辑区背景色/透明度...", self.choose_bg_color)
        s.addSeparator()
        self.add_action(s, "暗色主题", lambda: self.set_theme("dark"))
        self.add_action(s, "亮色主题", lambda: self.set_theme("light"))
        s.addSeparator()
        self.add_action(s, "设置背景图片...", self.choose_bg_image)
        self.add_action(s, "设置动态 HTML 背景...", self.choose_bg_html)
        self.add_action(s, "清除背景", self.clear_background)
        s.addSeparator()
        self.act_hl = self.add_action(s, "Python 语法高亮", self.toggle_highlight,
                                      checkable=True)
        self.act_hl.setChecked(True)

        r = self.menuBar().addMenu("运行")
        self.add_action(r, "运行", self.run_file, "F5")
        self.add_action(r, "设置运行命令...", self.set_run_cmd)

        mu = self.menuBar().addMenu("音乐")
        self.add_action(mu, "添加音乐文件...", self.add_music)
        self.add_action(mu, "播放/暂停", self.toggle_play, "F6")
        self.add_action(mu, "上一首", self.prev_music)
        self.add_action(mu, "下一首", self.next_music)
        mu.addSeparator()
        self.list_menu = mu.addMenu("播放列表")
        self.list_menu.aboutToShow.connect(self.refresh_list_menu)
        mu.addSeparator()

        # 菜单内嵌音量滑块
        box = QWidget()
        hl = QHBoxLayout(box)
        hl.setContentsMargins(12, 4, 12, 4)
        hl.addWidget(QLabel("音量"))
        self.vol_slider = QSlider(Qt.Horizontal)
        self.vol_slider.setRange(0, 100)
        self.vol_slider.setFixedWidth(120)
        self.vol_slider.valueChanged.connect(self.set_volume)
        hl.addWidget(self.vol_slider)
        vol_act = QWidgetAction(self)
        vol_act.setDefaultWidget(box)
        mu.addAction(vol_act)

        mu.addSeparator()
        self.add_action(mu, "清空播放列表", self.clear_music)

    # ---------- 菜单栏右侧：极简进度条 ----------
    def build_music_bar(self):
        w = QWidget()
        hl = QHBoxLayout(w)
        hl.setContentsMargins(0, 0, 8, 0)
        hl.setSpacing(6)

        self.music_title = QLabel("")
        self.music_title.setFixedWidth(140)
        self.music_slider = QSlider(Qt.Horizontal)
        self.music_slider.setFixedWidth(160)
        self.music_slider.setRange(0, 0)
        self.music_time = QLabel("00:00 / 00:00")

        hl.addWidget(self.music_title)
        hl.addWidget(self.music_slider)
        hl.addWidget(self.music_time)
        self.menuBar().setCornerWidget(w, Qt.TopRightCorner)

        self.player.durationChanged.connect(self.on_duration)
        self.player.positionChanged.connect(self.on_position)
        self.playlist.currentIndexChanged.connect(self.on_track_changed)
        self.player.error.connect(self.on_music_error)
        self.music_slider.sliderMoved.connect(self.player.setPosition)
        self.music_slider.sliderReleased.connect(
            lambda: self.player.setPosition(self.music_slider.value()))

    def on_duration(self, d):
        self.music_slider.setRange(0, d)
        self.update_music_time()

    def on_position(self, p):
        if not self.music_slider.isSliderDown():
            self.music_slider.setValue(p)
        self.update_music_time()

    def update_music_time(self):
        self.music_time.setText(
            f"{fmt_time(self.player.position())} / {fmt_time(self.player.duration())}")

    def on_track_changed(self, idx):
        if 0 <= idx < len(self.music_paths):
            name = os.path.basename(self.music_paths[idx])
            self.music_title.setText(
                QFontMetrics(self.music_title.font()).elidedText(
                    name, Qt.ElideRight, self.music_title.width()))
            self.music_title.setToolTip(self.music_paths[idx])
        else:
            self.music_title.setText("")
            self.music_title.setToolTip("")

    def on_music_error(self, *_):
        self.statusBar().showMessage("音乐播放出错：" + self.player.errorString(), 5000)

    # ---------- 音乐功能 ----------
    def _append_music(self, paths):
        for p in paths:
            self.music_paths.append(p)
            self.playlist.addMedia(QMediaContent(QUrl.fromLocalFile(p)))

    def add_music(self):
        paths, _ = QFileDialog.getOpenFileNames(
            self, "添加音乐文件", "",
            "音频 (*.mp3 *.wav *.flac *.ogg *.m4a *.aac *.wma);;所有文件 (*)")
        if not paths:
            return
        self._append_music([os.path.abspath(p) for p in paths])
        self.save_music()

    def toggle_play(self):
        if self.playlist.mediaCount() == 0:
            self.add_music()
            return
        if self.player.state() == QMediaPlayer.PlayingState:
            self.player.pause()
        else:
            if self.playlist.currentIndex() < 0:
                self.playlist.setCurrentIndex(0)
            self.player.play()

    def prev_music(self):
        if self.playlist.mediaCount():
            self.playlist.previous()

    def next_music(self):
        if self.playlist.mediaCount():
            self.playlist.next()

    def play_index(self, i):
        self.playlist.setCurrentIndex(i)
        self.player.play()

    def clear_music(self):
        self.player.stop()
        self.playlist.clear()
        self.music_paths = []
        self.music_slider.setRange(0, 0)
        self.music_time.setText("00:00 / 00:00")
        self.on_track_changed(-1)
        self.save_music()

    def refresh_list_menu(self):
        self.list_menu.clear()
        if not self.music_paths:
            a = self.list_menu.addAction("（空）")
            a.setEnabled(False)
            return
        cur = self.playlist.currentIndex()
        for i, p in enumerate(self.music_paths):
            prefix = "▶ " if i == cur else "    "
            a = self.list_menu.addAction(prefix + os.path.basename(p))
            a.triggered.connect(lambda _=False, i=i: self.play_index(i))

    def set_volume(self, v):
        self.player.setVolume(v)
        self.settings.setValue("volume", v)

    def save_music(self):
        self.settings.setValue("music_list", json.dumps(self.music_paths, ensure_ascii=False))

    def load_music(self):
        try:
            vol = int(self.settings.value("volume", 70))
        except (TypeError, ValueError):
            vol = 70
        self.vol_slider.setValue(vol)
        self.player.setVolume(vol)
        try:
            paths = json.loads(self.settings.value("music_list", "[]"))
        except Exception:
            paths = []
        # 只加载仍然存在的文件；不自动播放
        self._append_music([p for p in paths if isinstance(p, str) and os.path.isfile(p)])

    # ---------- 设置的读取与保存 ----------
    def load_settings(self):
        s = self.settings
        self.theme = s.value("theme", "dark")
        if self.theme not in THEMES:
            self.theme = "dark"
        t = THEMES[self.theme]
        self.text_color = s.value("text_color", t["text"])
        try:
            self.bg_rgba = tuple(int(x) for x in s.value("bg_rgba", "").split(","))
            if len(self.bg_rgba) != 4:
                raise ValueError
        except Exception:
            self.bg_rgba = t["bg"]
        fs = s.value("font", "")
        if fs:
            font = QFont()
            if font.fromString(fs):
                self.editor.apply_font(font)
        self.bg_image = s.value("bg_image", "")
        self.bg_html = s.value("bg_html", "")
        self.apply_style()
        self.apply_background()

    def save_settings(self):
        s = self.settings
        s.setValue("theme", self.theme)
        s.setValue("text_color", self.text_color)
        s.setValue("bg_rgba", ",".join(str(x) for x in self.bg_rgba))
        s.setValue("font", self.editor.font().toString())
        s.setValue("bg_image", self.bg_image)
        s.setValue("bg_html", self.bg_html)

    # ---------- 样式 ----------
    def apply_style(self):
        self.editor.apply_style(THEMES[self.theme], self.bg_rgba, self.text_color)
        self.highlighter.set_theme(self.theme)
        self.save_settings()

    def apply_background(self):
        if self.bg_html and os.path.exists(self.bg_html) and QWebEngineView is not None:
            self.bg.set_html(self.bg_html)
        elif self.bg_image and os.path.exists(self.bg_image):
            self.bg.set_image(self.bg_image)
        else:
            self.bg.clear()

    def set_theme(self, name):
        self.theme = name
        self.text_color = THEMES[name]["text"]
        self.bg_rgba = THEMES[name]["bg"]
        self.apply_style()

    def choose_font(self):
        font, ok = QFontDialog.getFont(self.editor.font(), self, "选择字体")
        if ok:
            self.editor.apply_font(font)
            self.save_settings()

    def choose_text_color(self):
        c = QColorDialog.getColor(QColor(self.text_color), self, "选择文字颜色")
        if c.isValid():
            self.text_color = c.name()
            self.apply_style()

    def choose_bg_color(self):
        c = QColorDialog.getColor(QColor(*self.bg_rgba), self, "选择背景色（含透明度）",
                                  QColorDialog.ShowAlphaChannel)
        if c.isValid():
            self.bg_rgba = (c.red(), c.green(), c.blue(), c.alpha())
            self.apply_style()

    def choose_bg_image(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "选择背景图片", "", "图片 (*.png *.jpg *.jpeg *.bmp *.gif *.webp)")
        if not path:
            return
        if not self.bg.set_image(path):
            QMessageBox.warning(self, "错误", "无法加载该图片")
            return
        self.bg_image, self.bg_html = path, ""
        self.save_settings()

    def choose_bg_html(self):
        if QWebEngineView is None:
            QMessageBox.warning(self, "缺少依赖",
                                "需要安装 PyQtWebEngine：\npip install PyQtWebEngine")
            return
        path, _ = QFileDialog.getOpenFileName(self, "选择 HTML 文件", "",
                                              "HTML (*.html *.htm)")
        if not path:
            return
        self.bg.set_html(path)
        self.bg_html, self.bg_image = path, ""
        self.save_settings()

    def clear_background(self):
        self.bg_image = self.bg_html = ""
        self.bg.clear()
        self.save_settings()

    def toggle_highlight(self, checked):
        self.highlighter.setDocument(self.editor.document() if checked else None)

    # ---------- 文件操作 ----------
    def maybe_save(self):
        if not self.editor.document().isModified():
            return True
        r = QMessageBox.question(
            self, "未保存的修改", "当前文件有未保存的修改，是否保存？",
            QMessageBox.Save | QMessageBox.Discard | QMessageBox.Cancel,
            QMessageBox.Save)
        if r == QMessageBox.Save:
            return self.save_file()
        return r == QMessageBox.Discard

    def new_file(self):
        if not self.maybe_save():
            return
        self.editor.clear()
        self.editor.document().setModified(False)
        self.path = None
        self.act_hl.setChecked(True)
        self.update_title()

    def open_file(self):
        if not self.maybe_save():
            return
        path, _ = QFileDialog.getOpenFileName(
            self, "打开文件", "", "Python 文件 (*.py *.pyw);;文本文件 (*.txt);;所有文件 (*)")
        if not path:
            return
        try:
            with open(path, "rb") as f:
                data = f.read()
        except OSError as e:
            QMessageBox.critical(self, "错误", f"无法打开文件：\n{e}")
            return
        for enc in ("utf-8-sig", "gbk"):
            try:
                text = data.decode(enc)
                break
            except UnicodeDecodeError:
                continue
        else:
            text = data.decode("utf-8", errors="replace")

        self.editor.setPlainText(text)
        self.editor.document().setModified(False)
        self.path = path
        self.act_hl.setChecked(os.path.splitext(path)[1].lower() in (".py", ".pyw"))
        self.update_title()

    def _write(self, path):
        try:
            with open(path, "w", encoding="utf-8") as f:
                f.write(self.editor.toPlainText())
        except OSError as e:
            QMessageBox.critical(self, "错误", f"保存失败：\n{e}")
            return False
        self.path = path
        self.editor.document().setModified(False)
        self.update_title()
        return True

    def save_file(self):
        if not self.path:
            return self.save_as()
        return self._write(self.path)

    def save_as(self):
        path, _ = QFileDialog.getSaveFileName(
            self, "导出/另存为", self.path or "",
            "Python 文件 (*.py);;文本文件 (*.txt);;所有文件 (*)")
        if not path:
            return False
        return self._write(path)

    # ---------- 一键运行 ----------
    def set_run_cmd(self):
        cmd, ok = QInputDialog.getText(
            self, "设置运行命令",
            "输入命令，$self 代表当前文件：",
            text=self.settings.value("run_cmd", "python $self"))
        if ok and cmd.strip():
            self.settings.setValue("run_cmd", cmd.strip())

    def run_file(self):
        cmd = self.settings.value("run_cmd", "python $self")
        tmp_path = None

        if self.path:
            if self.editor.document().isModified() and not self.save_file():
                return
            target = self.path
        else:
            # 新建未保存：写到临时文件，运行结束后删除
            fd, tmp_path = tempfile.mkstemp(suffix=".py", prefix="pyeditor_")
            os.close(fd)
            try:
                with open(tmp_path, "w", encoding="utf-8") as f:
                    f.write(self.editor.toPlainText())
            except OSError as e:
                QMessageBox.critical(self, "错误", f"无法创建临时文件：\n{e}")
                return
            target = tmp_path

        full_cmd = cmd.replace("$self", f'"{target}"')
        # 在文件所在目录运行，相对路径读写文件时更符合预期
        cwd = os.path.dirname(target)

        try:
            if sys.platform == "win32":
                # 新开控制台窗口；cmd /k 会在程序结束后保留窗口，方便看输出
                proc = subprocess.Popen(f'cmd /k "{full_cmd}"', cwd=cwd,
                                        creationflags=subprocess.CREATE_NEW_CONSOLE)
            else:
                proc = subprocess.Popen(full_cmd, shell=True, cwd=cwd)
        except Exception as e:
            QMessageBox.critical(self, "运行失败", str(e))
            if tmp_path:
                self._remove_quietly(tmp_path)
            return

        if tmp_path:
            self._watch_and_delete(proc, tmp_path)

    def _watch_and_delete(self, proc, path):
        timer = QTimer(self)
        timer.setInterval(500)

        def check():
            if proc.poll() is not None:      # 进程已结束
                timer.stop()
                timer.deleteLater()
                self._remove_quietly(path)

        timer.timeout.connect(check)
        timer.start()

    @staticmethod
    def _remove_quietly(path):
        try:
            os.remove(path)
        except OSError:
            pass

    def closeEvent(self, e):
        if self.maybe_save():
            self.player.stop()
            self.save_settings()
            e.accept()
        else:
            e.ignore()

    # ---------- 状态显示 ----------
    def update_title(self):
        name = os.path.basename(self.path) if self.path else "未命名"
        self.setWindowTitle(f"{name}[*] - PyEditor")
        self.setWindowModified(self.editor.document().isModified())

    def update_pos(self):
        c = self.editor.textCursor()
        self.pos_label.setText(f"行 {c.blockNumber() + 1}，列 {c.positionInBlock() + 1}")


# ======================= 动态 HTML 背景模板 =======================
HTML_TEMPLATE = r'''<!DOCTYPE html>
<!--
  【背景 HTML 编写规范】（把整个文件发给 AI 时，请让它遵守以下规则）
  1. 只能写成单个 HTML 文件，CSS 和 JS 都写在里面；外部库只能用 <script src="相对路径"> 引入本地文件，
     或使用 CDN（需要联网）。
  2. 不要使用 fetch / XMLHttpRequest 读取本地文件，不要使用 <script type="module">，
     因为页面是 file:// 协议加载的，会被跨域拦截。
  3. 必须铺满窗口：html、body 设置 margin:0; height:100%; overflow:hidden。
  4. 窗口变化时要监听 resize 并重设 canvas 尺寸。
  5. 背景是自动播放的动画，不需要鼠标交互（上面有编辑器遮挡，点击不到）。
  6. 控制性能：粒子数量和帧率不要过高，避免影响打字流畅度。
  7. 视频背景请使用 WebM(VP8/VP9)，H.264 的 mp4 可能无法播放。
  8. 不要在页面里放音频（背景页没有声音，音乐由程序的"音乐"菜单播放）。
-->
<html>
<head>
<meta charset="utf-8">
<style>
  html, body { margin: 0; height: 100%; overflow: hidden; background: #181818; }
  canvas { display: block; width: 100%; height: 100%; }
</style>
</head>
<body>
<canvas id="c"></canvas>
<script>
  const c = document.getElementById('c');
  const ctx = c.getContext('2d');

  function resize() { c.width = innerWidth; c.height = innerHeight; }
  addEventListener('resize', resize);
  resize();

  // 示例：漂浮的粒子，替换成你自己的动画逻辑即可
  const N = 80;
  const ps = Array.from({length: N}, () => ({
    x: Math.random() * c.width,
    y: Math.random() * c.height,
    r: Math.random() * 2 + 1,
    vx: (Math.random() - 0.5) * 0.6,
    vy: (Math.random() - 0.5) * 0.6
  }));

  function frame() {
    ctx.fillStyle = '#181818';
    ctx.fillRect(0, 0, c.width, c.height);
    ctx.fillStyle = 'rgba(86,156,214,0.8)';
    for (const p of ps) {
      p.x += p.vx; p.y += p.vy;
      if (p.x < 0) p.x = c.width;  if (p.x > c.width)  p.x = 0;
      if (p.y < 0) p.y = c.height; if (p.y > c.height) p.y = 0;
      ctx.beginPath();
      ctx.arc(p.x, p.y, p.r, 0, Math.PI * 2);
      ctx.fill();
    }
    requestAnimationFrame(frame);
  }
  frame();
</script>
</body>
</html>
'''


if __name__ == "__main__":
    write_template()                      # 每次启动都写出/覆盖模板文件

    # Windows 下让任务栏使用自己的图标，而不是 python.exe 的图标
    if sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("PyEditor.App")
        except Exception:
            pass

    app = QApplication(sys.argv)
    icon_path = find_icon()
    if icon_path:
        app.setWindowIcon(QIcon(icon_path))   # 所有窗口和对话框都会使用这个图标

    w = MainWindow()
    w.show()
    sys.exit(app.exec_())
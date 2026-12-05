# PyEditor

基于 PyQt5 的单文件 Python 文本编辑器，支持自定义背景（图片 / 动态 HTML）、一键运行和内置音乐播放。

## 功能

- **文件**：新建、导入（打开）、保存、导出（另存为），打开时自动识别 UTF-8 / GBK
- **Python 语法高亮**：关键字、内置函数、字符串（含三引号）、注释、数字、装饰器等
- **Tab 补全**：按 Tab 补全文档中出现过的单词，连续按 Tab 循环切换候选；选中多行时 Tab 缩进，Shift+Tab 反缩进
- **回车自动缩进**：保持上一行缩进，行尾为 `:` `(` `[` `{` 时多缩进一级，`return/pass/break/continue/raise` 后回退一级
- **Ctrl + 滚轮**：调整字号（6~72pt）
- **个性化**：字体、文字颜色、编辑区背景色与透明度、暗色 / 亮色主题
- **背景**：静态图片，或动态 HTML（需 PyQtWebEngine）
- **一键运行**（F5）：命令中的 `$self` 代表当前文件；未保存的新文件会写入临时目录，运行结束后自动删除
- **音乐播放**：多文件播放列表、上一首 / 下一首、音量、菜单栏右侧进度条（不自动播放）

## 环境配置

要求：Python 3.8+，Windows 优先（音乐解码依赖系统组件）。

```
pip install PyQt5 PyQtWebEngine
```

`PyQtWebEngine` 仅用于动态 HTML 背景，不装也能运行，只是该功能不可用。

运行：

```
python py3.py
```

## 目录与文件

程序目录（脚本所在目录，打包后为 exe 所在目录）下：

| 文件 | 说明 |
|---|---|
| `ico.ico` / `ico.png` / `ico.jpg` | 窗口图标，按此顺序查找，可选 |
| `background_template.html` | 每次启动自动生成（覆盖），是动态背景的编写规范和示例，可整个发给 AI 让它按规范写背景 |

## 配置存储

设置通过 `QSettings` 保存在注册表（Windows）：

```
HKEY_CURRENT_USER\Software\PyEditor\PyEditor
```

包括字体、颜色、透明度、主题、背景路径、运行命令、音乐列表、音量。重置设置时删除该项即可。保存的是文件**路径**而非内容，路径失效时会自动忽略。

如需便携模式（配置跟随程序目录），把 `MainWindow.__init__` 中的

```python
self.settings = QSettings("PyEditor", "PyEditor")
```

改为：

```python
self.settings = QSettings(os.path.join(app_dir(), "config.ini"), QSettings.IniFormat)
```

## 一键运行说明

- 默认命令：`python $self`，可在"运行 → 设置运行命令"中修改
- 示例：`D:\envs\py311\python.exe $self`、`python -u $self`、`node $self`
- Windows 下使用 `cmd /k` 在新控制台中运行，程序结束后窗口保留，方便查看输出；临时文件会在该窗口关闭后才被删除
- 打包后的 exe 不自带 Python，`python` 命令依赖系统 PATH，必要时填写完整解释器路径

## 动态 HTML 背景注意事项

- 只能是单个 HTML 文件，外部库用本地相对路径或 CDN
- 页面以 `file://` 加载：不要用 `fetch` / `XMLHttpRequest` 读本地文件，不要用 `<script type="module">`
- 背景被编辑器覆盖，无法点击交互，只适合自动播放的动画
- 不建议在页面里放音频，音乐请用程序的"音乐"菜单
- 视频背景建议使用 WebM，H.264 的 mp4 可能无法播放
- 动画别太重，否则会影响打字流畅度
- 想透出背景，需在"设置 → 编辑区背景色 / 透明度"中调低 Alpha

## 打包

```
pyinstaller -w -D -i ico.ico --exclude-module PyQt5.QtSql --exclude-module PyQt5.QtBluetooth --exclude-module tkinter py3.py
```

- `-D`：目录模式，启动比 `-F` 单文件快
- `-i ico.ico`：设置 exe 文件自身图标；窗口图标还需把 `ico.ico` 放在 **exe 同级目录**（不是 `_internal` 里）
- 成品在 `dist\py3\`
- **不要**排除 `QtMultimedia`（音乐用到）以及 `QtNetwork`、`QtQml`、`QtQuick`（WebEngine 依赖）

### 体积说明

- 打包后体积一般在 **100MB 以上**，几乎全部来自 QtWebEngine（内置完整 Chromium）
- 可选优化：
  - 使用 UPX 压缩（需排除 `Qt5WebEngineCore.dll`，否则可能出错）
  - `-D` 模式下删除 `qtwebengine_locales` 中不需要的语言包，只保留 `zh-CN.pak` 和 `en-US.pak`
- 想显著减小体积：在**没有安装 PyQtWebEngine 的环境**中打包，代码已做兼容，只是失去动态 HTML 背景，体积通常能降到 20~30MB

## 已知限制

- `QMediaPlayer` 依赖系统解码器，MP3 / WAV 通常正常，个别 FLAC / OGG / M4A 可能无法播放，可先转成 MP3
- 菜单栏右侧音乐控件约占 340 像素宽度，窗口过窄时会与菜单项拥挤
- 新建未保存文件运行时，临时文件后缀固定为 `.py`
- 若运行窗口未关闭就退出编辑器，临时文件（前缀 `pyeditor_`）会残留在系统临时目录
- 个别显卡 / 驱动下 WebEngine 可能黑屏或闪烁，可设置环境变量 `QTWEBENGINE_CHROMIUM_FLAGS=--disable-gpu`

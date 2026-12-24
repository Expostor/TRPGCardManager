# 跑团人物卡管理器（TRPG Card Box）

一款专为多规则本地表格/文档人物卡、规则书与跑团 Log 打造的轻量中文桌面端管理工具（Python + pywebview / WebView2）。

## 主要特性

- **多规则自动识别与分类**：支持扫描本地人物卡文件夹（`.xlsx` / `.xls` / `.docx` / `.doc` / `.pdf` / 图片 / `.txt` / `.md`），自动识别「角色卡 / 空白模板卡 / GM 表与杂项」及所属规则（COC、DND/PF、圣杯战系列、无限、宝可梦、最终物语、赛博朋克、战锤、黑暗世界等），并支持自定义分类、标签、星标置顶、批量管理与拖拽归类。
- **零依赖表格与文档解析**：内置原生 ZIP/XML 解析器，自动读取 COC7 人物卡（如 CY23）的基础属性、技能与简化卡 `.st` 骰娘导入指令；自动提取 `.xlsx` / `.docx` 内嵌立绘生成 `.webp` 缩略图（兼容 WPS 坏 CRC 压缩包），支持卡内选图、图库选图与本地选图。
- **跑团 Log 染色阅读器**：支持 QQ / 海豹骰 `.txt`、`.docx` 及 MHTML `.doc` 跑团记录，自动识别模组标题，提供分角色配色、筛选发言人、隐藏场外 OOC / 骰点、导出独立彩色 HTML 等功能。
- **规则书库管理**：支持递归扫描本地规则书文件夹，按规则体系分类检索与快速打开。
- **撕卡标注与分享卡导出**：支持斜向「已撕卡 · R.I.P」封面印章；一键生成角色分享卡 PNG 与 PL-Life 风格跑团个人名片 PNG。
- **全窗口拖拽智能导入**：把 `.xlsx` / `.docx` / `.pdf` / `.txt` / 图片直接拖进窗口任意位置，自动识别人物卡、规则书与跑团 Log，支持确认弹窗内手动调整归属与重名保护。
- **局域网手机扫码访问**：一键开启局域网共享并生成二维码，同 Wi-Fi 下手机/平板扫码即可浏览人物卡、一键复制 `.st`、阅读染色 Log、在线预览/下载原文件（默认只读，可选 4 位 PIN 口令与手机端上传开关）。
- **跑团成就与数据统计**：内置 22 项跑团成就与可视化库统计面板，所有配置与缓存均保存在程序目录 `data/` 下，绝不破坏原始文件，删除操作均安全移入系统回收站。

## 快速开始

### 方式一：直接下载绿色免安装版（Windows）

前往本仓库右侧 **Releases** 页面下载最新的 `TRPGCardManager-Windows-x64.zip`，解压到任意目录后双击 `TRPGCardManager.exe` 即可运行。

> 首次运行如触发 Windows SmartScreen 提示，点击「更多信息」→「仍要运行」即可。打开后请前往右上角「设置 → 目录与扫描」选择你的人物卡、规则书或跑团 Log 文件夹（也可直接使用「导入」功能）。

### 方式二：从源码运行

需要 Python 3.10+（Windows 需系统自带 WebView2 运行时，Windows 10/11 默认已包含）：

```powershell
pip install -r requirements.txt
python app.py
```

## 本地打包为 Windows 可执行程序

```powershell
pip install pyinstaller
pyinstaller --noconfirm --clean --onedir --windowed `
  --name TRPGCardManager `
  --icon icon.ico `
  --add-data "web;web" `
  --add-data "icon.ico;." `
  --add-data "icon.png;." `
  app.py
```

打包产物位于 `dist/TRPGCardManager/`。

## License

MIT

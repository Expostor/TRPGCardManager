<div align="center">
  <img src="icon.png" alt="TRPG Card Box" width="112" height="112" />
  <h1>跑团人物卡管理器（TRPG Card Box）</h1>
  <p>专为多规则本地表格/文档人物卡、规则书与跑团 Log 打造的轻量中文桌面端管理工具</p>
  <p>
    <img src="https://img.shields.io/github/v/release/Expostor/TRPGCardManager?style=flat-square&color=d89238" alt="Release" />
    <img src="https://img.shields.io/badge/Platform-Windows%2010%2F11-blue?style=flat-square" alt="Platform" />
    <img src="https://img.shields.io/badge/License-MIT-green?style=flat-square" alt="License" />
  </p>
</div>

---

## 主要特性

| 模块 | 功能亮点 |
| --- | --- |
| **🎭 多规则人物卡管理** | 自动扫描 `.xlsx` / `.xls` / `.docx` / `.doc` / `.pdf` / 图片 / `.txt` / `.md`，智能区分角色卡、空白模板卡与 GM 杂项，支持 COC、DND/PF、圣杯战、无限、宝可梦、最终物语、战锤等规则，支持自定义标签、星标置顶、批量整理、拖拽归类与一键重命名（同步文件名与显示名）。 |
| **⚡ 零依赖表格与立绘解析** | 内置原生 ZIP/XML 解析器，自动读取 COC7 人物卡属性、技能与简化卡 `.st` 骰娘导入指令；自动提取表格/文档内嵌立绘生成 `.webp` 缩略图（兼容 WPS 坏 CRC 压缩包），支持卡内选图、图库选图、本地选图。 |
| **📜 跑团 Log 染色阅读器** | 支持 QQ / 海豹骰 `.txt`、`.docx` 及 MHTML `.doc`，自动识别模组标题；提供分角色配色、按发言人筛选、关键词台词搜索、隐藏场外 OOC / 骰点、导出独立彩色 HTML，以及**人物卡履历 ↔ 跑团 Log 双向跳转**。 |
| **🎲 内置掷骰器与技能检定** | 支持 `1d100`、`3d6*5`、`1d20`、奖励骰 `b1` / 惩罚骰 `p1` 等常用表达式与历史复制；在 COC 人物卡详情中**点击任意技能可直接模拟 1d100 检定**（自动判大成功/极难/困难/大失败）。 |
| **📥 全窗口拖拽智能导入** | 把文件直接拖进窗口任意位置，自动预判人物卡 / 规则书 / 跑团 Log 并弹出确认清单，支持手动调整归属与重名保护。 |
| **📱 局域网手机扫码访问** | 顶栏一键开启局域网共享并生成二维码，同 Wi-Fi 下手机/平板扫码即可浏览人物卡、抄 `.st`、染色读 Log、在线看 PDF 规则书；默认只读，可选 PIN 口令与手机上传开关。 |
| **🖼️ 撕卡印章、分享卡与备份** | 支持斜向「已撕卡 · R.I.P」封面印章；一键导出角色分享卡 PNG、PL-Life 个人名片 PNG；内置 22 项跑团成就、档案备份/还原压缩包、新手引导与 GitHub 更新检测。 |
| **🧩 独立插件接口（Plugin API v1）** | 主程序不内置具体插件，预留完整前端 SDK（`window.TRPGPlugins`）、动态毛玻璃背景层、按规则挂载卡片编辑动作、后端模块与 `.zip` 一键导入管理，详见 [PLUGINS.md](PLUGINS.md)。 |

## 快速开始

### 方式一：下载绿色免安装版（推荐）

前往本仓库 **[Releases 页面](https://github.com/Expostor/TRPGCardManager/releases/latest)** 下载 `TRPGCardManager-Windows-x64.zip`，解压后双击 `TRPGCardManager.exe` 即可使用。

- 首次打开会自动在程序同级创建 `library/` 默认文件夹（含 `人物卡` / `规则书` / `跑团Log`）并弹出 3 步新手教程，零配置拖入文件即可开用。
- 首次运行如出现 Windows SmartScreen 提示，点击「更多信息」→「仍要运行」即可。

### 方式二：从源码运行

需要 Python 3.10+（Windows 10/11 默认已自带 WebView2 运行时）：

```powershell
pip install -r requirements.txt
python app.py
```

## 本地打包命令

```powershell
pip install pyinstaller
python -m PyInstaller --noconfirm --clean --onedir --windowed `
  --name TRPGCardManager `
  --icon icon.ico `
  --collect-all webview `
  --add-data "web;web" `
  --add-data "icon.ico;." `
  --add-data "icon.png;." `
  app.py
```

## License

本项目基于 [MIT License](LICENSE) 开源。

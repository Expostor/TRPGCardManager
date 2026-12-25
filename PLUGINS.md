# 插件开发与接口文档（Plugin API v1）

跑团人物卡管理器（TRPG Card Box）内置独立的本地插件扩展系统，主程序不捆绑具体插件，所有插件均以独立目录形式存放在程序同级的 `plugins/` 文件夹中，支持在 **「⚙️ 设置 → 🧩 插件管理」** 中通过 `.zip` 一键导入、启用、禁用与卸载。

---

## 1. 目录结构与 `plugin.json`

每个插件位于 `plugins/<plugin-id>/` 下，必须包含 `plugin.json`：

```text
plugins/
└── my-plugin/
    ├── plugin.json      # 必填：插件清单
    ├── main.js          # 可选：前端入口脚本
    ├── style.css        # 可选：前端样式表
    └── backend.py       # 可选：Python 后端扩展模块
```

`plugin.json` 示例：

```json
{
  "id": "wallpaper-engine-bg",
  "name": "壁纸引擎动态背景",
  "version": "1.0.0",
  "author": "Expostor",
  "description": "将 Wallpaper Engine 本地视频/网页壁纸渲染在软件底层背景中",
  "entry": "main.js",
  "style": "style.css",
  "backend": "backend.py",
  "permissions": ["background", "local-media"]
}
```

- `id` 仅允许字母、数字、`.`、`_`、`-`（长度 1–64）。
- 打包为 `.zip` 分发时，支持将 `plugin.json` 放在压缩包根目录或单层子目录内。

---

## 2. 前端插件 SDK（`window.TRPGPlugins`）

所有已启用插件的 `main.js` 加载时，均可直接访问全局 `window.TRPGPlugins`（当前版本 `1.0.0`）：

### 界面扩展
- `TRPGPlugins.registerToolbarButton({ id, label, title, onClick })`：在顶栏注册按钮（仅限极高频工具使用）。
- `TRPGPlugins.registerSettingsAction({ id, pluginId, label, title, onClick })`：在「⚙️ 设置 → 🎨 外观与维护」及「🧩 插件管理」对应插件行上注册入口按钮（推荐，不占顶栏空间）。
- `TRPGPlugins.unregisterToolbarButton(id)`：移除顶栏按钮。
- `TRPGPlugins.registerCardAction({ id, label, kinds, systems, exts, onClick })`：在卡片详情左侧注册动作按钮，可按 `kinds`（如 `["character"]`）、`systems`（如 `["COC", "红心杯"]`）、`exts`（如 `["xlsx", "docx"]`）精准过滤，`onClick(card)` 会收到当前卡片完整对象。
- `TRPGPlugins.openModal({ title, html, wide, onMount })` / `TRPGPlugins.closeModal()`：复用主程序主题弹出自定义模态框（`wide: true` 可启用宽屏编辑弹窗）。

### 动态背景层（Wallpaper Engine 等）
- `TRPGPlugins.setBackground({ type, url, html, opacity, blur })`：
  - `type` 支持 `"video"` / `"image"` / `"iframe"` / `"html"`。
  - 调用后自动启用 `body.has-plugin-bg` 磨砂毛玻璃半透明主题，文字保持高对比度清晰可读。
- `TRPGPlugins.clearBackground()`：清除背景并恢复默认主题。

### 数据、事件与后端通信
- `TRPGPlugins.getCards()` / `TRPGPlugins.getProfile()` / `TRPGPlugins.getConfig()`
- `TRPGPlugins.refreshLibrary()`：通知主程序重新扫描并刷新视图。
- `TRPGPlugins.showToast(msg, isError)`
- `TRPGPlugins.on(event, handler)` / `off(event, handler)`：
  - 支持事件：`"library:loaded"`、`"card:opened"`、`"dice:rolled"`。
- `await TRPGPlugins.callBackend(pluginId, action, payload)`：调用插件 `backend.py` 中的 `handle(action, payload, ctx)`。
- `TRPGPlugins.getMediaUrl(pluginId, subpath, params)`：生成流式媒体 URL（自动支持 HTTP `Range` 206，适用于大体积 `.mp4` / `.webm` 视频壁纸）。

---

## 3. 后端插件规范（`backend.py`）

可选的 `backend.py` 可实现以下两个入口函数：

```python
from pathlib import Path
from typing import Any

def handle(action: str, payload: dict[str, Any], ctx) -> dict[str, Any]:
    """
    响应前端 TRPGPlugins.callBackend(plugin_id, action, payload)
    或外部 POST /api/plugin/<plugin_id>/<action>
    """
    if action == "ping":
        return {"ok": True, "message": "pong", "cardsCount": len(ctx.api.get_library()["cards"])}
    return {"ok": False, "error": f"未知动作：{action}"}

def resolve_media(subpath: str, query: dict[str, list[str]], ctx) -> Path | str | None:
    """
    可选：响应 GET /api/plugin-file/<plugin_id>/<subpath>
    返回本地绝对文件路径，主程序自动以支持 Range 206 的流式方式输出。
    """
    return None
```

### `ctx`（`PluginContext`）提供的属性
- `ctx.plugin_id`：当前插件 ID
- `ctx.plugin_dir`：插件安装目录 `Path`
- `ctx.data_dir`：该插件专属持久化数据目录 `data/plugins_data/<plugin_id>/`
- `ctx.store`：主程序 `Store` 实例（访问配置、元数据、成就）
- `ctx.api`：主程序 `DesktopApi` 实例（可调用 `get_library()`、`update_card()`、`read_log_colored()` 等）
- `ctx.resolve_card_path(card_id)`：安全解析卡片原文件磁盘路径 `(root_dir, file_path, prefix)`

---

## 4. 三大典型插件对接参考

1. **AI MCP 桥接插件**：在 `backend.py` 中通过 `ctx.api` 和 `ctx.store` 读取人物卡属性/技能/Log 或写回履历与备注，并通过插件路由 `/api/plugin/<id>/<action>`（或插件内启动本地 MCP 桥接服务）向 AI 客户端暴露标准 Tool。
2. **规则内直编插件（如 COC7 / 红心杯）**：使用 `registerCardAction({ kinds: ["character"], systems: ["COC"], exts: ["xlsx"], ... })` 挂载编辑按钮，在 `openModal({ wide: true })` 里渲染表单，保存时调 `callBackend` 使用 `ctx.resolve_card_path(cardId)` 写回原文件后调 `TRPGPlugins.refreshLibrary()`。
3. **Wallpaper Engine 动态背景插件**：`backend.py` 扫描 Steam 创意工坊壁纸目录，通过 `resolve_media` 流式输出 `.mp4`/`.webm` 或网页壁纸，前端调用 `TRPGPlugins.setBackground({ type: "video", url: TRPGPlugins.getMediaUrl(...), opacity: 0.9 })` 即可实现动态毛玻璃窗口。

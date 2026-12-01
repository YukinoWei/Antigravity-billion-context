<div align="center">

# Billion Context Studio

**面向 Google Antigravity 的全链路上下文工程、自适应缓存保活、高速本地批处理与崩溃抢救插件**

![Version](https://img.shields.io/badge/version-v3.4.0-5e6ad2?style=flat-square)
![Python](https://img.shields.io/badge/Python-3.12%2B%20Stdlib-34c77b?style=flat-square)
![Dependencies](https://img.shields.io/badge/dependencies-zero-34c77b?style=flat-square)
![Platform](https://img.shields.io/badge/platform-Windows%20%7C%20macOS%20%7C%20Linux-56b6f6?style=flat-square)
![License](https://img.shields.io/badge/license-MIT-8a8f98?style=flat-square)

[核心特性](#核心特性) · [快速安装](#快速安装) · [使用指南](#使用指南) · [MCP 工具速查](#核心-mcp-工具速查) · [命令行工具](#命令行工具) · [更新日志](CHANGELOG.md)

</div>

---

**纯 Python 3.12 标准库实现（零外部 `pip` / `npm` 依赖，单 MCP 进程运行）**，通过原生 **MCP Server + 5 阶段 Lifecycle Hooks + Sidecar Web UI** 深度集成进 Google Antigravity。

它直击长周期 AI 编程的 5 大痛点：

| 常见痛点 | Billion Context Studio v3.4.0 解决方案 |
| :--- | :--- |
| 长对话越写越慢、上下文突然爆窗 | 零 LLM `<20ms / 0 Token` 抽取折叠 + `T1→T2→T3` LSM 记忆树，随时 `decompress` 无损还原 |
| `/compact` 或开新对话后遗忘架构约束与进度 | 活体续接点 `acp_handoff.md` + `/compact` 后 Hook 自动回注 `<acp-memory-rehydration>` |
| 读大文件、刷屏测试日志狂烧 Token | Python AST 代码骨架、语义级 CLI 降噪（`≤ 8.8 KB`，0% 丢堆栈）、SHA-256 重复输出去重 |
| 思考片刻 KV-Cache 就过期冷启动、账单飙升 | 按模型预设 + 跨会话实测双向校准 TTL，临近过期前（最后 8%）自动轻量续温 |
| 多文件重构、批量检索来回回合过多 | 融合 `agy-fast` 理念：`apply_edits` 原子改 50 文件、`batch_search` 20 路并发、`read_slices` 40 文件大纲 |

---

## 核心特性

### 1. Linear 工程风原生控制台 · 自动跟随会话与主题
- **无缝会话自动跟随**：基于 Antigravity 原生 Sidecar Web UI，切换任意历史对话或点击 `+ 新建对话` 时自动切换/重置，每 **1.5 秒**实时同步，无需手动选会话或手动刷新。
- **零闪烁深浅双主题**：严格遵循 [`DESIGN.md`](DESIGN.md)（Linear 极简工程风），实时监听宿主 `--background` 与系统 `prefers-color-scheme`，深色 / 浅色模式毫秒级自动切换。
- **一目了然「上下文窗口」卡片**：严格按最新 API 实测 `input_tokens + cache_read_tokens` 与 `/compact` 边界精准统计，自动适配 `128K / 200K / 256K / 512K / 1M` 模型容量，展示占比、剩余空间、分段进度条（含 88% 警戒线）、缓存前缀、本轮新增与 `tok/s`。

### 2. 零 LLM 无损压缩 & 3 级 LSM 记忆树
- **零耗抽取折叠与蒸馏**：控制台一键或调用 `compress(operation="auto_fold" | "auto_distill")`，在 `<20ms` 内、**消耗 0 Token** 完成历史步骤折叠与 T1→T2 蒸馏，内置观测掩码与 3 级收敛保证。
- **3 级分级存储与无损还原**：`T1 片段 → T2 里程碑 → T3 纪元` 持久化至本地 SQLite WAL + FTS5，硬保护近期工作尾；随时可用 `search_context(workspace_wide=True)` 跨会话检索或 `decompress` 还原原文。
- **活体状态锚点 & `/compact` 自动回注**：生成 `acp_handoff.md` 续接点或在 `/compact` 后自动回注 Pinned 约束、LSM 记忆块、已修改文件列表与最近测试结果，压缩或换对话不丢进度。

### 3. 按模型自适应 KV-Cache 监测与自动续温
- **按模型预设 + 跨会话双向校准**：内置模型缓存 TTL 预设（如 Neon `60 分钟`、Flash `8 分钟`），并在 `5m / 8m / 15m / 30m / 60m` 梯度间基于真实缓存命中与空闲失效间隔**自动双向学习**、跨会话持久化复用。
- **智能动态保活（Auto-Keepalive）**：实时追踪 15 轮缓存命中趋势、TTL 倒计时与缓存失效归因；提供 `关闭 / 自适应 / 4m / 9m / 15m / 55m` 档位，「自适应」模式在缓存临近过期前（最后 8%）自动轻量保活。

### 4. 高速本地批处理与原子多文件编辑（v3.4.0 新增）
- **原子多文件编辑 (`apply_edits`)**：单回合跨最多 **50 个文件**执行多 hunk 修改，先在内存完成全量匹配、歧义与行区重叠校验（任意失败 0 文件落盘）；保留原文件 CRLF/LF 与 UTF-8 BOM，自动诊断 Tab/空格缩进错位；内置越界/密钥护栏、支持 `dry_run` 与改后行内 `verify` 命令，自动联动 Watchdog 与缓存失效。
- **增强批检索与多语言大纲 (`batch_search` / `read_slices` / `run_checks`)**：单轮最多 **20 路**并发查询（支持 `text / regex / glob / fuzzy 模糊路径 / 只读 git` 与本地 `rg` 自动加速）、单轮 **40 文件**多语言符号大纲、6 路并发短检查，输出严控 `≤ 8.8 KB`。
- **轻量 `SessionStart` 快照 & 离线 `benchmark`**：新会话 `<50ms / ≤1.5KB` 自动注入 2 层浅目录树、构建测试脚本与 Git 分支摘要；支持 `python bili.py benchmark` 离线对比加速前后回合数与缓存命中率。

### 5. 全链路源头控膨护栏
- **Python AST 骨架 & 4 档读限额**：盲读超大文件首读返回精准 AST 函数签名、类型注解与行号区间（二连读自动放行）；图片、PDF、音视频等二进制文件自动直通。
- **命令语义级 CLI 降噪（`≤ 8.8 KB`）**：针对 `git diff / status`、`pytest / unittest / vitest / cargo / go test` 及常见 Linter 输出做结构化压缩，折叠刷屏日志、**0% 丢弃报错堆栈**，全量日志归档至本地 FTS5 知识库。
- **会话级 SHA-256 去重与安全脱敏**：同会话重复命令输出自动压缩为 ~15 Token `§ref` 引用；支持未改文件重复读去重与可选 `diff_read` 增量差异守卫；拦截 `.env` / 私钥直读并对日志密钥自动脱敏。

### 6. Watchdog 看门狗 & 一键崩溃抢救
- 后台 Sidecar 每 20 秒检测多会话心跳与修改文件，突发卡死或异常中断时一键生成并复制脱敏抢救简报 `acp_rescue.md`，粘贴到新对话即可原地接盘；附带 Windows DWM 硬件圆角底部输入栏快捷小组件。

---

## 快速安装

### 环境要求
- **Python 3.12+**（纯标准库，零外部依赖）
- **Node.js 18+**（运行 Antigravity 原生 Sidecar Web UI）
- **Google Antigravity**（Windows / macOS / Linux）

### 方式一：源码一键安装（推荐）

```powershell
# 1. 克隆仓库
git clone https://github.com/YukinoWei/Antigravity-billion-context.git
cd Antigravity-billion-context

# 2. 一键同步安装到 ~/.gemini/config/plugins/billion-context 并热重载 MCP
python bili.py install
# Windows 亦可直接运行：
.\bili.cmd install
```

### 方式二：Release 插件包解压安装

1. 前往 [Releases](https://github.com/YukinoWei/Antigravity-billion-context/releases) 下载 `billion-context-plugin-v3.4.0.zip`。
2. 解压至 Antigravity 插件目录（确保目录内直接包含 `plugin.json`）：
   - **Windows**：`C:\Users\<你的用户名>\.gemini\config\plugins\billion-context\`
   - **macOS / Linux**：`~/.gemini/config/plugins/billion-context/`
3. 重启一次 Antigravity 即可在侧边栏打开 **Billion Context 控制台** 并启用全部工具。

### 卸载

```powershell
python bili.py uninstall
```

---

## 使用指南

### 1. 原生控制台操作
在 Antigravity 侧边栏打开 **「Billion Context 控制台」**：
- **顶部遥测区**：实时查看当前会话的上下文窗口占用、剩余空间、缓存命中率、`tok/s` 与累计节省 Token。
- **一键动作**：点击 **「生成续接点」** 生成 `acp_handoff.md`；点击 **「折叠」/「蒸馏」** 零耗归档历史步骤；点击右上角 **「抢救」** 一键复制脱敏崩溃抢救简报。
- **4 大视图切换**（下拉菜单）：`概览与自动续温` · `看门狗与崩溃抢救` · `记忆树与知识库` · `配额护栏与设置`。

### 2. 续接点与无损换会话
- **开新对话无缝接力**：点击 `+ 新建对话`（同一工作区），发送：
  > 请先读取 `<会话目录>/acp_handoff.md`（或用 `search_context(workspace_wide=True)` 恢复上个会话记忆），然后继续做：……
- **当前对话压缩续写**：生成续接点后直接发 `/compact`，下一轮 Hook 自动回注 Pins、LSM 记忆块与活跃修改文件。

---

## 核心 MCP 工具速查

| 工具 | 核心作用 |
| :--- | :--- |
| `acp_status` | 查看当前窗口占用、KV-Cache 状态、节省账本与可折叠区间 |
| `compress` | `capture` / 零耗 `auto_fold` 折叠为 T1；`distill` / `auto_distill` / `condense` 升 T2/T3 |
| `decompress` | 按 `block_id` 或 `range_ref` 跨会话无损还原原始转录或子块摘要 |
| `search_context` | 跨会话统一检索 Pins、LSM 记忆块、FTS5 知识库与历史转录 |
| `pin_context` | 固定/更新/取消工作区级或会话级架构不变量（压缩与换会话永久保留） |
| `handoff_checkpoint` | 生成或读取无损续接点 `acp_handoff.md` |
| `apply_edits` | 单轮跨最多 50 文件原子批量修改 hunk（内存全量校验、保留 CRLF/BOM、可选行内 `verify`） |
| `batch_search` | 单轮 20 路并发检索（`text / regex / glob / fuzzy / 只读 git`，支持本地 `rg` 加速） |
| `read_slices` | 单轮提取最多 40 文件多语言符号大纲及精准行号切片（输出 `≤ 8.8 KB`） |
| `run_checks` | 并发执行最多 6 条短测试/Lint/构建检查，优先保真报错堆栈 |
| `ctx_index` / `ctx_execute` | 大文档/URL 建 FTS5 索引；本地沙盒分析数 MB JSON/CSV/日志并返回精炼摘要 |
| `ctx_rescue` / `ctx_purge` | 生成脱敏崩溃抢救简报；清理 FTS5 知识库、去重缓存与文件快照 |
| `context_estimator_ui` | 打开 Billion Context Studio 原生交互式控制台 |

---

## 命令行工具

支持 `python bili.py <命令>` 或 Windows 快捷命令 `.\bili.cmd <命令>`：

| 命令 | 说明 |
| :--- | :--- |
| `python bili.py install` | 同步安装插件、自动清理旧版残留文件并热重载 MCP |
| `python bili.py pack` | 按 `plugin.json` 版本号自动打包插件包、源码包与 `SHA256SUMS.txt` |
| `python bili.py status` | 查看当前会话窗口占用、KV 缓存、节省统计与 LSM 记忆树 |
| `python bili.py benchmark` | 离线分析本地转录日志，对比加速会话与基线会话的回合数与缓存命中率 |
| `python bili.py doctor` | 诊断安装状态、SQLite FTS5、Watchdog 心跳与 `agentapi` 健康度 |
| `python bili.py audit` | 体检 MCP Turn-0 前缀开销与本地 Skills Frontmatter 开销 |
| `python bili.py mode <preset>` | 切换读文件护栏：`host-45k` / `fast-32k` / `balanced-16k` / `strict-8k` / `off` |
| `python bili.py keepalive <mode>` | 切换自动续温：`off` / `auto` / `4m` / `9m` / `15m` / `55m` |
| `python bili.py rescue` | 输出当前会话的脱敏崩溃抢救简报 |
| `python bili.py widget` | 启动 Windows 底部输入栏固定按钮小组件（也可双击 `start_widget.bat`） |

---

## 项目结构

```text
├── DESIGN.md                        # Linear 极简工程风 UI 设计规范
├── CHANGELOG.md                     # 版本更新日志
├── bili.py / bili.cmd               # CLI 工具（install / pack / status / benchmark / doctor / audit）
├── install.py                       # 插件同步安装器（自动清理旧残留）
├── tests/test_acp.py                # 完整单元与端到端集成测试套件
└── plugin/
    ├── plugin.json                  # 插件清单与单一版本源
    ├── mcp_config.json              # MCP Server 配置
    ├── hooks.json                   # 5 阶段 Lifecycle Hooks 挂载配置
    ├── rules/AGENTS.md              # 内置 Agent 上下文工程与批处理纪律
    ├── core/
    │   ├── acp_store.py             # SQLite WAL + FTS5 3 级 LSM 内核与精准窗口统计
    │   ├── guard_engine.py          # 自适应 KV-Cache、配额护栏、Watchdog 与高速批处理引擎
    │   └── smart_compressor.py      # 多语言 AST/结构骨架、语义 CLI 压缩与零耗抽取折叠引擎
    ├── server/mcp_server.py         # 纯标准库 JSON-RPC 2.0 MCP Stdio 服务
    ├── scripts/
    │   ├── hook_runner.py           # 5 阶段 Hook 调度器（0-byte stderr & Fail-Open）
    │   ├── cli_filter.py            # 透明 CLI 降噪与 SHA-256 去重归档器
    │   └── chatbar_widget.py        # Windows DWM 硬件圆角 + SDF 抗锯齿输入栏小组件
    ├── sidecars/watchdog/           # 原生 Sidecar Web UI（自动跟会话）+ 后台 Watchdog 守护
    └── ui/dashboard.html            # Linear 风格深浅双主题控制台页面
```

## 运行测试

```powershell
python -m unittest discover -s tests -v
```

---

## 致谢与开源协议

- 融合并借鉴了 [`ranxianglei/billion-context`](https://github.com/ranxianglei/billion-context)、[`zou172866/Antigravity-agy-dart`](https://github.com/zou172866/Antigravity-agy-dart)、[`INK-Q/agy-fast`](https://github.com/INK-Q/agy-fast)、[`headroomlabs-ai/headroom`](https://github.com/headroomlabs-ai/headroom)、[`rtk-ai/rtk`](https://github.com/rtk-ai/rtk)、[`ojuschugh1/sqz`](https://github.com/ojuschugh1/sqz)、[`Martian-Engineering/lossless-claw`](https://github.com/Martian-Engineering/lossless-claw) 与 [`VoltAgent/awesome-design-md`](https://github.com/VoltAgent/awesome-design-md) 的优秀设计理念。
- 本项目采用 [MIT License](LICENSE) 开源协议，欢迎 Star、Issue 与 PR。

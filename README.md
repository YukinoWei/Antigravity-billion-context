<div align="center">

# Billion Context Studio

**面向 Google Antigravity 的极致自动上下文压缩、高速本地批处理、自适应缓存保活与崩溃抢救一体化插件**

![Version](https://img.shields.io/badge/version-v4.1.0-5e6ad2?style=flat-square)
![Python](https://img.shields.io/badge/Python-3.12%2B%20Stdlib-34c77b?style=flat-square)
![Dependencies](https://img.shields.io/badge/dependencies-zero-34c77b?style=flat-square)
![Tests](https://img.shields.io/badge/tests-20%2F20%20passing-34c77b?style=flat-square)
![Platform](https://img.shields.io/badge/platform-Windows%20%7C%20macOS%20%7C%20Linux-56b6f6?style=flat-square)
![License](https://img.shields.io/badge/license-MIT-8a8f98?style=flat-square)

[架构闭环](#v400-极致自动压缩闭环架构) · [核心特性](#核心特性) · [快速安装](#快速安装) · [使用指南](#使用指南) · [MCP 工具速查](#核心-mcp-工具速查) · [CLI 命令](#命令行工具) · [更新日志](CHANGELOG.md)

</div>

---

**Billion Context Studio v4.1.0** 采用 **纯 Python 3.12 标准库实现（零 `pip` / `npm` 外部依赖、零中间人代理、零修改宿主文件）**，通过 Google Antigravity 原生 **MCP Server（27 个确定性工具）+ 5 阶段 Lifecycle Hooks + Sidecar Web UI & Watchdog 守护进程** 深度集成。

它将三大能力融为一体：
1. **极致自动 + 手动双模式上下文压缩闭环**（前端 21+ 语言源头骨架强控 + 突发读流控 + 2.4KB CLI 限流 + 零耗 3 级 LSM 记忆树 + 空闲超阈值自动真 `/compact` + 100% 抗重试无损回注）
2. **100% 完整移植 [`INK-Q/agy-fast v0.4.1`](https://github.com/INK-Q/agy-fast) 全部本地批处理加速引擎**（21+ 语言大纲含 ObjC/Lua/Makefile + LRU 大纲缓存 + ENOENT 路径纠错 + `.gitignore` 线性匹配 + Swarm `GEMINI.md` 自动 CLI 注入 + 精简规则预设 + Claude Code `alwaysLoad` + 失败优先 `run_checks` + `--cli` 直调 + WAL 撤销）
3. **Orchestrator 感知的分模型自适应 KV-Cache 监测、可开关震荡检测（Loop Watch）、续温与崩溃抢救套件**

| 长周期 AI 编程痛点 | Billion Context Studio v4.1.0 解决方案 |
| :--- | :--- |
| **长对话迅速膨胀、越写越卡、突然爆窗** | **前端源头控流**：21+ 语言 `agy_outliners` 签名骨架首读拦截（砍掉 75%–90% 体积）+ 120s 滑动窗口突发读流控 + `2.4KB`–`6KB` 通用 Base64 CLI 降噪（0% 丢报错堆栈） |
| **需要手动盯水位、频繁手动打 `/compact`** | **后端自动清窗闭环**：对话间隙 `<20ms / 0 Token` 自动 `T1→T2→T3` LSM 折叠；超阈值且空闲 `≥20s` 时经 6 重安全护栏校验自动封存续接点并触发原生 `/compact`；同时保留控制台**一键「手动压缩」**自动键入 `/compact` |
| **和原生 `/compact` 没区别，压缩后遗忘架构与细节** | **100% 抗 EOF 重试无损回注**：精准检测最新 `CHECKPOINT`，下轮自动回注 **6,000 字符级 `<acp-memory-rehydration>`**（工作区 Pins + 真实决策 + 已改文件账本 + LSM 分层树 + FTS5 知识库），随时可用 `decompress` 精准还原原文 |
| **多文件排查、重构、跑检查回合数过多** | **全量 `agy-fast v0.4.1` 加速引擎**：`quick_outline`（21+ 语言含 ObjC/Lua/Makefile、LRU 缓存、ENOENT 纠错）、7 模 `.gitignore` 对齐 `batch_search`、`read_slices`（含 ObjC `@implementation`/`#-[::]`）、50 文件原子/`bestEffort` WAL `apply_edits`、失败优先 12 路 `run_checks`、Swarm `GEMINI.md` 自动 CLI 注入 |
| **Orchestrator（`4n` 审查 + `4h` 执行）误按 `4h` 狂发保活** | **分模型族独立 KV 追踪**：自动识别 Planner（`4n` 60m）与 Executor（`4h` 5m）混用会话，默认按主模型节拍保活，抗伪冷启动污染并自动屏蔽后台子代理误保活；控制台支持随时开关**震荡检测告警（Loop Watch）** |

---

## v4.0.0 极致自动压缩闭环架构

```mermaid
flowchart LR
    subgraph Front["前端源头控流（进入窗口前削减 75%~90%）"]
        A["read_file / view_file"] --> B["18语言 Skeleton 拦截<br/>(extreme-12k + 120s 突发流控)"]
        C["run_command"] --> D["Base64 通用 CLI 降噪<br/>(2.4KB / 3.6KB / 6KB + SHA-256 去重)"]
    end

    subgraph Core["本地零耗无损记忆内核（SQLite WAL + FTS5）"]
        E["T1 片段 → T2 里程碑 → T3 纪元<br/>(<20ms · 0 LLM Token)"]
        F["FTS5 原文知识库 + 工作区 Pins<br/>+ 7段式 acp_handoff.md"]
    end

    subgraph Back["后端无人值守闭环（Watchdog Sidecar）"]
        G["超阈值 (默认自适应容量 80%)<br/>6重安全护栏校验"]
        H["自动触发原生 /compact<br/>释放真实物理窗口"]
        I["PreInvocation 自动无损回注<br/>6,000 字符记忆锚点 + decompress 还原"]
    end

    B --> E
    D --> F
    E --> G
    F --> G
    G --> H --> I --> E
```

> **目标上下文预算默认策略**：默认保持 **「自适应」（`target_context_budget = 0`）**，自动贴合当前模型真实窗口（`128K / 200K / 256K / 512K / 1M`），不会强行锁定 `100K`；如需小窗极限控流，可随时在控制台或 CLI 手动切换至 `100K / 200K / 512K`。

---

## 核心特性

### 1. 极致自动压缩闭环 + 手动一键压缩（v4.0.0 核心升级）
- **21+ 语言源头 Skeleton 骨架拦截（`extreme-12k`）**：`PreToolUse` 读取护栏全面升级为 `agy_outliners` 多语言签名骨架引擎（覆盖 TS/JS、Vue/Svelte/Astro、Python、GDScript、Go、Rust、Java/Kotlin/C#/Swift/C/C++、Objective-C、Lua、Makefile、Dart、Shell、Markdown、JSON/YAML、SQL、Dockerfile、Protobuf、GraphQL、Terraform，支持 UTF-16/GB18030 只读，内置共享 LRU 大纲缓存）。大文件或超长行段首读直接返回签名与行号骨架（二连读自动放行绝不死锁）；图片、PDF、音视频二进制文件自动直通。
- **120 秒滑动窗口突发读流控（Burst Read Guard）**：短时连读 `≥3` 个中等代码文件（或累计 `≥32 KB`）时，自动首读切骨架并引导改用 `quick_outline(mode="skeleton")`、`read_slices(symbols=...)` 或委派 `research` 子代理，从源头杜绝跨仓排查一口气灌爆主窗口。
- **通用 Base64 CLI 透明降噪（`2.4 KB` / `3.6 KB` / `6 KB`）**：支持管道 `|`、分号 `;`、PowerShell/POSIX 脚本与测试/构建/Git 输出，极致模式下内联上限自动收紧至 **`2.4 KB`**，**0% 丢弃报错堆栈**，全量原文自动入库 FTS5 并支持同会话 SHA-256 重复输出 `§ref` 秒级去重。
- **空闲超阈值自动真 `/compact`（6 重防误触铁律）**：Watchdog 后台巡检在完成全量零耗 LSM 封存与 `acp_handoff.md` 写入后，严格满足全部 6 项条件才自动向输入框发送 `/compact`：
  1. 全局无活跃 `LLM_INFLIGHT` / `TOOL_RUNNING` 任务（绝不打断正在生成的回答）
  2. 仅作用于**当前最新活跃的交互式主标签页**（绝不跨标签误发）
  3. 严格跳过后台子代理会话
  4. 会话已稳定空闲 `20s..900s`
  5. 强校验 OS 前台窗口确认为 Antigravity（切到浏览器等应用时静默跳过且不消耗冷却，切回后自动补发）
  6. 单会话 **10 分钟（600s）防循环冷却**
- **100% 抗重试无损回注 + 一键手动压缩**：基于 `transcript.jsonl` 真实 `CHECKPOINT` 自检（抗网络 EOF 重试），`/compact` 后下轮自动回注 Pins、修改账本、测试状态、LSM 分层记忆与 FTS5 索引；同时完整保留控制台 **「手动压缩」** 按钮（一键完成 LSM 归档 + 生成续接点 + 免疫中文输入法自动键入 `/compact`）。

### 2. 100% 完整移植 `INK-Q/agy-fast v0.4.1` 本地批处理引擎
- **`quick_outline` & `read_slices`**：单次提取最多 40 文件的 **21+ 语言**大纲或 `mode="skeleton"` 签名骨架（新增 **Objective-C / Lua / Makefile** 与 C/C++20 多行返回类型/模板特化/`requires` 支持）；内置按文件 stat 强校验的 **256 项共享 LRU 大纲缓存**与 **ENOENT `(did you mean: ...?)` 路径纠错**；支持直接按符号名读取函数/类体（含 ObjC `@implementation`/`@protocol` 及 `Foo.m#-[::]` 简写）、紧凑行段 `lineRanges` 与基于 12 轮 PageRank 的 `repo_map=True` 架构地图。
- **7 模并发 `batch_search`**：单轮 20 路并发，覆盖 `text`、`regex`、`symbol`（定义优先分桶）、`related`（Imports / 被引用 / Tests / Git 共变）、`glob`（`sortBy=mtime`）、`fuzzy` 与 **16 条加固只读 `git` 子命令**；内置线性无回溯 `.gitignore`/`.ignore`/`.rgignore` 匹配引擎；支持 `enclosing: true` 展开最内层函数块、`multiline`、`fileType`（新增 `objc`/`objcpp`/`lua`/`make`/`makefile`）、默认跳过 lockfile/`*.min.*`/`*.map`、`rg` 自动加速及 `spills/` + FTS5 双归档。
- **原子 & `bestEffort` `apply_edits` + SQLite WAL 一键撤销**：单轮最多 50 文件，支持 `create`/`overwrite`（拦截 APFS/NTFS 大小写冲突重复创建）、写入后自动失效工作区缓存、`startLine`/`endLine`（全局唯一偏移 `≤50` 行自动纠偏）、`diff: true`（`±2` 行紧凑差异）、Tab/空格错位 `→` 诊断、`.git`/软链边界拦截、内联 `verify`（`CI=1` + 失败源码自动回填）与 `rollback_id` / `bili.py undo` 原子回滚。
- **失败优先 `run_checks` + Swarm `GEMINI.md` 自动 CLI 注入 + 协议兼容**：12 路并发 `run_checks` 混合 PASS+FAIL 溢出时优先压缩通过项保真报错堆栈，支持 Windows 单引号内联脚本直跑与 Termux `$PREFIX`；主会话 `SessionStart` 默认开启安全工作区 `GEMINI.md` Swarm Worker CLI 自动注入（`.git/info/exclude` 隐藏、跳过插件根/已跟踪文件、卸载无痕清理）；支持 Claude Code `_meta["anthropic/alwaysLoad"]`、严格 Schema `null` 容错、UTF-16 确定性快照排序、嵌套 `Rules:` 索引与 `--rules-profile compact`（~2.5KB 精简规则预设）。

### 3. Orchestrator 感知的分模型自适应 KV-Cache 监测与自动续温
- **精准识别 `4n` 审查 + `4h` 执行混用会话**：分模型族独立追踪缓存时间、命中率与成本节省，默认跟随 Planner 主模型（如 `Gemini 4 Neon` 60m）计算倒计时与续温节拍，彻底杜绝按 `4h`（5m）误频触发（控制台支持自由切换「主模型优先 / 最短 TTL」）。
- **抗污染双向 TTL 学习**：自动归一化 `-xhigh` / `-tiered` 变体后缀，过滤伪冷启动样本；自动屏蔽无 `USER_INPUT` 的后台子代理，绝不误发 `OK`。

### 4. Linear 极简工程风原生控制台 · 自动跟随会话与主题
- **零手动操作**：基于 Antigravity 原生 Sidecar Web UI，切换任意历史对话或点击 `+ 新建对话` 时瞬间自动跟随/重置，每 **1.5 秒**实时同步。
- **零闪烁深浅双主题**：严格遵循 [DESIGN.md](DESIGN.md)（Linear 工程美学），毫秒级自动跟随 Antigravity `--background` 与系统深浅色模式。
- **崩溃抢救与安全护栏**：Watchdog 每 20 秒监测多会话心跳与修改文件，一键生成并复制脱敏抢救简报 `acp_rescue.md`；拦截 `.env`/私钥直读并自动脱敏日志密钥。

---

## 快速安装

### 环境要求
- **Python 3.12+**（纯标准库，无需 `pip install`）
- **Node.js 18+**（运行 Antigravity 原生 Sidecar Web UI）
- **Google Antigravity**（Windows / macOS / Linux）

### 方式一：源码一键安装（推荐，自动适配当前系统 Python 3 路径）

```bash
# 1. 克隆仓库
git clone https://github.com/YukinoWei/Antigravity-billion-context.git
cd Antigravity-billion-context

# 2. 一键同步安装至 ~/.gemini/config/plugins/billion-context、自动绑定当前系统 Python 3 并热重载 MCP
# macOS / Linux：
python3 bili.py install
# Windows：
python bili.py install   # 或直接运行 .\bili.cmd install

# 3.（可选）一键启用极致自动压缩闭环（预算默认保持自适应）
python3 bili.py autocompress extreme   # Windows 用 python
```

### 方式二：Release 插件包解压安装

1. 前往 [Releases](https://github.com/YukinoWei/Antigravity-billion-context/releases) 下载 `billion-context-plugin-v4.1.0.zip`。
2. 解压至 Antigravity 插件目录（确保目录内直接包含 `plugin.json`）：
   - **macOS / Linux**：`~/.gemini/config/plugins/billion-context/`（默认配置已使用 `python3`，若使用 Homebrew / pyenv / conda 自定义环境，建议执行一次 `python3 ~/.gemini/config/plugins/billion-context/scripts/setup_python.py` 自动绑定绝对路径）
   - **Windows**：`C:\Users\<你的用户名>\.gemini\config\plugins\billion-context\`（解压后执行一次 `python "%USERPROFILE%\.gemini\config\plugins\billion-context\scripts\setup_python.py"` 自动绑定当前 Windows Python 路径，避免触发系统商店 `python3` 占位符）
3. 重启一次 Antigravity 即可在侧边栏打开 **Billion Context 控制台** 并启用全部能力。

### 卸载

```bash
# macOS / Linux：
python3 bili.py uninstall
# Windows：
python bili.py uninstall
```

---

## 使用指南

### 1. 原生控制台操作
在 Antigravity 侧边栏打开 **「Billion Context 控制台」**：
- **顶部遥测区**：实时展示当前会话的上下文窗口占比、剩余空间、缓存命中率、`tok/s`、累计节省 Token 与自动压缩模式状态（`极致闭环 / 全自动+清窗 / 全自动压缩 / 自动折叠 / 手动模式`）。
- **一键动作**：点击 **「手动压缩」** 自动完成全量零耗 `T1→T2→T3` 折叠、保底生成最新续接点并自动向输入框键入 `/compact`；亦可按需点击 **「生成续接点」**、单区间 **「折叠」/「蒸馏」** 或右上角 **「抢救」**。
- **4 大视图（下拉菜单）**：`概览与自动续温` · `看门狗与崩溃抢救` · `记忆树与知识库` · `配额护栏与设置`（含 **「极致自动压缩闭环」一键总开关**、独立的「空闲超阈值自动发送 `/compact`」开关、**「震荡检测告警 (Loop Watch)」独立开关**、`75% / 80% / 82% / 88%` 触发阈值、`12KB` 极致读档位与 `自适应 / 100K / 200K / 512K` 目标预算）。

### 2. 日常模式选择
- **极致闭环模式（推荐长会话）**：开启「极致自动压缩闭环」（或运行 `python bili.py autocompress extreme`），源头启用 `12KB` 21+ 语言骨架 + 突发读流控 + `2.4KB` CLI 限流，预算默认**自适应模型容量**，空闲超 `80%` 自动真 `/compact` 并无损回注。
- **标准自动模式**：关闭总开关或运行 `python bili.py autocompress on`，保持全自动零耗 LSM 折叠与超阈值静默封存，由你决定何时点击「手动压缩」或发送 `/compact`。
- **开新对话无缝接力**：在同一工作区点击 `+ 新建对话`，发送：
  > 请先读取 `<会话目录>/acp_handoff.md`（或调用 `search_context(workspace_wide=True)` 恢复上个会话记忆），然后继续做：……

---

## 核心 MCP 工具速查

| 工具 | 核心作用 |
| :--- | :--- |
| `acp_status` | 查看当前上下文窗口占用、KV-Cache 倒计时、节省账本与可折叠区间 |
| `compress` | `capture` / 零耗 `auto_fold` 折叠 T1；`distill` / `auto_distill` / `condense` / `auto_condense` 升 T2/T3；`auto_sweep` 全量扫描 |
| `decompress` | 按 `block_id` 或 `range_ref` 跨会话无损还原原始转录或子块摘要 |
| `search_context` | 跨会话统一检索 Pins、LSM 记忆块、FTS5 知识库与历史转录 |
| `pin_context` | 固定/更新/取消工作区级或会话级架构不变量（压缩与换会话永久保留） |
| `handoff_checkpoint` | 生成或读取 7 段式无损续接点 `acp_handoff.md` |
| `quick_outline` | 扁平参数提取最多 40 文件的 21+ 语言符号大纲（含 ObjC/Lua/Makefile、LRU 缓存与 ENOENT 纠错）或 `mode="skeleton"` 签名骨架 |
| `read_slices` | PageRank `repo_map=True` 架构地图、40 文件大纲、`symbols` 符号体直读（`path::Cls.m`）及 `slices` / `lineRanges` |
| `batch_search` | 单轮 20 路并发检索（`text / regex / symbol / related / glob / fuzzy / 16 只读 git`、`enclosing`、`multiline`、`rg` 加速） |
| `apply_edits` | 单轮跨最多 50 文件原子/`bestEffort` 修改或 `create`（偏移 ≤50 行自动纠偏、`diff`、`verify` 错误回填、WAL `rollback_id` 撤销） |
| `run_checks` | 并发执行最多 12 条非交互检查（`concurrency`、`failFast`、`CI=1`、错误源码回填、信号/NTSTATUS 诊断、溢写） |
| `ctx_index` / `ctx_execute` | 大文档/URL 建 FTS5 索引；本地沙盒筛选数 MB JSON/CSV/日志并返回 `≤8.8KB` 精炼摘要 |
| `ctx_rescue` / `ctx_purge` | 生成脱敏崩溃抢救简报；清理 FTS5 知识库、去重缓存与文件快照 |
| `context_estimator_ui` | 打开 Billion Context Studio 原生交互式控制台 |

---

## 命令行工具

支持 `python bili.py <命令>` 或 Windows 快捷命令 `.\bili.cmd <命令>`：

| 命令 | 说明 |
| :--- | :--- |
| `python bili.py install` | 同步安装插件（保留 `rules/*.local.md`）、清理旧版残留并热重载 MCP |
| `python bili.py pack` | 按 `plugin.json` 版本号自动打包插件包、源码包与 `SHA256SUMS.txt` |
| `python bili.py status` | 查看当前会话窗口占用、KV 缓存、节省统计与 LSM 记忆树 |
| `python bili.py autocompress extreme\|on\|off\|status` | 一键切换极致闭环（默认自适应预算，`extreme-12k`，`80%` 自动清窗）或按需附加 `--budget auto\|100k\|200k\|512k`、`--threshold 75\|80\|82\|88`、`--dispatch-compact on\|off` |
| `python bili.py compress` | 立即执行全量零耗 `T1→T2→T3` LSM 压缩并生成 `acp_handoff.md` 续接点 |
| `python bili.py mode <preset>` | 切换读文件护栏：`host-45k` / `fast-32k` / `balanced-16k` / `extreme-12k` / `strict-8k` / `off` |
| `python bili.py keepalive <mode>` | 切换自动续温：`off` / `auto` / `4m` / `9m` / `15m` / `55m`（支持 `--orchestrator-target planner\|shortest`） |
| `python bili.py map` | 生成基于 PageRank 依赖图的工作区架构地图（支持 `--focus` / `--max-files`） |
| `python bili.py undo [wal_id]` | 一键原子回滚最近一次或指定的 `apply_edits` WAL 批量编辑 |
| `python bili.py cli <search\|outline\|slice\|edit\|check>` | 终端或 Swarm Worker 直接调用 5 大批处理工具（支持 `--json-b64` / `--from-file` / `--stdin`） |
| `python bili.py swarm-brief` | 输出 `<1 KB` 的 Swarm / 子代理 `--cli` 极简使用指引 |
| `python bili.py mcp-config [--rules]` | 生成跨客户端标准 MCP 配置 JSON（支持 `--host` / `--tools` / `--schema-compat minimal`） |
| `python bili.py config` | 持久化 `agy-fast v0.4.1` 引擎配置（`--spill`、`--profile`、`--tools`、`--rules-profile default\|compact`、`--swarm-rules on\|off`、`--edits-format`、`--search-engine`、`--reset`） |
| `python bili.py oscillation on\|off\|status` | 开关或查看「震荡检测告警 (Loop Watch)」状态（与控制台开关实时双向同步） |
| `python bili.py benchmark` | 流式离线分析本地转录（支持 `--recent`/`--since`/`--days`/`--split-usage`/`--before`/`--after`/`--surfaces`） |
| `python bili.py doctor [--json]` | 体检安装状态、`rg`、溢写缓存、24KB 规则超限、本地存储体积、SQLite FTS5 与 Watchdog 健康度 |
| `python bili.py audit` | 体检 MCP Turn-0 前缀开销与本地 Skills Frontmatter 开销 |
| `python bili.py rescue` | 输出当前会话的脱敏崩溃抢救简报 |

---

## 项目结构

```text
├── DESIGN.md                        # Linear 极简工程风 UI 设计规范
├── CHANGELOG.md                     # 完整版本更新日志
├── bili.py / bili.cmd               # CLI 工具（install / pack / autocompress / cli / benchmark / doctor）
├── install.py                       # 插件同步安装器（保留 rules/*.local.md，清理旧残留）
├── tests/test_acp.py                # 20 项全链路单元与端到端集成测试套件
└── plugin/
    ├── plugin.json                  # 插件清单与单一版本源 (v4.1.0)
    ├── mcp_config.json              # MCP Server 配置
    ├── hooks.json                   # 5 阶段 Lifecycle Hooks 挂载配置
    ├── rules/AGENTS.md              # 内置 Agent 上下文工程与混合路由纪律
    ├── skills/acp-context-management/
    ├── agents/context-curator.md    # 专用 ACP 记忆整理子代理
    ├── core/
    │   ├── acp_store.py             # SQLite WAL + FTS5 3 级 LSM 内核与精准窗口统计
    │   ├── guard_engine.py          # 极致自动压缩闭环、21+语言骨架拦截、震荡检测开关、KV-Cache 与 Watchdog 引擎
    │   ├── composer_dispatch.py     # 纯标准库 Antigravity 原生输入框 /compact 发送器
    │   ├── agy_outliners.py         # 21+ 语言符号大纲（含 ObjC/Lua/Makefile/C++20）与 skeleton 骨架引擎
    │   ├── agy_fast.py              # 完整 agy-fast v0.4.1 五工具本地加速引擎
    │   ├── agy_gitignore.py         # 线性无回溯 .gitignore / .ignore / .rgignore 匹配引擎
    │   ├── agy_workspace_cache.py   # 256 项 stat 校验 LRU 大纲缓存、文件索引缓存与 ENOENT 路径纠错
    │   ├── agy_swarm_rules.py       # Git 安全的工作区 GEMINI.md Swarm Worker CLI 规则自动注入与清理
    │   ├── agy_utils.py             # 参数容错、strict-schema null 清理、私有 spills/、信号诊断与源码回填
    │   ├── agy_compat.py            # 宿主兼容矩阵、Claude Code alwaysLoad、compact 规则预设与 ACP 体检
    │   ├── agy_snapshot.py          # <50ms .gitignore 对齐 UTF-16 快照、嵌套 Rules 索引与 24KB 截断预警
    │   ├── agy_cli.py               # Swarm/子代理 --cli 直调器、swarm-brief 与 mcp-config 生成器
    │   ├── agy_benchmark.py         # 流式 JSONL 离线基准分析器与双条件 Actionable Diagnostics
    │   └── smart_compressor.py      # PageRank Repo-Map、AST 骨架、语义 CLI 压缩与零耗抽取折叠
    ├── server/mcp_server.py         # 纯标准库 JSON-RPC 2.0 MCP Stdio 服务 (0-byte stderr)
    ├── scripts/
    │   ├── hook_runner.py           # 5 阶段 Hook 调度器（0-byte stderr & Fail-Open）
    │   └── cli_filter.py            # 通用 Base64 CLI 透明降噪与 SHA-256 去重归档器
    ├── sidecars/watchdog/           # 原生 Sidecar Web UI（自动跟会话）+ Watchdog 守护进程
    └── ui/dashboard.html            # Linear 极简工程风深浅双主题控制台页面
```

## 运行测试

```powershell
python -m unittest discover -s tests -v
```

---

## 致谢与开源协议

- 融合并借鉴了 [`ranxianglei/billion-context`](https://github.com/ranxianglei/billion-context)、[`INK-Q/agy-fast`](https://github.com/INK-Q/agy-fast)、[`zou172866/Antigravity-agy-dart`](https://github.com/zou172866/Antigravity-agy-dart)、[`Tyan66666/billion-context-dsh`](https://github.com/Tyan66666/billion-context-dsh)、[`BobbyCats/agy-hyper`](https://github.com/BobbyCats/agy-hyper)、[`MCK564/token-context-mcp`](https://github.com/MCK564/token-context-mcp)、[`mksglu/context-mode`](https://github.com/mksglu/context-mode)、[`MStock2025/mcp-context-cleaner`](https://github.com/MStock2025/mcp-context-cleaner)、[`headroomlabs-ai/headroom`](https://github.com/headroomlabs-ai/headroom)、[`rtk-ai/rtk`](https://github.com/rtk-ai/rtk)、[`ojuschugh1/sqz`](https://github.com/ojuschugh1/sqz)、[`Martian-Engineering/lossless-claw`](https://github.com/Martian-Engineering/lossless-claw) 与 [`VoltAgent/awesome-design-md`](https://github.com/VoltAgent/awesome-design-md) 的优秀设计理念。
- 本项目采用 [MIT License](LICENSE) 开源协议，欢迎 Star、Issue 与 PR。

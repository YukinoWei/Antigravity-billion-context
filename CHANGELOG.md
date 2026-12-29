# 更新日志 (Changelog)

本项目遵循 [语义化版本规范 (SemVer)](https://semver.org/lang/zh-CN/)。所有发布包均通过 `python bili.py pack` 生成并附带 `SHA256SUMS.txt` 校验和。

---

## v4.1.0 (2026-12-29)

> **功能升级：全量同步集成 `INK-Q/agy-fast` 至最新 `v0.4.1`（覆盖 `v0.4.0` + `v0.4.1` 全部核心能力与修复），并在控制台新增「震荡检测告警 (Loop Watch)」独立开关**

### `agy-fast` 引擎同步升级（`v0.3.5` → `v0.4.1`）
- **新增 Objective-C / Lua / Makefile 大纲提取与 C/C++ 解析增强（21+ 语言，`plugin/core/agy_outliners.py`、`plugin/core/agy_utils.py`）**：
  - 支持 **Objective-C / Objective-C++**（`.m`/`.mm` 与自动识别 ObjC `.h` 头文件，支持泛型分类、`@implementation`/`@protocol` 容器查找、`read_slices` 匿名冒号简写 `Foo.m#-[::]`、未闭合 `-`/`+` 防吞并及行内 `/* ... */ @end` 闭合）。
  - 支持 **Lua**（`.lua` 局部/全局/冒号方法、每帧 `await_do`、`repeat`/`until` 与带上限长括号 `--[=[...]=]` 扫描）与 **Makefile**（`Makefile`/`GNUmakefile`/`*.mk`/`*.mak`，含 `::` 规则、`::=`/`:::=` 赋值跳过、`define` 宏未闭合恢复与 EOF 反斜杠裁剪）。
  - 升级 C/C++ 大纲提取：支持多行返回类型（`static void\nfoo(...)`）、多参模板返回类型（`std::pair<int, int>`）、类/结构体模板特化与 C++20 `requires` 子句，并拦截 C `struct`/`union` 变量声明误判及仅对 C/C++ 作用域生效 `#` 预处理跳过。
  - `batch_search` `fileType` 新增 `objc` / `objcpp` / `lua` / `make` / `makefile` 过滤器。
- **共享工作区 LRU 大纲缓存、ENOENT 路径纠错与线性 wildmatch `.gitignore` 引擎（新增 `plugin/core/agy_workspace_cache.py`、`plugin/core/agy_gitignore.py`）**：
  - 新增按 `(mtime_ns, ctime_ns, size, ino, dev)` 强校验的 **256 项 LRU 大纲缓存**，跨 `quick_outline`、`read_slices`、`batch_search(enclosing=True)` 与读配额骨架守卫复用，写入后由 `apply_edits` 自动失效。
  - 新增 2 层 **ENOENT `(did you mean: ...?)`** 路径纠错建议（支持同目录快扫 + 缓存工作区索引回退、非 ENOENT 祖先 fail-closed、大小写变体去重与 UTF-16 码元排序），接入 `quick_outline`、`read_slices`、`batch_search` 与 `apply_edits`。
  - 新增线性无回溯 `.gitignore` / `.ignore` / `.rgignore` 匹配引擎，统一接入 `walk_workspace_files`、`batch_search`（`glob`/`fuzzy`/Python 回退）与 `SessionStart` 快照。
- **Swarm Worker CLI 工作区 `GEMINI.md` 自动注入（Beta，默认开启，新增 `plugin/core/agy_swarm_rules.py`）**：
  - 主会话 `SessionStart` 自动向安全工作区根目录写入带标记块的紧凑 `--cli` 规则（跳过子代理会话），使不挂载插件的 `/swarm` Worker 自动继承 5 大批处理工具。
  - 完整继承 `v0.4.1` 安全护栏：跳过插件仓库根（`plugin.json` 等）、`$HOME`/系统根/临时目录/`~/.gemini`、软链接、二进制/UTF-16 及超 24KB 规则上限；Git 仓库使用加固参数检测已跟踪文件并通过 `.git/info/exclude` 隐藏新建文件（写失败即中止、嵌套路径 glob 转义）；`bili.py config --swarm-rules off` 或 `uninstall` 时自动无痕清理。
- **协议兼容、批处理工具加固与 CLI/规则预设升级（`mcp_server.py`、`agy_fast.py`、`agy_compat.py`、`agy_snapshot.py`、`agy_cli.py`、`bili.py`、`install.py`）**：
  - **Claude Code `alwaysLoad`**：针对 `claude-code` 客户端在 `tools/list` 自动注入 `_meta["anthropic/alwaysLoad"] = true`（支持 `AGY_FAST_ALWAYS_LOAD=0|1`）。
  - **严格 Schema `null` 兼容**：自动清理严格 Schema 宿主传入的显式 `null` 可选参数，消除无谓校验失败。
  - **失败优先 `run_checks` 溢出折叠**：混合 PASS+FAIL 溢出时优先压缩 `[PASS]` 为单行摘要，绝不饿死 `[FAIL]` 报错堆栈；补齐 Windows 单引号内联脚本直跑与 Termux `$PREFIX/bin/sh` 适配。
  - **`apply_edits` 大小写冲突防护**：拦截同批次仅大小写不同的重复 `create` 路径（防止 APFS/NTFS 静默覆盖）。
  - **`SessionStart` 快照升级**：全量改用确定性 UTF-16 码元排序消除中文 locale 漂移，新增嵌套规则索引（`Rules: sub/AGENTS.md`）、`package.json` 软链真实路径防护与负向 workspace glob 剔除。
  - **CLI 与持久化配置升级**：`slice --symbol` 截断前精准判定缺失符号退出码；`bili.py config` 新增 `--tools`（与 `--profile` 互斥）、`--rules-profile default|compact`（~2.5KB 精简规则预设）与 `--swarm-rules on|off`；`bili.py doctor` 新增 `agy_fast_version`、`rules_profile`、`swarm_rules`、非法 `AGY_FAST_TOOLS` 告警与隔离 ACP profile 检测；更新 `rules/AGENTS.md` 单文件多处编辑分流回原生 `edit_file(Edits)`。

### 控制台新增「震荡检测开关」
- **新增「震荡检测告警 (Loop Watch)」控制开关（`plugin/ui/dashboard.html`、`plugin/core/guard_engine.py`、`plugin/scripts/hook_runner.py`、`bili.py`）**：
  - `DEFAULT_SETTINGS` 新增 `oscillation_detection: True`（默认开启，保持向后兼容）。
  - 控制台「配额护栏与设置」面板新增独立滑动开关 **`震荡检测告警 (Loop Watch)`**（`#swOscillation`），支持实时切换并持久化至 SQLite；同步提供 CLI 命令 `python bili.py oscillation on|off|status`。
  - 关闭后，`GuardEngine.analyze_session_kv_cache()` 将 `loop_watch.enabled` 与 `oscillation_detected` 置为 `False`，同时 `PreInvocation` Hook 跳过检测扫描、不再在对话中弹出震荡检测提示。

### 质量验证
- 新增 `v4.1.0` 全链路回归测试（覆盖 ObjC/Lua/Makefile/C++20 大纲与 `#-[::]` 简写、LRU 大纲缓存与写失效、ENOENT 路径建议、`.gitignore` 线性匹配、Swarm `GEMINI.md` 注入/排除/清理、失败优先 `run_checks`、大小写冲突 `create` 拦截、Claude Code `alwaysLoad`、严格 Schema `null` 容错、UTF-16 排序与嵌套规则快照，以及控制台/Hook 震荡检测开关全链路），**20/20 单元测试**、`py_compile` 与 `node --check` 全部通过。

---

## v4.0.2 (2026-12-25)

> **关键热修复：修复自动保活 `keepalive_count` 每次归零导致无限保活，以及 `/compact` 后保活反复注入记忆打穿 KV-Cache（`cache=0`）的问题**

### 问题修复
- **修复 `keepalive_count` 在保活轮次被错误清零、`keepalive_max_pings` 失效（Issue 反馈 #1）**：
  - 在 `plugin/core/guard_engine.py`（`watchdog_leases` 新增 `keepalive_user_turn_step`、`last_seen_user_turn_step`、`last_seen_user_input_hash`、`keepalive_pending` 迁移列与 `classify_pre_invocation_turn()`）与 `plugin/core/acp_store.py`（`is_keepalive_ping_text()` + `TranscriptStats.last_step_is_keepalive_ping`，并将保活消息排除出真实 `user_turn_steps`）中建立三重精确判定，彻底取代原本误判的 `bool(payload.get("lastUserInput"))`。
  - `tick_auto_keepalive()` 在调用 `agentapi send-message` **之前**预先落盘 `last_keepalive_ts`、`keepalive_user_turn_step` 与 `keepalive_pending = 1`（发送失败则回滚，`Stop` 结束保活时清零 `keepalive_pending`），彻底消除竞态窗口与保活后用户立刻发言的误判窗口。
  - 仅当检测到**真实新增用户消息**（`USER_INPUT` 的 `step_index` 严格递增，或无转录时的非保活文本哈希变化）才重置 `keepalive_count = 0`，严格保证 `keepalive_max_pings=1` 时单次空闲周期最多触发 1 次保活。
- **修复 `/compact` 后保活轮次反复触发动态 `<acp-memory-rehydration>` 导致 `cache_read_tokens = 0`（Issue 反馈 #2）**：
  - 在 `plugin/scripts/hook_runner.py`（`handle_pre_invocation`）中为 `Reply with OK only.` 保活轮次增加最高优先级快速通道：保持 `keepalive_count` 不变、直接返回 `{}`（**0 字节注入**，跳过 `<acp-memory-rehydration>`、自动 LSM 折叠、UI 提示卡与压力提醒），完整保护提示词前缀与 KV-Cache 命中率。
  - 在 `handle_stop` 中识别刚结束的保活轮次（`detail == "keepalive"`），标记 `stopped:keepalive` 并跳过自动折叠与续接点写入，避免 `OK` 回复改写 LSM 记忆块计数。
  - 修复粘滞 `lastUserInput == "/compact"` 误触发：`is_manual_compact` 现严格要求 `has_genuine_new_user_input` 为 `True`，不再因 `/compact` 后残留的 `lastUserInput` 在保活或系统消息轮次反复触发 `force_compact` 重注。

### 质量验证
- 新增全链路端到端回归测试 `test_v402_keepalive_max_pings_and_post_compact_cache_preservation`（完整模拟 `gemini-helium-xhigh` + `/compact` 粘滞输入 + 保活发送前后 `PreInvocation` / `Stop` + 下轮 4 分钟冷却拦截 + 真实用户回归重置计数并单次无损回注），**18/18 单元测试**、`py_compile` 与 `node --check` 全部通过。

---

## v4.0.1 (2026-12-20)

> **社区 Issue 专项修复（修复 GitHub Issues #1、#2、#3）**

### 问题修复
- **修复 macOS / Linux 因硬编码 `python` 导致插件无法启动（Issue #1）**：
  - 将源目录 `plugin/mcp_config.json` 与 `plugin/hooks.json` 默认命令更新为跨 POSIX 标准的 `python3`，`plugin/core/agy_cli.py` 改为按当前平台自动选择 `python3` / `python`。
  - 升级 `plugin/sidecars/watchdog/main.mjs` 的 Python 解释器解析逻辑（`resolvePythonExe()`）：按 `BILLION_CONTEXT_PYTHON` → `.python_exe` → 平台有序候选路径（macOS/Linux 优先探测 `python3`、`/opt/homebrew/bin/python3`、`/usr/local/bin/python3`、`/usr/bin/python3`；Windows 优先探测 `python` / `py` 并通过实测版本输出自动剔除 Microsoft Store `python3.exe` 空壳占位符）。
  - 新增 `plugin/scripts/setup_python.py` 并集成至 `install.py` / `bili.py install`：安装时自动将目标目录的 `mcp_config.json`、`hooks.json` 与 `.python_exe` 绑定至当前运行的真实 `sys.executable`，彻底规避 macOS GUI 极简 `$PATH` 与 Windows 占位符问题；同步更新 `README.md` 补充 macOS / Linux `python3 bili.py install/uninstall` 指南。
- **修复 `PreInvocation` Hook 中 `systemMessage.metadata` 字符串值引发宿主 panic（Issue #2）**：
  - 将 `plugin/scripts/hook_runner.py` 的 `_make_ui_only_step()` 由 `metadata: {"user_markdown": ...}` 迁移至宿主 `HookSystemMessageRenderInfo` 原生通道 `renderInfo: {"markdown": ...}`（保持 `systemMessage: ""` 零前缀污染），彻底消除 `language_server` 日志中的 `type mismatch: cannot convert string to message` panic 与整个 `injectSteps` 被丢弃的问题。
- **修复 `PreInvocation` Hook 在同一轮工具往返调用中反复注入记忆与提醒噪音（Issue #3）**：
  - 在 `plugin/scripts/hook_runner.py` 与 `plugin/core/acp_store.py` 引入严格的轮次边界判定（`is_pre_invocation_turn_start()`）：基于 `invocationNum == 0` 主信号与缺失 `invocationNum` 时的 `(last_pre_inv_user_turn_step, last_pre_inv_max_step)` SQLite 兜底追踪，在 `invocationNum > 0` 的工具往返调用中直接走快速通道返回 `{}`（仅在检测到轮中全新 `CHECKPOINT` 时触发单次无损回注）。
  - 在 `sessions` 表新增 `last_rehydrated_checkpoint_step` 与 `last_rehydrated_max_step` 持久化去重字段，确保每个压缩 `CHECKPOINT` 纪元仅回注一次（同时完整保留 Turn 0 API EOF 失败自动重试能力），并修正 `check_and_update_nudge()` 在自动折叠后 `RECOMMEND -> OK -> RECOMMEND` 反复抖动的问题。

### 质量验证
- 新增专项回归测试 `test_github_issues_1_2_3_regressions`（覆盖 macOS/Windows `setup_python.py` 绑定、`renderInfo.markdown` 零 `metadata` 断言、工具往返 `invocationNum=1..5` 及省略 `invocationNum` 场景零重复注入、轮中全新 `CHECKPOINT` 单次补注及 `check_and_update_nudge` 防抖），**17/17 单元测试**、`py_compile` 与 `node --check` 全部通过。

---

## v4.0.0 (2026-12-09)

> **里程碑版本：极致自动压缩闭环（18 语言源头 Skeleton 强控 + 突发读流控 + 2.4KB CLI 限流 + 空闲超阈值自动真 `/compact`）**

### 核心新增
- **前端源头 18 语言 Skeleton 骨架强控（`plugin/core/guard_engine.py`）**：
  - 将 `PreToolUse` 大文件读取拦截引擎全面升级为 **`agy_outliners` 18+ 语言签名骨架引擎**（覆盖 TS/JS、Vue/Svelte/Astro、Python、GDScript、Go、Rust、Java/Kotlin/C#/Swift/C++/Dart、Shell、Markdown、JSON/YAML、SQL、Dockerfile、Protobuf、GraphQL、Terraform，兼容 BOM UTF-16 与 GB18030 只读），超限首读直出导入与函数签名骨架（削减 **75%–90%** 体积），二连读自动放行绝不死锁。
  - 新增 **`extreme-12k` 极致读配额档位**（代码 `12 KB` / 补丁 `48 KB` / 日志 `6 KB`，大行号切片收紧至 `>12KB & >240 行`）。
  - 新增 **120 秒滑动窗口突发读流控（Burst Read Guard）**：单会话 120 秒内连读 `≥3` 个中等代码文件（或累计 `≥32 KB`）时，自动拦截并首读返回 18 语言骨架，同时引导改用 `quick_outline(mode="skeleton")`、`read_slices(symbols=...)` 或委派 `research` 子代理（二连读正常放行，且兼容重复读去重状态机）。
- **极致模式 CLI 强限流与 `SessionStart` 动态提示（`plugin/scripts/hook_runner.py`）**：
  - 开启极致闭环后，`cli_filter.py` 内联输出上限自动收紧至 **`2.4 KB`**（100K/高压模式 `3.6 KB`，常规 `6 KB`），全量原文继续 100% 归档 FTS5 知识库。
  - `SessionStart` 动态根据当前预算显示 `adaptive budget` 或自定义预算，并在阈值封存卡片上明确告知是否已开启空闲自动清窗。
- **后端无人值守空闲超阈值自动真 `/compact` 闭环（`plugin/core/guard_engine.py`、`plugin/sidecars/watchdog/watchdog_sidecar.py`）**：
  - Watchdog 巡检 `tick_auto_compact()` 新增 **`auto_compact_dispatch`** 能力：在完成零耗 `T1→T2→T3` 全量 LSM 封存与 7 段式 `acp_handoff.md` 续接点写入后，自动通过 `composer_dispatch.py` 触发 Antigravity 原生 `/compact` 真正释放物理窗口，下轮 `PreInvocation` 自动无损回注全部记忆与 Pins。
  - **6 重铁律防误触安全护栏**：① 全局无活跃 `LLM_INFLIGHT` / `TOOL_RUNNING` 任务；② 仅针对**最新活跃的交互式主标签页**（绝不跨标签误发）；③ 严格跳过后台子代理；④ 会话稳定空闲 `20s..900s`；⑤ 强校验 OS 前台窗口确认为 Antigravity（切到其他软件时静默跳过且不消耗冷却，切回后自动补发）；⑥ 单会话 **10 分钟（600s）防循环冷却**。
  - `watchdog_sidecar.py` 心跳与 `get_watchdog_health()` 同步暴露 `dispatched_compact` 实时计数与详情。
- **目标上下文预算默认保持自适应**：
  - 无论初始默认配置、控制台一键总开关还是 `python bili.py autocompress extreme`，**目标上下文预算均默认保持「自适应」（`target_context_budget = 0`）**，贴合当前模型真实窗口（`128K / 200K / 256K / 512K / 1M`），不再默认强锁 `100K`；如需小窗模式可按需手动切换 `100K / 200K / 512K`。
- **原生控制台与 CLI 全面升级（`plugin/ui/dashboard.html`、`bili.py`）**：
  - 控制台「配额护栏与设置」新增 **「极致自动压缩闭环 (18语言骨架 + 突发流控 + 空闲自动 /compact)」** 一键总开关、独立的 **「空闲超阈值自动发送 /compact（真清窗）」** 开关、`80%` 触发阈值档位与 `12KB` (`extreme-12k`) 读配额档位，压缩模式徽章实时显示 **`极致闭环`**。
  - CLI 新增 `python bili.py autocompress extreme`、`--dispatch-compact on|off`、`--threshold 80` 与 `python bili.py mode extreme-12k`。

### 质量验证
- 新增全链路端到端测试 `test_v40_extreme_auto_compress_closed_loop`（覆盖 18 语言骨架拦截、突发流控二连读放行、2.4KB CLI 限流、6 重自动 `/compact` 安全护栏、Watchdog 心跳与 UI 契约），**16/16 单元测试**、`py_compile`、`node --check` 与 `bili.py audit`（104 frontmatter tokens，0 警告）全绿通过。

---

## v3.9.0 (2026-12-09)

### 完整融合移植 GitHub `INK-Q/agy-fast v0.3.5` 全部功能（纯 Python 3.12 零依赖）
- **新增第 5 个批处理工具 `quick_outline` 与 18+ 语言模块化大纲 + `skeleton` 骨架引擎（`core/agy_outliners.py`）**：
  - 完整覆盖 **TS/JS**（含 Express/Fastify 路由与 `describe`/`it` 测试块）、**Vue / Svelte SFC**、**Astro**、**HTML**、**CSS/SCSS/Less**、**Python**（含 Flask/FastAPI 路由、`@dataclass`、`@pytest.fixture` 装饰器元数据）、**Godot GDScript (`.gd`)**、**Go**、**Rust**、**Java / Kotlin / C# / Swift / C / C++ / Dart**、**Shell**、**Markdown**、**JSON / YAML**、**SQL**、**Dockerfile/Containerfile**、**Protobuf**、**GraphQL** 与 **Terraform/HCL**。
  - 支持 `mode="skeleton"` 仅输出导入与函数/类签名骨架，配合水填充预算分配、1 行截断摘要，以及 **BOM UTF-16 LE/BE** 与 **GB18030 只读解码回退**。
- **全面升级 `read_slices`**：在保留 Billion-Context `repo_map`（PageRank 仓库地图）与 FTS5 超限归档的基础上，补齐 **`symbols` 符号体直读**（`"path::sym1,Cls.m"` / `"path#sym"`，含类方法与 Rust `impl` 规范化）、**`lineRanges` 紧凑行段**（`"path:1-40,60-80"`，兼容 Windows 盘符）与裸字符串自动包数组容错。
- **全面升级 `batch_search` 至 7 大查询模式（`core/agy_fast.py`）**：
  - 新增 **`symbol` 定义优先分桶检索**（`definitions → exports/imports → usages → tests/comments`）、**`related` 4 路关联发现**（`Imports` / `Imported by` / `Tests` / `Git co-change`）与 **`enclosing: true`**（自动展开命中的最内层函数/类块）；
  - 完整支持 16 条加固只读 Git 子命令、逐条 `path` 跨目录/跨仓查询、`fileType`、`multiline`、`outputMode`（`content` / `files_with_matches` / `count`）、`sortBy`（`path` / `mtime`）、`contextLines <= 20`、默认跳过 lockfile / `*.min.*` / `*.map`、共享 `dir_cache`、`AGY_FAST_SEARCH_ENGINE=auto|rg|python` 与私有 `spills/` 溢写。
- **全面升级 `apply_edits`（融合 WAL `rollback_id` 撤销）**：
  - 新增 **`create` / `overwrite`**（WAL 撤销可自动删除新建文件）、**`bestEffort: true`**、**`startLine`/`endLine` 行窗 + 全局唯一偏移 `≤50` 行自动纠偏（`auto-shifted`）**、**`diff: true`（`±2` 行紧凑差异）**、JSON 字符串 `edits` 兼容、`oldText`/`newText` 别名容错、Tab/空格 `→` 诊断、进程内写锁 + 写前过期检查、`.git`/软链拦截、非 UTF-8 写入拦截与内联 `verify`（`CI=1`、错误源码回填、watch 提示、溢写）。
- **全面升级 `run_checks`**：上限提至 **12 条命令**，新增 **`concurrency`（1..8）**、共享 **150s MCP 预算**、**`failFast: true`**、默认 **`CI=1`**、Windows 冗余 PowerShell 透明解包、`compact` 1 行通过摘要 + exit-0 警告标签、POSIX 信号 / Windows NTSTATUS 崩溃诊断、失败错误源码自动回填与超限溢写。
- **MCP 协议、宿主兼容、`SessionStart` 与维护工具全量移植（`core/agy_compat.py`、`core/agy_snapshot.py`、`core/agy_cli.py`、`core/agy_benchmark.py`）**：
  - 双向 JSON-RPC `roots/list`、全绝对路径 `cwd` 推断、`--tools` / `--schema-compat=minimal` / 宿主兼容矩阵；`<1ms` 24KB 规则超限检测、`install.py` 保留 `rules/*.local.md`；`--cli` 直调、`bili.py swarm-brief / mcp-config / config / doctor / benchmark`。

---

## v3.8.2 (2026-12-09)

### 修复自动发送 `/compact` 走剪贴板粘贴未激活斜杠命令胶囊的问题
- **根因修复（`core/composer_dispatch.py`）**：`Ctrl+L` 聚焦输入框后，改用 `KEYEVENTF_UNICODE` 逐字键入 `/compact`（无尾随空格，**100% 免疫中文输入法且完全不触碰剪贴板**），激活 Antigravity 原生斜杠联想菜单；停顿 `280ms` 按第 1 次 `Enter` 转为 `/compact` 命令胶囊，再停顿 `240ms` 按第 2 次 `Enter` 正式提交触发原生 `CHECKPOINT` 压缩。

---

## v3.8.1 (2026-12-09)

### 修复「手动压缩」自动发送 `/compact` 走 `sendMessage` 误唤醒模型的问题
- **纯标准库 Antigravity 原生输入框 `/compact` 发送器（`core/composer_dispatch.py`）**：点击「手动压缩」先完成全量零耗 LSM 折叠并保底生成最新续接点，再校验前台确认为 Antigravity 窗口后触发 `Ctrl+L` / `Cmd+L` 聚焦输入框发送原生 `/compact`；非前台时自动复制 `/compact` 到剪贴板并给出清晰原因提示。

---

## v3.8.0 (2026-12-09)

### 新增「手动压缩」一键自动生成续接点并发送 `/compact`
- 控制台点击 **「手动压缩」** 按序完成全量零耗 `T1→T2→T3` 折叠、强制保底生成最新 `acp_handoff.md` 续接点并自动向当前对话发送 `/compact`，增加防连点锁与执行态反馈。
- 清理 `sidecars/watchdog/sidecar.json` 冗余限制；Windows `cli_filter.py` 屏蔽 PowerShell `#< CLIXML` 进度条噪声。

---

## v3.7.0 (2026-12-09)

### 深度重构自动压缩引擎 & 修复 Orchestrator 多模型误保活
- **全命令实时源头压降 (`cli_filter.py --cmd-b64`)**：改用 Base64 编码透明覆盖绝大多数含管道/分号的非交互命令，常规 `6 KB` / `100K` 或高压模式 `3.6 KB`，全量原文入库 FTS5。
- **压力自适应 Read Guard + 行号切片重复读去重**：补齐带 `StartLine..EndLine` 切片重复读去重与高压自动收紧读上限。
- **100% 抗 EOF 重试无损回注**：改为直接核验 `transcript.jsonl` 最新 `CHECKPOINT` 后是否已落盘 `<acp-memory-rehydration>`，支持 `<60K` / `100K` 窗口，回注包升级至 **6,000 字符级高保真锚点**，并修复 `auto_compress_sweep()` 统计键名 Bug。
- **Orchestrator 多模型精准保活（`4n` 审查 + `4h` 执行）**：分模型族独立追踪 KV 缓存，默认跟随主模型 (`4n`, 60m) 保活而非误按执行器 (`4h`, 5m) 高频触发；归一化 `-xhigh / -tiered` 变体、过滤伪冷启动样本并自动拦截无用户输入子代理误保活。

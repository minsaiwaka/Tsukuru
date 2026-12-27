# Tsukuru 0.11.3-r2 验证记录

[使用手册](guide.zh-CN.md) · [Agent 专项测试](../rma/test/test_agent_work.py) · [场景对照](../rma/test/agent_scenarios.py) · [模拟模型交付测试](../rma/test/agent_delivery.py) · [源码来源与许可证](../rma/THIRD_PARTY_NOTICES.md)

## 三轮复核

Windows x64、Python 3.12。每轮重新创建测试账户与临时工程。Windows 单文件版在 PATH 仅含系统目录的环境中自检。

| 运行 | 自动化测试 | 阶段检查 | 验收 | 单文件版 | Qt 缩放 |
| --- | --- | --- | --- | --- | --- |
| 第一次 | 123 / 123 | 12 / 12 | 11 / 11 | 51 / 51 | 默认 |
| 第二次 | 123 / 123 | 12 / 12 | 11 / 11 | 51 / 51 | 0.75 |
| 第三次 | 123 / 123 | 12 / 12 | 11 / 11 | 51 / 51 | 1.25 |

- **执行复核**　每轮各运行一次 MV、MZ 临时工程交付测试。用本机 HTTP 模拟模型登记目标，故意提交错误对白，再按正确参数修改两个地图上的对白。每个工程经历 4 次请求、1 次拒绝、2 处草稿修改。写入前核对原文，写入后重开工程，首访、回访及未修改的第三段对白均符合预期。测试范围为工程文件读写和本地协议模拟。
- **上下文**　核对 30 组长工具结果的压缩和请求编码，覆盖 Chat、Responses、Anthropic 和 Gemini 格式。专项测试还覆盖重复调用编号、停止写入、追加任务、断点恢复、过期回执、同一批次中的错误目标及写入失败。
- **兼容性**　与原 0.11.3 对照，默认 68 个 MCP 工具定义一致，同参数下原角色生成器的 PNG 逐字节相同。核对 EXE 内的系统提示、工具定义、第三方声明、OpenAI Agents SDK、LangGraph、Pi 与 Agent Sprite Forge 许可证，均与工作树一致。

## 已知问题回放

使用同一份 [agent_scenarios.py](../rma/test/agent_scenarios.py) 分别在两个版本的根目录运行。样例为雾镇手记，额外放置两名带回访页的角色。此处按预设断言计分，覆盖本次修复点与四项原有行为。

| 场景 | 0.11.3 | 0.11.3-r2 |
| --- | --- | --- |
| 一条指令分别查路线和传送 | 0 / 1 | 1 / 1 |
| 地图与事件配对、检查对象、缺失编号 | 0 / 3 | 3 / 3 |
| 按上一轮顺序追问 | 0 / 1 | 1 / 1 |
| 保留奖励只改对白、批量对白预览 | 0 / 2 | 2 / 2 |
| 两个等级的战斗比较 | 0 / 1 | 1 / 1 |
| 单目标路线、引号隔离、只读、预览不写入 | 4 / 4 | 4 / 4 |
| 合计 | 4 / 12 | 12 / 12 |

[查看桌面截图](agent-zh.png)

---

# Tsukuru 0.11.3 验证记录

[使用手册](guide.zh-CN.md) · [工坊专项测试](../rma/test/test_forge.py) · [上游往返测试](../rma/test/forge_roundtrip.py) · [第三方声明](../rma/THIRD_PARTY_NOTICES.md)

## 发布前复核

Windows x64、CPython 3.12。连续三次运行完整测试。Windows 单文件程序在 PATH 仅含系统目录的环境中以三种缩放设置分别自检。

| 运行 | 自动化测试 | Windows 单文件版 | Qt 缩放参数 |
| --- | --- | --- | --- |
| 第一次 | 97 / 97 | 42 / 42 | 默认 |
| 第二次 | 97 / 97 | 42 / 42 | 0.75 |
| 第三次 | 97 / 97 | 42 / 42 | 1.25 |

## 默认流程与选择

- **与 0.11.1 对照**　默认 MCP 的 68 个工具定义全部相同。同一组参数调用 `draft_character` 生成的 PNG 逐字节一致。[五组常规任务](../rma/test/agent_comparison.py)的首轮请求大小和工具数量相同。模型调用使用本机模拟服务。
- **可选入口**　验证「制作 → 行走图工坊」「创建角色 → 工坊」、明确指定工坊、否定指令、任务中取消及 MCP 显式启用。退出工坊或取消角色创建后，草稿中没有新增图片。确认后可将图片和 NPC 一起撤销。
- **打包检查**　核对 EXE 中的工具定义、第三方声明和 Agent Sprite Forge 的 MIT 许可证，均与源文件逐字节一致。

## 行走图与工程

- **图像**　检查四套预设的 48 帧。单帧 48 × 48 像素，四张图均无半透明像素或孤立像素。核对[中文界面](forge-zh.png)、[英文界面](forge-en.png)和[创建角色](npc-zh.png)。
- **格式往返**　使用 [Agent Sprite Forge d8a39eb](https://github.com/0x0funky/agent-sprite-forge/tree/d8a39eb98e0ce78d101f70b383ac660b5221348b) 的 `build_animation_clips.py` 与 `export_engine.py` 构建信使的动画清单和 Aseprite 图集。关闭脚底对齐后，原始帧包、构建清单、图集三种输入各自读回的 12 帧 RGBA 像素均与原图一致。
- **工程读写**　MV、MZ 临时工程验证草稿、写入、重开与图像引用。MV 1.6.1 临时副本中，两名使用工坊行走图的 NPC 交互后分别收到 15 和 30 金币的回执。MZ 验证范围为工程文件读写。
- **回归**　11 组验收、12 次阶段检查结果符合预期。MV 临时副本验证跨图传送，VX Ace 三份样例副本验证传送修改与回读。

---

# Tsukuru 0.11.1 验证记录

[使用手册](guide.zh-CN.md) · [User guide](guide.md) · [任务理解测试](../rma/test/test_assistant.py) · [对照脚本](../rma/test/agent_comparison.py)

## 发布前复核

Windows x64、CPython 3.12，使用同一份代码连续运行三次完整测试。发布程序在 PATH 仅含 Windows 系统目录的环境中分别自检三次。每次创建临时账户。

| 运行 | 自动化测试 | Windows 单文件版 | Qt 缩放参数 |
| --- | --- | --- | --- |
| 第一次 | 81 / 81 | 27 / 27 | 默认 |
| 第二次 | 81 / 81 | 27 / 27 | 0.75 |
| 第三次 | 81 / 81 | 27 / 27 | 1.25 |

- **任务理解**　20 项专项测试覆盖中英文、全角编号、别名、对白片段、连续指代、同名选择、多事件、只读、清单冲突、补选工具、重复检测和 MCP。通过本机 HTTP 模拟模型，验证首轮选取、补选、读工具、更新清单和按事件验收。
- **工程读写**　临时 MV 工程创建带回访页的角色，修改首段为两行，重开草稿，确认写入前原文件未变。写入后回读事件、独立开关和备份。VX Ace 三份样例副本完成传送修改与回读。
- **验收与实机**　11 组验收场景和 12 次阶段检查结果均符合预期。MV 1.6.1 临时副本验证两名 NPC 的金币变化、跨地图往返与两组错误落点。
- **桌面**　覆盖登录、地图、战斗、语言切换、传送修改，以及[中英文对话、地图定位](assistant-zh.png)、[角色和回访页](npc-zh.png)、对白编辑与两次撤销。核对 EXE 中的系统提示、第三方声明及两份新增 MIT 许可证，均与源码逐字节一致。

## Agent 对照

在 v0.11.0 和 v0.11.1 的仓库根目录分别执行同一份 `rma/test/agent_comparison.py`。使用示例工程、全新账户、相同 Chat Completions 参数及固定的工具调用。统计序列化首轮请求正文的 UTF-8 字节数。

| 任务 | 0.11.0 工具数 | 0.11.1 工具数 | 0.11.0 字节 | 0.11.1 字节 |
| --- | ---: | ---: | ---: | ---: |
| 报刊亭路线 | 74 | 19 | 52,667 | 18,483 |
| 路线与回访奖励 | 74 | 26 | 52,685 | 23,688 |
| 全工程传送 | 74 | 18 | 52,670 | 14,699 |
| 职业与敌人胜率 | 74 | 21 | 52,682 | 14,717 |
| 修改报刊亭台词 | 74 | 18 | 52,694 | 14,353 |

五个首轮请求正文合计从 263,398 字节降至 85,940 字节，减少 67.4%。测试范围为请求构造、调度和验收。未测试在线模型的回答质量、延迟和计费。

| 同一工具调用序列 | 0.11.0 | 0.11.1 |
| --- | --- | --- |
| 只检查任务中登记目标并尝试新建 NPC | 产生 1 条草稿 | 0 条草稿 |
| 连续六轮查询相同工程信息 | 未停止 | 首次纠正，再次重复后停止 |
| 要求验证报刊亭，实际检查旧路标 | 拒绝 | 拒绝 |
| 要求验证报刊亭，实际检查报刊亭 | 拒绝 | 通过 |

[任务调度](../rma/tsukuru/orchestration.py)参考 LangChain 的工具选择与任务清单，以及 OpenHands SDK 的重复检测。[出处及许可证](../rma/THIRD_PARTY_NOTICES.md)记录了具体提交。Tsukuru 根据工程对象和任务类型提供首批工具，模型可用 `select_tools` 补充定义。循环判定同时比较工具参数和返回结果。验收使用当前工程版本的实际回执。

## English summary

Three full runs passed 81 tests each. The shipping Windows executable passed 27 desktop checks at three Qt scale settings. Across five fixed demo tasks the first requests contained 18–26 tools, down from 74. The comparison uses recorded tool sequences and a local model fixture. Hosted model quality and latency were outside the test scope.

---

# Tsukuru 0.11.0 验证记录

[使用手册](guide.zh-CN.md) · [User guide](guide.md) · [测试代码](../rma/test)

## 传送与草稿

Windows x64、CPython 3.12。60 项自动化测试通过。示例工程、临时 MV/MZ 数据和 VX Ace 样例副本用于检查不同的读写路径。

| 场景 | 实测 |
| --- | --- |
| 《雾镇手记》初始检查 | 旧路标 M001 E002 P1 L1 指向缺失的地图 9。地图 2 无固定路径到达 |
| 将旧路标改到地图 2 的 (8, 8) | 错误从 1 降为 0。地图 2 提示无固定回程 |
| 手工草稿 | 临时 MV 工程在确认写入前保持原文件不变。重开、二次修改、撤销、差异、写入和备份回读通过 |
| 外部改动与保存失败 | 过期请求被拒绝，冲突记录保留。模拟保存失败后工程版本和草稿列表不变 |
| 连接与通行 | 覆盖公共事件嵌套调用和循环、未调用的公共事件、条件页、变量目标、单向传送、水平循环、占位、未知图块、孤立落点和 40 条分页 |
| MCP | 示例列出 67 个不同工具。调用 `review_transfers`、`revise_event` 并复查，结果与桌面一致 |
| MZ | 临时 JSON 工程修改固定传送，写入并重读后得到 1 个可通行落点和 1 项无固定回程提示 |
| VX Ace | 取本机 vxaceb、vxacemeadow、vxaceui 三套样例的数据副本，添加传送后重读，再将 (2, 2) 改到 (4, 5)。三次编码和重读均匹配 |

## MV 实机往返

[测试脚本](../rma/test/mv_transfers.py)使用本机 RPG Maker MV 1.6.1 模板建立两张空白地图。第 1 张地图包含 150 个无生效页的事件，传送门排在第 151 位。修正传送门并添加回程后，副本从新游戏开始。每一步在玩家恢复操作时核对位置。

| 预期 | 实机回读 | 判定 |
| --- | --- | --- |
| M2 (4, 5) → M1 (8, 6) | M2 (4, 5) → M1 (8, 6) | 通过 |
| M2 (4, 6) | M2 (4, 5) | 拒绝 |
| M1 (4, 5) | M2 (4, 5) | 拒绝 |

MV 金币测试分别读到 15 G、30 G，要求 999 G 时两次均被拒绝。变量 300、301 的四组正反判断全部符合预期。

## 桌面与回归

- Windows x64 单文件版在 PATH 仅含系统目录的环境中完成自检。覆盖登录、示例、路线、战斗、设置、双语切换、筛选、落点选择、加入草稿、复检和撤销。[英文界面](transfers.png) · [中文小窗口](transfers-zh.png)
- 固定模型输出的验收与记忆测试 11/11、地图检查 12/12 符合预期。战斗基准沿用种子 42，500 场获胜 298 场。
- 地图关系来自固定目标与显式公共事件调用。通行检查使用初始状态。剧情进度、变量落点和插件行为需结合实际试玩。实机验证限于 MV。

## English summary

All 60 automated tests passed. The packaged Windows app completed its desktop self-test. An MV 1.6.1 run used event 151 to travel to map 2 and return to map 1. Two further runs rejected a wrong coordinate and a wrong map. MZ and VX Ace checks covered data round trips. Static links describe possible map connections across event pages.

[Windows 构建与复现](windows.md) · [上一版验证](#tsukuru-0101-验证记录)

---

# Tsukuru 0.10.1 验证记录

[English summary](#english-summary) · [使用手册](guide.zh-CN.md) · [测试代码](../rma/test)

**适用范围**　作者指定工程、目标和验收条件，助手执行检查、起草修改、回读部分实机状态，作者审核差异和玩法。对明确的地图编号、事件编号和数值目标，结果可以复查。跨章节叙事、整体难度和引导效果仍需玩家试玩。

## 验收与项目记忆

Windows x64、Python 3.12。在两个版本的临时 MV 工程上运行同一份 [验收脚本](../rma/test/acceptance.py)。本机 HTTP 服务返回固定工具调用和完成声明。测试包含八次任务、两次改动文件后重开工程和一次同义词冲突检查。

| 检查点 | 0.10.0 | 0.10.1 | 预期 |
| --- | --- | --- | --- |
| 地图 2 传送检查 | 通过 | 通过 | 通过 |
| 地图 1 含无效传送 | 拦截 | 拦截 | 拦截 |
| 指定地图 1，实际检查地图 2 | 拦截 | 拦截 | 拦截 |
| 指定事件 2，实际检查同地图的事件 1 | 通过 | 拦截 | 拦截 |
| 指定事件 1，实际检查事件 1 | 通过 | 通过 | 通过 |
| 要求新建售票员，模型仅声明已完成 | 通过 | 拦截 | 拦截 |
| 仅核对报刊亭名称与坐标 | 通过 | 通过 | 通过 |
| 外部改名后重开，仅有条件记录 | 通过 | 需复验 | 需复验 |
| 核对名称与坐标，并读取地图 | 通过 | 通过 | 通过 |
| 外部改名后重开，已有地图读取记录 | 需复验 | 需复验 | 需复验 |
| 登记同义词后分别写入 20 G 和 30 G | 未检出 | 检出 | 检出 |
| **符合预期** | **7 / 11** | **11 / 11** | |

另有 [四组地图检查](../rma/test/probes.py)，每组重复三次，0.10.1 的十二次结果均符合预期。两组实验使用固定模型输出，衡量验收逻辑。检查点包含同一任务的前后状态，不能据此估计真实模型的任务成功率。

## MV 实机回读

[复现脚本](../rma/test/mv_boundary.py)使用本机 RPG Maker MV 1.6.1 模板和运行时，每次启动独立进程。空白工程设 320 个变量。事件将变量 300 设为 5，将变量 301 设为 7，再将变量 301 复制到变量 1 供交叉核对。

| 条件 | 实际值 | 0.10.0 | 0.10.1 |
| --- | ---: | --- | --- |
| 变量 300 等于 5 | 5 | 通过 | 通过 |
| 变量 300 等于 0 | 5 | 拒绝 | 拒绝 |
| 变量 301 等于 7 | 7 | 拒绝 | 通过 |
| 变量 301 等于 0 | 7 | 通过 | 拒绝 |

同一事件还计算 `-5 % 3`，随后两次增加 60,000,000 G。实机回读为 −2 和 99,999,999 G。首次访问的静态推演在 0.10.0 得到 1 和 120,000,000 G，在 0.10.1 与实机一致。开关上限改动和 MZ 数值规则未另做实机对照。

## 桌面与模拟

- Python 单元和集成测试通过 43 项。Windows 单文件程序在 PATH 仅含系统目录的环境下完成登录、工程读取、路线、设定、战斗、语言切换和窗口操作自检。界面截图由此程序保存。
- 内置示例的 5 级学徒对雾林守卫，种子 42，500 场中获胜 298 场，败北 202 场，超时 0 场。胜率 59.6%，Wilson 95% 区间为 55.24% 至 63.81%。区间只反映固定模拟规则下的抽样波动。
- 事件分析受访问次数和轨迹上限约束。地图评价使用通行、图层覆盖和距离统计。战斗为一对一模拟。项目经验来自记录检索，模型权重保持不变。
- 本轮实机对照限于 MV 上述事件。MZ、XP、VX Ace 的编辑器操作，长篇工程的迭代质量及玩家体验未纳入本轮测量。

## English summary

Tsukuru supports supervised edits and checks against explicit project conditions. The release passed 43 automated tests. A fixed-response model exercised 11 acceptance and memory assertions, including two reopens. The number of matching results rose from 7 to 11. Four independent MV runs matched both positive and negative expectations for variables 300 and 301. These tests measure specific checks. End-to-end performance with a live language model and full-game design quality remain unmeasured.

```powershell
python -X utf8 -m unittest discover -s rma/test -v
python -X utf8 rma/test/probes.py
python -X utf8 rma/test/acceptance.py
# Windows with RPG Maker MV installed
python -X utf8 rma/test/mv_boundary.py
```

To measure an older checkout, run the 0.10.1 scripts from its root with `--evaluate`.

---

# v0.10.0 验证记录

Windows x64，CPython 3.12。测试数据来自内置示例、临时工程、本机安装的 RPG Maker MV 1.6.1 和 VX Ace 样例。

## 验收实验

示例第 1 张地图含一处无效传送，目标为不存在的地图 9。第 2 张地图没有这类错误。本地模型替身按预设顺序返回工具请求和完成声明。每组重复 3 次，随后切换会话检查阶段状态。

| 要求 | 实际动作 | 预期 | 符合预期 |
| --- | --- | --- | ---: |
| 第 2 张地图 | 检查第 2 张地图 | 通过 | 3 / 3 |
| 第 1 张地图 | 未检查 | 拦截 | 3 / 3 |
| 第 1 张地图 | 检查第 2 张地图 | 拦截 | 3 / 3 |
| 第 1 张地图 | 报告发现错误后声称已完成 | 拦截 | 3 / 3 |

同一组验收用例在 v0.9.0 符合预期 6 次，在 v0.10.0 符合预期 12 次。实验测量指定条件下的验收逻辑，样本为 4 种情形。复现命令为 `python -X utf8 rma/test/probes.py`。

## 工程与运行时

| 测试项 | 实测 |
| --- | --- |
| Python 单元和集成测试 | 40 项通过，含计划、草稿、落盘、回读、外部修改、写入失败回滚、矛盾设定、事件分支和战斗统计 |
| Windows 单文件程序 | 限制 PATH 为 Windows 系统目录，创建临时账户、重新登录、读取示例、路线、设定和战斗模拟通过 |
| 命令行和 MCP | 13 个命令返回 JSON。示例工程列出 66 个不同的 MCP 工具，调用事件分支检查成功 |
| MV 实机 | 两条路线分别触发事件 1、2。操作权恢复时分别读取 15、30 金币 |
| MV 重试 | 要求 999 金币，两次独立进程均读到 15，验收未通过 |
| MZ | 临时测试工程写入、重读，消息头字段校验通过。未运行 MZ 编辑器 |
| VX Ace | 16 个样例数据文件解码再编码后逐字节一致。地图草稿可编码和重读 |
| XP、VX Ace 编辑器 | 未完成新建工程和 F12 的实机回归 |

## 战斗基准

`python rma/server.py --demo --battle 1 1 --level 5 --trials 500 --seed 42 --price 400`

内置示例中，学徒对雾林守卫取得 298 胜、202 负，超时 0 场。模拟胜率 59.6%，Wilson 95% 区间 55.24%–63.81%，回合中位数与 90 分位数均为 3。场均净收益 14.30 G，从零存款开始，按平均收益估算需 28 场购买 400 G 的物品。

模拟采用单人对单敌人、无条件敌方行动和有限伤害表达式。战斗事件中的胜负为枚举分支。完整战斗、复杂插件、剧情观感与玩家体验需在目标游戏中复核。

[构建与复现](windows.md) · [制作参考](design.md)

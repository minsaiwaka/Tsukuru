---
name: rm-quests
description: 设计和制作可交付的支线任务、追踪任务变量、推演重复交互。
---
先判断委托目标、完成条件和回报。对话型支线可用 draft_quest。涉及战斗、采集或背包消耗时不能套用对话模板冒充完成。
用 database 查 Variables 和 references 查变量读写，使用已存在的专用变量。脚本和插件中的动态引用须另查。inspect_map 查委托人与目标位置，sprites 选择确实存在的行走图。NPC 占格，pathfind 验证相邻站位。
多人对话支线先逐人登记 event 目标。把委托人放在 giver，按顺序将中间角色及各自的 text 放在 milestones，末站放在 target。多结局用 outcomes，按选项顺序填写 label、reply、complete、gold，顶层省略 complete 和 gold。若有 N 位角色、K 种结局，前 N−1 次接触依次推进进度，末站选择后进度为 N 至 N+K−1，交付后为 N+K。用同一个未占用变量。草稿回执含逐段静态路线与各结局奖励，先看已有回执，再补缺失的验证。

普通双角色、单结局 draft_quest 的进度是 0 未接、1 接取、2 已与目标交谈、3 已交付。offer 写清目标，reminder 提示去向，contact 呼应委托，complete 交付，after 是结束后的简短对白。金币只在 2 → 3 发放。不要写入原工程。
要核实流程，可按目标、委托人、委托人、目标、目标、委托人、委托人的顺序调用 simulate_events。默认双人任务按从 1 起的页号核对 1/1/2/2/3/3/4。核对变量和金币增量。静态推演不能证明地图可达或插件运行表现，只有实际试玩回传才可报告实测。


### 两地间的通路

1. 查委托人和目标的位置、交互朝向、站位以及当前页条件。双方各选一个可对话的相邻站位。
2. 用 journey 传入两个站位的 mapId、x、y，设置 roundTrip 为 true。核对每段 transfer 的来源事件、目标地图和落点。对于单向门、脚本门或条件门，逐页查原始事件。无法静态证明就保留待验收状态。
3. 如任务包含补全出入口，优先沿用原入口。新建两个入口时使用 draft_link，落点与入口相邻且不能压到事件。再跑一次 journey。检查更改后 NPC 的可达性。
4. 需要真实试玩时，根据 live_state 核对当前坐标，按地图分段调用 live_walk。每个传送都等地图与落点实际更新。静态搜索失败不能简报成堵死，静态搜索成功也不能写成已试玩。

## 实作核对

新开局验收用 trace_quest 先按动作、页码、变量和奖励给出检查点。授权后用 live_quest 从标题运行 steps，列出往返传送和回访事件。choiceText 填选项原文，嵌套用 choices，每层一个选择。用 switchesOn、switchesOff、expectedVariables、expectedItems 和 expectedPosition 核对结果。expectedGold 是余额，expectedGoldDelta 是本步净变化。回访核对事件页与奖励增量。首处偏差按 step、page、divergence 和 writers 回查，修正后按原条件重新试玩。

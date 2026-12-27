<p align="center">
  <a href="README.md">English</a> &nbsp;·&nbsp; <strong>简体中文</strong> &nbsp;·&nbsp; <a href="README.ja.md">日本語</a> &nbsp;·&nbsp; <a href="README.ko.md">한국어</a>
</p>

<p align="center">
  <img src="rma/resources/Tsukuru.svg" width="64" height="64" alt="">
</p>
<h1 align="center">Tsukuru</h1>
<p align="center"><strong>RPG Maker 游戏设计与制作助手</strong></p>
<p align="center">
  <a href="https://github.com/minsaiwaka/tsukuru/releases/download/v0.11.3-r2/Tsukuru-0.11.3-r2-windows-x64.exe">下载 Windows x64 版</a> &nbsp;·&nbsp;
  <a href="https://github.com/minsaiwaka/tsukuru/releases/tag/v0.11.3-r2">v0.11.3-r2 Preview</a> &nbsp;·&nbsp;
  <a href="CHANGELOG.zh-CN.md">更新日志</a> &nbsp;·&nbsp;
  <a href="https://github.com/minsaiwaka/tsukuru/releases/download/v0.11.3-r2/Tsukuru-0.11.3-r2-windows-x64.exe.sha256">SHA-256</a>
</p>

从一条支线开始。让 Tsukuru 检查玩家能否走到任务点，推演事件分支，再把修改整理成可逐项核对的草稿。

![雾镇手记的路线、对白和回访结果](docs/assistant-zh.png)

## 试用《雾镇手记》

首次启动时创建本地账户，密码至少 15 个字符。单独保存恢复码。点击工程名，选择「示例工程」。左下角可切换简体中文与英文。

| 操作 | 示例结果 |
| --- | --- |
| 输入「报刊亭怎么走？顺便查一下台词。」 | 本地助手给出站位、方向和原文，点「地图定位」查看事件。 |
| 追问「那它回访会重复发奖励吗？」 | 延续上一轮的报刊亭，推演三次访问。 |
| 输入「在诊所大厅（8，8）放一个叫小夏的护士，说『早上好。』，回访说『今天感觉好些了吗？』」 | [预览角色位置和两段对白](docs/npc-zh.png)，确认后加入草稿。 |
| 工程 → 报刊亭 | 从出生点到交互位置有三条路线，最短六步。 |
| 工程检查 → 传送 | 选中旧路标，将不存在的 9 号地图改为诊所大厅，点选 (8, 8) 并加入草稿。复检会提示缺少固定回程。 |
| 制作 → 战斗与经济 | 5 级学徒对雾林守卫，随机种子 42，模拟 500 场，获胜 298 场。 |

[查看传送检查](docs/transfers-zh.png) · [查看交互路线](docs/route.png) · [查看战斗结果](docs/battle.png)

## 打开自己的工程

点「打开工程」，选择 RPG Maker 项目文件。本地助手可以查路线、查对白、推演奖励、检查传送和编辑角色草稿。跨地图制作与自由描述的任务可在「模型设置」中接入支持工具调用的本地或在线模型。输入框下方可切换助手。

> 检查售票员会不会重复扣款。分别推演购票、取消和再次交谈，先列出涉及的事件页，暂时保留原样。

在「制作计划」中安排阶段与验收条件，在「项目知识库」中保存约定、同义词和设定版本。点工程名进入「草稿与备份」，查看差异，保存副本或写入工程。

MV、MZ 可按需打开[制作 → 行走图工坊](docs/guide.zh-CN.md#可选的行走图工坊)，预览四向动作或导入 Agent Sprite Forge 帧包。原角色图工具仍可直接使用。

## 工程版本

| 引擎 | 项目文件 | 主要功能 |
| --- | --- | --- |
| RPG Maker MV | `.rpgproject` | 数据库、地图、事件、素材、插件检查、战斗模拟、模板建项、独立副本试玩 |
| RPG Maker MZ | `.rmmzproject` | 数据库、地图、事件、素材、插件检查、战斗模拟 |
| RPG Maker VX Ace | `.rvproj2` | 读取 RGSS3 数据，检查地图、区域、事件，修改图块与事件 |
| RPG Maker XP | `.rxproj` | 读取 RGSS 数据，检查三层地图、通行与事件，修改图块与事件 |

XP、VX Ace 的新建和 F12 试玩需要对应的 Windows 编辑器。[RGSS 数据与试玩](docs/rgss.md)

**计划适配**　RPG Maker VX、RPG Maker 2003、RPG Maker 2000

**不支持**　 ACTION GAME MAKER、RPG MAKER U2U、Pixel Game Maker MV / アクションゲームツクールMV。

## 文档

[使用手册](docs/guide.zh-CN.md) · [制作案例与官方资料](docs/design.md) · [模型设置](rma/多模态与平台.md) · [Windows 构建](docs/windows.md) · [验证记录](docs/validation.md) · [第三方许可](rma/THIRD_PARTY_NOTICES.md)

<p align="center">
  <img src="rma/resources/Tsukuru.svg" width="64" height="64" alt="">
</p>
<h1 align="center">Tsukuru</h1>
<p align="center"><strong>RPG Maker 游戏设计与制作助手</strong></p>

<p align="center">
  <a href="README.md"><img src="https://img.shields.io/badge/English-292f36?style=plastic" alt="English"></a>
  <img src="https://img.shields.io/badge/%E7%AE%80%E4%BD%93%E4%B8%AD%E6%96%87-952f32?style=plastic" alt="简体中文">
  <a href="README.ja.md"><img src="https://img.shields.io/badge/%E6%97%A5%E6%9C%AC%E8%AA%9E-292f36?style=plastic" alt="日本語"></a>
  <a href="README.ko.md"><img src="https://img.shields.io/badge/%ED%95%9C%EA%B5%AD%EC%96%B4-292f36?style=plastic" alt="한국어"></a>
</p>

<p align="center">
  <a href="https://github.com/minsaiwaka/Tsukuru/releases/latest"><img src="https://img.shields.io/badge/%E4%B8%8B%E8%BD%BD%E6%9C%80%E6%96%B0%E7%89%88-a33236?style=plastic" alt="下载最新版"></a>
  <a href="docs/guide.zh-CN.md"><img src="https://img.shields.io/badge/%E4%BD%BF%E7%94%A8%E6%89%8B%E5%86%8C-292f36?style=plastic&amp;logo=readthedocs&amp;logoColor=white" alt="使用手册"></a>
  <a href="https://github.com/minsaiwaka/Tsukuru/issues"><img src="https://img.shields.io/badge/%E9%97%AE%E9%A2%98%E5%8F%8D%E9%A6%88-292f36?style=plastic" alt="问题反馈"></a>
  <a href="https://github.com/minsaiwaka/Tsukuru/discussions"><img src="https://img.shields.io/badge/%E5%8F%82%E4%B8%8E%E8%AE%A8%E8%AE%BA-292f36?style=plastic&amp;logo=github&amp;logoColor=white" alt="参与讨论"></a>
  <a href="https://github.com/minsaiwaka/Tsukuru/stargazers"><img src="https://img.shields.io/github/stars/minsaiwaka/Tsukuru?style=plastic&amp;label=Stars&amp;labelColor=292f36&amp;color=535de2" alt="Stars"></a>
  <a href="https://github.com/minsaiwaka/Tsukuru/graphs/contributors"><img src="https://img.shields.io/github/contributors/minsaiwaka/Tsukuru?style=plastic&amp;label=%E8%B4%A1%E7%8C%AE%E8%80%85&amp;labelColor=292f36&amp;color=444c56" alt="贡献者"></a>
</p>

<p align="center">
  <a href="https://github.com/minsaiwaka/tsukuru/releases/download/v1.0.3/Tsukuru-1.0.3-windows-x64.zip"><strong>Windows x64 完整版（ZIP）</strong></a> &nbsp;·&nbsp;
  <a href="https://github.com/minsaiwaka/tsukuru/releases/download/v1.0.3/Tsukuru-1.0.3-windows-x64.exe">仅下载 EXE</a> &nbsp;·&nbsp;
  <a href="https://github.com/minsaiwaka/tsukuru/releases/tag/v1.0.3">v1.0.3</a> &nbsp;·&nbsp;
  <a href="CHANGELOG.zh-CN.md">更新日志</a><br>
  SHA-256 &nbsp; <a href="https://github.com/minsaiwaka/tsukuru/releases/download/v1.0.3/Tsukuru-1.0.3-windows-x64.zip.sha256">ZIP</a> &nbsp;·&nbsp;
  <a href="https://github.com/minsaiwaka/tsukuru/releases/download/v1.0.3/Tsukuru-1.0.3-windows-x64.exe.sha256">EXE</a>
</p>

玩家能走到任务点吗？交完任务再找同一个 NPC，还能领第二次奖励吗？Tsukuru 会沿着工程里的地图和事件页逐步检查。修改先存为草稿，核对差异后再写回工程。

![雾镇手记的路线、对白和回访结果](docs/assistant-zh.png)

## 试用《雾镇手记》

完整版含离线识图组件和示例设计稿 `Cape-Letters.tsui`。解压后，保留 `TsukuruVision` 文件夹与 EXE 在同一目录。

首次启动时创建本地账户，密码至少 15 个字符，恢复码另存。点击工程名，选择「示例工程」。左下角可切换简体中文、英文和韩语。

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

[使用手册](docs/guide.zh-CN.md) · [制作案例与官方资料](docs/design.md) · [模型设置](rma/多模态与平台.md) · [Windows 构建](docs/windows.md) · [工程检查](docs/validation.md) · [第三方许可](rma/THIRD_PARTY_NOTICES.md)

## 反馈与讨论

遇到问题，欢迎[提个 Issue](https://github.com/minsaiwaka/Tsukuru/issues)。写上 RPG Maker 版本、操作步骤和实际结果，方便我复现。想聊制作思路、提建议，或是分享你正在做的游戏，都可以来 [Discussions](https://github.com/minsaiwaka/Tsukuru/discussions)。

如果 Tsukuru 帮你省了些时间，欢迎点个 **Star**。

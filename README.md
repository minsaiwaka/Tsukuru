<p align="center">
  <strong>English</strong> &nbsp;·&nbsp; <a href="README.zh-CN.md">简体中文</a> &nbsp;·&nbsp; <a href="README.ja.md">日本語</a> &nbsp;·&nbsp; <a href="README.ko.md">한국어</a>
</p>

<p align="center">
  <img src="rma/resources/Tsukuru.svg" width="64" height="64" alt="">
</p>
<h1 align="center">Tsukuru</h1>
<p align="center"><strong>A game design and development agent for RPG Maker</strong></p>
<p align="center">
  <a href="https://github.com/minsaiwaka/tsukuru/releases/download/v0.11.3-r2/Tsukuru-0.11.3-r2-windows-x64.exe">Download for Windows x64</a> &nbsp;·&nbsp;
  <a href="https://github.com/minsaiwaka/tsukuru/releases/tag/v0.11.3-r2">v0.11.3-r2 Preview</a> &nbsp;·&nbsp;
  <a href="CHANGELOG.md">Changelog</a> &nbsp;·&nbsp;
  <a href="https://github.com/minsaiwaka/tsukuru/releases/download/v0.11.3-r2/Tsukuru-0.11.3-r2-windows-x64.exe.sha256">SHA-256</a>
</p>

Plan a quest, draft its events and test the route a player will take. Tsukuru reads your project files and keeps proposed changes in a draft until you apply them.

![Fogtown Journal with the map and event list open](docs/workspace.png)

## Try the demo

Create a local account with a password of at least 15 characters. Save the recovery code. Select **English** at the bottom of the sidebar and open **Fogtown Journal** from the project menu using **Demo project**.

| In the demo | What to look for |
| --- | --- |
| Ask “How do I get to the Newsstand?” | The local assistant shows the shortest route, coordinates and map actions. |
| Ask “What does it say?” | The follow-up uses the same event and quotes the original dialogue. |
| **Create NPC** | Pick a tile, enter first and return-visit messages and review the draft. |
| **Project → Newsstand** | Three routes lead from the starting tile to the counter. The shortest takes six steps. |
| **Project checks → Transfers** | Select the Old Signpost, change missing map #009 to Clinic Lobby, pick (8, 8) and add the change to a draft. The next check flags the missing return path. |
| **Studio → Battle & economy** | A level 5 Apprentice wins 298 of 500 trials against the Mistwood Guard with seed 42. |

[Check a transfer](docs/transfers.png) · [See the paths](docs/route.png) · [See the battle results](docs/battle.png)

## Work on your game

Choose **Open project** and select the RPG Maker project file. The local assistant supports project questions, dialogue edits and NPC drafts offline. For open-ended tasks, open **Models** and configure a local or hosted model with tool calling.

> Check whether the ticket seller can charge the player twice. Trace the purchase, cancellation and return visit. Show me the event pages before changing anything.

Use **Project plan** to define stages and checks. **Project notes** keeps rules, alternate names and past decisions together. Open **Drafts & backups** from the project menu to inspect the diff, save a copy or apply changes.

MV and MZ users can open [Studio → Sprite Forge](docs/guide.md#optional-sprite-forge) to preview a walk cycle or import Agent Sprite Forge frames. This is optional.

## Engine coverage

| Project | Features |
| --- | --- |
| MV · `.rpgproject` | Map, event and database edits, asset and plugin checks, battle simulation, new projects and live tests on copies |
| MZ · `.rmmzproject` | Map, event and database edits, asset and plugin checks, battle simulation |
| VX Ace · `.rvproj2` | RGSS3 data reader, map and event checks, tile and event edits |
| XP · `.rxproj` | RGSS data reader, three-layer passability, tile and event edits |

XP and VX Ace project creation and F12 tests require the corresponding Windows editor. [RGSS coverage](docs/rgss.md)

**Planned**　RPG Maker VX, 2003 and 2000

**Unsupported**　ACTION GAME MAKER, RPG MAKER U2U and Pixel Game Maker MV / アクションゲームツクールMV

## Documentation

[User guide](docs/guide.md) · [Python and MCP](docs/guide.md#python-312) · [Windows build](docs/windows.md) · [Validation](docs/validation.md) · [Third-party notices](rma/THIRD_PARTY_NOTICES.md)

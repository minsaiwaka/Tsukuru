<p align="center">
  <strong>English</strong> &nbsp;·&nbsp; <a href="CHANGELOG.zh-CN.md">简体中文</a> &nbsp;·&nbsp; <a href="CHANGELOG.ja.md">日本語</a> &nbsp;·&nbsp; <a href="CHANGELOG.ko.md">한국어</a>
</p>

# Changelog

[← Tsukuru](README.md)

## 1.0.3

- MV playtests now check choices by their text and can take a detour around a blocked tile. Fixed false passes when choices moved, labels repeated or the gold balance stayed the same.
- Create native MV and MZ plugins, edit parameters and load order, and insert plugin commands on an event page.
- Design title screens, menus and message windows on a canvas. Import a sketch, draw hotspots over painted buttons, assign actions and focus images, and save the design as a `.tsui` file.
- Edit a copy in Aseprite and reload the changes. Sprite Forge now imports four-direction walk cycles from `.ase` and `.aseprite` files.
- Inspect artwork locally, see its visible bounds and find events that use it. Reduced memory use during image recognition and fixed overlapping portraits and portraits left on screen after dialogue.
- Added a Korean interface and adjusted spacing in chat, the sidebar and forms.

## 1.0.2

- Improved task planning to reduce missed edits when changing dialogue, transfer destinations and enemy stats together.
- Improved condition checks and mid-task corrections. Canceling one edit preserves the remaining steps, and resuming a task rechecks the project state.
- Fixed turn-in instructions appearing in choice labels for multi-map quests. Improved checks for branch rewards and repeat claims.
- Improved recall of confirmed story details. Answers follow the order of your questions and are less likely to include outdated or withdrawn details.

## 1.0.1

- Reduced repeated requests for local Qwen3 queries and drafts. Improved checks for characters, dialogue and rewards in multi-map quests.
- Improved multi-step planning, conditional changes and mid-task corrections. Failed reads can be retried and results are checked against the draft.
- Search linked worldbuilding, 2D and 2.5D art guides in the library. Long notes and earlier decisions are easier to find.
- Refined the chat timeline, step status and library layout.

## 1.0.0

- Recover interrupted saves, preview restores and confirm conflicts with external edits.
- Improved multi-step edits, corrections and battle comparisons. Quests support item, reputation, time and parallel objectives.
- Explore lore links and history, review MV frames, inspect VX projects in read-only mode and connect to a local llama.cpp server.

## 0.16.0 · Preview

- Use the conversation timeline to preview questions, jump between turns and expand task steps.
- Improved multi-step requests and corrections. Fixed cases where advice triggered edits or completed steps were repeated.
- Dialogue quests support intermediate stops, multiple endings and checks for broken routes, skipped steps and repeated rewards.
- Added tile, shadow and walk-cycle inspection, with guidance on art and visual effects.

## 0.11.5 · Preview

- Improved multi-step requests and corrections. Failed batches now roll back together.
- Search project memories and follow tags and backlinks with Ctrl + Shift + K.

## 0.11.4 · Preview

- Ask about different events in the same turn, combine a route check with a transfer edit, and refer back to a previous task when its sources are still current.
- For a specified transfer or enemy stat, the agent checks the requested target against the draft. Stat edits preserve the rest of the enemy record.
- Incorrect claims about routes, landings and values trigger a correction. A change of target discards superseded drafts from the current turn. [Validation results](docs/validation.md)

## 0.11.3-r2 · Preview

- Ask about multiple events in order, including cross-map IDs. Follow up with “the second one” or specify a page. An unavailable event stays unresolved.
- Preview several dialogue edits together, stage the batch and undo it in one step. Compare basic battles across levels using a specified class, enemy and trial count.
- Model turns gather scoped project evidence before answering. After an edit, checks use the current draft. Multi-domain tool selection, in-flight corrections and long conversations keep tool calls paired with results.
- Sprite Forge remains optional. [Agent verification](docs/validation.md)

## 0.11.3 · Preview

- **Studio → Sprite Forge** is an optional MV/MZ workshop. Pick from four original presets, change hair, outfit, accessories and colours, or import artwork. The existing character tool remains the default.
- Import four-row PNGs, Agent Sprite Forge animation manifests or tagged Aseprite atlases. Check foot alignment and duplicate poses, preview all directions and export a single-character PNG or a Sprite Forge frame pack.
- Pending sheets now appear in the character picker. A sheet and its NPC can be staged and undone together.
- Agent tools are task-specific. MCP clients can opt in with `--mcp --sprite-forge`.

[Guide](docs/guide.md#optional-sprite-forge) · [Validation](docs/validation.md) · [Credits](rma/THIRD_PARTY_NOTICES.md)

## 0.11.1 · Preview

- Ask the local assistant about event paths, dialogue, repeat rewards, transfers and references. Resolve names, IDs, aliases, dialogue fragments and follow-ups. Choose between duplicate names.
- Preview NPCs on the map, add a return visit or replace a message block. Fixed dialogue edits at the start of a Show Text command.
- Load tools by task and request extra definitions on demand. Track subtasks, detect repeated results, block draft writes on read-only requests and verify the specified event and revision.
- Added CLI `--ask` and MCP `ask_project`.

[User guide](docs/guide.md) · [Validation](docs/validation.md) · [Source credits](rma/THIRD_PARTY_NOTICES.md)

## 0.11.0 · Preview

- Open **Project checks → Transfers** to find broken destinations, blocked or occupied tiles, variable transfers and maps without a fixed path in or back. Filter by map, event or ID.
- Pick a landing tile for a fixed transfer on a map event page. Adding it to the draft preserves facing and fade settings and reruns the check. You can undo the change or reopen the draft.
- MV route tests now accept `expectedPosition` for map and coordinate checks. Event readback includes entries after the first 150 and retains start records across map loads. Static paths avoid using touch transfers as conversation tiles.
- Run `--transfers` from the CLI or `review_transfers` in plans, agent tasks and MCP. Fixed a crash when restoring a draft after external changes.

[User guide](docs/guide.md) · [Validation](docs/validation.md)

## 0.10.1 · Preview

- Restored the conversation workspace, collapsible project map and on-demand check panels. Switch between English and Simplified Chinese from the sidebar.
- Added path tables, combat summaries, event selection for multi-route tests and a raw evidence view in task history.
- Match numbered event checks to the requested map and event. Reopen affected stages when a file supporting an acceptance condition changes. Flag common claims of an edit when no draft exists.
- Review different values filed under linked aliases together. Preserve the earlier source and revision.
- Read MV variables beyond #300 and active switches beyond the previous limit. Match MV and MZ remainder signs and currency and item limits in event analysis.

[User guide](docs/guide.md) · [Test results](docs/validation.md)

## 0.10.0 · Preview

- Rewrote project I/O, agent tools, storage, task checks and the desktop in Python. Windows x64 uses a single PySide6 executable. Only in-game bridges use JavaScript or Ruby.
- Bound stage acceptance to actual results, maps and revisions. Added checked writes, per-project fact history, conflict review, synonyms and retrieval of feedback and playtest observations.
- Added bounded event-state exploration, branch traces, cycle detection, repeat reward checks, alternative routes and layout and pacing reports.
- Added seeded MV/MZ duel trials with win intervals, turn percentiles and purchase estimates. MV tests launch independent copies, retry failed runs and check game state.
- The new desktop has a Simplified Chinese interface. The former browser UI, web extensions and media generation panel remain in v0.9.0. Finish outstanding tasks there before upgrading. See [test coverage](docs/validation.md).

## 0.9.0

**Preview · 2026-12-23** · [Windows x64 and source](https://github.com/minsaiwaka/tsukuru/releases/tag/v0.9.0)

### Production
- Load an editable workflow for each editor, from the brief and prototype through maps, story, progression, combat, assets, testing and release.
- Run project checks offline. Export JSON, send a report to chat or trace a route directly from an event search result.
- Browse 22 engine topics with examples, manuals and tutorials.

### Checks and recall
- Detect shadowed event pages, risky autoruns, passage errors and invalid transfers. Compare class curves and purchases. New map risks pause automatic delivery.
- Filter task recall by project, delivery state and object changes. Combine keyword and optional vector rankings in project notes.

### Runtime
- Python runs the local service, sessions, model requests, task scheduling and MCP. Node.js handles engine tools and plugins.
- The Windows build bundles both runtimes. Media conversion uses a local FFmpeg installation.
- Choose a high local port to avoid browser restrictions on lower ports.

## 0.8.0

Tsukuru can now create, save and reopen projects in the Windows editions of RPG Maker XP and VX Ace. It can edit map tiles and events, then launch a test copy with **F12**.

Both editors passed the NPC dialogue check. In VX Ace, the agent also corrected the impassable starting terrain. The packaged Windows app repeated both playtests. [Verification details](docs/rgss.md)

## 0.7.0

**Preview · 2026-12-17**

### Projects and maps

- Create a blank MV project from the local `NewData` template. Set the party, starting tile and maps before adding events.
- Inspect tiles by layer. See which flag controls passage, whether the next tile accepts entry and which event a button press would start across a counter.
- Lay out rooms on unpainted MV maps. The room tool groups matching tiles into objects, reserves transfer destinations and reports objects it skipped.
- Replace a character sheet on matching event pages without filling in pages where the character disappears.

### Playtesting

- Launch a temporary copy from the MV editor. Follow a quest across maps, choose dialogue options and compare the active event page, variables and gold after each interaction.
- Check the order of fades, portraits, ambient sounds and the return of player control. The playtest report keeps the checks that ran.
- Write `plugins.js` in the format expected by the MV editor. The playtest bridge now reads facing direction after a movement attempt, including when a blocked step turns the player in place.

### Interface

- Start in English on a new account. The built-in project title, both maps and the original event names follow the language selector. Names in your own games stay as written.
- Switch between English, Simplified Chinese, Japanese and Korean in the README and changelog.

### Known issues

The latest full quest run on the furnished map stopped during interaction checks. The earlier route passed on a simpler layout. The updated facing check still needs a complete MV run. Custom battle menus and some scripted movement may require manual play.

We tested the editor and runtime with RPG Maker MV 1.6.1 on Windows. MZ tests covered project files only.

## 0.6.0

Project plans now span sessions. Each stage can require specific tool results. Resuming a task checks whether its target event, database row or file changed in the editor. Added cross-map route checks, battle quests, dialogue revisions and checks for missing assets.

## 0.5.1

Added the Windows desktop build, optional launch at sign-in, DPI-aware icons, file attachments and web research. Introduced four-direction character sheets and project-level permission controls.

## 0.5.0

Added local accounts with separate encrypted `work` and `output` folders, avatars and recovery codes. Optional sign-in tickets expire after seven days. Model settings gained sampling controls, output limits and extra JSON fields.

## 0.4.0

Added separate adapters for vision, images, transcription, speech and embeddings. Project notes gained semantic search. Scene drafts can combine pictures, spoken dialogue and text.

## 0.3.0

Added project notes with folders and backlinks, more model providers, localized UI and MV runtime traces. Separated the model loop, job state and context handling.

## 0.2.0

The local browser app could open MV and MZ projects, inspect events, stage changes, track model usage and connect to a local MV playtest.

# Working with Tsukuru

[Home](../README.md) · [简体中文](guide.zh-CN.md) · [Build for Windows](windows.md)

## The workspace

The project name opens the project menu. Choose **Demo project** for *Fogtown Journal*, **New project** for an installed template or **Drafts & backups** to review changes. **Project** opens the map panel. The white square marks the starting position, orange diamonds mark active events and dark blocks mark impassable cells. Select a tile for its layers, region, shadow and exits.

| Shortcut | Action |
| --- | --- |
| Ctrl + N | Start a new task |
| Ctrl + O | Open a project |
| Ctrl + K | Search dialogue, events and database records |
| Ctrl + Shift + K | Search project memories |
| Ctrl + B | Toggle the sidebar |
| Ctrl + Shift + P | Toggle the project panel |
| Ctrl + , | Open model settings |
| Enter / Shift + Enter | Send / insert a line break |
| Esc | Close the current panel |

## Local assistant

Choose **Local assistant** below the prompt. English and Chinese project queries work offline. In the demo, ask “How do I get to the Newsstand?”, then “What does it say?” or “Does it repeat rewards?”. Choose **Show on map** to locate the event or **Edit dialogue** to review the old and new text. Use `M001 E001` to specify an exact target. Duplicate names open a list of candidates.

**Create NPC** opens a map picker with a sprite slot and messages for the first and return visits. Review the draft before applying it. Keep control codes and the original line count for XP and VX Ace messages. Static paths use the initial game state.

For multi-step model tasks, the assistant can show a checklist and request extra tools. A request such as “Check only, do not edit” blocks writes for that turn. Repeated calls with unchanged results trigger a correction and then a stop if the loop continues.

## Multi-step tasks

In model mode, try `Change the Newsstand dialogue to "Strong winds today." and increase enemy 1 DEF by 4.` The assistant checks the source records, groups supported edits and reads back the draft. A failed or interrupted batch rolls back as a unit. Confirm changes in **Drafts & backups** before writing to disk.

Try “Check the route to M1E1 and then check the transfer at M1E2.” Follow up with “What does the first one say?” Name each event and quote its new dialogue to stage multiple edits as one undoable batch. Specify the page number or quote the old text if an event has several dialogue blocks.

To compare basic battle outcomes, ask “Compare class 1 vs enemy 1 at level 5 and level 10, 100 trials each.” The assistant reports win rate, median turns and timeouts.

With a model connected, the agent runs scoped project checks and rechecks the current draft after edits. A read-only correction during a task rolls back edits from that turn, leaving earlier drafts intact.

Try “Change the transfer at M1E2 to map 2 (8,8)” or “Set enemy 1 HP to 500.” The agent checks the target against the draft. Landing checks use the initial map state. Review the diff before writing to the project. If the source files for a previous task have changed, specify the event again.

## Optional Sprite Forge

For MV and MZ, open **Studio → Sprite Forge** or select **Forge** in the NPC editor. The workshop runs locally. Choose an original preset, adjust hair, clothing, accessories and colours, or import an existing sheet. Preview each direction at the selected rate. The default cycle plays centre, right, centre, left at 150 ms per step.

![Sprite Forge](forge-en.png)

**Add to draft** stages the sheet. **Place NPC** stages the sheet and event together after editing the NPC. Undo removes both. **Export** saves a single-character PNG or a Sprite Forge ZIP containing 12 transparent frames and `clips.json` for the upstream builder. Extract the ZIP before opening its manifest.

- PNG input uses four rows in down, left, right, up order and 3–32 columns. Frame dimensions are 24–192 px per side. Exact colour removal and foot alignment are optional.
- For built `animation-clips.json` v1/v2 or single-page Aseprite JSON, keep referenced PNGs below the manifest directory. Use untrimmed, unrotated frames and tags `walk_down`, `walk_left`, `walk_right`, `walk_up`. Three-frame clips use RPG Maker column order. Longer cycles start at rest and are sampled at 75%, 0% and 25% of duration.
- Ask for Sprite Forge explicitly to use it in an agent task. MCP clients can opt in to `draft_forge_character` and `sprite_report` using `--mcp --sprite-forge`. Standard tasks retain the original tools.

## Connecting a model

Open **Models**, choose a provider and enter the model ID. Local servers use a full endpoint URL. For tool use, choose a model with function calling and leave **Chat only** off. The interface supports English, Simplified Chinese and Korean. You can choose the reply language separately.

Model tasks send your prompt, relevant project context, history and tool results to the selected provider. Optional embedding search sends the query and note excerpts to its endpoint. Use **Standard** to grant playtest or plugin permissions for the current chat.

## Plans and acceptance

Open **Project plan** and load the production template. It covers the brief, world, opening, map, event, narrative, character, combat, asset, usability, testing and release stages. Each row contains a title, required tools and optional JSON postconditions.

```text
Map 2 transfers | review_events | [{"kind":"valid_transfers","mapId":2}]
Map 2 ticket seller | draft_event review_events | [{"kind":"event","mapId":2,"x":4,"y":4,"name":"Ticket seller"}]
Map 2 event 1 return visit | map_layout route_trials explore_event
```

Use the actual event ID in the final row. The agent records intended results before editing. A stage needs evidence for the requested maps and current revision. A failed check, stale result or mismatched postcondition keeps the stage open. Check the task record for evidence and file versions.

Use **Drafts & backups** to view diffs, undo the latest batch, save a copy or write the draft. Applying a draft backs up the affected files and reopens the project for verification. Export a backup to obtain the `before` and `after` folders. Reload the project in RPG Maker after applying changes.

## Project memory

Press **Ctrl + Shift + K** to search local project memories. Filter by source or tag. Write `[[Harbor]]` in a character note, then open Harbor to find the character under **Backlinks**. Click **＋** to create a missing page. Model requests may include relevant notes as context.

Open **Project library → Rules & aliases** to link names such as `ticket price=single fare`. Different values under either name appear for review. **Project library** stores settings, sources, revision history and conflicting candidates. Approve a replacement to supersede the previous value. Add synonyms, project rules, notes and feedback. Retrieval combines project-specific records and keyword ranking, with optional vector search for notes. A changed file marks related evidence for review. Test results and human feedback are retrieved for later tasks.

## Checking and editing transfers

Open **Project checks → Transfers**. Filter by map, event or ID. M, E, P and L identify the map, event, page and command line. CE identifies a common event. Pages and lines start at 1. Coordinates start at 0.

![Selecting a new landing tile for the Old Signpost](transfers.png)

1. Open *Fogtown Journal* and select **Old Signpost**. Map #009 is missing, so the preview shows the signpost on Clocktower Street.
2. Choose **Clinic Lobby** and click (8, 8) or enter the coordinates. Check the preview for blocked tiles, occupied cells, touch transfers and missing exits.
3. Select **Add to draft**. The missing map error clears. The clinic now has a fixed path in and no fixed return. Use **Drafts & backups** to inspect the diff, undo the change or apply it to a local project.

The picker edits fixed destinations on map event pages and preserves the direction and fade settings. Variable destinations and common events are read-only. The path check follows fixed destinations on all pages and explicit calls to common events, starting at the new game map. Landing checks use the initial event state. Playtest story gates, intentional one-way exits, moving events and plugins in the game.

Use `--transfers` for the full report. The `review_transfers` tool returns up to 40 rows. Pass `next` as the next `offset`. Use `Check project transfers | review_transfers` in a plan. Missing maps, invalid coordinates and malformed destinations block acceptance. Other findings are flagged for review.

## Maps, events and playtesting

![Alternative routes to an event](route.png)

Analyze four tile planes, shadows and regions in MV/MZ. The layout report counts walkable components, dead ends, split regions and upper-layer density by screen third. The experience report covers opening distances, waiting time, long passages of dialogue and duplicate choices.

The event interpreter tracks conditions, choices, switches, variables, items, gold, common events and battle outcomes. The default is three visits, capped at eight visits and 128 traces. Repeated rewards, loops and unresolved commands are listed with their traces.

For an MV project, open **Project checks → Test routes** and select events for independent runs. On Windows, MV tests start local runtime copies. Run only trusted projects. The copies execute the game's scripts and plugins. Each route starts a new game. If an OS error occurs, the game fails to respond or the game state expires, Tsukuru retries once in a fresh copy. A choice or outcome mismatch stops that route. For a project with two reward events, enter the following in **Test routes → Custom routes (JSON)**.

```json
[
  {"steps":[{"mapId":1,"eventId":1,"page":1,"expectedGold":15}]},
  {"steps":[{"mapId":1,"eventId":2,"page":1,"expectedGold":30}]}
]
```

Supply up to eight routes with 1–16 steps each. Use `choiceText` for one option’s exact text or `choices` for an ordered list of nested option labels. In `choices`, numeric indices start at 0 and `-2` means cancel. Use `switchesOn` for required switches and `expectedVariables` for numeric variable values.

Set `expectedPosition` to the map ID, X and Y expected when control returns to the player. This example checks both legs of a round trip.

```json
[{"steps":[
  {"mapId":1,"eventId":151,"expectedPosition":[2,4,5]},
  {"mapId":2,"eventId":1,"expectedPosition":[1,8,6]}
]}]
```

## Battle trials

![The Apprentice against the Mistwood Guard](battle.png)

Open **Studio → Battle & economy**. The one-on-one simulator reads class curves, equipment stats, enemy actions and supported damage formulas. It samples turn order, hit, critical hits and variance, accounting for MP and repeats. Run 10–3000 trials to see the win rate, Wilson interval, timeouts, median and 90th percentile turns, remaining HP and net income. Each trial stops after 60 turns. Status effects, elemental modifiers and custom battle plugins require testing in the game.

## Python 3.12

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -X utf8 rma\server.py --demo
```

Replace `--demo` with a project folder or project file for local checks. The MCP server uses standard input and output. Edits made in an MCP process are held in memory.

```powershell
$py = ".\.venv\Scripts\python.exe"
& $py -X utf8 rma/server.py --demo --ask "How do I get to the Newsstand?" --language en
& $py rma/server.py --demo --audit
& $py rma/server.py --demo --events 1
& $py rma/server.py --demo --transfers
& $py rma/server.py --demo --explore 1 1
& $py rma/server.py --demo --layout 1
& $py rma/server.py --demo --alternatives 1 1
& $py rma/server.py --demo --experience 1
& $py rma/server.py --demo --battle 1 1 --level 5 --trials 500 --seed 42 --price 400
& $py rma/server.py "D:\Games\MyProject" --refs switch 12
& $py rma/server.py "D:\Games\MyProject" --mcp
```

[Build and test](windows.md) · [Project checks](validation.md) · [Design examples and references](design.md) · [Component notices](../rma/THIRD_PARTY_NOTICES.md)

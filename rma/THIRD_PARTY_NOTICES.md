# Third-party notices

The application includes code or reference material under the following licenses. The full licenses are distributed in vendor.

| Component | License |
|---|---|
| [Hugging Face smolagents · final answer checks](https://github.com/huggingface/smolagents/blob/e31bf18292d54d7708759a6b026f88f7cf06b6cc/src/smolagents/agents.py#L591-L620) · adapted the validation sequence to project observations and task goals | [Apache-2.0](vendor/smolagents-LICENSE.txt) |
| [Pydantic AI · output validation](https://github.com/pydantic/pydantic-ai/blob/4d81a9c27e31ff48037cf78c0077e225a358781b/pydantic_ai_slim/pydantic_ai/_output.py#L285-L365) · adapted retry feedback for unresolved checks and current evidence | [MIT](vendor/Pydantic-AI-LICENSE.txt) |
| [OpenAI Agents SDK · tool input and output guardrails](https://github.com/openai/openai-agents-python/blob/9c8584efba4d7831eff264f18b88fd894dc15f38/src/agents/run_internal/tool_execution.py) · adapted validation and rejection flow for project edits | [MIT](vendor/OpenAI-Agents-LICENSE.txt) |
| [LangGraph · chat history validation](https://github.com/langchain-ai/langgraph/blob/b792412387b682fae4e5468f39e197d6bafccd52/libs/prebuilt/langgraph/prebuilt/chat_agent_executor.py) · adapted tool call and result validation per reply | [MIT](vendor/LangGraph-LICENSE.txt) |
| [Agent Sprite Forge](https://github.com/0x0funky/agent-sprite-forge/tree/d8a39eb98e0ce78d101f70b383ac660b5221348b) · adapted grid slicing and stance alignment from [forge_core.py](https://github.com/0x0funky/agent-sprite-forge/blob/d8a39eb98e0ce78d101f70b383ac660b5221348b/shared/forge_core.py), clip loading and atlas interchange from [export_engine.py](https://github.com/0x0funky/agent-sprite-forge/blob/d8a39eb98e0ce78d101f70b383ac660b5221348b/skills/generate2dsprite/scripts/export_engine.py) | [MIT](vendor/Agent-Sprite-Forge-LICENSE.txt) |
| [LangChain tool selection](https://github.com/langchain-ai/langchain/blob/81934f246e3dc226f68f247e7c1b400cf7495d10/libs/langchain_v1/langchain/agents/middleware/tool_selection.py) and [task lists](https://github.com/langchain-ai/langchain/blob/81934f246e3dc226f68f247e7c1b400cf7495d10/libs/langchain_v1/langchain/agents/middleware/todo.py) | [MIT](vendor/LangChain-LICENSE.txt) |
| [OpenHands SDK stuck detector](https://github.com/OpenHands/software-agent-sdk/blob/4e5990987e4da6fad028d9f85552cbc078bc24bd/openhands-sdk/openhands/sdk/conversation/stuck_detector.py) | [MIT](vendor/OpenHands-LICENSE.txt) |
| [CowAgent](https://github.com/zhayujie/CowAgent) | [MIT](vendor/CowAgent-LICENSE.txt) |
| [DeepSeek Harness](https://github.com/deepseek-ai/deepseek-harness) | [MIT](vendor/DeepSeek-LICENSE.txt) |
| [Pi](https://github.com/earendil-works/pi) · adapted [compaction boundaries](https://github.com/earendil-works/pi/blob/295ba95efc37a1096fe9aea1f6ee518447968008/packages/coding-agent/src/core/compaction/compaction.ts) and referred to [turn preparation and steering](https://github.com/earendil-works/pi/blob/295ba95efc37a1096fe9aea1f6ee518447968008/packages/agent/src/agent-loop.ts) | [MIT](vendor/Pi-LICENSE.txt) |
| [RPG Maker MV MCP](https://github.com/Xerolo44/RPG-Maker-MV-MCP) | [MIT](vendor/MV-MCP-LICENSE.txt) |
| [MV CoreScript](https://github.com/rpgtkoolmv/corescript) | [MIT](vendor/MV-Core-LICENSE.txt) |
| [RPG Maker Agent Skills](https://github.com/nightquill/rpgmaker-agent-skills) | [MIT](vendor/nightquill-LICENSE.txt) |

The Windows build uses CPython, aiohttp, cryptography, Pillow, pywin32, psutil, PyInstaller and their dependencies. The embedded licenses directory contains distribution notices.

Qt, PySide6 Essentials and Shiboken use the GNU Lesser General Public License version 3. See [LGPLv3](vendor/lgpl-3.0.txt), [GPLv3](vendor/gpl-3.0.txt) and [component notices](https://doc.qt.io/qtforpython-6/licenses.html). The v0.11.4 Windows build uses unmodified 6.12.1 packages. [Qt sources](https://download.qt.io/archive/qt/6.12/6.12.1/single/) and [Qt for Python sources](https://download.qt.io/official_releases/QtForPython/pyside6/) are available from Qt. For a replacement library, install the compatible wheel in the Python environment and run `python desktop/build.py`. Modification and reverse engineering for debugging those modifications are permitted.

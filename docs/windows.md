# Windows x64

[中文说明](../README.zh-CN.md) · [English](../README.md) · [工程检查](validation.md)

## 运行发行版

在 [Releases](https://github.com/minsaiwaka/tsukuru/releases/latest) 下载 Windows x64 版及同名的 `.sha256` 文件。用 `Get-FileHash` 计算下载文件的 SHA-256，与校验文件的第一列比对。

- **ZIP** 包含主程序、离线识图组件和示例设计稿。完整解压后运行 EXE，保留同级的 `TsukuruVision` 文件夹。
- **EXE** 可以直接运行。已有离线识图组件时，将 EXE 放在 `TsukuruVision` 文件夹旁。

首次启动时创建本地账户。升级前先在旧版完成已暂停的任务，关闭程序并备份工程和 `%LOCALAPPDATA%\Tsukuru`。升级后可使用原账户登录。

## 从源码构建

Windows x64，CPython 3.12。在仓库根目录运行以下命令。

```powershell
py -3.12 -m venv .venv
$py = ".\.venv\Scripts\python.exe"
& $py -m pip install -r requirements.txt
& $py -m pip install pyinstaller
& $py -X utf8 -m unittest discover -s rma/test -v
& $py -X utf8 rma/test/probes.py
& $py -X utf8 rma/test/acceptance.py
& $py -X utf8 desktop/build.py
```

产物为 `desktop\build\native\Tsukuru.exe`。发行构建使用 CPython 3.12、PySide6 Essentials 6.12.1、PyInstaller 6.22.3。运行 `Tsukuru.exe --self-test desktop/screens` 在临时账户中进行自检，结果和截图写到指定目录。

## MV 运行时

默认搜索本机 Steam 库。安装路径可设置 `RMA_MV_HOME`，`RMA_MV_RUNTIME` 可指定测试版 `Game.exe`。新建工程需要 MV 安装目录内的 `NewData`。运行 `python -X utf8 desktop/playtest.py`，测试使用临时空白地图、两名 NPC 和独立进程。运行 `python -X utf8 rma/test/mv_transfers.py`，检查第 151 号事件、跨地图往返和两组错误落点。

## 接口

`python rma/server.py --demo --mcp` 启动标准输入输出服务。每行一个 JSON-RPC 请求。`tools/list` 根据引擎列出工具，`tools/call` 执行检查或在内存中生成草稿。

`python rma/server.py --no-open` 启动回环 HTTP 接口。启动输出中 `#` 后的值作为 `X-Tsukuru` 请求头，登录后用 `X-Tsukuru-Session` 传会话令牌。

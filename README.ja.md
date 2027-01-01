<p align="center">
  <img src="rma/resources/Tsukuru.svg" width="64" height="64" alt="">
</p>
<h1 align="center">Tsukuru</h1>
<p align="center"><strong>RPG Maker のゲーム制作アシスタント</strong></p>

<p align="center">
  <a href="README.md"><img src="https://img.shields.io/badge/English-292f36?style=plastic" alt="English"></a>
  <a href="README.zh-CN.md"><img src="https://img.shields.io/badge/%E7%AE%80%E4%BD%93%E4%B8%AD%E6%96%87-292f36?style=plastic" alt="简体中文"></a>
  <img src="https://img.shields.io/badge/%E6%97%A5%E6%9C%AC%E8%AA%9E-952f32?style=plastic" alt="日本語">
  <a href="README.ko.md"><img src="https://img.shields.io/badge/%ED%95%9C%EA%B5%AD%EC%96%B4-292f36?style=plastic" alt="한국어"></a>
</p>

<p align="center">
  <a href="https://github.com/minsaiwaka/Tsukuru/releases/latest"><img src="https://img.shields.io/badge/%E3%83%80%E3%82%A6%E3%83%B3%E3%83%AD%E3%83%BC%E3%83%89-a33236?style=plastic" alt="ダウンロード"></a>
  <a href="#使い方"><img src="https://img.shields.io/badge/%E4%BD%BF%E3%81%84%E6%96%B9-292f36?style=plastic&amp;logo=readthedocs&amp;logoColor=white" alt="使い方"></a>
  <a href="https://github.com/minsaiwaka/Tsukuru/issues"><img src="https://img.shields.io/badge/%E4%B8%8D%E5%85%B7%E5%90%88%E5%A0%B1%E5%91%8A-292f36?style=plastic" alt="不具合報告"></a>
  <a href="https://github.com/minsaiwaka/Tsukuru/discussions"><img src="https://img.shields.io/badge/%E8%B3%AA%E5%95%8F%E3%83%BB%E7%9B%B8%E8%AB%87-292f36?style=plastic&amp;logo=github&amp;logoColor=white" alt="質問・相談"></a>
  <a href="https://github.com/minsaiwaka/Tsukuru/stargazers"><img src="https://img.shields.io/github/stars/minsaiwaka/Tsukuru?style=plastic&amp;label=Stars&amp;labelColor=292f36&amp;color=535de2" alt="Stars"></a>
  <a href="https://github.com/minsaiwaka/Tsukuru/graphs/contributors"><img src="https://img.shields.io/github/contributors/minsaiwaka/Tsukuru?style=plastic&amp;label=%E8%B2%A2%E7%8C%AE%E8%80%85&amp;labelColor=292f36&amp;color=444c56" alt="貢献者"></a>
</p>

<p align="center">
  <a href="https://github.com/minsaiwaka/tsukuru/releases/download/v1.0.3/Tsukuru-1.0.3-windows-x64.zip"><strong>Windows x64 版（ZIP・推奨）</strong></a> &nbsp;·&nbsp;
  <a href="https://github.com/minsaiwaka/tsukuru/releases/download/v1.0.3/Tsukuru-1.0.3-windows-x64.exe">EXE 単体</a> &nbsp;·&nbsp;
  <a href="https://github.com/minsaiwaka/tsukuru/releases/tag/v1.0.3">v1.0.3</a> &nbsp;·&nbsp;
  <a href="CHANGELOG.ja.md">変更履歴</a><br>
  SHA-256 &nbsp; <a href="https://github.com/minsaiwaka/tsukuru/releases/download/v1.0.3/Tsukuru-1.0.3-windows-x64.zip.sha256">ZIP</a> &nbsp;·&nbsp;
  <a href="https://github.com/minsaiwaka/tsukuru/releases/download/v1.0.3/Tsukuru-1.0.3-windows-x64.exe.sha256">EXE</a>
</p>

![Fogtown Journal](docs/workspace.png)

## 使い方

初めて使う方には ZIP 版がおすすめです。オフラインでの素材識別に使う `TsukuruVision` フォルダーと、画面デザインのサンプル `Cape-Letters.tsui` が入っています。

デモで「How do I get to the Newsstand?」と聞いてみてください。売店までの道順がわかったら、続けて「What does it say?」と聞くと、そこでの台詞も読めます。ローカルアシスタントには英語と中国語で質問できます。NPC を作るときは、立ち位置や初回・再訪時の台詞を下書きで確認できます。

1. ローカルアカウントを作成し、復旧コードを保管します。パスワードは 15 文字以上です。
2. 左下のメニューで **English** を選び、プロジェクト名から **Demo project** を開きます。**Project → Newsstand** で売店への経路を確認できます。**[Project checks → Transfers](docs/transfers.png)** で Old Signpost の移動先を Clinic Lobby の (8, 8) に変更し、**Add to draft** を押すと帰路も確認できます。
3. **Open project** で自分のゲームを開きます。画面の表示言語は英語、簡体字中国語、韓国語です。モデルの回答言語は **Models** で日本語、英語、中国語、韓国語から選べます。

## 対応範囲

| エンジン | プロジェクト | 機能 |
| --- | --- | --- |
| MV | `.rpgproject` | マップ、イベント、データベース、素材、プラグイン、戦闘試算、複製での実機テスト |
| MZ | `.rmmzproject` | マップ、イベント、データベース、素材、プラグイン、戦闘試算 |
| VX Ace | `.rvproj2` | RGSS3 データの読み込み、タイルとイベントの編集 |
| XP | `.rxproj` | RGSS データの読み込み、3 層マップの通行検査、タイルとイベントの編集 |

VX、2003、2000 は今後の対応予定です。ACTION GAME MAKER、RPG MAKER U2U、Pixel Game Maker MV / アクションゲームツクールMV は対象外です。

## 制作とテスト

「Project plan」で目標と検査条件を指定します。各行は段階名、必須ツール、任意の JSON 条件で構成します。

```text
マップ 2 の移動先を検査 | review_events | [{"kind":"valid_transfers","mapId":2}]
マップ 2 の経路と二重報酬 | map_layout route_trials explore_event
```

対象マップと最新版の検査結果を照合します。「Drafts & backups」で差分を確認し、書き込み後にエディターで開き直します。「Project notes」では設定の履歴、競合する候補、別名、フィードバック、テスト結果を管理できます。

イベントの選択肢、条件分岐、スイッチ、変数、所持金と再訪時の報酬を追跡します。上限は 8 回の訪問、128 件の経路記録です。MV の実機テストではゲームのスクリプトも動くため、信頼できるプロジェクトを使用してください。

「Battle & economy」では職業、装備、スキル、敵を指定し、10〜3000 回の一対一の戦闘を試算できます。勝率、95% 区間、ターン数、純収入を比較します。属性、ステート、独自プラグインはエディターで確認してください。

## Python 3.12

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -X utf8 rma\server.py --demo
```

```powershell
$py = ".\.venv\Scripts\python.exe"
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

[ビルド](docs/windows.md) · [プロジェクトの確認](docs/validation.md) · [ライセンス](rma/THIRD_PARTY_NOTICES.md)

## ご意見・不具合の報告

不具合を見つけたら、[Issues](https://github.com/minsaiwaka/Tsukuru/issues) でお知らせください。お使いのツクールのバージョンと、どんな操作で何が起きたかを書いていただけると助かります。使い方の相談や機能のご要望、制作中のゲームの紹介も [Discussions](https://github.com/minsaiwaka/Tsukuru/discussions) でお待ちしています。

ゲーム作りのお役に立てたら、**Star** をいただけるとうれしいです。

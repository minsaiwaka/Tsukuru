<p align="center">
  <img src="rma/resources/Tsukuru.svg" width="64" height="64" alt="">
</p>
<h1 align="center">Tsukuru</h1>
<p align="center"><strong>RPG Maker 게임 제작 도우미</strong></p>

<p align="center">
  <a href="README.md"><img src="https://img.shields.io/badge/English-292f36?style=plastic" alt="English"></a>
  <a href="README.zh-CN.md"><img src="https://img.shields.io/badge/%E7%AE%80%E4%BD%93%E4%B8%AD%E6%96%87-292f36?style=plastic" alt="简体中文"></a>
  <a href="README.ja.md"><img src="https://img.shields.io/badge/%E6%97%A5%E6%9C%AC%E8%AA%9E-292f36?style=plastic" alt="日本語"></a>
  <img src="https://img.shields.io/badge/%ED%95%9C%EA%B5%AD%EC%96%B4-952f32?style=plastic" alt="한국어">
</p>

<p align="center">
  <a href="https://github.com/minsaiwaka/Tsukuru/releases/latest"><img src="https://img.shields.io/badge/%EC%B5%9C%EC%8B%A0%20%EB%B2%84%EC%A0%84%20%EB%B0%9B%EA%B8%B0-a33236?style=plastic" alt="최신 버전 받기"></a>
  <a href="#시작하기"><img src="https://img.shields.io/badge/%EC%8B%9C%EC%9E%91%ED%95%98%EA%B8%B0-292f36?style=plastic&amp;logo=readthedocs&amp;logoColor=white" alt="시작하기"></a>
  <a href="https://github.com/minsaiwaka/Tsukuru/issues"><img src="https://img.shields.io/badge/%EB%B2%84%EA%B7%B8%20%EC%A0%9C%EB%B3%B4-292f36?style=plastic" alt="버그 제보"></a>
  <a href="https://github.com/minsaiwaka/Tsukuru/discussions"><img src="https://img.shields.io/badge/%EC%BB%A4%EB%AE%A4%EB%8B%88%ED%8B%B0-292f36?style=plastic&amp;logo=github&amp;logoColor=white" alt="커뮤니티"></a>
  <a href="https://github.com/minsaiwaka/Tsukuru/stargazers"><img src="https://img.shields.io/github/stars/minsaiwaka/Tsukuru?style=plastic&amp;label=Stars&amp;labelColor=292f36&amp;color=535de2" alt="Stars"></a>
  <a href="https://github.com/minsaiwaka/Tsukuru/graphs/contributors"><img src="https://img.shields.io/github/contributors/minsaiwaka/Tsukuru?style=plastic&amp;label=%EA%B8%B0%EC%97%AC%EC%9E%90&amp;labelColor=292f36&amp;color=444c56" alt="기여자"></a>
</p>

<p align="center">
  <a href="https://github.com/minsaiwaka/tsukuru/releases/download/v1.0.3/Tsukuru-1.0.3-windows-x64.zip"><strong>Windows x64 다운로드 (ZIP 권장)</strong></a> &nbsp;·&nbsp;
  <a href="https://github.com/minsaiwaka/tsukuru/releases/download/v1.0.3/Tsukuru-1.0.3-windows-x64.exe">실행 파일만 받기</a> &nbsp;·&nbsp;
  <a href="https://github.com/minsaiwaka/tsukuru/releases/tag/v1.0.3">v1.0.3</a> &nbsp;·&nbsp;
  <a href="CHANGELOG.ko.md">변경 기록</a><br>
  SHA-256 &nbsp; <a href="https://github.com/minsaiwaka/tsukuru/releases/download/v1.0.3/Tsukuru-1.0.3-windows-x64.zip.sha256">ZIP</a> &nbsp;·&nbsp;
  <a href="https://github.com/minsaiwaka/tsukuru/releases/download/v1.0.3/Tsukuru-1.0.3-windows-x64.exe.sha256">EXE</a>
</p>

![Fogtown Journal](docs/workspace.png)

## 시작하기

처음 쓰신다면 **ZIP**을 받아 압축을 모두 풀고 실행하세요. 오프라인 이미지 분석용 `TsukuruVision` 폴더와 UI 예제 `Cape-Letters.tsui`가 함께 들어 있습니다.

1. 로컬 계정을 만들 때 비밀번호는 15자 이상으로 정하고 복구 코드는 따로 보관하세요.
2. 왼쪽 아래에서 **한국어**를 선택하고 프로젝트 이름을 눌러 **예제 프로젝트**를 여세요. **프로젝트 → 신문 가판대**에서 가판대까지 가는 길을 확인해 보세요. **[프로젝트 점검 → 장소 이동](docs/transfers.png)**에서 낡은 표지판의 목적지를 진료소 로비 (8, 8)로 바꾸고 **초안에 추가**를 누르면 돌아오는 길도 확인할 수 있습니다.
3. **프로젝트 열기**에서 만들고 있는 게임을 여세요. 화면 언어는 한국어, 영어, 중국어 간체를 지원합니다. **모델 설정 → 답변 언어**에서는 한국어, 영어, 중국어, 일본어 중 하나를 고를 수 있습니다.

로컬 도우미는 중국어와 영어 질문을 지원합니다. 예제 프로젝트에서 “How do I get to the Newsstand?”에 이어 “What does it say?”라고 물으면 가판대까지 가는 길과 대사를 차례로 보여 줍니다. NPC의 위치와 첫 방문 및 재방문 대사는 초안에서 검토할 수 있습니다.

## 호환 범위

| 엔진 | 프로젝트 | 기능 |
| --- | --- | --- |
| MV | `.rpgproject` | 맵, 이벤트, 데이터베이스, 리소스, 플러그인, 모의 전투, 복사본 테스트 |
| MZ | `.rmmzproject` | 맵, 이벤트, 데이터베이스, 리소스, 플러그인, 모의 전투 |
| VX Ace | `.rvproj2` | RGSS3 데이터 읽기, 타일과 이벤트 편집 |
| XP | `.rxproj` | RGSS 데이터 읽기, 3개 레이어의 통행 검사, 타일과 이벤트 편집 |

VX, 2003, 2000은 향후 지원 예정입니다. ACTION GAME MAKER, RPG MAKER U2U, Pixel Game Maker MV / アクションゲームツクールMV는 지원 대상에서 제외됩니다.

## 제작과 검증

**제작 계획**에서 목표와 검증 조건을 입력합니다. 한 줄에 단계 이름과 필수 도구를 적고, 필요하면 JSON으로 조건을 덧붙이세요.

```text
맵 2 이동 위치 검사 | review_events | [{"kind":"valid_transfers","mapId":2}]
맵 2 이동 경로 및 중복 보상 | map_layout route_trials explore_event
```

프로젝트의 최신 상태와 대상 맵의 검사 결과를 대조합니다. **초안 및 백업**에서 변경 사항을 확인하고 저장한 뒤 편집기에서 프로젝트를 다시 여세요. **프로젝트 지식 베이스**에서는 설정 이력, 서로 충돌하는 설정 후보, 동의어, 사용자 의견, 테스트 기록을 관리합니다.

이벤트 검사는 선택지, 조건 분기, 스위치, 변수, 소지금, 반복 보상을 추적합니다. 최대 8회 방문, 128개 경로를 기록합니다. MV 복사본은 게임 스크립트를 실행하므로 신뢰할 수 있는 프로젝트만 테스트하세요.

**전투 및 경제**에서 직업, 장비, 기술, 적을 지정해 일대일 전투를 10~3000회 실행합니다. 승률, 95% 구간, 턴 수, 순수입을 비교합니다. 속성, 상태 효과, 별도 플러그인은 편집기에서 확인하세요.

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

[빌드](docs/windows.md) · [프로젝트 점검](docs/validation.md) · [라이선스](rma/THIRD_PARTY_NOTICES.md)

## 의견과 버그 제보

오류를 발견하셨다면 [Issues](https://github.com/minsaiwaka/Tsukuru/issues)에 사용 중인 RPG Maker 버전과 어떤 작업을 하다가 문제가 생겼는지 남겨 주세요. 사용법이 궁금하거나 원하는 기능이 있다면 [Discussions](https://github.com/minsaiwaka/Tsukuru/discussions)에서 이야기해 주세요. 만들고 계신 게임 이야기도 환영합니다.

Tsukuru가 게임 제작에 도움이 됐다면 **Star**를 눌러 주시면 큰 힘이 됩니다.

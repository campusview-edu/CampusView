# CampusView — 학교 업무 현황판

기한 알림, 시간표, 교직원 안내, 정보화기기, CCTV와 학교 지도를 학교 내부망에서 함께 쓰는 오프라인 웹 현황판입니다.

- 설치 없이 동작하는 내장 Python 서버(외부 라이브러리·인터넷 불필요)
- 일반 사용자는 조회, 관리자는 로그인 후 편집. 선택적으로 조회 비밀번호를 걸 수 있고, IP·시리얼은 관리자에게만 보임
- 기한 알림: 마감과 받을 선생님을 정하면 홈 화면과 선생님 PC의 트레이 프로그램(또는 업무데스크 오르빗)이 때맞춰 알림. 수업 교체나 새 시간표로 자기 수업이 바뀐 선생님에게도 알림
- 선생님 PC 등록: 트레이 프로그램에서 관리번호와 위치만 적으면 모델·일련번호·윈도우 버전을 관리대장에 채움
- 체험 학교: 설치하면 먼저 가상 학교를 역할별로 써 보고, 관리자 계정을 만들면 빈 우리 학교에서 시작
- 학교 시작하기: 14단계로 필요한 파일·예시 파일·끝난 정도를 보여 주는 관리자 안내
- 화면 길라잡이: 처음 쓰는 사람에게 실제 화면을 짚어 가며 안내(손님·선생님·관리자별)
- 연수 이수증 취합: 웹과 트레이 프로그램에서 이수증 PDF 제출·현황 확인·미제출 알림, 웹은 파일별 내려받기·트레이 프로그램은 폴더 구조 일괄 내려받기
- 교직원 명렬 출력: 부서별·이름순·연령순·연수용·비상연락망 5종 화면 보기, 인쇄 미리보기·여백/배율 설정, 엑셀 내려받기
- 특별실 예약: 빈 교시·방과 후·토요일·방학 현황판, 매주 반복, 수업과 겹치면 알림
- 기기 고장 접수: 선생님 신고, 담당자 처리, 학교 밖 기사님 페이지(학교 구글 계정, 선택)
- 기기 대여: 날짜와 대수를 정해 빌리고, 돌려줄 날을 알림
- 자료 취합: 전달사항 확인, 투표·희망 순위·이름 없는 조사, 파일·엑셀 표를 걷어 하나로 합치고, 정한 날에 지움
- 당번표: 급식 지도·교문 지도·주번을 고르게 나누고, 선생님끼리 바꾸고, 전날 알림
- 인수인계 장: 업무마다 다음 담당에게 알려 줄 것을 적고, 올해와 다음 업무분장을 견주어 새 담당에게 전달
- 시험 감독 배정: 고르게 나누고 손으로 다듬은 뒤 확정하면 본인에게 알림
- 수업 전 알림: 내 수업 몇 분 전에 PC로 알림(선생님마다 켬)
- 시간표: NEIS 엑셀 가져오기, 날짜별 교체, 학기말 시수 점검, 교육과정 편제표로 시수표 채우기·대조, 시간표 자동 만들기
- 학교 구조도: 건물 지상 1~20층·지하 0~5개 층·최대 100동·연결통로 0~300구간 지원, 3D·입체 3D(보기 전용)·2D 보기(편집은 2D에서만)
- 학교 이름·교표는 「학교 설정」, 학교안내도는 구조도 메뉴에서 등록
- 자료는 설치 폴더의 `runtime\campus.sqlite3`에만 저장(외부 전송 없음)
- 선택 기능: 도면 이미지로 AI 3D 구조도 초안 만들기(OpenAI API 키 필요, 기본 꺼짐)
- 프린터 현황: 위치·모델 관리, 네트워크 자동 찾기(SNMP), [연결하기]로 PC에 프린터 추가
- 정보화기기·보관: 종류·수량·상태·위치·관리번호·도입일자·IP 기록, 변경 이력, 엑셀 일괄 등록, 학교 관리대장 형식으로 내보내기·올리기, 지도 표시(보관 장소는 상자 그림)
- 실 배치도: 실별 선생님 자리 설정, 지도 표시, 이름으로 자리 찾기
- 새 버전 알림: 관리자 화면에 GitHub 최신 릴리스 안내(끌 수 있음, 자동 설치 없음)

## 교내망 전용 서버 이름

관리자는 「학교 설정 › 접속 주소(서버 이름)」에서 IP 대신 쓸 이름(예: `학교현황판.home.arpa`)을 등록할 수 있습니다. 인터넷 공개 기능이 아니며, 그 이름을 서버 PC의 IP에 연결하는 일(교내 DNS 또는 hosts)은 학교 네트워크에서 해야 합니다. 자세한 주의점은 설명서 25번을 보세요.

## 내려받기

선생님들께는 **다운로드 안내 페이지**(GitHub Pages, `https://<계정>.github.io/<저장소>/`) 주소를 알려 주세요.
파일은 [Releases](../../releases/latest)에 있습니다.

| 파일 | 용도 |
|---|---|
| `CampusView-Setup-<버전>-sample.exe` | 설치 마법사(관리자 권한 불필요, 다시 설치해도 자료 유지) |
| `CampusView-<버전>-sample-win-x64.zip` | 압축만 풀어서 쓰는 이동식 패키지 |

공개 배포본은 모든 학교 공통이며 **가상의 샘플 학교** 자료만 들어 있습니다. 설치 뒤 화면에서 학교 이름·교표·안내도·CCTV를 등록합니다.

학교에서 쓰기 전에 [학교 PC 설치 확인 순서표](docs/INSTALL-CHECK.md)를 한 번 따라 해 보세요.

## 저장소 구조

```
app/
  server/server.py     공동 저장 서버(Python 표준 라이브러리만 사용)
  server/limits.py     층·건물·통로 상한 설정(지상 20층, 지하 5층, 최대 100동)
  server/plans.py      도면 보관·학교 이름/로고·AI 구조도 초안 API
  server/devices.py    프린터·정보화기기·자리 API, 네트워크 찾기(SNMP/IPP), 연결 스크립트
  server/updates.py    새 버전 확인(GitHub 최신 릴리스, 하루 한 번)
  server/staff.py      학교 생활 안내: 교직원 마스터·업무분장·가이드·공용 계정·학사일정·교실·체크리스트, 교직원 로그인
  server/newyear.py    새 학년 안내: 받는 사람별 체크리스트, 올해 연수, 아직 없는 안내
  server/features.py   학교별 「사용할 기능」 설정(화면 표시만 정함)
  server/timetable.py  시간표: NEIS 엑셀 가져오기(4가지 모양)·확인·확정, 학교별 시간표 설정, 엑셀 내보내기·표준 목록
  server/swaps.py      날짜별 교체: 요청·수락·승인, 신청서
  server/alerts.py     학사일정 알림 규칙, NEIS 학사일정 가져오기
  server/schoolfeed.py 연결한 오르빗에 보내는 학교 정보·학사일정·급식·학급 시간표
  server/reminders.py  기한 알림과 트레이 프로그램 연결
  server/pcs.py        선생님 PC 등록: 트레이 프로그램이 보낸 PC 정보를 정보화기기에 반영
  server/backups.py    서버 전체 백업(이수증 PDF 포함, 하루 한 번 자동)과 되돌리기
  server/training.py   연수 이수증 제출·취합·마감·감사 기록 API
  server/roster.py     교직원 명렬 5종 정렬·쪽 나눔·엑셀 내보내기·관리자 설정 API
  server/hours.py      학기말 시수 점검
  server/maker.py      시간표 자동 만들기
  tray/                트레이 프로그램(C#, build/build-tray.ps1로 빌드)
  server/vault.py      보호 항목 암호화(표준 라이브러리, 키는 runtime\campus.key에 따로 보관)
  web/                 화면(HTML·JS·CSS), school-ui.js가 학교별 기본 문구를 적용
  web/devices-printer.js  프린터 메뉴·창(원본 화면 파일과 분리)
  web/map3d.js            입체 3D 구조도(WebGL2, 구조도 자료를 읽어 그림)
  web/devices-map.js      지도 표시층, 정보화기기·보관, 관리대장 엑셀, 실 배치도·자리 찾기
  web/access.js           조회 비밀번호 설정·새 버전 알림·조회 끝내기
  web/home.js             홈 화면(통합 검색·기능 타일·일정), 관리 화면, 학교 설정 창, 학교별 「사용할 기능」
  web/ui.js, ui.css       화면 틀(메뉴 묶음·기능 화면)과 화면 규약(docs/UI-GUIDE.md)
  web/reminders.js, hours.js, maker.js  기한 알림, 시수 점검, 시간표 만들기 화면
  web/grants.js, server/grants.py  권한(부장교사·부서·직위·개인)
  web/guide.js            화면 길라잡이(손님·선생님·관리자별)
  web/staff.js            학교 생활 안내 창, 교직원 로그인, 자리의 교직원 카드
  web/timetable.js        시간표 창(내 시간표·교사·학급·교실·전체판·관리), 학교 설정의 시간표 칸
  web/lock.html, lock.js  조회 비밀번호 입력 화면
  tools/backup.py, restore.py  서버 전체 백업·되돌리기(암호화 키는 포함하지 않음)
  tools/key-export.py, key-import.py  암호화 키를 설치 폴더 밖에 보관·복원
  launchers/           00~05 실행 파일, INSTALL-KO.txt, MANUAL-KO.html(사용설명서)
schools/
  sample/              공개 샘플 학교(가상 자료) — 공통 설치파일에 들어감
  <학교>/              실제 학교 자료 — .gitignore로 저장소에서 제외
build/
  build.ps1            패키지·ZIP·setup.exe 빌드
  installer.iss        Inno Setup 설치 마법사 정의
  python.json          내장 Python 버전·다운로드 주소·SHA256
tests/                 자동 테스트(python -X utf8 tests/run_all.py, 가상 샘플 학교만 사용)
docs/                  GitHub Pages 다운로드 안내 페이지·사용설명서
.github/workflows/release.yml   태그를 올리면 Release 자동 생성
```

## 함께 개발하기

[CONTRIBUTING.md](CONTRIBUTING.md)를 참고하세요. 요약하면 `main`에 직접 올리지 않고, 브랜치 → Pull Request → 서로 확인 후 합치기입니다.

## 학교별 설치파일이 따로 필요할 때 (선택)

보통은 공통 설치파일로 충분합니다. 학교 자료를 미리 넣은 설치파일이 필요하면 `schools/sample`을 `schools/<학교영문약칭>`으로 복사해 바꾼 뒤 로컬에서 빌드합니다.

| 파일 | 내용 |
|---|---|
| `school.js` | 학교명·약칭·기준일·안내 문구·층별 기본 실 이름(`rooms`) |
| `seed.json` | 최초 구조도·CCTV 목록(서버 첫 실행 시 DB에 들어감) |
| `data.js` | 원본 CCTV 목록(상세 화면의 “원본 정보” 표시용) |
| `school-logo.png` | 교표 |
| `school-plan.png` | 학교안내도 |
| `seed-assets.json` (선택) | 도면 파일·학교 이름/로고를 DB에 미리 넣을 때 |

### 샘플 프리셋 3종

`schools/sample/presets/` 아래에 구조가 다른 가상 학교 3종이 들어 있습니다. 각 폴더에 `seed.json`·`school.js`·`data.js`가 있고, `schools/sample` 바로 아래 파일은 `a`와 같습니다.

| 폴더 | 구조 | 실 수 |
|---|---|---|
| `presets/a` | 단일동 복도 양측형 3층 | 24 |
| `presets/b` | 본관 + 별동(연결통로 1) | 16 |
| `presets/c` | 소규모 단층 | 7 |

사용법: `schools/sample`을 `schools/<학교영문약칭>`으로 복사하고, 원하는 프리셋의 파일 3개를 그 폴더에 덮어쓴 뒤 `.\build\build.ps1 -School <학교영문약칭>`으로 빌드합니다. 이미지(`school-logo.png`, `school-plan.png`)는 복사본에 들어 있는 것을 학교 것으로 바꿉니다. 건물 수·층수·통로는 모두 `seed.json`의 `structure` 데이터이므로 코드를 고칠 필요가 없습니다.

> ⚠️ 실제 학교 폴더는 `.gitignore`로 커밋되지 않습니다. CCTV 위치는 보안 정보이므로 **공개 저장소에 올리지 마세요.**

## 직접 빌드하기 (Windows)

```powershell
# 공통(샘플) 설치파일, 서버 기동 시험 포함
.\build\build.ps1 -Test

# 학교 자료를 넣은 설치파일(로컬 전용)
.\build\build.ps1 -School <학교폴더> -Version 1.2.5 -Test
```

- 결과물은 `out\`에 생깁니다.
- 처음 빌드할 때 python.org에서 내장 Python을 내려받고 SHA256을 검사합니다(`.cache\`에 보관).
- `setup.exe`를 만들려면 [Inno Setup 6](https://jrsoftware.org/isinfo.php)이 있어야 합니다. 없으면 ZIP만 만듭니다.

## 새 버전 배포

1. `CHANGELOG.md`에 바뀐 점을 적고 PR로 합칩니다.
2. 태그를 올립니다.

```powershell
git tag v1.2.5
git push origin v1.2.5
```

GitHub Actions가 Windows에서 빌드·시험한 뒤 Releases에 `setup.exe`와 ZIP을 올립니다. 다운로드 안내 페이지는 자동으로 최신 파일을 가리킵니다.

## 참고

- 예전 백업 JSON을 읽기 위한 호환용 식별자(`geoje-jungang-v2`, 브라우저 저장 키 `geoje-jungang-cctv-v2`)가 코드에 남아 있습니다. 특정 학교와는 무관하며, 값을 바꾸면 옛 백업을 읽지 못하므로 그대로 둡니다.
- 설치파일은 코드 서명이 없어 SmartScreen 경고가 나올 수 있습니다.
- AI 기능의 API 키는 `runtime\*.openai-key`에 저장되며 저장소에 올라가지 않습니다.

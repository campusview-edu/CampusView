# 함께 개발하는 방법

## 역할

| 분야 | 담당 |
|---|---|
| CCTV·구조도·3D·AI 초안 | 원작자 |
| 프린터·정보화기기 | 공동 개발자 |

새 기기 종류는 가능한 한 별도 파일(예: `app/web/devices-printer.js`, `app/server/devices.py`)로 나눠서, 두 사람이 같은 파일을 동시에 고치는 일을 줄입니다.

## 작업 순서

1. 최신 `main`을 받습니다: `git switch main` → `git pull`
2. 브랜치를 만듭니다: `git switch -c feature/printers`
3. 작업하고 로컬에서 시험합니다: `.\build\build.ps1 -Test -NoInstaller`
4. 커밋하고 올립니다: `git push -u origin feature/printers`
5. GitHub에서 **Pull Request**를 만들고 상대방에게 리뷰를 요청합니다.
6. 자동 빌드(Actions)가 통과하고 상대방이 승인하면 합칩니다.

## 지킬 것

- 실제 학교 자료(CCTV 목록·도면·내부 IP·계정·API 키)는 커밋하지 않습니다. 시험은 `schools/sample`로 합니다.
- 서버는 Python 표준 라이브러리만 씁니다(학교 PC에 설치 없이 실행되도록).
- 화면 자원은 외부 CDN 없이 패키지 안에 둡니다(폐쇄망 대응).
- 새 정적 파일을 추가하면 `app/server/server.py`의 허용 목록(`allowed`)에도 넣습니다.
- 바뀐 점은 `CHANGELOG.md`에 적습니다.

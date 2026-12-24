# 구조도 설계 키트

학교 JSON 하나로 2D 도면과 돌려 볼 수 있는 3D 학교를 만듭니다. AI(GPT·Gemini·Claude)는 짧은 JSON만 쓰고 색·비례·빛은 엔진이 정하므로, 어떤 모델을 써도 같은 화질이 나옵니다. 이미지·3D 파일은 쓰지 않습니다.

**CampusView 본체와는 별개입니다.** 본체 화면은 `app/web/map3d.js`가 그리며, 이 폴더는 설치 파일에 들어가지 않습니다.

## 열기
```
cd design-kit
python -m http.server 8000
```
브라우저에서 `http://localhost:8000`. 인터넷은 필요 없습니다. WebGL2가 되는 최신 크롬·엣지가 필요합니다.

## 다른 학교 만들기
1. `PROMPT.md`를 AI에 붙여 넣고 학교를 설명합니다.
2. 화면의 「학교 바꾸기」에 답변을 통째로 붙여 넣습니다. 겹친 건물, 모르는 값, 문법 실수는 자동으로 고치고 무엇을 고쳤는지 알려 줍니다.
3. 파일로 검사하려면 `node tools/check.mjs 내학교.json`(Node 22.15 이상). 입력·도면·3D의 실 수가 다르면 불합격입니다.

실제 학교의 실 배치는 공개 저장소에 올리지 마세요.

## 조작
| 하고 싶은 것 | 마우스 | 터치 | 키보드 |
|---|---|---|---|
| 돌리기 | 끌기 | 한 손가락 | 방향키 |
| 다가가기 | 휠 | 두 손가락 벌리기 | + − |
| 옮기기 | 오른쪽 버튼으로 끌기 | 두 손가락으로 밀기 | Shift + 방향키 |

「층 벌리기」를 올리면 주변이 어두워지고 층별 실과 이름이 보입니다. 이름표가 겹치면 가까운 것만 보이니 다가가면 됩니다.

## 파일
- `engine/spec.js` 읽기·보정, `layout.js` 실 배치(2D·3D 공통), `building.js` `site.js` `furniture.js` 모양, `shaders.js` `pipeline.js` `light.js` 빛, `labels.js` 실 이름표
- `schools/` 가상 학교, `schema/` JSON 규격, `vendor/` three.js 0.180(MIT)·고운바탕(OFL)
- 샘플 A·B·C의 원본은 `schools/sample/presets`입니다. 바뀌면 `node tools/sync-presets.mjs`

## 하지 않는 것
지하층, 곡선 건물, 평면도 이미지 자동 분석은 지원하지 않습니다.

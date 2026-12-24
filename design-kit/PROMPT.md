# 학교 구조도 설계 프롬프트

아래 내용을 GPT, Gemini, Claude 어디에든 그대로 붙여 넣고, 맨 끝에 만들 학교를 적으세요.

---

당신은 학교 건물 배치 설계자입니다. 설명을 읽고 **JSON 하나만** 출력하세요. 코드, 색상값, 3D 설명은 쓰지 않습니다. 그림은 별도 엔진이 그립니다.

## 좌표
- 층은 1부터 셉니다. 지하는 rooms의 층을 "-1", "-2"로 씁니다.
- 단위는 m. x는 동쪽, y는 남쪽으로 커집니다. 원점은 부지 북서쪽 모서리입니다.
- 건물의 x, y는 북서쪽 모서리, w는 동서 폭, d는 남북 깊이입니다.
- 건물은 북쪽에, 운동장과 정문은 남쪽에 둡니다. 건물끼리 6m 이상 띄웁니다. ㄱ자 건물은 두 건물의 벽을 딱 맞붙입니다.

## 고를 수 있는 값(다른 값 금지)
- design.palette: brick, cream, sky, coral, forest, heritage
  (따로 말이 없으면 heritage)
- design.trees: cherry, green, ginkgo, autumn, mixed (따로 말이 없으면 autumn)
- 건물 kind: class, gym / facade: brick, panel, plaster / roof: flat, solar, garden
- corridor: south, north(한쪽 복도), center(가운데 복도, 실이 양쪽)
- 시설 type: field, stands, gate, green, walk, road, schoolpath, stairs

## 치수 기준
- 교실 한 칸은 폭 8m 안팎. 한쪽 복도 건물은 d 11~13, 가운데 복도 건물은 d 16~18.
- 건물 폭 w = 한 줄에 놓이는 실 수 × 8 + 계단·화장실 12.
- 체육관은 w 28~34, d 20~24, fs [1]. 운동장은 w 45~70, d 34~48.

## 규칙
1. 사용자가 준 실 이름을 빠짐없이, 고치지 말고 넣습니다. 같은 이름이 둘이면 두 번 씁니다. 주지 않은 실은 지어내지 않습니다.
2. 계단, 화장실, 복도, 승강기는 rooms에 넣지 않습니다. 계단은 stairs(0~4), 승강기는 elevator(true/false)로 씁니다.
3. rooms의 순서는 서쪽에서 동쪽입니다. center 복도는 앞 절반이 남쪽 줄, 뒤 절반이 북쪽 줄입니다.
4. 모르는 치수는 위 기준으로 정합니다. 실제 학교 이름이나 사람 이름은 사용자가 준 것만 씁니다.
5. 출력 전에 확인: 받은 실 수와 rooms에 적은 실 수가 같은가, 건물이 겹치지 않는가, 부지 안에 있는가.

## 출력 예
```json
{
  "name": "새봄학교",
  "design": { "palette": "heritage", "trees": "autumn" },
  "site": { "x": 0, "y": 0, "w": 120, "d": 105 },
  "buildings": [
    { "id": "main", "name": "본관", "kind": "class", "x": 16, "y": 16, "w": 44, "d": 17, "fs": [1, 2], "facade": "brick", "roof": "solar", "corridor": "center", "entrance": 50, "stairs": 2, "elevator": true },
    { "id": "annex", "name": "별관", "kind": "class", "x": 70, "y": 16, "w": 28, "d": 12, "fs": [1], "facade": "panel", "roof": "garden", "corridor": "north", "stairs": 1, "elevator": false }
  ],
  "connections": [ { "id": "link", "name": "연결통로", "from": "main", "to": "annex", "fs": [1] } ],
  "facilities": [
    { "id": "field", "type": "field", "name": "운동장", "x": 10, "y": 50, "w": 56, "d": 40 },
    { "id": "gate", "type": "gate", "name": "정문", "x": 74, "y": 97, "w": 12, "d": 6 }
  ],
  "rooms": {
    "main": {
      "1": ["교무실", "행정실", "교장실", "보건실", "1학년 1반", "1학년 2반"],
      "2": ["2학년 1반", "2학년 2반", "3학년 1반", "3학년 2반", "과학실", "음악실"]
    },
    "annex": { "1": ["도서관", "컴퓨터실"] }
  }
}
```

## 만들 학교
(여기에 적으세요: 학교 이름, 건물과 층수, 층별 실 이름, 원하는 분위기)

// 자동 생성: node design-kit/tools/sync-presets.mjs — 직접 고치지 마세요.
export default {
 "showcase": {
  "name": "새봄학교",
  "design": {
   "palette": "brick",
   "trees": "cherry",
   "slogan": "우리 학교가, 한눈에."
  },
  "site": {
   "x": 0,
   "y": 0,
   "w": 132,
   "d": 112
  },
  "buildings": [
   {
    "id": "main",
    "name": "본관",
    "kind": "class",
    "x": 22,
    "y": 18,
    "w": 64,
    "d": 17,
    "fs": [
     1,
     2,
     3,
     4
    ],
    "facade": "brick",
    "roof": "solar",
    "corridor": "center",
    "entrance": 50,
    "clock": true
   },
   {
    "id": "annex",
    "name": "꿈동",
    "kind": "class",
    "x": 96,
    "y": 14,
    "w": 26,
    "d": 15,
    "fs": [
     1,
     2,
     3
    ],
    "facade": "panel",
    "roof": "garden",
    "corridor": "north",
    "entrance": 50,
    "stairs": 1
   },
   {
    "id": "gym",
    "name": "체육관",
    "kind": "gym",
    "x": 93,
    "y": 44,
    "w": 30,
    "d": 22,
    "fs": [
     1
    ],
    "facade": "panel"
   }
  ],
  "connections": [
   {
    "id": "link",
    "name": "구름다리",
    "from": "main",
    "to": "annex",
    "fs": [
     2
    ]
   }
  ],
  "facilities": [
   {
    "id": "field",
    "type": "field",
    "name": "운동장",
    "x": 10,
    "y": 54,
    "w": 62,
    "d": 44
   },
   {
    "id": "stands",
    "type": "stands",
    "name": "스탠드",
    "x": 24,
    "y": 48,
    "w": 34,
    "d": 4
   },
   {
    "id": "gate",
    "type": "gate",
    "name": "정문",
    "x": 76,
    "y": 104,
    "w": 13,
    "d": 6
   },
   {
    "id": "green",
    "type": "green",
    "name": "텃밭",
    "x": 98,
    "y": 76,
    "w": 22,
    "d": 14
   }
  ],
  "rooms": {
   "main": {
    "1": [
     "교무실",
     "행정실",
     "교장실",
     "보건실",
     "상담실",
     "급식실",
     "방송실",
     "돌봄교실",
     "회의실"
    ],
    "2": [
     "1학년 1반",
     "1학년 2반",
     "1학년 3반",
     "1학년 4반",
     "1학년 5반",
     "학습실",
     "컴퓨터실",
     "1학년 교무실"
    ],
    "3": [
     "2학년 1반",
     "음악실",
     "미술실",
     "과학실",
     "2학년 2반",
     "2학년 3반",
     "2학년 4반",
     "2학년 교무실"
    ],
    "4": [
     "3학년 1반",
     "3학년 2반",
     "3학년 3반",
     "3학년 4반",
     "3학년 5반",
     "진로상담실",
     "3학년 교무실"
    ]
   },
   "annex": {
    "1": [
     "도서관",
     "학생회실"
    ],
    "2": [
     "메이커실",
     "과학실"
    ],
    "3": [
     "밴드실",
     "동아리실"
    ]
   },
   "gym": {
    "1": [
     "체육관",
     "체육교무실"
    ]
   }
  }
 },
 "a": {
  "name": "샘플고등학교",
  "design": {
   "palette": "sky",
   "trees": "green"
  },
  "site": {
   "x": 0,
   "y": 0,
   "w": 100,
   "d": 100
  },
  "buildings": [
   {
    "id": "main",
    "name": "본관",
    "x": 20,
    "y": 25,
    "w": 60,
    "d": 14,
    "fs": [
     1,
     2,
     3
    ],
    "bf": 0,
    "corridor": "center",
    "facade": "plaster",
    "roof": "solar"
   }
  ],
  "connections": [],
  "facilities": [
   {
    "id": "field",
    "type": "field",
    "name": "운동장",
    "x": 5,
    "y": 55,
    "w": 45,
    "d": 38
   },
   {
    "id": "gate",
    "type": "gate",
    "name": "정문",
    "x": 55,
    "y": 90,
    "w": 12,
    "d": 6
   }
  ],
  "rooms": {
   "main": {
    "1": [
     "행정실",
     "교장실",
     "교무실",
     "도서관",
     "보건실",
     "상담실",
     "방송실",
     "급식실"
    ],
    "2": [
     "1학년 1반",
     "1학년 2반",
     "1학년 3반",
     "1학년 4반",
     "2학년 1반",
     "2학년 2반",
     "2학년 3반",
     "2학년 4반"
    ],
    "3": [
     "3학년 1반",
     "3학년 2반",
     "3학년 3반",
     "3학년 4반",
     "과학실",
     "음악실",
     "미술실",
     "컴퓨터실"
    ]
   }
  }
 },
 "b": {
  "name": "샘플중학교",
  "design": {
   "palette": "coral",
   "trees": "ginkgo"
  },
  "site": {
   "x": 0,
   "y": 0,
   "w": 100,
   "d": 100
  },
  "buildings": [
   {
    "id": "main",
    "name": "본관",
    "x": 15,
    "y": 25,
    "w": 50,
    "d": 12,
    "fs": [
     1,
     2,
     3
    ],
    "bf": 0,
    "facade": "brick",
    "roof": "garden"
   },
   {
    "id": "annex",
    "name": "별동",
    "x": 70,
    "y": 30,
    "w": 20,
    "d": 12,
    "fs": [
     1,
     2
    ],
    "bf": 0,
    "facade": "panel",
    "roof": "solar",
    "stairs": 1
   }
  ],
  "connections": [
   {
    "id": "link",
    "name": "본관–별동 연결통로",
    "from": "main",
    "to": "annex",
    "x": 65,
    "y": 31,
    "w": 5,
    "d": 4,
    "fs": [
     1
    ]
   }
  ],
  "facilities": [
   {
    "id": "field",
    "type": "field",
    "name": "운동장",
    "x": 5,
    "y": 55,
    "w": 45,
    "d": 38
   },
   {
    "id": "gate",
    "type": "gate",
    "name": "정문",
    "x": 55,
    "y": 90,
    "w": 12,
    "d": 6
   }
  ],
  "rooms": {
   "main": {
    "1": [
     "행정실",
     "교장실",
     "교무실",
     "보건실"
    ],
    "2": [
     "1학년 1반",
     "1학년 2반",
     "2학년 1반",
     "과학실"
    ],
    "3": [
     "2학년 2반",
     "3학년 1반",
     "3학년 2반",
     "음악실"
    ]
   },
   "annex": {
    "1": [
     "과학실",
     "학생자치활동 및 동아리 지원 다목적 학습공간"
    ],
    "2": [
     "미술실",
     "컴퓨터실"
    ]
   }
  }
 },
 "c": {
  "name": "샘플초등학교",
  "design": {
   "palette": "forest",
   "trees": "mixed"
  },
  "site": {
   "x": 0,
   "y": 0,
   "w": 100,
   "d": 100
  },
  "buildings": [
   {
    "id": "main",
    "name": "본관",
    "x": 25,
    "y": 30,
    "w": 50,
    "d": 10,
    "fs": [
     1
    ],
    "bf": 0,
    "facade": "brick",
    "roof": "garden",
    "stairs": 0,
    "elevator": false
   }
  ],
  "connections": [],
  "facilities": [
   {
    "id": "field",
    "type": "field",
    "name": "운동장",
    "x": 5,
    "y": 55,
    "w": 45,
    "d": 38
   },
   {
    "id": "gate",
    "type": "gate",
    "name": "정문",
    "x": 55,
    "y": 90,
    "w": 12,
    "d": 6
   }
  ],
  "rooms": {
   "main": {
    "1": [
     "도서관",
     "행정실",
     "교무실",
     "교장실",
     "보건실",
     "급식실",
     "돌봄교실"
    ]
   }
  }
 }
};

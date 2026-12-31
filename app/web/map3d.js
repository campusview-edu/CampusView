'use strict';
// 입체 3D 구조도: 외부 라이브러리 없이 WebGL2로 그립니다. 자료는 기존 구조도(BLDGS·CONNS·SITE·FACILITIES·INTERIORS·cameras)를 그대로 읽고,
// 지도 한 칸을 1m로 봅니다(x 동쪽, y 위, z 남쪽). 층 높이 3.6m.
// 지도의 첫 화면입니다. 구조 편집(app.js) 중에는 클릭한 건물·벽을 알려주고 고른 곳을 표시합니다. 위치·크기·실 편집은 2D에서 합니다.
// 실 배치도에서 놓은 가구(devices-map.js가 읽는 /api/devices/furniture)와 장비 배지를 함께 그리고,
// 교실·교무실·복도 바닥과 벽에는 app/web/props/textures의 무늬를 입힙니다. 그림을 못 읽으면 단색으로 그립니다.
window.Map3D = (() => {
  const FH = 3.6, WALL = 0.3;
  const rgb = h => [1, 3, 5].map(i => parseInt(h.slice(i, i + 2), 16) / 255);
  const C = Object.fromEntries(Object.entries({ wall: '#efe7da', wallIn: '#f6f1e8', slab: '#b9b3a8', glass: '#6f93b5', frame: '#f8fafc', roof: '#46566b', desk: '#d9a566', chair: '#6b7f97',
    metal: '#8b98a8', dark: '#27313f', white: '#f7f8fa', board: '#3f6b57', grass: '#a3c285', soil: '#a58a6c', trunk: '#8a6a4b', bench: '#a9794c', leaf: '#6f9e5a', leaf2: '#88b36d', stand: '#cbd3dd',
    base: '#cfc8bb', trim: '#ece2d0', stone: '#a89b88', paver: '#b9a68a', curb: '#cfc4b0', asphalt: '#7b7f89', seat: '#5f8f9e', metalRoof: '#9aa196', soil2: '#8d6b4c', track: '#96442f', lawn: '#7fae5b', lawn2: '#8fbc68', sand: '#e6cfa0', line: '#fbfaf2', court: '#5f93a8', shrub: '#5f9a4a', shrub2: '#9ac45f', conn: '#a9cbe8', pole: '#e5e9ef' }).map(([k, v]) => [k, rgb(v)]));
  const ROOT = () => document.getElementById('stage3d');
  let picker = null, placing = null, marks = null, needFit = false, auto = false, focus = null, seen = '', watcher = null;
  let gl, cv, labels, main, depth, shadowTex, shadowFb, texArr, fine = null, lite = null, depthCut = null, shadowSeen = null, ok = null, active = false, dirty = true, raf = 0, sig = '', parts = [], ground = null, groundKey = '', VP = null, cones = null, markers = [], cutFloor = null;
  const view = { cut: false, explode: 0, yaw: -0.5, pitch: 0.55, dist: 150, tx: 50, ty: 0, tz: 50 };
  const EXPLODE_MAX = 3, EXPLODE_STEP = 4;
  // 화면 품질: 'high'(부드러운 그림자·벽돌·유리·음영) 또는 'low'(예전 모습, 빠름). 이 PC의 브라우저에만 기억합니다.
  const QUALITY_KEY = 'campusview-map-quality', SHADOW = { high: 4096, low: 2048 }, MAX_RATIO = { high: 2, low: 1 };
  const savedQuality = () => { try { const v = localStorage.getItem(QUALITY_KEY); return v === 'high' || v === 'low' ? v : null; } catch { return null; } };
  let quality = savedQuality() || 'high', chosen = savedQuality() !== null;
  // 돌리는 동안 느리면 해상도를 낮추고(moving) 멈추면 원래대로 한 번 더 그립니다. pace는 이어서 그린 화면 사이 시간의 평균(ms)입니다.
  let moving = 1, pace = 16, drawnAt = 0, lowRes = false;

  // 꼭짓점 하나 = 위치3·법선3·색3·무늬 좌표2·무늬 번호1(-1이면 무늬 없음, 100 이상이면 투명한 곳을 뚫는 바닥 그림).
  const STRIDE = 12, Z4 = [[0, 0], [0, 0], [0, 0], [0, 0]], NOTEX = {};
  class Geo {
    constructor() { this.a = []; }
    tri(p, q, r, c, L = -1, uv = Z4) { const u = [q[0] - p[0], q[1] - p[1], q[2] - p[2]], v = [r[0] - p[0], r[1] - p[1], r[2] - p[2]]; let n = [u[1] * v[2] - u[2] * v[1], u[2] * v[0] - u[0] * v[2], u[0] * v[1] - u[1] * v[0]]; const l = Math.hypot(...n) || 1; n = n.map(x => x / l); [p, q, r].forEach((t, k) => this.a.push(...t, ...n, ...c, uv[k][0], uv[k][1], L)); }
    quad(p, q, r, s, c, L = -1, uv = Z4) { this.tri(p, q, r, c, L, [uv[0], uv[1], uv[2]]); this.tri(p, r, s, c, L, [uv[0], uv[2], uv[3]]); }
    // t: 면마다 무늬 번호(top·s·n·e·w, side는 네 옆면). k가 있으면 k m마다 되풀이하는 바닥·벽 무늬, 없으면 면 하나에 그림 하나(uv로 그림의 일부만).
    box(x, y, z, w, h, d, c, t = NOTEX) {
      const l = x - w / 2, r = x + w / 2, n = z - d / 2, s = z + d / 2, tp = y + h, k = t.k, U = t.uv || [0, 0, 1, 1];
      const face = (key, pts) => {
        const L = t[key] ?? (key === 'top' || key === 'bot' ? undefined : t.side) ?? -1;
        const uv = L < 0 && !t.uv ? Z4 : pts.map(([X, Y, Z]) => k ? (key === 'top' || key === 'bot' ? [X / k, Z / k] : key === 's' || key === 'n' ? [X / k, -Y / k] : [Z / k, -Y / k])
          : key === 'top' || key === 'bot' ? [U[0] + (U[2] - U[0]) * (X - l) / w, U[1] + (U[3] - U[1]) * (Z - n) / d]
            : [U[0] * !k * (L < 0) + (key === 's' ? (X - l) / w : key === 'n' ? (r - X) / w : key === 'e' ? (s - Z) / d : (Z - n) / d), 1 - (Y - y) / h]);
        this.quad(...pts, c, L, uv);
      };
      face('bot', [[l, y, s], [l, y, n], [r, y, n], [r, y, s]]); face('top', [[l, tp, s], [r, tp, s], [r, tp, n], [l, tp, n]]);
      face('s', [[l, y, s], [r, y, s], [r, tp, s], [l, tp, s]]); face('e', [[r, y, s], [r, y, n], [r, tp, n], [r, tp, s]]);
      face('n', [[r, y, n], [l, y, n], [l, tp, n], [r, tp, n]]); face('w', [[l, y, n], [l, y, s], [l, tp, s], [l, tp, n]]);
      return this;
    }
    // 둥근 기둥(16각). 윗면에 그림을 입히면 사각 그림의 uv 범위 안에서 원 모양으로 잘라 씁니다.
    cyl(x, y, z, rx, rz, h, c, t = NOTEX) {
      const N = 16, tp = y + h, U = t.uv || [0, 0, 1, 1], L = t.top ?? -1, P = (i, Y) => { const a = i / N * 6.2832; return [x + rx * Math.cos(a), Y, z + rz * Math.sin(a)]; };
      const tuv = ([X, , Z]) => L < 0 ? [0, 0] : [U[0] + (U[2] - U[0]) * (X - x + rx) / (2 * rx), U[1] + (U[3] - U[1]) * (Z - z + rz) / (2 * rz)];
      for (let i = 0; i < N; i++) {
        const a = P(i, y), b = P(i + 1, y), at = P(i, tp), bt = P(i + 1, tp), m = [x, tp, z];
        this.quad(b, a, at, bt, c);
        this.tri(m, bt, at, c, L, [tuv(m), tuv(bt), tuv(at)]);
      }
      return this;
    }
    ball(x, y, z, r, c) { const N = 8, M = 5, P = (i, j) => { const a = i / N * 6.283, b = j / M * 3.1416; return [x + r * Math.sin(b) * Math.cos(a), y + r * .92 * Math.cos(b), z + r * Math.sin(b) * Math.sin(a)]; }; for (let i = 0; i < N; i++) for (let j = 0; j < M; j++) this.quad(P(i, j), P(i + 1, j), P(i + 1, j + 1), P(i, j + 1), c); }
    // 고품질 나무: 둥근 잎 덩어리 여러 개(부드러운 법선, 울퉁불퉁한 겉면).
    crown(x, y, z, r, seed) {
      const rnd = k => { const v = Math.sin(seed * 12.9898 + k * 78.233) * 43758.5453; return v - Math.floor(v); }, N = 12, M = 8, hue = rnd(99) * .5;
      for (let q = 0; q < 7; q++) {
        const a = q * 2.4 + seed, e = q ? .62 : 0, R = r * (q ? .52 + rnd(q) * .2 : .86), ox = x + Math.cos(a) * r * e, oy = y + (q ? (rnd(q + 20) - .3) * r * .9 : 0), oz = z + Math.sin(a) * r * e, m = Math.min(1, hue + rnd(q + 40) * .5), c = C.leaf.map((v, i) => v + (C.leaf2[i] - v) * m);
        const P = (i, j) => { const u = i % N / N * 6.2832, w = j / M * 3.1416, n = [Math.sin(w) * Math.cos(u), Math.cos(w), Math.sin(w) * Math.sin(u)], k = R * (1 + .08 * Math.sin(n[0] * 9 + q) * Math.sin(n[1] * 8 + seed) * Math.cos(n[2] * 9)); return [ox + n[0] * k, oy + n[1] * k * .9, oz + n[2] * k, ...n, ...c, 0, 0, MAT.leaf - 1]; };
        for (let i = 0; i < N; i++) for (let j = 0; j < M; j++) { const p = P(i, j), b = P(i + 1, j), d = P(i + 1, j + 1), f = P(i, j + 1); this.a.push(...p, ...b, ...d, ...p, ...d, ...f); }
      }
      return this;
    }
    // 본(틀)으로 만든 나무를 크기·방향·밝기만 바꿔 찍습니다.
    stamp(v, x, y, z, k, turn, tone) {
      const co = Math.cos(turn), si = Math.sin(turn);
      for (let i = 0; i < v.length; i += STRIDE) this.a.push(x + (v[i] * co - v[i + 2] * si) * k, y + v[i + 1] * k, z + (v[i] * si + v[i + 2] * co) * k, v[i + 3] * co - v[i + 5] * si, v[i + 4], v[i + 3] * si + v[i + 5] * co, v[i + 6] * tone, v[i + 7] * tone, v[i + 8] * tone, v[i + 9], v[i + 10], v[i + 11]);
      return this;
    }
    // 모서리가 둥근 띠(트랙·차선·잔디). r0 = 바깥 반지름, inset 만큼 안쪽까지 채웁니다. inset이 없으면 속까지 채웁니다.
    ring(x, z, w, d, r, y, inset, c, t = -1) {
      const N = 12, pts = []; for (let q = 0; q < 4; q++) for (let i = 0; i <= N; i++) { const a = (q + i / N) * Math.PI / 2, sx = q === 0 || q === 3 ? 1 : -1, sz = q < 2 ? 1 : -1; pts.push([sx, sz, Math.cos(a), Math.sin(a)]); }
      const P = ([sx, sz, ca, sa], e) => { const R = Math.max(0, r - e), o = Math.max(0, e - r); return [x + sx * (w / 2 - r - o) + ca * R, y, z + sz * (d / 2 - r - o) + sa * R]; };
      for (let i = 0; i < pts.length; i++) { const p = pts[i], q = pts[(i + 1) % pts.length]; if (inset === undefined) this.tri([x, y, z], P(q, 0), P(p, 0), c, t); else this.quad(P(p, inset), P(q, inset), P(q, 0), P(p, 0), c, t); }
      return this;
    }
    // 가구처럼 제자리에서 만든 모양을 돌려(0·90·180·270°, 위에서 볼 때 시계 방향) 옮겨 붙입니다.
    put(g, ox, oy, oz, deg) {
      const a = deg * Math.PI / 180, co = Math.round(Math.cos(a) * 1e6) / 1e6, si = Math.round(Math.sin(a) * 1e6) / 1e6, v = g.a;
      for (let i = 0; i < v.length; i += STRIDE) {
        const x = v[i], z = v[i + 2], nx = v[i + 3], nz = v[i + 5];
        this.a.push(ox + x * co - z * si, oy + v[i + 1], oz + x * si + z * co, nx * co - nz * si, v[i + 4], nx * si + nz * co, ...v.slice(i + 6, i + STRIDE));
      }
      return this;
    }
    // 벽 선분 좌표(x: 시작점에서 끝점 쪽, z: 바깥쪽)로 만든 모양을 선분 자리에 옮겨 붙입니다. 선분 방향은 어느 각도여도 됩니다.
    along(g, seg, oy) {
      const [ax, az] = seg.a, len = segLength(seg), tx = (seg.b[0] - ax) / len, tz = (seg.b[1] - az) / len, [nx, nz] = seg.n, v = g.a;
      for (let i = 0; i < v.length; i += STRIDE) {
        const u = v[i], w = v[i + 2], mu = v[i + 3], mw = v[i + 5];
        this.a.push(ax + u * tx + w * nx, oy + v[i + 1], az + u * tz + w * nz, mu * tx + mw * nx, v[i + 4], mu * tz + mw * nz, ...v.slice(i + 6, i + STRIDE));
      }
      return this;
    }
  }

  // ---------------------------------------------------------------- 무늬와 가구 그림
  // 무늬 배열의 층 순서: 바닥·벽 무늬 다음에 가구 그림(위에서 본 아이콘). 그림은 서버의 /props/ 에서 읽습니다.
  const TEXTURES = ['floor_class_tile', 'floor_corridor_tile', 'floor_office_tile', 'wall_paint_tile', 'blackboard_math', 'corkboard', 'books_shelf', 'server_front', 'screen_portal', 'screen_code', 'copier_panel'];
  const WOOD = '#f6cfa5', WOOD2 = '#ebbd8f', GRAY = '#cfd5dc', GRAY2 = '#aab3bf', WHITE = '#f8fafc', MINT = '#c4e6e3', LEG = '#8b93a1';
  // 가구 모양: [서쪽 비율, 북쪽 비율, 폭 비율, 깊이 비율, 바닥에서 높이 m, 높이 m, 색, 무늬]. 비율은 위에서 본 그림(100×100)과 같은 자리입니다.
  // 무늬 'i'는 그 종류의 위에서 본 그림을 윗면에, 'd'는 바닥에 붙인 그림(투명한 곳은 뚫림), 객체는 면마다 무늬 이름. legs는 네 귀퉁이 다리, cyl은 둥근 모양.
  const MODELS = {
    desk_student: [[.12, .34, .76, .56, .7, .04, WOOD, 'i'], ['legs', .12, .34, .76, .56, 0, .7, LEG], [.3, .14, .4, .26, .42, .04, MINT, 'i'], ['legs', .3, .14, .4, .26, 0, .42, LEG], [.27, .1, .46, .05, .46, .36, '#9fcfca']],
    chair_student: [[.26, .32, .48, .46, .42, .04, MINT, 'i'], ['legs', .26, .32, .48, .46, 0, .42, LEG], [.24, .17, .52, .08, .46, .38, '#9fcfca']],
    desk_teacher: [[.08, .12, .84, .54, .72, .04, WOOD, 'i'], ['legs', .08, .12, .84, .54, 0, .72, LEG], [.62, .66, .3, .24, 0, .45, '#e9b98a', 'i']],
    chair_office: [['cyl', .27, .28, .46, .44, .42, .08, '#445276', 'i'], ['cyl', .47, .47, .06, .06, .06, .36, LEG], ['cyl', .2, .2, .6, .6, 0, .06, LEG], [.3, .2, .4, .08, .5, .5, '#445276']],
    desk_pc: [[.08, .2, .84, .62, .72, .04, WHITE, 'i'], ['legs', .08, .2, .84, .62, 0, .72, LEG], [.47, .3, .06, .06, .76, .08, GRAY2], [.28, .26, .44, .04, .82, .34, '#2f3541', { s: 'screen_portal' }]],
    table_round: [['cyl', .23, .23, .54, .54, .7, .04, WOOD, 'i'], ['cyl', .46, .46, .08, .08, 0, .7, LEG], ...[0, 120, 240].map(a => {
      const t = a * Math.PI / 180, cx = .5 + .37 * Math.sin(t), cz = .5 - .37 * Math.cos(t);
      return [cx - .09, cz - .09, .18, .18, 0, .44, MINT];
    })],
    sofa: [[.08, .26, .84, .52, 0, .42, GRAY, 'i'], [.08, .18, .84, .12, 0, .82, GRAY2], [.08, .26, .13, .52, 0, .6, '#b8c0cb'], [.79, .26, .13, .52, 0, .6, '#b8c0cb']],
    bed_clinic: [[.26, .06, .48, .88, 0, .45, MINT], [.3, .1, .4, .8, .45, .12, WHITE, 'i']],
    lab_bench: [[.08, .22, .84, .56, 0, .9, '#e3dccb', 'i']],
    lectern: [[.14, .26, .72, .5, 0, 1.05, WOOD, 'i']],
    blackboard: [[.05, .38, .9, .24, .85, 1.3, '#3f6b57', { s: 'blackboard_math', n: 'blackboard_math', top: 'i' }]],
    locker: [[.08, .28, .84, .44, 0, 1.8, '#b9c7dc', 'i']],
    cabinet: [[.26, .22, .48, .56, 0, 1.3, GRAY, 'i']],
    bookshelf: [[.1, .32, .8, .36, 0, 1.8, WOOD, { s: 'books_shelf', n: 'books_shelf', top: 'i' }]],
    printer_mfp: [[.14, .22, .72, .56, 0, 1.1, '#dfe4ea', 'i']],
    printer_small: [[.22, .18, .56, .62, 0, .7, GRAY2], [.26, .2, .48, .56, .7, .25, '#dfe4ea', 'i']],
    server_rack: [[.27, .12, .46, .76, 0, 2, '#3b4252', { s: 'server_front', n: 'server_front', top: 'i' }]],
    network_switch: [[.18, .22, .64, .56, 1.5, .6, GRAY, 'i']],
    wifi_ap: [['cyl', .17, .17, .66, .66, 2.75, .05, WHITE, 'i']],
    cctv: [[.14, .38, .62, .24, 2.55, .16, WHITE, 'i'], [.14, .44, .14, .12, 2.45, .3, GRAY]],
    door_swing: [[0, 0, 1, 1, 0, .02, WHITE, 'd'], [.14, .22, .06, .48, 0, 2.1, WOOD]],
    plant: [['cyl', .33, .33, .34, .34, 0, .45, '#d9a679'], ['leaf', .5, .5]],
    toilet_stall: [[0, 0, 1, 1, 0, .02, WHITE, 'd'], [.38, .3, .24, .32, 0, .42, WHITE], [.15, .14, .02, .7, .1, 1.8, GRAY], [.83, .14, .02, .7, .1, 1.8, GRAY], [.16, .13, .68, .02, .1, 1.8, GRAY], [.16, .82, .38, .03, .1, 1.8, WOOD]],
    sink: [[.16, .26, .68, .48, 0, .85, WHITE, 'i']],
  };
  const LAYERS = [...TEXTURES.map(n => ['textures', n]), ...Object.keys(MODELS).map(k => ['icons/top', k])];
  const LAYER = Object.fromEntries(LAYERS.map(([, n], i) => [n, i]));
  const TEX = 256;
  // 위에서 본 가구 그림 하나를 실 좌표(m)의 w×d 크기로 만듭니다. 가운데가 원점입니다.
  function furnitureGeo(kind, w, d) {
    const g = new Geo(), parts = MODELS[kind], X = f => -w / 2 + w * f, Z = f => -d / 2 + d * f;
    if (!parts) { g.box(0, 0, 0, w, .8, d, rgb(GRAY)); return g; }
    const icon = LAYER[kind];
    for (const pt of parts) {
      if (pt[0] === 'leaf') { const r = Math.max(.18, Math.min(w, d) * .42); g.ball(X(pt[1]), .45 + r * .9, Z(pt[2]), r, C.leaf); continue; }
      if (pt[0] === 'legs') {
        const [, fx, fz, fw, fd, y, h, col] = pt, t = .045;
        for (const [a, b] of [[fx, fz], [fx + fw, fz], [fx, fz + fd], [fx + fw, fz + fd]]) g.box(X(a) + (a === fx ? t : -t), y, Z(b) + (b === fz ? t : -t), t * 1.4, h, t * 1.4, rgb(col));
        continue;
      }
      const round = pt[0] === 'cyl', [fx, fz, fw, fd, y, h, col, tx] = round ? pt.slice(1) : pt, uv = [fx, fz, fx + fw, fz + fd];
      let t = NOTEX;
      if (tx === 'i' || tx === 'd') t = { top: tx === 'd' ? icon + 100 : icon, uv };
      else if (tx) t = Object.fromEntries(Object.entries(tx).map(([k, v]) => [k, v === 'i' ? icon : LAYER[v]]).concat([['uv', uv]]));
      if (round) g.cyl(X(fx + fw / 2), y, Z(fz + fd / 2), w * fw / 2, d * fd / 2, h, rgb(col), t);
      else g.box(X(fx + fw / 2), y, Z(fz + fd / 2), w * fw, h, d * fd, rgb(col), t);
    }
    return g;
  }

  // ---------------------------------------------------------------- 자료 읽기
  const live = b => !b.deleted && b.fs && b.fs.length;
  const partId = b => interiorPartId(b);
  const shown = b => belongsToBuilding(b.id, selectedBuilding());
  const maxBasementCount = () => typeof BLDGS === 'undefined' ? 0 : Math.max(0, ...BLDGS.filter(live).map(b => Number.isInteger(b.bf) ? b.bf : 0));
  const explodeGap = () => !picker && typeof floor !== 'undefined' && floor === 'all' && view.explode > 0 ? view.explode * EXPLODE_STEP : 0;
  const exploding = () => explodeGap() > 0;
  const floorY = f => {
    const idx = f < 0 ? f : f - 1, g = explodeGap();
    if (!g) return idx * FH;
    const bf = maxBasementCount();
    return (idx + bf) * (FH + g) + (bf > 0 ? .35 : 0);
  };   // 지하 -1~-5는 땅 아래(층 벌리기 때는 지하 깊이만큼 위로 올려 드러냄), 옥상(ROOF)은 따로 계산
  // 땅 높이(선택 설정). 높은 땅(단)·비탈길이 없고 1층 높이를 정하지 않은 자료는 전부 0입니다. 통로는 시작 건물의 높이를 따릅니다.
  const terrainList = () => typeof FACILITIES === 'undefined' ? [] : FACILITIES.filter(f => !f.deleted && (f.type === 'terrace' || f.type === 'ramp'));
  const groundY = (x, z) => terrainList().length ? groundAt(x, z) : 0;
  const baseOf = b => !b ? 0 : b.from !== undefined ? (typeof BLDGS === 'undefined' ? 0 : BLDGS.find(x => x.id === b.from)?.z || 0) : b.z || 0;
  const partOf = id => typeof BLDGS === 'undefined' ? null : BLDGS.find(b => b.id === id) || CONNS.find(b => b.id === id);
  // 1층 바닥을 높여 땅 위로 드러난 지하층. 그중 「트인 주차장」은 벽 없이 기둥과 주차선으로 그립니다.
  const exposed = (b, f) => !!b && f < 0 && baseOf(b) + f * FH >= -.01;
  const openFloor = (b, f) => !!b.park && exposed(b, f);
  // 고른 층까지만 그립니다. 지하 층을 고르면 그 층까지 땅 아래만 보입니다.
  // 99는 '층 제한 없음(옥상 포함 전부)'이라는 뜻의 예약값입니다. 서버 상한(지상 20)보다 커서 층 번호와 겹치지 않습니다.
  const limitOf = v => v === 'all' || ['0', 'unknown', String(ROOF)].includes(v) ? 99 : +v;
  function maxFloor() { return limitOf(floor); }
  // 전체·옥상·실외는 외관, 한 층(지상·지하)을 고르면 단면. 고른 층이 바뀔 때만 바꾸므로 직접 누른 체크는 그대로 남습니다.
  function followFloor(v) { if (v !== cutFloor) { cutFloor = v; view.cut = limitOf(v) !== 99; } return view.cut; }

  // 배치도가 없는 실의 기본 가구는 종류와 이름으로 고릅니다. 'empty'는 가구를 짐작하지 않는 실입니다.
  const KIND = [['empty', /주차|기계실|전기실|보일러|발전기|창고|문서고|로비|무대|탈의|준비실|기구|조리실$|확인 필요/], ['office', /교무|행정|교장|교감|사무|연구실/], ['server', /서버|통신실/], ['science', /과학|실험|생물|화학|물리/], ['computer', /컴퓨터|정보|전산|코딩|방송/], ['music', /음악|합주|밴드/], ['art', /미술|가사|기술|목공|메이커|공작|조리/],
    ['library', /도서|독서|열람/], ['health', /보건/], ['lounge', /상담|위클래스|휴게/], ['meeting', /회의|협의|세미나/], ['meal', /급식|식당/], ['gym', /체육관|강당|무용|체력/]];
  const roomKind = r => !['classroom', 'office', 'other'].includes(r.type) ? 'empty' : (KIND.find(([, re]) => re.test(r.name || '')) || [r.type === 'other' ? 'empty' : r.type])[0];
  const FACING = ['classroom', 'science', 'computer', 'music', 'art', 'library'];   // 북쪽 벽에 칠판이나 책장을 둔 실
  function furnishKind(g, kind, x0, z0, w, d, y, open) {
    const cx = x0 + w / 2, cz = z0 + d / 2, put = (k, x, z, a, b, deg = 0) => g.put(furnitureGeo(k, a, b), x, y, z, deg), dark = rgb('#2f3541'), wood = rgb(WOOD), white = rgb(WHITE);
    // 앞뒤·양옆 여백을 뺀 자리에 물건을 고르게 놓습니다. sx·sz는 물건 사이 최소 간격(m)입니다.
    const grid = (sx, sz, mx, mz, top, bot, fn) => { const D = d - top - bot, nx = Math.max(1, Math.min(mx, Math.floor((w - .6) / sx))), nz = Math.max(1, Math.min(mz, Math.floor(D / sz))); for (let j = 0; j < nz; j++) for (let i = 0; i < nx; i++) fn(x0 + .3 + (w - .6) * (i + .5) / nx, z0 + top + D * (j + .5) / nz, i, j); };
    const board = () => !open?.n && g.box(cx, y + 1, z0 + .1, Math.min(w * .6, 4.5), 1.2, .06, C.board, { s: LAYER.blackboard_math }), row = (n, fn) => { for (let i = 0; i < n; i++) fn(i); };
    const table = (x, z, a, b, c, h = .72) => { g.box(x, y + h, z, a, .06, b, c); for (const i of [-1, 1]) for (const j of [-1, 1]) g.box(x + i * (a / 2 - .08), y, z + j * (b / 2 - .08), .06, h, .06, C.metal); };
    const stool = (x, z, c = MINT) => g.cyl(x, y, z, .17, .17, .45, rgb(c));
    if (kind === 'science') { board(); grid(2.9, 2.1, 4, 4, 1.8, .3, (x, z) => { g.box(x, y, z, 1.9, .82, .8, white); g.box(x, y + .82, z, 2, .06, .9, dark); g.box(x + .6, y + .88, z, .4, .02, .4, C.metal); g.cyl(x - .5, y + .88, z - .1, .07, .07, .22, C.glass); g.cyl(x - .25, y + .88, z + .1, .05, .05, .16, rgb('#5fc7a8')); for (const i of [-.55, .55]) stool(x + i, z + .72); }); }
    else if (kind === 'computer') { board(); grid(1.6, 1.7, 7, 5, 1.7, .2, (x, z) => { put('desk_pc', x, z - .1, 1.3, .8); put('chair_office', x, z + .55, .8, .8, 180); }); }
    else if (kind === 'music') { board(); g.box(x0 + 1.3, y, z0 + 1.3, 1.5, 1.15, .55, dark); g.box(x0 + 1.3, y + .62, z0 + 1.68, 1.4, .08, .24, white); stool(x0 + 1.3, z0 + 2.15, '#445276'); if (w > 6) { g.cyl(x0 + w - 1.6, y, z0 + 1.5, .42, .42, .55, rgb('#c8574e')); g.cyl(x0 + w - 1, y + .3, z0 + 1.8, .24, .24, .3, rgb('#e2b04a')); g.cyl(x0 + w - 2.2, y + .3, z0 + 1.8, .24, .24, .3, rgb('#e2b04a')); } grid(1, 1.1, 8, 4, 2.8, .3, (x, z) => put('chair_student', x, z, .85, .85, 180)); }
    else if (kind === 'art') { board(); grid(2.8, 2.3, 4, 3, 1.6, .2, (x, z, i, j) => { table(x, z, 1.7, 1, wood); g.box(x - .35, y + .78, z, .5, .02, .36, white); g.box(x + .4, y + .78, z + .1, .24, .1, .16, rgb(['#e2b04a', '#6fa8c9', '#c8574e'][(i + j) % 3])); for (const k of [-.45, .45]) { stool(x + k, z + .78); stool(x + k, z - .78); } }); }
    else if (kind === 'library') { const n = Math.max(1, Math.floor((w - .4) / 1.7)); row(n, i => put('bookshelf', x0 + w * (i + .5) / n, z0 + .3, Math.min(1.9, w / n), 1)); if (d > 6) { const m = Math.max(1, Math.floor(w / 3.4)); row(m, i => put('bookshelf', x0 + w * (i + .5) / m, z0 + 2.3, 1.9, 1)); } grid(2.6, 2.3, 6, 3, d > 6 ? 3 : 1.2, .2, (x, z) => put('table_round', x, z, 2, 2)); }
    else if (kind === 'health') { grid(2.1, 9, 4, 1, .1, Math.max(0, d - 2.6), (x, z) => put('bed_clinic', x, z, 2, 2.2)); table(x0 + w * .3, z0 + d - 1.5, 1.4, .7, wood); put('chair_office', x0 + w * .3, z0 + d - .8, .8, .8, 180); put('cabinet', x0 + w - .7, z0 + d - 1, 1.4, .9); put('plant', x0 + .5, z0 + d - .6, .9, .9); }
    else if (kind === 'lounge') { put('sofa', cx, z0 + .7, Math.min(2.4, w * .7), 1.2); grid(2.8, 2.6, 3, 2, 1.5, .2, (x, z) => put('table_round', x, z, 1.9, 1.9)); put('plant', x0 + .5, z0 + .5, .9, .9); }
    else if (kind === 'meeting') { const a = Math.max(1.6, Math.min(w - 2, 7)), n = Math.max(2, Math.floor(a / .85)); table(cx, cz, a, 1.3, wood); row(n, i => { const x = cx + a * ((i + .5) / n - .5); put('chair_office', x, cz + 1.05, .8, .8, 180); put('chair_office', x, cz - 1.05, .8, .8); }); if (!open?.n) g.box(cx, y + 1, z0 + .08, Math.min(3, w * .5), 1.3, .05, white); }
    else if (kind === 'meal') grid(3, 2.1, 7, 6, .4, .4, (x, z) => { table(x, z, 2.4, .8, white); for (const j of [-.72, .72]) { g.box(x, y + .4, z + j, 2.3, .05, .3, rgb(MINT)); g.box(x, y, z + j, 1.8, .4, .06, C.metal); } });
    else if (kind === 'server') { const n = Math.max(1, Math.min(8, Math.floor(w / 1.3))); row(n, i => put('server_rack', x0 + w * (i + .5) / n, z0 + .8, 1.5, 1.2)); if (d > 4) put('desk_pc', cx, z0 + d - 1.2, 1.4, .9); }
    else if (kind === 'gym') {
      const a = w * .86, b = d * .8, line = rgb('#ffffff'), L = (x, z, p, q) => g.box(x, y + .012, z, p, .01, q, line), side = d > w; g.box(cx, y, cz, a, .012, b, rgb('#dca066'));
      L(cx, cz - b / 2, a, .08); L(cx, cz + b / 2, a, .08); L(cx - a / 2, cz, .08, b); L(cx + a / 2, cz, .08, b); side ? L(cx, cz, a, .08) : L(cx, cz, .08, b);
      const R = Math.min(a, b) * .15; for (let i = 0; i < 24; i++) { const t = i / 24 * 6.2832; L(cx + Math.cos(t) * R, cz + Math.sin(t) * R, R * .2, R * .2 * .5); }
      if (Math.max(a, b) > 9) for (const s of [-1, 1]) { const x = side ? cx : cx + s * (a / 2 - .1), z = side ? cz + s * (b / 2 - .1) : cz; g.box(x, y, z, .14, 2.3, .14, C.metal); side ? g.box(x, y + 1.7, z - s * .3, 1.5, .9, .06, white) : g.box(x - s * .3, y + 1.7, z, .06, .9, 1.5, white); const ox = side ? x : x - s * .6, oz = side ? z - s * .6 : z; g.cyl(ox, y + 1.85, oz, .24, .24, .04, rgb('#e07a3f')); }
    }
  }
  function furnish(g, type, x0, z0, w, d, y, tall, open) {
    if (type !== 'classroom' && type !== 'office') { if (type !== 'empty' && w > 2.6 && d > 2.6) furnishKind(g, type, x0, z0, w, d, y + .05, open); return; }
    const desk = (x, z) => { g.box(x, y + .62, z, .9, .07, .6, C.desk); g.box(x - .38, y, z, .06, .62, .5, C.metal); g.box(x + .38, y, z, .06, .62, .5, C.metal); g.box(x, y + .38, z + .55, .42, .05, .4, C.chair); g.box(x, y + .43, z + .73, .42, .4, .05, C.chair); g.box(x, y, z + .55, .3, .38, .28, C.metal); };
    const cx = x0 + w / 2, cz = z0 + d / 2;
    if (type === 'classroom' && w > 4 && d > 4) {
      const nx = Math.max(1, Math.min(6, Math.floor((w - 1.2) / 1.5))), nz = Math.max(1, Math.min(5, Math.floor((d - 3) / 1.4)));
      for (let i = 0; i < nx; i++) for (let j = 0; j < nz; j++) desk(x0 + .6 + (w - 1.2) * (i + .5) / nx, z0 + 2.2 + (d - 3.2) * (j + .3) / nz);
      if (!open?.n) g.box(cx, y + 1, z0 + .2, Math.min(w * .6, 4.5), 1.2, .06, C.board, { s: LAYER.blackboard_math }); g.box(x0 + .9, y, z0 + 1, 1.2, .9, .55, C.desk);
      if (!open?.s) tall.box(cx, y + 1.1, z0 + d + .14, Math.min(w * .4, 3), 1, .05, rgb('#c99a62'), { n: LAYER.corkboard });
    } else if (type === 'office' && w > 4 && d > 4) {
      const nx = Math.max(2, Math.min(6, Math.floor((w - 1) / 2.4))), nz = Math.max(2, Math.min(4, Math.floor(d / 2.6)));
      for (let i = 0; i < nx; i++) for (let j = 0; j < nz; j++) { const x = x0 + .8 + (w - .8) * (i + .5) / nx, z = z0 + d * (j + .38) / nz; desk(x, z); g.box(x, y + .8, z - .12, .5, .32, .04, rgb('#2f3541')); g.box(x, y + .69, z - .14, .12, .12, .08, C.metal); }
      g.box(x0 + .4, y, cz, .4, 1.5, Math.min(d * .5, 3), C.metal);
    }
  }
  // 바닥 무늬와 되풀이 간격(m): 교실은 비닐 타일, 교무·행정실은 나무 널, 복도는 테라조.
  const FLOOR_TEX = { classroom: ['floor_class_tile', 1.2], office: ['floor_office_tile', 1], corridor: ['floor_corridor_tile', 2] };
  const PAINT = { side: LAYER.wall_paint_tile, k: 2 };
  // 고품질에서만 쓰는 재질 표시: 무늬 번호의 소수 부분(1/16 단위)에 넣습니다. 저품질 셰이더는 번호를 반올림하므로 모습이 그대로입니다.
  // 외벽 재질은 모든 건물이 기본값(벽돌) 하나를 씁니다.
  const MAT = Object.fromEntries(['brick', 'glass', 'roof', 'grass', 'leaf'].map((k, i) => [k, (i + 1) / 16])), only = m => ({ side: MAT[m] - 1, top: MAT[m] - 1 });
  const EXTERIOR = { ...PAINT, s: PAINT.side + MAT.brick }, GLASS = only('glass'), ROOFING = only('roof'), GRASS = only('grass'), PARAPET = { side: MAT.brick - 1 };
  // 실 배치도에서 놓은 가구(실 크기에 대한 %, 90°씩 회전). 놓은 가구가 있으면 자동으로 채우는 책상 대신 그것을 그립니다.
  function furnitureIn(b, f, r) { const rooms = window.CampusFurniture?.rooms; return (rooms && rooms[`${partId(b)}|${f}|${r.id}`]) || []; }
  function putFurniture(g, it, q, y) {
    const w = q.w * it.w / 100, d = q.d * it.d / 100;
    if (!(w > 0 && d > 0)) return;
    g.put(furnitureGeo(it.kind, w, d), q.x + q.w * (it.x + it.w / 2) / 100, y, q.z + q.d * (it.y + it.d / 2) / 100, +it.rot || 0);
  }
  function rectOf(b, r) { return { x: b.x + b.w * r.x / 100, z: b.y + b.d * r.y / 100, w: b.w * r.w / 100, d: b.d * r.d / 100 }; }
  // 여러 조각으로 된 건물(선택 설정)의 바닥 사각형들. 조각이 없으면 건물 사각형 하나입니다.
  const rectsOf = b => b.pieces ? footprint(b) : [b];
  const inShape = (b, x, z) => rectsOf(b).some(r => x >= r.x && x <= r.x + r.w && z >= r.y && z <= r.y + r.d);
  // 건물 외곽선 = 벽 선분 목록(시작점 a, 끝점 b는 [x, z], 바깥 법선 n). 지금은 직사각형이라 4개이고, 곡선은 짧은 선분 여러 개로 늘리면 됩니다.
  // side는 출입문 자료(n·s·e·w 벽)와 잇는 이름일 뿐, 벽을 만들고 숨기는 데에는 쓰지 않습니다.
  function outline(b) {
    if (b.pieces) return outlineOf(footprint(b));
    const l = b.x, r = b.x + b.w, n = b.y, s = b.y + b.d;
    return [{ side: 's', a: [l, s], b: [r, s], n: [0, 1] }, { side: 'e', a: [r, s], b: [r, n], n: [1, 0] }, { side: 'n', a: [r, n], b: [l, n], n: [0, -1] }, { side: 'w', a: [l, n], b: [l, s], n: [-1, 0] }];
  }
  // 꺾인 통로(같은 id의 여러 구간): 이어지는 구간과 맞닿은 부분은 벽·난간을 세우지 않습니다.
  function linkWalls(b, f) {
    const near = CONNS.filter(c => c !== b && c.id === b.id && !c.deleted && (f === undefined || c.fs.includes(f)));
    return outline(b).flatMap(s => {
      const i = s.side === 'n' || s.side === 's' ? 0 : 1, k = Math.sign(s.b[i] - s.a[i]), at = s.a[1 - i]; let left = [[Math.min(s.a[i], s.b[i]), Math.max(s.a[i], s.b[i])]];
      for (const o of near) {
        const face = { n: o.y + o.d, s: o.y, w: o.x + o.w, e: o.x }[s.side]; if (Math.abs(face - at) > .05) continue;
        const lo = i ? o.y : o.x, hi = lo + (i ? o.d : o.w); left = left.flatMap(([p, q]) => [[p, Math.min(q, lo)], [Math.max(p, hi), q]]).filter(([p, q]) => q - p > .05);
      }
      return left.map(([p, q]) => { const at2 = v => i ? [at, v] : [v, at]; return { ...s, a: at2(k > 0 ? p : q), b: at2(k > 0 ? q : p) }; });
    });
  }
  const segLength = s => Math.hypot(s.b[0] - s.a[0], s.b[1] - s.a[1]);
  // 단면에서는 카메라 쪽을 향한 벽을 숨깁니다.
  const wallHidden = (n, yaw, cut) => cut && n[0] * Math.sin(yaw) + n[1] * Math.cos(yaw) > .12;
  // 조각 건물에서 이 문이 놓이는 벽 선분인가(같은 방향의 선분 가운데 하나).
  function doorOn(b, door, seg) {
    const across = door.wall === 'n' || door.wall === 's', i = across ? 0 : 1, edge = doorEdge(b, door), at = across ? b.x + b.w * door.offset / 100 : b.y + b.d * door.offset / 100;
    return edge !== null && Math.abs(seg.a[1 - i] - edge) < .01 && at >= Math.min(seg.a[i], seg.b[i]) - .01 && at <= Math.max(seg.a[i], seg.b[i]) + .01;
  }
  // 뚫린 면(실의 open): 이 층의 바깥벽 선분에서 열리는 구간 [u0, u1](시작점에서의 거리). 두 층 높이 실은 위층 바깥벽도 엽니다.
  const tallBelow = (b, f, conn) => { const low = f === 1 ? -1 : f - 1; return !conn && f !== ROOF && hasFloor(b, f) && hasFloor(b, low) ? roomsFor(partId(b), low).filter(r => r.tall && r.open) : []; };
  function openSpans(b, f, seg, conn) {
    const i = seg.side === 'n' || seg.side === 's' ? 0 : 1, at = seg.a[1 - i], dir = Math.sign(seg.b[i] - seg.a[i]), L = segLength(seg), out = [];
    const found = [...roomsFor(partId(b), f), ...tallBelow(b, f, conn)].filter(r => r.type !== 'door' && r.open?.[seg.side]).map(r => {
      const q = rectOf(b, r), face = { n: q.z, s: q.z + q.d, w: q.x, e: q.x + q.w }[seg.side], lo = i ? q.z : q.x, [u, v] = [lo, lo + (i ? q.d : q.w)].map(p => (p - seg.a[i]) * dir).sort((p, q) => p - q);
      return Math.abs(face - at) > .25 ? null : [Math.max(0, u), Math.min(L, v)];
    }).filter(s => s && s[1] - s[0] > .05).sort((p, q) => p[0] - q[0]);
    // 벽 두께보다 좁게 남는 조각(이웃한 열린 실 사이, 모서리)은 함께 엽니다.
    for (const [u, v] of found) { const last = out[out.length - 1]; if (last && u <= last[1] + .35) last[1] = Math.max(last[1], v); else out.push([u < .35 ? 0 : u, v]); }
    return out.map(([u, v]) => [u, v > L - .35 ? L : v]);
  }
  // 벽 선분의 개구부(u0~u1: 시작점에서의 거리, y0~y1: 층 바닥에서의 높이), u 순서. 출입문은 실 자료의 door 자리, 창은 지상층의 남은 자리에 냅니다.
  const SILL = 1, HEAD = 2.65, DOOR_H = 2.4;
  function openings(b, f, seg, conn) {
    const L = segLength(seg), tx = (seg.b[0] - seg.a[0]) / L, tz = (seg.b[1] - seg.a[1]) / L, doors = [], windows = [];
    const spans = roomsFor(partId(b), f).filter(r => r.type === 'door').map(r => attachedDoor(r)).filter(r => r.wall === seg.side && (!b.pieces || doorOn(b, r, seg))).map(r => {
      const across = r.wall === 'n' || r.wall === 's';
      const [p, q] = [-1, 1].map(k => { const v = (r.offset + k * r.span / 2) / 100; return across ? (b.x + b.w * v - seg.a[0]) * tx : (b.y + b.d * v - seg.a[1]) * tz; });
      return [Math.max(WALL, Math.min(p, q)), Math.min(L - WALL, Math.max(p, q))];
    }).filter(([p, q]) => q - p > .2).sort((p, q) => p[0] - q[0]);
    for (const [u0, u1] of spans) { const last = doors[doors.length - 1]; if (last && u0 <= last.u1 + .1) last.u1 = Math.max(last.u1, u1); else doors.push({ door: true, u0, u1, y0: 0, y1: DOOR_H }); }
    // 열린 구간(gap)에는 문·창을 두지 않습니다.
    const gaps = openSpans(b, f, seg, conn).map(([u0, u1]) => ({ gap: true, u0, u1, y0: 0, y1: FH - .35 }));
    for (const g of gaps) doors.splice(0, doors.length, ...doors.flatMap(d => d.u1 <= g.u0 || d.u0 >= g.u1 ? [d] : [{ ...d, u1: g.u0 }, { ...d, u0: g.u1 }].filter(p => p.u1 - p.u0 > .6)));
    const n = b.pieces ? (L < 2.5 ? 0 : Math.max(1, Math.round(L / 4.1))) : Math.max(2, Math.round(L / 4.1)), s = L / n;
    for (let i = 0; f > 0 && i < n; i++) { const u0 = s * (i + .13), u1 = s * (i + .87); if (!doors.some(d => u0 < d.u1 + .2 && u1 > d.u0 - .2) && !gaps.some(g => u0 < g.u1 && u1 > g.u0)) windows.push({ u0, u1, y0: SILL, y1: HEAD }); }
    return [...doors, ...windows, ...gaps].sort((p, q) => p.u0 - q.u0);
  }
  // 벽 하나: 개구부 사이의 기둥, 개구부 아래·위의 벽으로 나눠 만들고, 개구부 안쪽에 창틀·유리(불투명)나 문짝을 넣습니다.
  function wallGeo(b, f, seg, conn) {
    const g = new Geo(), L = segLength(seg), H = FH - .35, col = conn ? rgb('#d6e8f6') : C.wall, tex = conn ? NOTEX : EXTERIOR;
    // u: 벽을 따라, y: 높이, v: 바깥면(0)에서의 거리(안쪽이 음수)
    const put = (u0, u1, y0, y1, v0, v1, c, t = NOTEX) => { if (u1 - u0 > 1e-6 && y1 - y0 > 1e-6) g.box((u0 + u1) / 2, y0, (v0 + v1) / 2, u1 - u0, y1 - y0, v1 - v0, c, t); };
    const wall = (u0, u1, y0, y1) => put(u0, u1, y0, y1, -WALL, 0, col, tex);
    let u = 0;
    for (const o of openings(b, f, seg, conn)) {
      const { u0, u1, y0, y1 } = o, m = (u0 + u1) / 2, t = .08;
      if (o.gap) { wall(u, u0, 0, H); u = u1; continue; }
      wall(u, u0, 0, H); wall(u0, u1, 0, y0); wall(u0, u1, y1, H); u = u1;
      put(u0, u1, y0, y1, -.2, -.16, C.glass, { ...GLASS, uv: [Math.round(m), 0, 0, 0] }); const FR = o.door ? rgb(ROOM_TYPES.door.color) : C.frame; if (o.door) put(u0, u1, y0, .35, -.17, -.11, FR);
      for (const [p, q] of [[u0, u0 + t], [m - t / 2, m + t / 2], [u1 - t, u1]]) put(p, q, y0, y1, -.16, -.1, FR);
      put(u0, u1, y1 - t, y1, -.16, -.1, FR);
      if (!o.door) { put(u0, u1, y0, y0 + t, -.16, -.1, C.frame); put(u0 - .06, u1 + .06, y0 - .08, y0, -.05, .08, C.frame); }
    }
    wall(u, L, 0, H);
    // 안쪽으로 꺾이는 모서리(ㄱ자의 안쪽)는 두 벽 사이의 빈틈을 메웁니다.
    if (b.pieces && u < L - 1e-6 && inShape(b, seg.b[0] + (seg.b[0] - seg.a[0]) / L * .05 - seg.n[0] * .05, seg.b[1] + (seg.b[1] - seg.a[1]) / L * .05 - seg.n[1] * .05)) wall(L, L + WALL, 0, H);
    return new Geo().along(g, seg, floorY(f));
  }
  // 바깥벽의 꾸밈: 두 칸마다 기둥, 1층의 돌림띠(기단), 바깥으로 나가는 1층 출입문의 지붕과 바닥. 벽과 함께 숨겨집니다.
  // 자료(벽 길이·출입문)에서만 정하고, 다른 건물·통로에 붙은 문에는 지붕을 달지 않습니다.
  function trimGeo(b, f, seg) {
    const g = new Geo(), L = segLength(seg), H = FH - .35, holes = openings(b, f, seg).filter(o => o.door || o.gap), doors = holes.filter(o => o.door), n = Math.max(b.pieces ? 1 : 2, Math.round(L / 4.1)), s = L / n;
    const put = (u0, u1, y0, y1, v0, v1, c) => { if (u1 - u0 > .02) g.box((u0 + u1) / 2, y0, (v0 + v1) / 2, u1 - u0, y1 - y0, v1 - v0, c); };
    if (f < 1) return g;
    for (let i = 0; i <= n; i += i + 2 > n && i < n ? 1 : 2) { const u = Math.min(L - .17, Math.max(.17, i * s)); if (!holes.some(d => u > d.u0 - .3 && u < d.u1 + .3)) put(u - .17, u + .17, 0, H, -.02, .13, C.trim); }
    if (f !== 1) return new Geo().along(g, seg, floorY(f));
    let u = 0; for (const d of [...holes, { u0: L, u1: L }]) { put(u, d.u0, 0, .42, -.02, .17, C.stone); u = d.u1; }
    const [nx, nz] = seg.n, tx = (seg.b[0] - seg.a[0]) / L, tz = (seg.b[1] - seg.a[1]) / L;
    for (const d of doors) {
      const m = (d.u0 + d.u1) / 2, x = seg.a[0] + tx * m + nx * 1.2, z = seg.a[1] + tz * m + nz * 1.2, w = d.u1 - d.u0; if (occupied(x, z, 0)) continue;
      const a = Math.max(0, d.u0 - .7), e = Math.min(L, d.u1 + .7), out = w > 2.4 ? 3 : 1.5;
      put(a, e, 0, .1, .02, out + .5, C.stone); put(a, e, DOOR_H + .12, DOOR_H + .42, .02, out, C.trim); put(a + .15, e - .15, DOOR_H + .42, DOOR_H + .48, .1, out - .15, C.roof);
      if (w > 2.4) for (const p of [a + .35, e - .35]) g.cyl(p, .1, out - .35, .15, .15, DOOR_H + .02, C.trim);
    }
    return new Geo().along(g, seg, floorY(f));
  }
  const everyPart = () => [...(typeof BLDGS === 'undefined' ? [] : BLDGS), ...(typeof CONNS === 'undefined' ? [] : CONNS)].filter(live);
  const within = (r, x, z, m) => x > r.x - m && x < r.x + r.w + m && z > r.y - m && z < r.y + r.d + m;
  const occupied = (x, z, m) => everyPart().some(b => rectsOf(b).some(r => within(r, x, z, m)));
  // 한 층의 실: base는 늘 보이는 바닥·가구, full은 외관용 높은 칸막이, low는 단면용 낮은 칸막이(1.1m).
  // 옥상(ROOF)의 실은 지붕 위에 놓고 full에서는 지붕을 덮은 옥탑으로, low에서는 낮은 칸막이로 그립니다.
  const PARTITION = 2.9, LOW = 1.1, PENTHOUSE = 2.6;
  const hasFloor = (b, f) => f < 0 ? Number.isInteger(b.bf) && f >= -b.bf : b.fs.includes(f);
  // 두 층 높이 실이 있는 층의 바로 위층에서, 바닥을 뚫을 자리(바깥벽 두께는 남깁니다).
  function voidsOf(b, f) {
    if (f === ROOF) return [];
    const low = f === 1 ? -1 : f - 1, tall = roomsFor(partId(b), low).filter(r => r.tall);
    if (!tall.length || !hasFloor(b, f) || !hasFloor(b, low)) return [];
    if (b.pieces) {
      // 바깥선 안쪽의 벽 두께 띠(모서리까지 덮게 양끝을 늘임)를 빼고 남은 자리만 뚫는다.
      const walls = outline(b).map(s => { const i = s.n[0] ? 1 : 0, lo = Math.min(s.a[i], s.b[i]) - WALL, len = Math.abs(s.b[i] - s.a[i]) + 2 * WALL, at = s.a[1 - i] - (s.n[1 - i] > 0 ? WALL : 0); return i ? { x: at, y: lo, w: WALL, d: len } : { x: lo, y: at, w: len, d: WALL }; });
      // 실끼리 겹쳐도 구멍은 겹치지 않게 만든다(난간을 바깥선으로 구하기 위해).
      return tall.map(r => { const q = rectOf(b, r); return { x: q.x, y: q.z, w: q.w, d: q.d }; }).reduce((out, q) => out.concat(cutRects([q], [...walls, ...out])), []);
    }
    return tall.map(r => { const q = rectOf(b, r), x = Math.max(q.x, b.x + WALL), y = Math.max(q.z, b.y + WALL); return { x, y, w: Math.min(q.x + q.w, b.x + b.w - WALL) - x, d: Math.min(q.z + q.d, b.y + b.d - WALL) - y }; }).filter(h => h.w > 0 && h.d > 0);
  }
  // 위층이 있어야 두 층 높이로 그립니다.
  const isHigh = (b, f, r, conn) => !!r.tall && !conn && f !== ROOF && hasFloor(b, f === -1 ? 1 : f + 1);
  // 실 안의 계단식 스탠드. 두 층 높이 실이면 위층 높이의 발코니(기둥·난간), 아니면 바닥에서 올라가는 세 단입니다.
  const standDepth = (q, side) => Math.min(4, (side === 'n' || side === 's' ? q.d : q.w) * .3);
  function standGeo(g, q, side, y, high) {
    const across = side === 'n' || side === 's', len = across ? q.w : q.d, deep = standDepth(q, side), step = deep / 3, deck = high ? y + FH : y;
    // u: 벽을 따라, v: 벽에서 떨어진 거리
    const put = (u, v, du, dv, at, h, c) => { const x = across ? q.x + u : side === 'w' ? q.x + v : q.x + q.w - v, z = across ? (side === 'n' ? q.z + v : q.z + q.d - v) : q.z + u; g.box(x, at, z, across ? du : dv, h, across ? dv : du, c); };
    if (high) {
      put(len / 2, deep / 2, len, deep, deck - .25, .25, C.trim);
      const n = Math.max(1, Math.round(len / 5));
      for (let i = 0; i <= n; i++) put(.2 + (len - .4) * i / n, deep - .2, .25, .25, y, FH - .25, C.stone);
      put(len / 2, deep - .05, len, .06, deck + .95, .08, C.metal);
      for (let i = 0; i <= n * 2; i++) put(.1 + (len - .2) * i / (n * 2), deep - .05, .07, .06, deck, .95, C.metal);
    }
    for (let i = 0; i < 3; i++) { const v = step * (2 - i) + step / 2, h = .35 * (i + (high ? 0 : 1)); if (h > 0) put(len / 2, v, len, step, deck, h, i % 2 ? C.curb : C.stand); put(len / 2, v, len - .5, step * .45, deck + h, .08, C.seat); }
  }
  // 뚫린 면의 기둥(3m 안팎 간격)과 난간. ew면 동서로 lo에서 len만큼, at = 선이 놓이는 자리.
  const SIDES = ['n', 's', 'w', 'e'], POST = .26;
  function openEdge(g, ew, lo, len, at, y, h, rail) {
    const put = (u, du, y0, hh, dv, c) => ew ? g.box(lo + u, y0, at, du, hh, dv, c) : g.box(at, y0, lo + u, dv, hh, du, c), n = Math.max(1, Math.round(len / 3));
    for (let i = 0; i <= n; i++) put(POST / 2 + (len - POST) * i / n, POST, y, h, POST, C.stone);
    if (!rail) return;
    put(len / 2, len, y + .98, .08, .09, C.metal); put(len / 2, len, y + .5, .05, .05, C.metal);
    for (let j = 1, m = Math.max(1, Math.round(len / .6)); j < m; j++) put(len * j / m, .05, y, .98, .05, C.metal);
  }
  function floorGeo(b, f, conn, only) {
    const base = new Geo(), full = new Geo(), low = new Geo(), roof = f === ROOF, y = roof ? floorY(Math.max(...b.fs) + 1) + .21 : floorY(f), cx = b.x + b.w / 2, cz = b.y + b.d / 2;
    const holes = conn ? [] : voidsOf(b, f), open = !conn && !roof && openFloor(b, f), bays = [];
    if (!roof && !holes.length && !b.pieces) base.box(cx, y - .35, cz, b.w + .3, .35, b.d + .3, conn ? C.conn : C.trim);
    else if (!roof) {
      for (const s of cutRects(rectsOf(b).map(r => ({ x: r.x - .15, y: r.y - .15, w: r.w + .3, d: r.d + .3 })), holes)) base.box(s.x + s.w / 2, y - .35, s.y + s.d / 2, s.w, .35, s.d, C.trim);
      // 트인 자리 둘레의 난간
      if (b.pieces) for (const s of outlineOf(holes)) {
        // 구멍 너머에 바닥이 있는 변에만 난간을 세운다(바깥벽 자리 제외).
        const x = (s.a[0] + s.b[0]) / 2, z = (s.a[1] + s.b[1]) / 2, len = segLength(s);
        if (inShape(b, x + s.n[0] * (WALL + .1), z + s.n[1] * (WALL + .1))) base.box(x, y, z, s.n[0] ? .08 : len, 1, s.n[0] ? len : .08, C.metal);
      }
      else for (const h of holes) for (const [x, z, w, d] of [[h.x + h.w / 2, h.y, h.w, .08], [h.x + h.w / 2, h.y + h.d, h.w, .08], [h.x, h.y + h.d / 2, .08, h.d], [h.x + h.w, h.y + h.d / 2, .08, h.d]])
        if (x > b.x + .5 && x < b.x + b.w - .5 && z > b.y + .5 && z < b.y + b.d - .5) base.box(x, y, z, w, 1, d, C.metal);
    }
    // 바깥벽에 닿는 칸막이·계단은 벽 안쪽에 머물게 해 창과 겹치지 않게 합니다.
    const inset = roof ? 0 : WALL - .02;
    // 조각 건물은 실의 변이 바깥선 위에 있는지를 바깥선 선분으로 봅니다.
    const shell = b.pieces ? outline(b) : null;
    const onShell = (side, at, lo, hi) => shell.some(s => { const i = side === 'n' || side === 's' ? 0 : 1; return s.side === side && Math.abs(s.a[1 - i] - at) < .25 && Math.min(hi, Math.max(s.a[i], s.b[i])) - Math.max(lo, Math.min(s.a[i], s.b[i])) > (hi - lo) / 2; });
    const inner = q => {
      if (shell) { const x = q.x + (onShell('w', q.x, q.z, q.z + q.d) ? inset : 0), z = q.z + (onShell('n', q.z, q.x, q.x + q.w) ? inset : 0); return { x, z, w: q.x + q.w - (onShell('e', q.x + q.w, q.z, q.z + q.d) ? inset : 0) - x, d: q.z + q.d - (onShell('s', q.z + q.d, q.x, q.x + q.w) ? inset : 0) - z }; }
      const x = Math.max(q.x, b.x + inset), z = Math.max(q.z, b.y + inset); return { x, z, w: Math.min(q.x + q.w, b.x + b.w - inset) - x, d: Math.min(q.z + q.d, b.y + b.d - inset) - z };
    };
    // 실의 네 면(SIDES 순서): [바깥선에 닿지 않는가, 동서 방향인가, 놓는 자리, 바깥벽에 닿은 면의 벽 두께 가운데].
    // 층에서는 건물 바깥선에 있는 변을 바깥벽이 대신합니다. 벽 두께 안에 다 들어가는 좁은 실은 그 방향의 칸막이를 만들지 않습니다.
    const sidesFor = (q, all = roof || open) => {
      const sides = [[all || q.z > b.y + .25, true, q.z], [all || q.z + q.d < b.y + b.d - .25, true, q.z + q.d], [all || q.x > b.x + .25, false, q.x], [all || q.x + q.w < b.x + b.w - .25, false, q.x + q.w]];
      if (shell && !all) [['n', q.z, q.x, q.x + q.w], ['s', q.z + q.d, q.x, q.x + q.w], ['w', q.x, q.z, q.z + q.d], ['e', q.x + q.w, q.z, q.z + q.d]].forEach(([side, at, lo, hi], i) => { sides[i][0] = !onShell(side, at, lo, hi); });
      const half = WALL / 2;
      return sides.map(([used, ew, at], k) => [used, ew, at, shell ? at + (k % 2 ? -half : half) : ew ? (at < cz ? b.y + half : b.y + b.d - half) : at < cx ? b.x + half : b.x + b.w - half]);
    };
    // 뚫린 면마다 fn(동서 방향인가, 시작, 길이, 자리, 종류). 모서리의 기둥이 겹치도록 이웃 면의 자리까지 잇습니다.
    // 여러 조각 건물은 한 면이 바깥벽과 안쪽 경계에 걸칠 수 있어 구간마다 [시작, 끝, 자리]를 따로 정합니다.
    const openFaces = (r, q, fn, all = roof || open) => {
      const parts = sidesFor(q, all).map(([used, ew, at, rim], k) => {
        const lo = ew ? q.x : q.z, hi = lo + (ew ? q.w : q.d);
        if (!shell || all) return [[lo, hi, used ? at : rim]];
        // 면이 아주 짧아도(서버가 받는 가장 작은 실) 구간이 하나는 남아야 모서리 자리를 정할 수 있습니다.
        const i = ew ? 0 : 1, min = Math.min(.05, (hi - lo) / 2), on = shell.filter(s => s.side === SIDES[k] && Math.abs(s.a[1 - i] - at) < .25).map(s => [Math.max(lo, Math.min(s.a[i], s.b[i])), Math.min(hi, Math.max(s.a[i], s.b[i]))]).filter(([u, v]) => v - u > min).sort((p, q) => p[0] - q[0]), out = [];
        let u = lo; for (const [v, w] of on) { if (v - u > min) out.push([u, v, at]); out.push([v, w, at + (k % 2 ? -WALL : WALL) / 2]); u = w; }
        if (hi - u > min) out.push([u, hi, at]);
        return out;
      });
      SIDES.forEach((side, k) => {
        const kind = r.open?.[side]; if (!kind) return;
        const ew = k < 2, pick = list => k % 2 ? list[list.length - 1] : list[0], from = pick(parts[ew ? 2 : 0])[2], to = pick(parts[ew ? 3 : 1])[2];
        parts[k].forEach(([u, v, pos], j) => { const lo = (j ? u : from) - POST / 2, len = (j < parts[k].length - 1 ? v : to) + POST / 2 - lo; if (len > POST) fn(ew, lo, len, pos, kind); });
      });
    };
    for (const r of roomsFor(partId(b), f)) {
      if (only !== undefined && r.id !== only) continue;
      // 출입문은 wall·offset·span이 없는 옛 자료도 개구부(openings)·2D와 같은 벽 자리에 둡니다.
      const t = ROOM_TYPES[r.type] || ROOM_TYPES.other, door = r.type === 'door' ? attachedDoor(r) : null, q = rectOf(b, door ? (b.pieces ? doorRect(b, door) : door) : r);
      if (door) {
        const across = door.wall === 'n' || door.wall === 's', th = Math.max(.4, across ? q.d : q.w), w = across ? q.w : th, d = across ? th : q.d, x = q.x + q.w / 2, z = q.z + q.d / 2;
        // 층의 출입문은 벽의 개구부(wallGeo)로 그리고, 벽을 숨겨도 자리가 보이게 문턱만 남깁니다. 옥상에는 바깥벽이 없어 문을 세웁니다.
        if (roof) { full.box(x, y, z, w, 2.2, d, rgb(t.color)); low.box(x, y, z, w, LOW, d, rgb(t.color)); } else base.box(x, y, z, w, .07, d, rgb(t.color));
        continue;
      }
      const fl = FLOOR_TEX[r.type], m = inner(q), high = isHigh(b, f, r, conn), tallH = high ? FH + PARTITION : PARTITION;
      // 트인 층의 주차장은 아스팔트 바닥만 두고 칸막이를 세우지 않습니다.
      const parking = open && /주차/.test(r.name || '');
      if (parking) bays.push(q);
      base.box(q.x + q.w / 2, y, q.z + q.d / 2, q.w, .05, q.d, parking ? C.asphalt : rgb(t.color), !parking && fl ? { top: LAYER[fl[0]], k: fl[1] } : NOTEX);
      const sides = sidesFor(q);
      if (r.open) {
        // 바깥에서는 위층 바닥 밑까지, 실을 들여다보는 두 층 높이 실은 두 층을 한 번에 세웁니다.
        const h = roof ? PENTHOUSE : high && only !== undefined ? 2 * FH - .35 : FH - .35;
        // 두 층 높이 실의 기둥은 단면에서도 위층 높이까지 세워야 위층이 떠 보이지 않습니다.
        openFaces(r, q, (ew, lo, len, at, kind) => { openEdge(full, ew, lo, len, at, y, h, kind === 'rail'); openEdge(low, ew, lo, len, at, y, high ? FH - .35 : LOW, kind === 'rail'); });
      }
      if (r.type !== 'corridor' && !parking) {
        for (const [k, [used, ew, at, rim]] of sides.entries()) {
          if (r.open?.[SIDES[k]]) continue;
          const len = ew ? m.w : m.d; if (len <= .01) continue;
          const x = ew ? m.x + len / 2 : at, z = ew ? at : m.z + len / 2, pw = ew ? len : .14, pd = ew ? .14 : len;
          // 두 층 높이 실을 들여다볼 때는 위층 바깥벽이 안 보이므로 그 높이를 대신 세웁니다.
          // 벽 두께의 가운데에 세웁니다. 안쪽으로 더 들어가면 앞쪽을 잘라낼 때 띠가 남습니다(roomCut의 WALL + .02).
          if (!used) { if (high && only !== undefined) full.box(ew ? x : rim, y + FH - .35, ew ? rim : z, pw, PARTITION + .35, pd, C.wallIn, PAINT); continue; }
          full.box(x, y, z, pw, roof ? PENTHOUSE : tallH, pd, roof ? C.wall : C.wallIn, PAINT);
          low.box(x, y, z, pw, LOW, pd, C.wallIn, PAINT);
        }
        if (roof && q.w > .1 && q.d > .1) full.box(q.x + q.w / 2, y + PENTHOUSE, q.z + q.d / 2, q.w - .1, .15, q.d - .1, rgb(t.color));
      }
      const placedFurniture = furnitureIn(b, f, r);
      // 바닥에서 올라가는 스탠드 자리에는 자동 가구를 놓지 않습니다.
      const free = { x: q.x, z: q.z, w: q.w, d: q.d };
      if (r.stand && !roof) {
        standGeo(base, m, r.stand, y + .05, high);
        if (!high) { const cut = standDepth(m, r.stand); if (r.stand === 'n') free.z += cut; if (r.stand === 'w') free.x += cut; if (r.stand === 'n' || r.stand === 's') free.d -= cut; else free.w -= cut; }
      }
      if (placedFurniture.length) { for (const it of placedFurniture) putFurniture(base, it, q, y + .05); }
      else if (r.type === 'stairs') { if (m.w <= .01 || m.d <= .01) continue; const g = roof ? low : base, along = m.w >= m.d, n = 8; for (let i = 0; i < n; i++) { const h = .38 * (i + 1); along ? g.box(m.x + m.w * (i + .5) / n, y, m.z + m.d / 2, m.w / n, h, m.d * .8, C.slab) : g.box(m.x + m.w / 2, y, m.z + m.d * (i + .5) / n, m.w * .8, h, m.d / n, C.slab); } }
      else furnish(base, roomKind(r), free.x + .2, free.z + .2, free.w - .4, free.d - .4, y, full, r.open);
    }
    // 아래층의 두 층 높이 실이 뚫려 있으면 그 기둥이 이 층 높이까지 이어집니다(층을 벌려 보면 층마다 따로 보입니다).
    if (only === undefined) for (const r of tallBelow(b, f, conn)) openFaces(r, rectOf(b, r), (ew, lo, len, at) => { for (const g of [full, low]) openEdge(g, ew, lo, len, at, y - .35, FH, false); }, openFloor(b, f === 1 ? -1 : f - 1));
    if (open && only === undefined) parkingGeo(base, full, low, b, f, y, bays);
    return { base, full, low };
  }
  // 트인 주차장의 기둥(8m 안팎 간격)과 주차선(폭 2.5m, 길이 5m 안팎). 실을 그리지 않은 층은 바닥 전체가 주차장입니다.
  function parkingGeo(base, full, low, b, f, y, bays) {
    if (!roomsFor(partId(b), f).some(r => r.type !== 'door')) { bays = rectsOf(b).map(r => ({ x: r.x, z: r.y, w: r.w, d: r.d })); for (const q of bays) base.box(q.x + q.w / 2, y, q.z + q.d / 2, q.w, .05, q.d, C.asphalt); }
    for (const q of bays) {
      const n = Math.floor((q.w - 1) / 2.5), long = Math.min(5, q.d / 2 - .5);
      if (n < 1 || long < 2) continue;
      for (let i = 0; i <= n; i++) { const x = q.x + .5 + i * 2.5; for (const z of q.d >= 11 ? [q.z + .3 + long / 2, q.z + q.d - .3 - long / 2] : [q.z + .3 + long / 2]) base.box(x, y + .05, z, .12, .015, long, C.line); }
    }
    for (const [x, z] of parkingPosts(b)) { full.box(x, y, z, COLUMN, FH - .35, COLUMN, C.trim); low.box(x, y, z, COLUMN, LOW, COLUMN, C.trim); }
  }
  const COLUMN = .45;
  function parkingPosts(b) {
    const posts = [];
    for (const r of rectsOf(b)) {
      const nx = Math.max(1, Math.round(r.w / 8)), nz = Math.max(1, Math.round(r.d / 8));
      for (let i = 0; i <= nx; i++) for (let j = 0; j <= nz; j++) {
        const x = r.x + .3 + (r.w - .6) * i / nx, z = r.y + .3 + (r.d - .6) * j / nz;
        if (b.pieces && posts.some(p => Math.hypot(p[0] - x, p[1] - z) < 1)) continue; posts.push([x, z]);
      }
    }
    return posts;
  }
  // 이름이 「체육관」인 건물은 둥근 지붕을 얹습니다. 옥상 실을 따로 그렸거나 세 층이 넘으면 평지붕 그대로입니다.
  const rounded = (b, top) => !b.pieces && /체육관/.test(b.name || '') && top <= 3 && !roomsFor(partId(b), ROOF).length;
  function barrelGeo(g, b, y) {
    const wide = b.w >= b.d, span = (wide ? b.d : b.w) + .9, len = (wide ? b.w : b.d) + .9, rise = Math.min(3, span * .16), N = 14, cx = b.x + b.w / 2, cz = b.y + b.d / 2;
    const at = (u, i, e = 0) => { const t = i / N * 2 - 1, h = y + rise * (1 - t * t) + e, v = t * span / 2; return wide ? [cx + u, h, cz + v] : [cx + v, h, cz - u]; };
    for (let i = 0; i < N; i++) {
      g.quad(at(-len / 2, i + 1), at(len / 2, i + 1), at(len / 2, i), at(-len / 2, i), C.metalRoof);
      for (const k of [-1, 1]) { const u = k * (len / 2 - .45), a = at(u, i), c = at(u, i + 1), lo = p => [p[0], y, p[2]]; k > 0 ? g.quad(lo(c), lo(a), a, c, C.wall) : g.quad(lo(a), lo(c), c, a, C.wall); }
      for (let u = -len / 2; u <= len / 2 + .01; u += len / Math.max(4, Math.round(len / 4))) { const e = .16, q = Math.min(u, len / 2 - e); g.quad(at(q, i + 1, .07), at(q + e, i + 1, .07), at(q + e, i, .07), at(q, i, .07), C.trim); }
    }
  }
  const joined = (g, more) => { if (more) for (let i = 0; i < more.a.length; i++) g.a.push(more.a[i]); return g; };
  function roofGeo(b, top, conn) {
    const g = new Geo(), y = floorY(top + 1) - .35, cx = b.x + b.w / 2, cz = b.y + b.d / 2;
    for (const r of rectsOf(b)) g.box(r.x + r.w / 2, y, r.y + r.d / 2, r.w + .6, .5, r.d + .6, C.trim);
    for (const r of rectsOf(b)) g.box(r.x + r.w / 2, y + .5, r.y + r.d / 2, r.w, .06, r.d, C.roof, ROOFING);
    if (conn && CONNS.some(c => c !== b && c.id === b.id && !c.deleted)) {
      for (const s of linkWalls(b, top)) { const L = segLength(s), x = (s.a[0] + s.b[0]) / 2 + s.n[0] * .25, z = (s.a[1] + s.b[1]) / 2 + s.n[1] * .25; g.box(x, y + .5, z, s.n[0] ? .3 : L, .8, s.n[0] ? L : .3, C.wall, PARAPET); }
      return g;
    }
    if (!conn && rounded(b, top)) { barrelGeo(g, b, y + .5); return g; }
    if (b.pieces) for (const s of outline(b)) {
      // 볼록한 모서리는 조금 늘여 맞추고, 안쪽으로 꺾이는 모서리는 줄여 지붕 위로 튀어나오지 않게 합니다.
      const L = segLength(s), tx = (s.b[0] - s.a[0]) / L, tz = (s.b[1] - s.a[1]) / L, ext = (p, k) => inShape(b, p[0] + k * tx * .05 - s.n[0] * .05, p[1] + k * tz * .05 - s.n[1] * .05) ? -.1 : .4;
      const e0 = ext(s.a, -1), e1 = ext(s.b, 1), mid = (L + e1 - e0) / 2, long = L + e0 + e1, x = s.a[0] + tx * mid + s.n[0] * .25, z = s.a[1] + tz * mid + s.n[1] * .25, w = s.n[0] ? .3 : long, d = s.n[0] ? long : .3;
      g.box(x, y + .5, z, w, .8, d, C.wall, PARAPET); g.box(x, y + 1.3, z, w + .12, .1, d + .12, C.trim);
    }
    else for (const [x, z, w, d] of [[cx, b.y - .25, b.w + .6, .3], [cx, b.y + b.d + .25, b.w + .6, .3], [b.x - .25, cz, .3, b.d + .6], [b.x + b.w + .25, cz, .3, b.d + .6]]) { g.box(x, y + .5, z, w, .8, d, C.wall, PARAPET); g.box(x, y + 1.3, z, w + .12, .1, d + .12, C.trim); }
    // 옥상으로 이어지는 계단실의 머리. 맨 위층에 계단이 있고 옥상 실을 따로 그리지 않은 건물에만 얹습니다.
    if (!conn && !roomsFor(partId(b), ROOF).length) for (const r of roomsFor(partId(b), top).filter(r => r.type === 'stairs')) {
      const q = rectOf(b, r), h = b.pieces ? pieceAt(b, q.x + q.w / 2, q.z + q.d / 2) : b, w = Math.min(Math.max(q.w, 2.6), 5, h.w - 1), d = Math.min(Math.max(q.d, 2.6), 5, h.d - 1), fit = (c, h, lo, len) => Math.min(lo + len - h / 2 - .4, Math.max(lo + h / 2 + .4, c)), x = fit(q.x + q.w / 2, w, h.x, h.w), z = fit(q.z + q.d / 2, d, h.y, h.d), t = y + .56, k = z > cz ? -1 : 1;
      g.box(x, t, z, w, 2.4, d, C.wall, PARAPET); g.box(x, t + 2.4, z, w + .5, .22, d + .5, C.trim); g.box(x, t, z + k * d / 2, 1, 2, .1, C.frame);
    }
    return g;
  }
  // 건물·통로 하나의 모양 전부: 층마다 실과 벽 선분, 지붕과 그 위의 옥상 실.
  function partGeo(b, conn) {
    const fs = [...(conn ? [] : basementList(b)), ...[...b.fs].filter(f => f >= 1).sort((a, c) => a - c)], top = Math.max(...b.fs);
    const floors = fs.map(f => ({ f, out: !conn && exposed(b, f), ...floorGeo(b, f, conn), walls: (!conn && openFloor(b, f) ? [] : conn ? linkWalls(b, f) : outline(b)).map(s => ({ n: s.n, geo: joined(wallGeo(b, f, s, conn), conn ? null : trimGeo(b, f, s)) })) }));
    const attic = floorGeo(b, ROOF, conn), roof = roofGeo(b, top, conn), dy = baseOf(b);
    for (const fl of floors) for (const g of [fl.base, fl.full, fl.low, ...fl.walls.map(w => w.geo)]) lift(g.a, 0, dy);
    for (const g of [attic.base, attic.full, attic.low, roof]) lift(g.a, 0, dy);
    return { top, floors, attic, roof };
  }
  // 꼭짓점 목록의 from 자리부터 dy만큼 올립니다.
  function lift(a, from, dy) { if (dy) for (let i = from + 1; i < a.length; i += STRIDE) a[i] += dy; }
  // ---------------------------------------------------------------- 부지: 나무·길·운동장
  // 나무 본 세 그루. 고품질은 잎을 한 장씩 붙이고(법선은 덩어리 바깥쪽이라 빛이 부드럽습니다), 저품질은 둥근 덩어리만 씁니다.
  const LEAVES = [['#4f8f3c', '#7db54a', '#b5d86a'], ['#5d9a48', '#93c25c', '#c8e07f'], ['#a9672f', '#d08a3c', '#edb95a']], treeCache = new Map();
  function treeModel(kind, leafy, far = false) {
    const key = [kind, leafy, far].join(':'); if (treeCache.has(key)) return treeCache.get(key);
    let i0 = kind * 977 + 13; const R = () => (i0 = (i0 * 16807) % 2147483647) / 2147483647, g = new Geo(), pal = LEAVES[kind].map(rgb), mixc = (a, b, t) => a.map((v, i) => v + (b[i] - v) * t), H = 2.1 + R() * .4;
    g.cyl(0, 0, 0, .17, .17, H + .5, C.trunk); const blobs = [[0, H + 1.5, 0, 1.55]];
    for (let i = 0; i < (far ? 3 : 7); i++) { const a = i * (far ? 2.1 : .9) + R() * .5, r = 1 + R() * .6; blobs.push([Math.cos(a) * r, H + .8 + R() * 1.5, Math.sin(a) * r, .8 + R() * .5]); }
    for (const [x, y, z, r] of blobs) {
      const N = far || leafy ? 7 : 9, M = far || leafy ? 5 : 6, q = leafy ? .8 : 1.02, ball = (i, j) => { const u = i % N / N * 6.2832, w = j / M * 3.1416, n = [Math.sin(w) * Math.cos(u), Math.cos(w), Math.sin(w) * Math.sin(u)], c = leafy ? pal[0].map(v => v * .86) : mixc(pal[0], pal[1], Math.max(0, n[1]) * .8 + .2); return [x + n[0] * r * q, y + n[1] * r * q * .92, z + n[2] * r * q, ...n, ...c, 0, 0, MAT.leaf - 1]; };
      for (let i = 0; i < N; i++) for (let j = 0; j < M; j++) { const p = ball(i, j), b = ball(i + 1, j), d = ball(i + 1, j + 1), f = ball(i, j + 1); g.a.push(...p, ...b, ...d, ...p, ...d, ...f); }
      const n = leafy ? Math.floor(95 * r * r) : 0;
      for (let i = 0; i < n; i++) {
        const v = 1 - 2 * (i + .5) / n, w = Math.sqrt(1 - v * v), a = i * 2.39996 + R() * .4, o = [Math.cos(a) * w, v, Math.sin(a) * w], k = r * (.78 + R() * .3), s = .145 + R() * .125;
        const u = norm([R() - .5, R() - .5, R() - .5]), e1 = norm(cross(norm(o.map(c => c + (R() - .5) * 1.1)), u)), e2 = norm(cross(e1, o)), c = mixc(mixc(pal[0], pal[1], Math.min(1, .3 + (v + 1) * .4)), pal[2], R() * .65 * (v * .5 + .5)), at = (p, t) => [0, 1, 2].map(m => [x, y, z][m] + o[m] * k * (m === 1 ? .92 : 1) + e1[m] * s * p + e2[m] * s * .8 * t);
        const P = [[-1, 0], [0, -1], [1, 0], [0, 1]].map(([p, t]) => [...at(p, t), o[0], o[1] * .9 + .15, o[2], ...c, 1 + (p + 1) / 2, 1 + (t + 1) / 2, MAT.leaf - 1]); g.a.push(...P[0], ...P[1], ...P[2], ...P[0], ...P[2], ...P[3]);
      }
    }
    treeCache.set(key, g.a); return g.a;
  }
  // 비탈길: 낮은 땅에서 h까지 오르는 쐐기 모양. A·B가 낮은 쪽, C·D가 높은 쪽입니다.
  function rampGeo(g, r) {
    const x0 = r.x, x1 = r.x + r.w, z0 = r.y, z1 = r.y + r.d;
    const [A, B, Cc, D] = { n: [[x0, z1], [x1, z1], [x1, z0], [x0, z0]], s: [[x1, z0], [x0, z0], [x0, z1], [x1, z1]], e: [[x0, z0], [x0, z1], [x1, z1], [x1, z0]], w: [[x1, z1], [x1, z0], [x0, z0], [x0, z1]] }[r.dir];
    const at = (p, y) => [p[0], y, p[1]], mid = (p, q, t) => [p[0] + (q[0] - p[0]) * t, p[1] + (q[1] - p[1]) * t], lo = .05, hi = r.h + .05;
    g.quad(at(A, lo), at(B, lo), at(Cc, hi), at(D, hi), C.paver);
    g.quad(at(B, 0), at(Cc, 0), at(Cc, hi), at(B, lo), C.stone); g.quad(at(D, 0), at(A, 0), at(A, lo), at(D, hi), C.stone); g.quad(at(Cc, 0), at(D, 0), at(D, hi), at(Cc, hi), C.stone);
    // 걷는 길로 보이게 가로줄과 양옆 턱
    const run = r.dir === 'n' || r.dir === 's' ? r.d : r.w, n = Math.max(2, Math.floor(run / 1.6));
    for (let i = 1; i < n; i++) { const t = i / n, u = t + .12 / run; g.quad(at(mid(A, D, t), lo + (hi - lo) * t + .015), at(mid(B, Cc, t), lo + (hi - lo) * t + .015), at(mid(B, Cc, u), lo + (hi - lo) * u + .015), at(mid(A, D, u), lo + (hi - lo) * u + .015), C.curb); }
    const wide = Math.hypot(B[0] - A[0], B[1] - A[1]), e = Math.min(.3, wide / 8) / wide;
    for (const [p, q] of [[0, e], [1 - e, 1]]) g.quad(at(mid(A, B, p), lo + .12), at(mid(A, B, q), lo + .12), at(mid(D, Cc, q), hi + .12), at(mid(D, Cc, p), hi + .12), C.trim);
  }
  // 운동장은 이름으로 바닥을 고릅니다: 흙·모래·마사토가 들어가면 흙바닥, 농구·테니스·코트가 들어가면 코트, 나머지는 트랙과 잔디.
  // 트랙과 골대는 모양일 뿐 저장된 자료가 아닙니다. 작은 운동장에는 그리지 않습니다.
  function fieldGeo(g, f) {
    const x = f.x + f.w / 2, z = f.y + f.d / 2, wide = f.w >= f.d, sandy = /흙|모래|마사/.test(f.name || ''), court = /농구|테니스|배드민턴|족구|코트/.test(f.name || '');
    if (court) {
      g.box(x, 0, z, f.w, .05, f.d, C.court); const a = f.w * .86, b = f.d * .84; g.ring(x, z, a, b, .01, .06, .1, C.line); g.box(x, .05, z, wide ? .1 : a, .012, wide ? b : .1, C.line); const r = Math.min(a, b) * .15; g.ring(x, z, r * 2, r * 2, r, .062, .1, C.line); return;
    }
    if (Math.min(f.w, f.d) < 16) { g.box(x, 0, z, f.w, .04, f.d, sandy ? C.sand : C.lawn, sandy ? NOTEX : GRASS); return; }
    const R = Math.min(f.w, f.d) / 2 * .96, lanes = Math.min(4, Math.max(2, Math.floor(Math.min(f.w, f.d) / 9))), m = lanes * 1.1, W = f.w - .6, D = f.d - .6;
    g.ring(x, z, f.w, f.d, R, .022, .3, C.curb); g.ring(x, z, W - 2 * m, D - 2 * m, Math.max(.5, R - .3 - m), .025, undefined, sandy ? C.sand : C.lawn, sandy ? -1 : GRASS.top);
    g.ring(x, z, W, D, R - .3, .035, m, C.track); for (let k = 0; k <= lanes; k++) g.ring(x, z, W - k * 2.2, D - k * 2.2, Math.max(.5, R - .3 - k * 1.1), .045, .09, C.line);
    // 잔디 줄무늬와 경기장 선은 트랙 안쪽 네모에만 그립니다.
    const along = wide ? W : D, across = wide ? D : W, a = Math.max(8, along - 2 * m - across * .42), b = across - 2 * m - 2.4, S = (u, v, p, q, y, c, t) => wide ? g.box(x + u, y, z + v, p, .006, q, c, t) : g.box(x + v, y, z + u, q, .006, p, c, t), L = (u, v, p, q) => S(u, v, p, q, .04, C.line);
    if (!sandy) for (let k = 0; k < 8; k += 2) S(-a / 2 + a * (k + .5) / 8, 0, a / 8, b, .03, C.lawn2, GRASS);
    for (const k of [-1, 1]) { L(0, k * b / 2, a, .1); L(k * a / 2, 0, .1, b); L(k * (a / 2 - 4), 0, .1, b * .5); for (const t of [-1, 1]) L(k * (a / 2 - 2), t * b * .25, 4, .1); }
    L(0, 0, .1, b); const r = Math.min(4.5, b * .2); g.ring(x, z, r * 2, r * 2, r, .047, .1, C.line);
    const bar = (u, y, v, p, h, q) => wide ? g.box(x + u, y, z + v, p, h, q, C.white) : g.box(x + v, y, z + u, q, h, p, C.white);
    for (const k of [-1, 1]) { const u = k * a / 2; for (const t of [-1, 1]) { bar(u, 0, t * 2.2, .11, 2.1, .11); bar(u + k * 1.3, 0, t * 2.2, .06, 1, .06); bar(u + k * .65, 1, t * 2.2, 1.3, .05, .05); } bar(u, 2.05, 0, .11, .11, 4.5); bar(u + k * 1.3, .95, 0, .06, .06, 4.5); }
  }
  // 스탠드: 긴 쪽을 따라 계단 세 단. 가장 가까운 운동장을 바라보게 놓습니다.
  function standsGeo(g, f, fields) {
    const x = f.x + f.w / 2, z = f.y + f.d / 2, wide = f.w >= f.d, near = [...fields].sort((a, b) => Math.hypot(a.x + a.w / 2 - x, a.y + a.d / 2 - z) - Math.hypot(b.x + b.w / 2 - x, b.y + b.d / 2 - z))[0];
    const toward = near && (wide ? near.y + near.d / 2 > z : near.x + near.w / 2 > x) ? -1 : 1, len = wide ? f.w : f.d, dep = (wide ? f.d : f.w) / 3;
    const put = (u, y, v, p, h, q, c) => wide ? g.box(x + u, y, z + v, p, h, q, c) : g.box(x + v, y, z + u, q, h, p, c);
    for (let i = 0; i < 3; i++) { const v = toward * dep * (i - 1), h = .45 * (i + 1); put(0, 0, v, len, h, dep, i % 2 ? C.trim : C.curb); put(0, h, v + toward * dep * .12, len - .5, .07, dep * .5, C.seat); }
  }
  // 1층과 땅 위로 드러난 지하층에서 남쪽 바깥벽이 뚫린 구간 [x 시작, x 끝, z].
  const southPassages = b => [1, ...basementList(b).filter(f => exposed(b, f))].filter(f => hasFloor(b, f)).flatMap(f => outline(b).filter(s => s.side === 's').flatMap(s => openSpans(b, f, s, false).map(([p, q]) => [s.a[0] + p, s.a[0] + q, s.a[1]])));
  function groundGeo(fine = false) {
    const rnd = (i => () => (i = (i * 16807) % 2147483647) / 2147483647)(11);   // 다시 만들어도 나무는 같은 자리
    const g = new Geo(), S = SITE, cx = S.x + S.w / 2, cz = S.y + S.d / 2, far = Math.hypot(S.w, S.d) * 1.6, all = FACILITIES.filter(f => !f.deleted), places = all.filter(f => f.type !== 'terrace' && f.type !== 'ramp'), hard = places.filter(f => f.type !== 'green'), slopes = all.filter(f => f.type === 'ramp');
    const flat = (r, y, c, t = NOTEX, m = 0) => g.box(r.x + r.w / 2, 0, r.y + r.d / 2, r.w + 2 * m, y, r.d + 2 * m, c, t);
    // 부지 밖은 멀어질수록 옅어지는 풀밭입니다(셰이더의 Z). 실제 주변 모습은 그리지 않습니다.
    g.box(cx, -.3, cz, far * 2, .24, far * 2, C.grass, GRASS); g.box(cx, -.06, cz, S.w, .06, S.d, C.grass, GRASS);
    for (const [x, z, w, d] of [[cx, S.y, S.w, .3], [cx, S.y + S.d, S.w, .3], [S.x, cz, .3, S.d], [S.x + S.w, cz, .3, S.d]]) g.box(x, -.06, z, w, .16, d, C.curb);
    const parts = everyPart(), solid = parts.filter(b => Math.min(...b.fs) <= 1);
    // fn이 만든 모양을 (x, z)의 땅 높이(또는 h)만큼 올립니다.
    const raised = (x, z, fn, h = groundY(x, z)) => { const from = g.a.length; fn(); lift(g.a, from, h); };
    // 높은 땅은 건물 자리(트인 주차장이 묻히지 않게)와 비탈길 자리를 비우고 채웁니다.
    const terrain = terrainList();
    if (terrain.length) {
      const ramps = terrain.filter(f => f.type === 'ramp'), cuts = [...(typeof BLDGS === 'undefined' ? [] : BLDGS).filter(live).flatMap(footprint), ...ramps];
      for (const t of terrain.filter(f => f.type === 'terrace')) for (const s of cutRects([t], cuts)) { g.box(s.x + s.w / 2, -.06, s.y + s.d / 2, s.w, t.h + .01, s.d, C.stone); g.box(s.x + s.w / 2, t.h - .05, s.y + s.d / 2, s.w, .05, s.d, C.grass, GRASS); }
      for (const r of ramps) rampGeo(g, r);
    }
    for (const b of solid) for (const p of rectsOf(b)) { const x = p.x + p.w / 2, z = p.y + p.d / 2, h = Math.max(0, Math.min(groundY(x, z), baseOf(b) - (b.bf || 0) * FH)); // 조각마다 그 자리의 땅 높이. 높인 포장은 높은 땅 끝에서 잘라 공중에 뜨지 않게 합니다.
      const apron = (m, y, c) => { const on = h ? terrain.filter(t => t.type === 'terrace' && Math.abs(t.h - h) < .01) : []; { const r = { x: p.x - m, y: p.y - m, w: p.w + 2 * m, d: p.d + 2 * m }; if (!on.length) flat(r, y, c); else for (const t of on) { const x0 = Math.max(r.x, t.x), x1 = Math.min(r.x + r.w, t.x + t.w), y0 = Math.max(r.y, t.y), y1 = Math.min(r.y + r.d, t.y + t.d); if (x1 > x0 && y1 > y0) flat({ x: x0, y: y0, w: x1 - x0, d: y1 - y0 }, y, c); } } };
      raised(x, z, () => { apron(1.75, .03, C.curb); apron(1.6, .04, C.paver); }, h); }
    // 정문에서 가까운 1층 바깥 출입문까지의 길. 건물이나 운동장을 가로지르게 되면 그리지 않습니다.
    const doors = solid.filter(b => BLDGS.includes(b) && !baseOf(b)).flatMap(b => outline(b).flatMap(s => { const L = segLength(s), tx = (s.b[0] - s.a[0]) / L, tz = (s.b[1] - s.a[1]) / L; return openings(b, 1, s).filter(o => o.door).map(o => { const m = (o.u0 + o.u1) / 2; return { x: s.a[0] + tx * m + s.n[0] * 1.5, z: s.a[1] + tz * m + s.n[1] * 1.5, n: s.n, w: o.u1 - o.u0 }; }); })).filter(d => !occupied(d.x, d.z, 0)), roads = [];
    for (const gt of places.filter(f => f.type === 'gate')) {
      const p = [gt.x + gt.w / 2, gt.y + gt.d / 2], width = Math.min(4.5, Math.max(2.4, Math.min(gt.w, 6) - 1)), strip = (a, b) => ({ x: Math.min(a[0], b[0]) - width / 2, y: Math.min(a[1], b[1]) - width / 2, w: Math.abs(a[0] - b[0]) + width, d: Math.abs(a[1] - b[1]) + width });
      const free = r => ![...parts.flatMap(rectsOf), ...hard.filter(f => !['gate', 'road', 'walk', 'schoolpath'].includes(f.type)), ...places.filter(f => f.type === 'green')].some(o => r.x < o.x + o.w - .1 && o.x < r.x + r.w - .1 && r.y < o.y + o.d - .1 && o.y < r.y + r.d - .1);
      for (const d of [...doors].sort((a, b) => Math.hypot(a.x - p[0], a.z - p[1]) - Math.hypot(b.x - p[0], b.z - p[1]))) {
        const e = [d.x + d.n[0] * width / 2, d.z + d.n[1] * width / 2], out = [e[0] + d.n[0] * 4, e[1] + d.n[1] * 4], ways = [[p, [p[0], e[1]], e], [p, [e[0], p[1]], e], [p, [p[0], out[1]], out, e], [p, [out[0], p[1]], out, e]];
        const way = ways.map(w => w.slice(1).map((q, i) => strip(w[i], q))).find(w => w.every(free)); if (way) { roads.push(...way); break; }
      }
    }
    for (const r of roads) raised(r.x + r.w / 2, r.y + r.d / 2, () => flat(r, .034, C.curb, NOTEX, .25)); for (const r of roads) raised(r.x + r.w / 2, r.y + r.d / 2, () => flat(r, .044, C.paver));
    const shrub = (x, z, r, tone) => { const c = C.shrub.map((v, i) => v + (C.shrub2[i] - v) * tone), N = 8, M = 4, P = (i, j) => { const u = i % N / N * 6.2832, w = j / M * 1.9, n = [Math.sin(w) * Math.cos(u), Math.cos(w), Math.sin(w) * Math.sin(u)]; return [x + n[0] * r, r * .45 + n[1] * r * .8, z + n[2] * r, ...n, ...c, 0, 0, MAT.leaf - 1]; }; for (let i = 0; i < N; i++) for (let j = 0; j < M; j++) { const p = P(i, j), b = P(i + 1, j), d = P(i + 1, j + 1), f = P(i, j + 1); g.a.push(...p, ...b, ...d, ...p, ...d, ...f); } };
    for (const f of places) {
      const col = rgb((FACILITY_TYPES[f.type] || { color: '#cccccc' }).color), x = f.x + f.w / 2, z = f.y + f.d / 2, from = g.a.length;
      if (f.type === 'field') fieldGeo(g, f);
      else if (f.type === 'stands') standsGeo(g, f, hard.filter(o => o.type === 'field'));
      else if (f.type === 'gate') { for (const s of [-1, 1]) { const px = f.x + (s < 0 ? .7 : f.w - .7); g.box(px, 0, z, 1.2, 4, 1.2, C.wall, PARAPET); g.box(px, 0, z, 1.4, .4, 1.4, C.stone); g.box(px, 4, z, 1.5, .18, 1.5, C.trim); } g.box(x, 3.4, z, Math.max(.2, f.w - 2.6), .5, .5, C.trim); }
      else if (f.type === 'green') {
        flat(f, .05, C.curb, NOTEX, .15); flat(f, .07, C.grass, GRASS); const n = Math.min(90, Math.floor(f.w * f.d / 7)), rows = /텃밭|화단|꽃밭/.test(f.name || '') && Math.min(f.w, f.d) > 3 ? Math.min(14, Math.floor((f.d - .6) / 1.8)) : 0;
        for (let j = 0; j < rows; j++) { const z0 = f.y + .3 + (f.d - .6) * (j + .5) / rows; g.box(x, .02, z0, f.w - 1.2, .16, 1.05, C.soil2); for (let u = f.x + 1.1; u < f.x + f.w - 1; u += Math.max(.95, f.w / 24)) shrub(u, z0, .26 + rnd() * .14, rnd()); }
        if (!rows) if (Math.min(f.w, f.d) > 1.6) for (let i = 0; i < n; i++) shrub(f.x + .8 + rnd() * (f.w - 1.6), f.y + .8 + rnd() * (f.d - 1.6), .35 + rnd() * .35, rnd());
      } else if (['road', 'walk', 'schoolpath'].includes(f.type)) {
        flat(f, .036, C.curb, NOTEX, .25); flat(f, .05, f.type === 'road' ? C.asphalt : C.paver); const len = Math.max(f.w, f.d); if (f.type === 'road' && Math.min(f.w, f.d) > 4) for (let i = 1; i < len - 2; i += 4) f.w >= f.d ? g.box(f.x + i + 1, .05, z, 2, .01, .14, C.line) : g.box(x, .05, f.y + i + 1, .14, .01, 2, C.line);
      } else g.box(x, 0, z, f.w, .06, f.d, col);
      lift(g.a, from, groundY(x, z));
    }
    // 건물 앞 화단: 문과 길, 다른 시설을 피해 남쪽 벽을 따라 심습니다.
    // 남쪽 면이 뚫린 구간 앞에는 덤불을 심지 않습니다(드나드는 자리).
    const passages = solid.filter(b => BLDGS.includes(b)).flatMap(southPassages);
    let bushes = 0; for (const b of solid) if (BLDGS.includes(b)) for (const p of rectsOf(b)) for (let x = p.x + .8; x < p.x + p.w - .6 && bushes < 700; x += .62) { const z = p.y + p.d + .85 + rnd() * .35; if (occupied(x, z, .3) || passages.some(([p, q, at]) => x > p - .5 && x < q + .5 && Math.abs(z - at) < 1.5) || doors.some(d => Math.hypot(d.x - x, d.z - z) < d.w / 2 + 1.8) || [...hard, ...roads, ...slopes].some(f => within(f, x, z, .5))) continue; raised(x, z, () => shrub(x, z, .36 + rnd() * .22, rnd() * .7)); bushes++; }
    // 정문 길가의 등과 벤치: 꾸밈입니다. 건물과 다른 시설, 갈라진 길은 비웁니다.
    const extras = []; for (const r of roads) {
      const wide = r.w >= r.d, len = Math.max(r.w, r.d), at = (u, v) => wide ? [r.x + u, r.y + r.d / 2 + v] : [r.x + r.w / 2 + v, r.y + u], half = Math.min(r.w, r.d) / 2;
      const clear = ([x, z]) => !occupied(x, z, .8) && ![...places, ...slopes, ...roads].some(f => f !== r && within(f, x, z, .9)), put = (x, y, z, p, h, q, c) => wide ? g.box(x, y, z, p, h, q, c) : g.box(x, y, z, q, h, p, c);
      for (let u = 6, k = 0; u < len - 4; u += 6.5, k++) {
        const side = k % 4 < 2 ? 1 : -1, [x, z] = at(u, side * (half + .75)); if (!clear([x, z])) continue; extras.push([x, z]); const from = g.a.length;
        if (k % 2) { put(x, .4, z, 1.7, .07, .46, C.bench); for (const s of [-.65, .65]) wide ? g.box(x + s, 0, z, .08, .4, .4, C.metal) : g.box(x, 0, z + s, .4, .4, .08, C.metal); const [bx, bz] = at(u, side * (half + 1)); put(bx, .6, bz, 1.7, .32, .06, C.bench); }
        else { g.cyl(x, 0, z, .16, .16, .12, C.stone); g.cyl(x, .1, z, .055, .055, 2.9, C.dark); g.ball(x, 3.15, z, .24, C.white); }
        lift(g.a, from, groundY(x, z));
      }
    }
    // 나무: 부지 가장자리를 따라 한 줄, 안쪽은 드문드문, 부지 밖은 멀리 옅게.
    const spots = [], plant = (x, z, k) => { if (occupied(x, z, 3.4) || [...places, ...slopes, ...roads].some(f => within(f, x, z, 1.6)) || extras.some(p => Math.hypot(p[0] - x, p[1] - z) < 2.4) || spots.some(p => Math.hypot(p[0] - x, p[1] - z) < 3.6)) return; spots.push([x, z, k * (.8 + rnd() * .35)]); };
    const gap = Math.max(6.4, (S.w + S.d) / 34); for (let x = S.x + 3; x < S.x + S.w - 2; x += gap) { plant(x + rnd(), S.y + 2.6, 1); plant(x + rnd(), S.y + S.d - 2.6, 1); } for (let z = S.y + 8; z < S.y + S.d - 6; z += gap) { plant(S.x + 2.6, z + rnd(), 1); plant(S.x + S.w - 2.6, z + rnd(), 1); }
    for (let i = 0; i < 40; i++) plant(S.x + 3 + rnd() * (S.w - 6), S.y + 3 + rnd() * (S.d - 6), .9);
    // 넓은 빈터에는 두세 그루씩 모아 심습니다. 넓이에 맞추고 많아도 여덟 무리입니다.
    for (let i = 0, n = Math.min(8, Math.round(S.w * S.d / 1500)); i < n; i++) { const x = S.x + 8 + rnd() * (S.w - 16), z = S.y + 8 + rnd() * (S.d - 16); if (spots.some(p => Math.hypot(p[0] - x, p[1] - z) < 13)) continue; for (let k = 0; k < 3; k++) plant(x + Math.cos(k * 2.1 + i) * 2.6, z + Math.sin(k * 2.1 + i) * 2.6, [1.05, .85, .7][k]); }
    const inner = spots.length; for (let i = 0; i < 330; i++) { const a = rnd() * 6.2832, r = .54 + rnd() * .8, x = cx + Math.cos(a) * S.w * r * 1.25, z = cz + Math.sin(a) * S.d * r * 1.25; if (!within(S, x, z, 5) && Math.sin(x * .061 + 2) + Math.sin(z * .053 + x * .02) > -.35) plant(x, z, 1.15); }
    spots.forEach(([x, z, k], i) => { const near = i < inner || within(S, x, z, 16), kind = [0, 1, 2, 0, 1][Math.floor(rnd() * 5)]; raised(x, z, () => g.stamp(treeModel(kind, fine && near, !near), x, 0, z, k, rnd() * 6.28, .9 + rnd() * .2)); });
    return g;
  }

  // ---------------------------------------------------------------- 장면 만들기
  function build() {
    const delRooms = r => [r.base, r.full, r.low].forEach(del);
    for (const p of parts) { p.floors.forEach(f => { delRooms(f); f.walls.forEach(w => del(w.mesh)); }); delRooms(p.attic); del(p.roof); del(p.pad); }
    parts = [];
    // 부지는 층을 벌리거나 실·가구만 바뀔 때에는 그대로 씁니다(나무가 많아 다시 만드는 데 시간이 듭니다).
    const doorsOf = b => live(b) ? roomsFor(partId(b), 1).filter(r => r.type === 'door') : 0, key = JSON.stringify([quality, SITE, FACILITIES, BLDGS, CONNS, BLDGS.map(doorsOf), BLDGS.map(b => live(b) ? southPassages(b) : 0)]);
    if (!ground || key !== groundKey) { del(ground); ground = mesh(groundGeo(quality === 'high')); groundKey = key; }
    for (const [list, conn] of [[BLDGS, false], [CONNS, true]]) for (const b of list) {
      if (!live(b)) continue;
      const g = partGeo(b, conn), rooms = r => ({ base: mesh(r.base), full: mesh(r.full), low: mesh(r.low) });
      const floors = g.floors.map(f => ({ f: f.f, out: f.out, ...rooms(f), walls: f.walls.map(w => ({ n: w.n, mesh: mesh(w.geo) })) }));
      // 땅에서 떠 있는 층이나 높인 1층 아래는 받침으로 채웁니다.
      const bottom = baseOf(b) + (b.fs[0] > 1 ? floorY(b.fs[0]) : -(b.bf || 0) * FH) - .35;
      const under = new Geo(), edge = b.pieces ? .02 : .4; if (!conn && bottom > .01) for (const r of rectsOf(b)) under.box(r.x + r.w / 2, -.04, r.y + r.d / 2, r.w - edge, bottom + .04, r.d - edge, C.base);
      const pad = under.a.length ? mesh(under) : null;
      parts.push({ b, conn, floors, top: g.top, pad, attic: rooms(g.attic), roof: mesh(g.roof) });
    }
    dirty = true;
  }
  // 지붕은 맨 위층까지 보일 때 외관에서(또는 옥상 층을 골랐을 때, 층 벌리기 때는 맨 위에) 덮고, 옥상 실은 층 제한이 없을 때 지붕과 함께 보입니다.
  function roofShown(v, top, cut, exp = false) { const slab = Math.min(limitOf(v), top) === top && (exp || !cut || v === String(ROOF)); return { slab, attic: slab && limitOf(v) === 99 }; }
  const I4 = new Float32Array([1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1]);
  function items() {
    const maxF = maxFloor(), exp = exploding(), cut = view.cut || exp, out = maxF < 0 ? [] : [[ground, I4]], add = (...m) => m.forEach(x => out.push([x, I4]));
    for (const p of parts) {
      if (!shown(p.b)) continue;
      const topShown = Math.min(maxF, p.top), roof = roofShown(floor, p.top, room ? p.top >= room.f : view.cut, exp); if (p.pad && maxF > 0 && !exp) add(p.pad);
      for (const f of p.floors) {
        if (f.f > topShown || f.f < 0 && maxF > 0 && !exp && !f.out) continue;
        const open = room ? f.f >= room.f : cut;   // 실을 들여다볼 때 아래층은 온전한 외관으로 둡니다
        add(f.base, open ? f.low : f.full);
        for (const w of f.walls) if (!wallHidden(w.n, room ? cutYaw() : view.yaw, open)) add(w.mesh);
      }
      if (roof.slab) add(p.roof);
      if (roof.attic) add(p.attic.base, cut ? p.attic.low : p.attic.full);
    }
    if (room && room.mesh) add(room.mesh);
    return out;
  }
  // ---------------------------------------------------------------- 실 들여다보기
  // 고른 실(room)을 정면에서 크게 봅니다. 앞쪽의 벽·칸막이·가구는 치우고, 고른 실의 나머지 벽은 천장 높이까지 세우고, 주변은 옅게 합니다.
  // fly = 시점을 옮기는 중 { from, to, t0, ms }, before = 들어가기 전에 보던 방향.
  let room = null, fly = null, before = null;
  const FLY = ['yaw', 'pitch', 'dist', 'tx', 'ty', 'tz'], cutYaw = () => fly ? fly.to.yaw : view.yaw;
  function roomFind(key) {
    const [pid, f, rid] = String(key).split('|');
    for (const p of parts) {
      if (partId(p.b) !== pid || !p.floors.some(x => String(x.f) === f)) continue;
      const r = roomsFor(pid, +f).find(x => String(x.id) === rid && x.type !== 'door'); if (r) return { key, b: p.b, conn: p.conn, f: +f, r, q: rectOf(p.b, r), high: isHigh(p.b, +f, r, p.conn) };
    }
    return null;
  }
  // 정면 = 칠판이 있으면 칠판을 마주 보는 쪽, 없으면 넓은 벽과 창(바깥벽)을 마주 보는 쪽. 같은 조건이면 덜 도는 쪽입니다.
  function roomYaw({ b, f, r, q }, from = 0) {
    const turn = y => Math.abs(Math.atan2(Math.sin(y - from), Math.cos(y - from))), board = furnitureIn(b, f, r).find(it => it.kind === 'blackboard');
    const sides = [[0, q.z - b.y, q.w, it => it.y + it.d / 2], [Math.PI, b.y + b.d - q.z - q.d, q.w, it => 100 - it.y - it.d / 2], [Math.PI / 2, q.x - b.x, q.d, it => it.x + it.w / 2], [-Math.PI / 2, b.x + b.w - q.x - q.w, q.d, it => 100 - it.x - it.w / 2]];
    if (board) return sides.reduce((a, s) => s[3](board) < a[3](board) ? s : a)[0];
    if (FACING.includes(roomKind(r)) && !furnitureIn(b, f, r).length) return 0;
    const score = ([y, gap, len]) => (len >= Math.max(q.w, q.d) - .5 ? 3 : 0) + (gap < .3 ? 2 : 0) - turn(y) / 10;
    return sides.reduce((a, s) => score(s) > score(a) ? s : a)[0];
  }
  function roomView(o, asp, from) {
    const yaw = roomYaw(o, from), side = Math.abs(Math.sin(yaw)) > .5, w = side ? o.q.d : o.q.w, d = side ? o.q.w : o.q.d, t = Math.tan(FOV), h = o.high ? FH + PARTITION : PARTITION;
    return { yaw: yaw + Math.round((from - yaw) / (2 * Math.PI)) * 2 * Math.PI, pitch: .4, dist: Math.max((w + .7) / 2 / (t * asp), (h + 1.6) / 2 / t) + d / 2, tx: o.q.x + o.q.w / 2, ty: floorY(o.f) + baseOf(o.b) + h * .32, tz: o.q.z + o.q.d / 2 };
  }
  // 카메라 쪽을 향한 면의 바깥을 지우는 값. 바깥벽에 닿은 면은 벽 두께까지, 칸막이는 그 두께까지 지웁니다.
  function roomCut(o, yaw, p) {
    const { b, q } = o, out = [0, 1, 0, 1], near = [], y = floorY(o.f) + baseOf(b);
    for (const s of outline(b)) {
      if (!wallHidden(s.n, yaw, true)) continue; const i = s.n[0] ? 0 : 2, k = s.n[0] || s.n[1], at = i ? (k > 0 ? q.z + q.d : q.z) : (k > 0 ? q.x + q.w : q.x), edge = b.pieces ? s.a[i ? 1 : 0] : i ? (k > 0 ? b.y + b.d : b.y) : (k > 0 ? b.x + b.w : b.x);
      // 조각 건물은 실 옆을 지나는 선분만 봅니다.
      if (b.pieces) { const j = i ? 0 : 1, lo = i ? q.x : q.z, len = i ? q.w : q.d; if (Math.min(lo + len, Math.max(s.a[j], s.b[j])) - Math.max(lo, Math.min(s.a[j], s.b[j])) <= 0) continue; }
      if (Math.abs(edge - at) >= (near[i] ?? Infinity)) continue; near[i] = Math.abs(edge - at);
      out[i] = k; out[i + 1] = k * at - (near[i] < .3 ? WALL + .02 : o.r.open?.[i ? (k > 0 ? 's' : 'n') : k > 0 ? 'e' : 'w'] ? POST / 2 + .02 : .09);
    }
    return { Q: out, B: [q.x - .2, q.z - .2, q.x + q.w + .2, q.z + q.d + .2], W: [y + .055 + (1 - p) * (o.high ? 2 : 1) * FH, .5 * p, y - .02, y + (o.high ? 2 : 1) * FH] };
  }
  const NOCUT = { Q: [0, 1, 0, 1], B: [0, 0, 0, 0], W: [1e4, 0, 0, 0] };
  function setCutUniforms(u, c) { for (const k of ['Q', 'B', 'W']) if (u[k]) gl.uniform4fv(u[k], c[k]); }
  const inRoom = (x, z, f) => f === room.f && x > room.q.x - .3 && z > room.q.z - .3 && x < room.q.x + room.q.w + .3 && z < room.q.z + room.q.d + .3;
  const roomBusy = () => !!picker || (!placing && typeof editBusy === 'function' && editBusy());
  function setRoom(o) { del(room?.mesh); room = o; if (o) { const g = floorGeo(o.b, o.f, o.conn, o.r.id).full; lift(g.a, 0, baseOf(o.b)); o.mesh = mesh(g); } drawCard(); dirty = true; }
  function enterRoom(key) {
    const o = roomBusy() ? null : roomFind(key); if (!o) return false;
    if (!room) before = { yaw: view.yaw, pitch: view.pitch };
    setRoom(o); needFit = 'room'; if (floor !== String(o.f)) selectFloor(String(o.f)); return true;
  }
  function leaveRoom() { if (!room) return; setRoom(null); needFit = 'back'; }
  function stepRoom(d) {
    const list = roomsFor(partId(room.b), room.f).filter(r => r.type !== 'door'), i = list.findIndex(r => r.id === room.r.id);
    enterRoom(`${partId(room.b)}|${room.f}|${list[(i + d + list.length) % list.length].id}`);
  }
  // 저장된 자료만 적습니다. 가구 자료가 없는 실은 예시 모습이거나 비어 있다고 알립니다.
  function drawCard() {
    const card = document.getElementById('room3d'); if (!card) return; card.hidden = !room; if (!room) return;
    const { b, f, r } = room, n = (window.CampusDeviceMap?.badgeGroups?.() || []).filter(g => inRoom(g.x, g.y, g.f)).reduce((s, g) => s + g.parts.reduce((t, it) => t + it.n, 0), 0);
    const own = furnitureIn(b, f, r).length, demo = roomKind(r) !== 'empty', plain = r.type === 'stairs' || r.type === 'corridor';
    document.getElementById('room3dName').textContent = r.name;
    document.getElementById('room3dInfo').textContent = [`${NAMES[b.id] || b.id} ${f < 0 ? `지하 ${-f}` : f}층`, room.high ? '두 층 높이' : '', n ? `기기 ${n}대` : '', own ? '가구: 실 배치도' : plain ? '' : demo ? '가구: 기본 모습(예시)' : '가구 자료 없음'].filter(Boolean).join(' · ');
    document.getElementById('room3dPlan').hidden = !window.CampusDeviceMap?.openRoom || !document.getElementById('seatLayerToggle')?.checked;
  }
  // 화면 좌표(-1~1)의 시선이 처음 닿는 층 바닥의 실. 단면이거나 층을 벌렸을 때만 고릅니다.
  function roomAt(v, nx, ny, asp) {
    const lim = limitOf(floor), exp = exploding(); if (!exp && (lim === 99 || !view.cut && !room)) return null;
    const { e, f, r, u } = basis(v), t = Math.tan(FOV), d = [0, 1, 2].map(i => f[i] + r[i] * nx * t * asp + u[i] * ny * t); let best = null;
    for (const p of parts) if (shown(p.b)) for (const fl of p.floors) {
      if (!exp && fl.f !== lim) continue; const k = (floorY(fl.f) + baseOf(p.b) + .05 - e[1]) / d[1], x = e[0] + d[0] * k, z = e[2] + d[2] * k;
      if (!(k > 0) || best && k >= best.k || !inShape(p.b, x, z)) continue;
      const hit = roomsFor(partId(p.b), fl.f).filter(q => q.type !== 'door').map(q => ({ q, a: rectOf(p.b, q) })).filter(({ a }) => x >= a.x && x <= a.x + a.w && z >= a.z && z <= a.z + a.d).sort((g, h) => g.a.w * g.a.d - h.a.w * h.a.d)[0];
      best = { k, key: hit ? `${partId(p.b)}|${fl.f}|${hit.q.id}` : null };
    }
    return best && best.key;
  }
  function flyTo(to) {
    const still = typeof matchMedia === 'function' && matchMedia('(prefers-reduced-motion: reduce)').matches;
    fly = { from: Object.fromEntries(FLY.map(k => [k, view[k]])), to, t0: null, ms: still ? 0 : 900 }; dirty = true;
  }
  function stepFly(now) {
    fly.t0 ??= now; const p = fly.ms ? Math.min(1, (now - fly.t0) / fly.ms) : 1, s = p * p * (3 - 2 * p);
    for (const k of FLY) view[k] = k === 'dist' ? fly.from.dist * Math.pow(fly.to.dist / fly.from.dist, s) : fly.from[k] + (fly.to[k] - fly.from[k]) * s;
    if (room) room.p = Math.max(room.p || 0, s); dirty = true; if (p >= 1) fly = null;
  }
  const colorOf = c => { try { return cameraColor(c, false); } catch { return '#dc2626'; } };
  // 붙인 곳에 따른 높이(그 층 바닥에서 m). 붙인 곳이 없는 예전 자료는 지금까지의 자리 그대로입니다.
  const MOUNT_Y = { ceiling: 2.78, wall: 2.4, corner: 2.55, pole: 3.2 };
  // 트인 층의 바깥선 s 위 자리 along(x 또는 z), 바닥에서 h 높이에 실제 면이 있는가: 주차장 기둥이나 실의 칸막이.
  function solidAt(o, f, s, along, h) {
    const i = s.n[0] ? 1 : 0, at = s.a[1 - i];
    if (parkingPosts(o).some(p => Math.abs(p[1 - i] - at) < .31 && Math.abs(p[i] - along) <= COLUMN / 2)) return true;
    return roomsFor(partId(o), f).some(r => {
      if (r.type === 'door' || r.type === 'corridor' || /주차/.test(r.name || '') || r.open?.[s.side]) return false;
      const q = rectOf(o, r), lo = i ? q.z : q.x, face = { n: q.z, s: q.z + q.d, w: q.x, e: q.x + q.w }[s.side];
      return Math.abs(face - at) < .25 && along >= lo && along <= lo + (i ? q.d : q.w) && h < (isHigh(o, f, r, false) ? FH + PARTITION : PARTITION);
    });
  }
  // 바깥 법선이 n인 o의 바깥벽 가운데 (x, z) 뒤, 높이 y(절대)인 자리가 뚫려 있으면 그 층의 천장 높이, 아니면 null.
  function openWallAt(o, n, x, z, y) {
    const conn = CONNS.includes(o), low = v => (v < 0 ? v : v - 1) * FH, h = y - baseOf(o), f = [...(conn ? [] : basementList(o)), ...o.fs].find(v => h >= low(v) && h < low(v) + FH - .35);
    if (f === undefined) return null;
    const open = outline(o).some(s => {
      if (s.n[0] !== n[0] || s.n[1] !== n[1]) return false;
      const i = s.n[0] ? 1 : 0, p = [x, z], out = (p[1 - i] - s.a[1 - i]) * s.n[1 - i], u = (p[i] - s.a[i]) * Math.sign(s.b[i] - s.a[i]);
      if (!(out > -.3 && out < .8)) return false;
      // 트인 주차장 층은 바깥벽을 세우지 않으므로, 기둥·칸막이가 없는 자리는 뚫린 면과 같습니다.
      return openSpans(o, f, s, conn).some(([v, w]) => u > v && u < w) || openFloor(o, f) && u > -.5 && u < segLength(s) + .5 && !solidAt(o, f, s, p[i], h - low(f));
    });
    return open ? baseOf(o) + low(f) + FH - .35 : null;
  }
  // 실외 CCTV 둘레(0.8m 안)의 바깥벽. hang이 있으면 그 벽은 뚫려 있습니다.
  // 조각 사각형의 변이 아니라 바깥선만 봅니다(조각의 이음매는 벽이 아닙니다). 거리가 같으면 n·s·w·e 순서입니다.
  function outWalls(c, y) {
    const p = [c.x, c.y], faces = o => outline(o).sort((a, q) => SIDES.indexOf(a.side) - SIDES.indexOf(q.side)).map(s => { const i = s.n[0] ? 1 : 0; return { n: s.n, gap: (p[1 - i] - s.a[1 - i]) * s.n[1 - i], u: p[i] - Math.min(s.a[i], s.b[i]), len: Math.abs(s.b[i] - s.a[i]) }; });
    return [...BLDGS, ...CONNS].filter(live).flatMap(o => faces(o).filter(s => s.u > -.5 && s.u < s.len + .5 && s.gap > -.05 && s.gap < .8).map(s => ({ ...s, hang: openWallAt(o, s.n, c.x, c.y, y) }))).sort((a, q) => a.gap - q.gap);
  }
  const wallMount = c => c.mount === 'wall' || c.mount === 'corner';
  function camPoint(c) {
    const b = BLDGS.find(b => b.id === c.b) || CONNS.find(b => b.id === c.b);
    if (c.mount) {
      const out = c.f === 0, roof = c.f === ROOF ? floorY((b ? Math.max(...b.fs) : 4) + 1) + .2 : 0, y0 = out ? groundY(c.x, c.y) : (roof || floorY(c.f)) + baseOf(b);
      const at = { x: c.x, y: y0 + (out ? 3.2 : MOUNT_Y[c.mount]), z: c.y, ground: y0 + (out ? .15 : .2), base: y0 };
      // 붙였던 바깥벽을 나중에 뚫었으면 위층 바닥 밑으로 들여 천장에 매단 모습으로 그립니다(저장된 자리는 그대로).
      if (out && wallMount(c)) {
        const near = outWalls(c, at.y).slice(0, c.mount === 'corner' ? 2 : 1);
        if (near.length && near.every(s => s.hang !== null)) for (const s of near) { at.x -= s.n[0] * (s.gap + .15); at.z -= s.n[1] * (s.gap + .15); at.hang = s.hang; }
      }
      return at;
    }
    const y = c.f === 0 || c.f === null || c.f === undefined ? 3 : c.f === ROOF ? floorY((b ? Math.max(...b.fs) : 4) + 1) + 1 : floorY(c.f) + 2.6, ground = c.f === 0 || c.f === null || c.f === undefined ? .15 : c.f === ROOF ? y - 1 + .28 : floorY(c.f) + .2;   // 옥상 부채꼴은 지붕 윗면(+.21)과 옥상 실 바닥 위
    const up = c.f === 0 || c.f === null || c.f === undefined ? groundY(c.x, c.y) : baseOf(b);
    return { x: c.x, y: y + up, z: c.y, ground: ground + up };
  }
  function visibleCameras() {
    if (!document.getElementById('markers').checked) return [];
    return filtered().filter(c => c.x !== null && c.y !== null && (!room || inRoom(c.x, c.y, c.f)) && (!(c.f < 0) || maxFloor() < 0 || exploding() || exposed(partOf(c.b), c.f)) && c.f !== undefined);
  }
  // CCTV 자리에서 가장 가까운 벽들. 실내는 그 실의 벽, 실외는 건물 바깥벽입니다. n = 벽에서 떨어지는 쪽, gap = 벽까지 거리.
  function sidesOf(q, out) {
    const k = out ? -1 : 1;
    return p => [{ side: 'n', gap: k * (p.z - q.z), n: [0, k], u: p.x - q.x, len: q.w }, { side: 's', gap: k * (q.z + q.d - p.z), n: [0, -k], u: p.x - q.x, len: q.w }, { side: 'w', gap: k * (p.x - q.x), n: [k, 0], u: p.z - q.z, len: q.d }, { side: 'e', gap: k * (q.x + q.w - p.x), n: [-k, 0], u: p.z - q.z, len: q.d }];
  }
  function roomBox(b, f, x, z) {
    const rs = roomsFor(partId(b), f).filter(r => r.type !== 'door').map(r => ({ ...rectOf(b, r), open: r.open })).filter(q => x >= q.x - .01 && x <= q.x + q.w + .01 && z >= q.z - .01 && z <= q.z + q.d + .01).sort((p, q) => p.w * p.d - q.w * q.d);
    const p = b.pieces ? pieceAt(b, x, z) : b;
    return rs[0] || { x: p.x, z: p.y, w: p.w, d: p.d };
  }
  const solid = box => s => !box.open?.[s.side];
  const angleOf = n => Math.round((Math.atan2(n[0], -n[1]) * 180 / Math.PI + 360) % 360);
  // 놓은 점(pos)을 실(box) 안의 붙는 자리로 맞춥니다. how: auto(가까우면 벽·구석, 아니면 천장)·ceiling·wall·corner.
  function snapMount(box, pos, how = 'auto', outer = () => false) {
    const near = v => Math.min(1, v * .22), off = s => Math.min(outer(s) ? WALL + .06 : .14, (s.n[0] ? box.w : box.d) / 2), mx = Math.min(.14, box.w / 2), mz = Math.min(.14, box.d / 2), all = sidesOf(box)(pos).filter(solid(box)), hw = all.filter(s => s.n[0]).sort((a, c) => a.gap - c.gap)[0], vw = all.filter(s => s.n[1]).sort((a, c) => a.gap - c.gap)[0];
    const inX = !!hw && hw.gap < near(box.w), inZ = !!vw && vw.gap < near(box.d), at = s => s.n[0] ? { x: s.side === 'w' ? box.x + off(s) : box.x + box.w - off(s) } : { z: s.side === 'n' ? box.z + off(s) : box.z + box.d - off(s) };
    const keep = { x: Math.max(box.x + mx, Math.min(box.x + box.w - mx, pos.x)), z: Math.max(box.z + mz, Math.min(box.z + box.d - mz, pos.z)) };   // 좁은 실에서도 실 밖으로 나가지 않습니다
    if (hw && vw && (how === 'corner' || how === 'auto' && inX && inZ)) return { ...keep, ...at(hw), ...at(vw), mount: 'corner', angle: angleOf([hw.n[0], vw.n[1]]) };
    if ((hw || vw) && (how === 'corner' || how === 'wall' || how === 'auto' && (inX || inZ))) { const s = how === 'auto' ? (inX ? hw : vw) : !vw || hw && hw.gap < vw.gap ? hw : vw; return { ...keep, ...at(s), mount: 'wall', angle: angleOf(s.n) }; }
    return { ...keep, mount: 'ceiling', angle: null };
  }
  // 천장형은 반구, 벽·구석·기둥형은 받침대에 달린 몸체로 그리고 몸체는 촬영 방향을 봅니다.
  function mountGeo(g, c, p, col) {
    const dark = rgb('#263041'), body = (y, r = 1) => { const m = new Geo(); m.box(0, y, -.12 * r, .24 * r, .22 * r, .56 * r, rgb('#f8fafc')); m.box(0, y + .22 * r, -.16 * r, .3 * r, .05, .66 * r, col); m.box(0, y + .04, -.42 * r, .16 * r, .14 * r, .06, dark); return m; };
    if (c.mount === 'ceiling') { g.cyl(p.x, p.y, p.z, .26, .26, .1, col); g.cyl(p.x, p.y - .08, p.z, .2, .2, .08, rgb('#f8fafc')); g.ball(p.x, p.y - .1, p.z, .17, dark); return; }
    if (c.mount === 'pole') { g.box(p.x, p.base, p.z, .12, p.y - p.base, .12, C.metal); g.put(body(0, 1.4), p.x, p.y, p.z, c.angle || 0); return; }
    const out = c.f === 0, host = out ? null : [...BLDGS, ...CONNS].filter(live).find(o => o.id === c.b && inShape(o, c.x, c.y));
    // 가까운 벽이 모두 뚫려 있으면 받침대 대신 천장까지 매답니다.
    let around = [], hang = p.hang;
    if (out) around = hang === undefined ? outWalls(c, p.y).filter(s => s.hang === null) : [];
    else if (host) {
      const box = roomBox(host, c.f, c.x, c.y), all = sidesOf(box)(p).filter(s => s.gap < .8);
      around = all.filter(solid(box)).sort((a, q) => a.gap - q.gap);
      if (wallMount(c) && !around.length && all.length) hang = p.base + FH - .35;
    }
    const walls = around.slice(0, c.mount === 'corner' ? 2 : 1);
    if (hang !== undefined && hang > p.y) g.box(p.x, p.y, p.z, .07, hang - p.y, .07, C.metal);
    for (const s of walls) { const t = Math.max(.1, s.gap), x = p.x - s.n[0] * t / 2, z = p.z - s.n[1] * t / 2; g.box(x, p.y - .02, z, s.n[0] ? t : .1, .1, s.n[1] ? t : .1, C.metal); g.box(p.x - s.n[0] * (t - .03), p.y - .14, p.z - s.n[1] * (t - .03), s.n[0] ? .06 : .3, .34, s.n[1] ? .06 : .3, C.metal); }
    // 몸체는 받침대 끝에서 벽 반대쪽으로 조금 나옵니다.
    const push = walls.reduce((a, s) => [a[0] + s.n[0] * .16, a[1] + s.n[1] * .16], [0, 0]); g.put(body(-.12), p.x + push[0], p.y, p.z + push[1], c.angle || 0);
  }
  // 화면 좌표(-1~1)의 시선이 닿는 배치 자리. 지금 보이는 층에서만 고르고, 벽을 가리키면 벽에, 바닥을 가리키면 그 위 천장에 답니다(기기는 바닥).
  function placeAt(v, nx, ny, asp, kind, how) {
    const { e, f, r, u } = basis(v), t = Math.tan(FOV), d = [0, 1, 2].map(i => f[i] + r[i] * nx * t * asp + u[i] * ny * t), at = k => ({ x: e[0] + d[0] * k, y: e[1] + d[1] * k, z: e[2] + d[2] * k });
    const exp = exploding(), lim = limitOf(floor), inside = (b, p) => inShape(b, p.x, p.z), list = parts.filter(p => shown(p.b)); let best = null;
    const take = (k, s) => { if (k > 0 && (!best || k < best.k)) best = { k, ...s }; };
    if (exp || lim !== 99) {
      for (const p of list) for (const { f: fl } of p.floors) {
        if (!exp && fl !== lim || room && (fl !== room.f || p.b !== room.b)) continue; const b = p.b, y = floorY(fl) + baseOf(b) + .05, k = (y - e[1]) / d[1], q = at(k);
        if (inside(b, q) && (!room || inRoom(q.x, q.z, fl))) take(k, { b, f: fl, x: q.x, z: q.z, wall: null });
        if (kind !== 'cctv') continue;
        // 눈에 보이는 벽 안쪽 면(카메라에서 먼 벽). 실을 들여다볼 때와 바깥벽은 천장까지, 칸막이는 낮게 그려진 높이까지입니다.
        for (const o of roomsFor(partId(b), fl)) {
          if (o.type === 'door' || room && o.id !== room.r.id) continue; const w = rectOf(b, o), h0 = b.pieces ? pieceAt(b, w.x + w.w / 2, w.z + w.d / 2) : b;
          for (const [i, face, far, lo, len, edge, side] of [['x', w.x, d[0] < 0, w.z, w.d, w.x - h0.x < .25, 'w'], ['x', w.x + w.w, d[0] > 0, w.z, w.d, h0.x + h0.w - w.x - w.w < .25, 'e'], ['z', w.z, d[2] < 0, w.x, w.w, w.z - h0.y < .25, 'n'], ['z', w.z + w.d, d[2] > 0, w.x, w.w, h0.y + h0.d - w.z - w.d < .25, 's']]) {
            if (!far || o.open?.[side]) continue; const kk = i === 'x' ? (face - e[0]) / d[0] : (face - e[2]) / d[2], h = at(kk), along = i === 'x' ? h.z : h.x;
            if (h.y > y && h.y < y + (room || edge ? PARTITION : LOW) && along > lo && along < lo + len) take(kk, { b, f: fl, x: i === 'x' ? face + (d[0] < 0 ? .02 : -.02) : h.x, z: i === 'z' ? face + (d[2] < 0 ? .02 : -.02) : h.z, wall: i });
          }
        }
      }
      if (!best) return null;
      const box = kind === 'cctv' ? roomBox(best.b, best.f, best.x, best.z) : null, b = box && best.b.pieces ? pieceAt(best.b, box.x + box.w / 2, box.z + box.d / 2) : best.b, outer = s => ({ n: box.z - b.y, s: b.y + b.d - box.z - box.d, w: box.x - b.x, e: b.x + b.w - box.x - box.w })[s.side] < .25;
      const near = box ? snapMount(box, best, how === 'auto' && best.wall && snapMount(box, best).mount === 'ceiling' ? 'wall' : how, outer) : { x: best.x, z: best.z };
      // 실 사각형이 건물 모양 밖까지 걸쳐 있어도 붙는 자리는 건물 안이어야 합니다(지하에서 바깥이 되면 저장할 수 없습니다).
      return { f: best.f, ...near, ...(inside(best.b, near) ? {} : { x: best.x, z: best.z }) };
    }
    // 외관(전체·옥상·실외): 땅이면 실외, 지붕이면 옥상, CCTV로 건물 바깥벽을 가리키면 그 벽입니다.
    const onlyRoof = floor === String(ROOF);
    // 땅은 평평한 단마다 따로 봅니다(높은 땅이 없으면 0m 하나).
    for (const h of [0, ...terrainList().filter(f => f.type === 'terrace').map(f => f.h)]) {
      const k = (h - e[1]) / d[1], g = at(k);
      if (!onlyRoof && g.x >= SITE.x && g.x <= SITE.x + SITE.w && g.z >= SITE.y && g.z <= SITE.y + SITE.d && (!h || Math.abs(groundY(g.x, g.z) - h) < .01)) take(k, { f: 0, x: g.x, z: g.z });
    }
    for (const { b } of list) {
      const conn = CONNS.includes(b), top = floorY(Math.max(...b.fs) + 1) + .2 + baseOf(b), k = (top - e[1]) / d[1], q = at(k), low = conn ? floorY(Math.min(...b.fs)) + baseOf(b) : Math.max(0, baseOf(b) - (b.bf || 0) * FH), raisedUp = conn && floorY(Math.min(...b.fs)) > 0; if (inside(b, q)) take(k, { f: ROOF, x: q.x, z: q.z });
      if (onlyRoof) continue;
      for (const s of outline(b)) { const i = s.n[0] ? 0 : 2, toward = d[i] * s.n[i ? 1 : 0] < 0, kk = ((i ? s.a[1] : s.a[0]) - e[i]) / d[i], h = at(kk), a = i ? h.x : h.z, j = i ? 0 : 1, lo = Math.min(s.a[j], s.b[j]), len = Math.abs(s.b[j] - s.a[j]); if (toward && a > lo && a < lo + len && h.y > low && h.y < top) {
        // 뚫린 구간은 붙일 벽이 없습니다. 뒤의 건물 속 바닥이 잡히지 않게 여기서 막습니다.
        // 실외 CCTV는 누른 높이와 상관없이 땅에서 3.2m에 달리므로 그 자리의 벽도 있어야 합니다.
        const x = h.x + s.n[0] * .3, z = h.z + s.n[1] * .3, gap = openWallAt(b, s.n, h.x, h.z, h.y) !== null || kind === 'cctv' && openWallAt(b, s.n, x, z, groundY(x, z) + 3.2) !== null;
        take(kk, { f: 0, x: h.x, z: h.z, n: s.n, floating: raisedUp || gap, gap });
      } }
    }
    if (!best || kind !== 'cctv') return best && { f: best.n ? 0 : best.f, x: best.x, z: best.z, ...(best.n ? { blocked: true } : {}) };
    if (best.n) return best.floating ? { f: 0, x: best.x, z: best.z, blocked: true, ...(best.gap ? { gap: true } : {}) } : { f: 0, x: best.x + best.n[0] * .3, z: best.z + best.n[1] * .3, mount: 'wall', angle: angleOf(best.n) };
    return { f: best.f, x: best.x, z: best.z, mount: 'pole', angle: null };
  }
  const ndcAt = (x, y) => { const box = cv.getBoundingClientRect(); return [(x - box.left) / box.width * 2 - 1, 1 - (y - box.top) / box.height * 2, box.width / box.height]; };
  // 기물 놓기(place.js)가 쓰는 창구. hook = { selected, frame(), tap(x, y) }
  function setPlacing(hook) { placing = hook; labels?.classList.toggle('placing', !!hook); shadowSeen = null; seen = ''; dirty = true; }
  const placeHit = (x, y, kind, how) => { const p = ndcAt(x, y); return Math.abs(p[0]) > 1 || Math.abs(p[1]) > 1 ? null : placeAt(view, ...p, kind, how); };
  function floorHit(x, y, h) { const [nx, ny, asp] = ndcAt(x, y), { e, f, r, u } = basis(view), t = Math.tan(FOV), d = [0, 1, 2].map(i => f[i] + r[i] * nx * t * asp + u[i] * ny * t), k = (h - e[1]) / d[1]; const p = { x: e[0] + d[0] * k, z: e[2] + d[2] * k }; return k > 0 && Number.isFinite(p.x) && Number.isFinite(p.z) ? p : null; }
  // 기기 점의 자리(그 층 바닥 위). 지금 화면에 보이는 층이 아니면 null입니다.
  function devPoint(d) {
    const lim = limitOf(floor), b = BLDGS.find(b => b.id === d.b) || CONNS.find(b => b.id === d.b);
    if (room ? !inRoom(d.x, d.y, d.f) : exploding() ? d.f === ROOF : lim !== 99 ? d.f !== lim : !(d.f === 0 || d.f === ROOF)) return null;
    return { x: d.x, y: (d.f === 0 ? groundY(d.x, d.y) : (d.f === ROOF ? floorY((b ? Math.max(...b.fs) : 4) + 1) + .2 : floorY(d.f)) + baseOf(b)) + .6, z: d.y };
  }
  function cameraGeo(list) {
    const g = new Geo(), cg = new Geo(); markers = [];
    for (const c of list) {
      const p = camPoint(c), col = rgb(colorOf(c).length === 7 ? colorOf(c) : '#dc2626'); markers.push({ c, p });
      if (c.mount) mountGeo(g, c, p, col); else { g.box(p.x, p.y - .15, p.z, .7, .35, .7, col); g.box(p.x, p.y - .45, p.z, .12, .3, .12, C.metal); }
      if (placing?.selected === c.id) { g.box(p.x, p.ground, p.z, .05, p.y - p.ground, .05, rgb('#2563eb')); g.cyl(p.x, p.ground, p.z, .32, .32, .03, rgb('#2563eb')); }
      if ((document.getElementById('coverage').checked || placing?.selected === c.id) && c.angle !== null && c.angle !== undefined) {
        const a = c.angle * Math.PI / 180, half = (c.fov ?? 70) * Math.PI / 360, len = c.range ?? 6, N = 14;
        const pt = t => [p.x + len * Math.sin(t), p.ground, p.z - len * Math.cos(t)];
        for (let i = 0; i < N; i++) cg.tri([p.x, p.ground, p.z], pt(a - half + 2 * half * i / N), pt(a - half + 2 * half * (i + 1) / N), col);
      }
    }
    return [g, cg];
  }

  // ---------------------------------------------------------------- WebGL
  const VS = `#version 300 es
layout(location=0) in vec3 p;layout(location=1) in vec3 n;layout(location=2) in vec3 c;layout(location=3) in vec3 t;uniform mat4 V,L;out vec3 N,K,U,P;out vec4 H;void main(){N=n;P=p;K=c;U=t;H=L*vec4(p,1.);gl_Position=V*vec4(p,1.);}`;
  // 무늬 그림은 미리 곱한 알파로 올립니다: 그림이 투명한 곳은 꼭짓점 색, 불투명한 곳은 그림 색. 그림을 아직 못 읽었으면(알파 0) 꼭짓점 색 그대로입니다.
  // 실 들여다보기: Q = 치울 쪽(x 방향·한계, z 방향·한계), W.x보다 높은 앞쪽을 지웁니다. B = 고른 실의 자리, W.y = 그 밖을 옅게 하는 정도, W.zw = 그 층의 높이.
  const CUT = 'uniform vec4 Q,B,W;bool gone(vec3 p){return (Q.x*p.x>Q.y||Q.z*p.z>Q.w)&&p.y>W.x;}', FAR = 'float far(vec3 p){return p.x>B.x&&p.z>B.y&&p.x<B.z&&p.z<B.w&&p.y>W.z&&p.y<W.w?0.:W.y;}';
  const FS = `#version 300 es
precision highp float;precision highp sampler2DShadow;precision mediump sampler2DArray;in vec3 N,K,U,P;in vec4 H;${CUT}${FAR}uniform sampler2DShadow T;uniform sampler2DArray X;uniform vec3 D;uniform float A;out vec4 o;
void main(){if(gone(P))discard;vec3 col=K;bool cut=U.z>99.5;vec4 m=texture(X,vec3(U.xy,max(cut?U.z-100.:U.z,0.)));if(U.z>-.5){if(cut&&m.a<.4)discard;col=K*(1.-m.a)+m.rgb;}
vec3 n=normalize(N);float d=max(dot(n,D),0.);vec3 h=H.xyz*.5+.5;float s=0.;for(int i=-1;i<=1;i++)for(int j=-1;j<=1;j++)s+=texture(T,vec3(h.xy+vec2(i,j)*1.4/2048.,h.z-.0015));s/=9.;
if(h.x<0.||h.x>1.||h.y<0.||h.y>1.)s=1.;vec3 amb=mix(vec3(.50,.48,.47),vec3(.66,.70,.76),n.y*.5+.5);o=vec4(mix(col*(amb+vec3(.52,.48,.41)*d*s),vec3(.86,.90,.95),far(P))*A,A);}`;
  // 고품질: 같은 꼭짓점 자료에 재질·하늘빛·부드러운 그림자·구석 음영(O)을 더합니다. 무늬는 멀어지면(fwidth) 옅어져 점이 튀지 않습니다.
  // 저품질(LITE)은 같은 재질에서 구석 음영을 빼고 그림자를 네 번만 읽습니다. Z = 부지 가운데와 옅어지기 시작하는·다 사라지는 거리.
  const VH = VS;
  const FH3 = lite => `#version 300 es
${lite ? '#define LITE\n' : ''}precision highp float;precision highp sampler2DShadow;precision mediump sampler2DArray;in vec3 N,K,U,P;in vec4 H;uniform mat4 L;uniform sampler2DShadow T;uniform sampler2DArray X;uniform sampler2D O;uniform vec3 D,E;uniform vec2 S;uniform vec4 Z;out vec4 o;${CUT}${FAR}
float h2(vec2 p){p=fract(p*vec2(123.34,456.21));p+=dot(p,p+45.32);return fract(p.x*p.y);}
float ns(vec2 p){vec2 i=floor(p),f=fract(p);f=f*f*(3.-2.*f);return mix(mix(h2(i),h2(i+vec2(1,0)),f.x),mix(h2(i+vec2(0,1)),h2(i+vec2(1,1)),f.x),f.y);}
vec3 sky(vec3 d){return mix(vec3(.98,.86,.72),vec3(.26,.42,.66),smoothstep(0.,.7,d.y))*smoothstep(-.35,.05,d.y)+vec3(.16,.18,.15)*smoothstep(.05,-.35,d.y);}
void main(){if(gone(P))discard;float away=smoothstep(Z.z,Z.w,length(P.xz-Z.xy));if(away>.995)discard;float q=floor(fract(U.z)*16.+.5);if(q>15.5)q=0.;float ly=floor(U.z-q/16.+.5);vec3 col=K;bool cut=ly>99.5;vec4 m=texture(X,vec3(U.xy,max(cut?ly-100.:ly,0.)));if(ly>-.5&&q<.5){if(cut&&m.a<.4)discard;col=K*(1.-m.a)+m.rgb;}
vec3 n=normalize(N),V=normalize(E-P),a=pow(col,vec3(2.2));float gloss=0.;
if(q==1.&&abs(n.y)<.5){vec2 b=vec2(dot(P.xz,vec2(n.z,-n.x)),P.y)/vec2(.46,.16),w=fwidth(b);b.x+=.5*mod(floor(b.y),2.);vec2 f=abs(fract(b)-.5),e=smoothstep(.5-vec2(.045,.11)-w,.5-vec2(.045,.11)+w,f)*clamp(1.25-w*2.2,0.,1.);
 float near=clamp(1.2-w.y*1.8,0.,1.);vec3 br=mix(vec3(.36,.118,.072),vec3(.25,.074,.050),h2(floor(b))*near+.5*(1.-near));br*=.88+.24*ns(P.xz*.35+P.y*.5);a=mix(br,vec3(.50,.41,.33),max(e.x,e.y)*.6+.08*(1.-near));a*=.62+.34*ns(vec2((P.x+P.z)*1.3,P.y*.16))+.16*ns(P.xz*.21+P.y*.4);}
else if(q==2.){float id=floor(U.x+.001),rn=h2(vec2(id*7.3+floor(P.y/3.6)*3.1,id+n.x*5.+n.z*3.)),fr=pow(1.-max(dot(n,V),0.),4.);vec2 g=vec2(clamp(U.x-id,0.,1.),clamp(U.y,0.,1.)),w=fwidth(U.xy)+1e-4;
 vec3 rm=mix(vec3(.020,.032,.042),vec3(.060,.080,.090),1.-g.y);float bl=.18+.5*fract(rn*7.);rm=mix(rm,vec3(.46,.42,.34),step(.55,rn)*smoothstep(bl+.02,bl,g.y));rm+=vec3(.40,.22,.07)*step(rn,.22)*(1.-.5*g.y);
 a=mix(rm,sky(reflect(-V,n)),.20+.6*fr);gloss=1.;if(abs(n.y)<.5){float e=max(smoothstep(.009+w.x,.009,abs(abs(g.x-.5)-.25)),smoothstep(.016+w.y,.016,abs(g.y-.30)));a=mix(a,vec3(.62,.58,.50),e*.9);gloss=1.-e;}}
else if(q==3.){vec2 b=P.xz/1.2,w=fwidth(b),f=abs(fract(b)-.5);a=vec3(.165,.205,.170)*(.70+.35*ns(P.xz*.5)+.25*ns(P.xz*.11));a*=1.-.22*max(smoothstep(.47-w.x,.47+w.x,f.x)*clamp(1.-w.x*3.,0.,1.),smoothstep(.47-w.y,.47+w.y,f.y)*clamp(1.-w.y*3.,0.,1.));}
else if(q==4.){float w=fwidth(P.x)+fwidth(P.z),big=ns(P.xz*.045),mid=ns(P.xz*.21+7.);a=pow(a,vec3(1.3))*mix(vec3(.34,.44,.25),vec3(.50,.50,.33),smoothstep(.45,.95,big*.65+mid*.35));a*=.74+.24*mid+.20*ns(P.xz*.9)*clamp(1.4-w,0.,1.);
 float tuft=ns(P.xz*3.1),k=clamp(1.2-w*5.,0.,1.);a*=1.+.34*(tuft-.5)*clamp(1.4-w*2.4,0.,1.);a*=1.+.62*(ns(P.xz*vec2(33.,19.)+tuft*4.)-.5)*k+.30*(ns(P.xz*vec2(15.,41.))-.5)*k;a+=vec3(.10,.10,.02)*smoothstep(.80,.92,ns(P.xz*5.3+3.))*smoothstep(.55,.8,big)*k;}
else if(q==5.){if(U.x>.5){vec2 t=(U.xy-1.)*3.4,w=fwidth(t),q0=t+vec2(.5*floor(t.y),0.),k=fract(q0)-.5;float h=fract(sin(dot(floor(q0),vec2(12.9,78.2))+K.g*90.)*43758.5),co=cos(h*6.3),si=sin(h*6.3);k=mat2(co,si,-si,co)*(k+(vec2(h,fract(h*7.))-.5)*.16);a*=.86+.28*h;float l=length(k*vec2(1.6,1.1));if(max(w.x,w.y)<.42&&l>.63)discard;a*=1.-.22*smoothstep(.10,.0,abs(k.x))*clamp(1.-w.x*6.,0.,1.);}else{float w=fwidth(P.x)+fwidth(P.y)+fwidth(P.z);a*=mix(1.,.45+.95*ns(P.xz*5.+vec2(P.y*4.,-P.y*3.)),clamp(1.3-w*4.,0.,1.))*mix(1.,.62+.76*smoothstep(.35,.65,ns(P.xz*15.+vec2(P.y*13.,-P.y*11.))),clamp(1.2-w*9.,0.,1.));}
 a=pow(a,vec3(1.22))*vec3(.84,.78,.74)*(.60+.56*ns(P.xz*1.9+P.y*2.3));}
else if(q<.5&&ly<-.5)a*=.86+.10*ns(P.xz*.8+P.y*.6)+.10*ns(vec2((P.x+P.z)*2.1,P.y*.3));
vec4 hh=L*vec4(P+n*.07,1.);vec3 h=hh.xyz*.5+.5;float s=0.,r=2.6/float(textureSize(T,0).x);
#ifdef LITE
#define TAP 4
#else
#define TAP 16
#endif
for(int i=0;i<TAP;i++){float t=float(i)*2.39996;s+=texture(T,vec3(h.xy+vec2(cos(t),sin(t))*sqrt((float(i)+.5)/float(TAP))*r,h.z-.0006));}s/=float(TAP);
if(h.x<0.||h.x>1.||h.y<0.||h.y>1.)s=1.;float d=max(dot(n,D),0.);if(q==5.)d=d*.75+.2;
float ao=1.;
#ifndef LITE
vec2 px=1./vec2(textureSize(O,0)),uv=gl_FragCoord.xy/S;ao=0.;for(int i=-1;i<=2;i++)for(int j=-1;j<=2;j++)ao+=texture(O,uv+(vec2(i,j)-.5)*px).r;ao/=16.;
#endif

vec3 amb=mix(vec3(.62,.50,.40),vec3(.66,.80,1.06),n.y*.5+.5)*.40*mix(vec3(.26,.25,.38),vec3(1.),ao);
vec3 c=gloss>.5?a*(.55+.40*s):a*(amb+vec3(1.70,1.26,.78)*d*s*mix(.8,1.,ao))+a*vec3(1.,.8,.5)*(q==5.?.30:.10)*pow(1.-max(dot(n,V),0.),3.)*(.3+.7*s);if(gloss>.5)c+=vec3(1.,.9,.7)*pow(max(dot(reflect(-V,n),D),0.),180.)*s*2.;
float g=dot(c,vec3(.2126,.7152,.0722));c=max(mix(vec3(g),c,.70),0.);c=clamp((c*(2.35*c+.10))/(c*(2.2*c+.60)+.15),0.,1.);c=pow(c,vec3(1./2.2));c=mix(c,c*vec3(1.045,.985,.885)+vec3(.012,.008,.010),.85);c=mix(c,vec3(.92,.88,.81),.75*smoothstep(Z.z*.55,Z.w,length(P.xz-Z.xy)));o=vec4(mix(c,vec3(.86,.90,.95),far(P)),1.)*(1.-away);}`;
  // 구석 음영: 반 크기 깊이 그림에서 가까운 벽·바닥이 하늘을 가리는 정도를 셉니다. C = (near, far, tan·비율, tan).
  const AV = `#version 300 es
void main(){vec2 p=vec2(gl_VertexID==1?3.:-1.,gl_VertexID==2?3.:-1.);gl_Position=vec4(p,0.,1.);}`, AF = `#version 300 es
precision highp float;uniform highp sampler2D G;uniform vec4 C;out vec4 o;
vec3 vp(vec2 u){float d=texture(G,u).r*2.-1.,z=2.*C.x*C.y/(C.y+C.x-d*(C.y-C.x));return vec3((u*2.-1.)*C.zw*z,-z);}
void main(){vec2 e=1./vec2(textureSize(G,0)),u=gl_FragCoord.xy*e;if(texture(G,u).r>=.99999){o=vec4(1.);return;}vec3 p=vp(u),r=vp(u+vec2(e.x,0.))-p,l=p-vp(u-vec2(e.x,0.)),t=vp(u+vec2(0.,e.y))-p,b=p-vp(u-vec2(0.,e.y));
vec3 n=normalize(cross(abs(r.z)<abs(l.z)?r:l,abs(t.z)<abs(b.z)?t:b));float a=fract(52.9829189*fract(dot(mod(gl_FragCoord.xy,4.),vec2(.7548,.5698))))*6.2832,s=0.;
for(int j=0;j<2;j++){float R=j==0?.8:3.,k=clamp(R/(C.w*-p.z)*.5,1.5*e.y,.2),c=0.;for(int i=0;i<8;i++){float q=(float(i)+.6)/8.,g=a+float(i)*2.39996;vec3 v=vp(u+vec2(cos(g)*C.w/C.z,sin(g))*q*k)-p;float vv=dot(v,v),vn=dot(v,n)+p.z*.0012;c+=max(0.,vn)/sqrt(vv+1e-3)*smoothstep(R*R*2.,0.,vv);}s+=c/8.*1.25;}
o=vec4(clamp(1.-s,0.,1.));}`;
  const DS = `#version 300 es
layout(location=0) in vec3 p;uniform mat4 L;void main(){gl_Position=L*vec4(p,1.);}`, DF = `#version 300 es
precision mediump float;void main(){}`, DVC = `#version 300 es
layout(location=0) in vec3 p;uniform mat4 L;out vec3 P;void main(){P=p;gl_Position=L*vec4(p,1.);}`, DFC = `#version 300 es
precision highp float;in vec3 P;${CUT}void main(){if(gone(P))discard;}`;
  function prog(v, f, names) { const p = gl.createProgram(); for (const [t, s] of [[gl.VERTEX_SHADER, v], [gl.FRAGMENT_SHADER, f]]) { const h = gl.createShader(t); gl.shaderSource(h, s); gl.compileShader(h); if (!gl.getShaderParameter(h, gl.COMPILE_STATUS)) throw Error(gl.getShaderInfoLog(h)); gl.attachShader(p, h); } gl.linkProgram(p); const u = {}; for (const k of names) u[k] = gl.getUniformLocation(p, k); return { p, u }; }
  function mesh(g) { const vao = gl.createVertexArray(), buf = gl.createBuffer(); gl.bindVertexArray(vao); gl.bindBuffer(gl.ARRAY_BUFFER, buf); gl.bufferData(gl.ARRAY_BUFFER, new Float32Array(g.a), gl.STATIC_DRAW); for (let i = 0; i < 4; i++) { gl.enableVertexAttribArray(i); gl.vertexAttribPointer(i, 3, gl.FLOAT, false, STRIDE * 4, i * 12); } gl.bindVertexArray(null); return { vao, buf, n: g.a.length / STRIDE }; }
  function del(m) { if (m) { gl.deleteBuffer(m.buf); gl.deleteVertexArray(m.vao); } }
  const mul = (a, b) => { const o = new Float32Array(16); for (let c = 0; c < 4; c++) for (let r = 0; r < 4; r++) for (let k = 0; k < 4; k++) o[c * 4 + r] += a[k * 4 + r] * b[c * 4 + k]; return o; };
  const norm = v => { const l = Math.hypot(...v); return v.map(x => x / l); }, cross = (a, b) => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]], dot = (a, b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
  function look(e, t) { const z = norm([0, 1, 2].map(i => e[i] - t[i])), x = norm(cross([0, 1, 0], z)), y = cross(z, x); return new Float32Array([x[0], y[0], z[0], 0, x[1], y[1], z[1], 0, x[2], y[2], z[2], 0, -dot(x, e), -dot(y, e), -dot(z, e), 1]); }
  const SUN = norm([-.42, .78, .55]);
  // 건물 높이(m): 가장 높은 층의 천장·옥상 난간까지(20층 ≈ 76m, 층 벌리기 때는 벌어진 높이까지). 그림자 범위·시점·확대 한계가 이 높이를 따릅니다.
  const heightOf = list => Math.max(0, ...list.filter(live).map(b => floorY(Math.max(...b.fs) + 1) + FH + baseOf(b)));
  // 그림자 지도: 해 방향 직교 투영. 낮은 건물은 거리 150·깊이 320·반경 site*.62 그대로, 높은 건물은 높이만큼 넓힙니다.
  const shadowFor = (site, H) => ({ dist: 150 + H, span: 320 + 2 * H, R: Math.hypot(site.w, site.d) * .62 + H * .65 });
  // 처음 시점. 세로 화각 FOV·기울기 PITCH는 fit()·frame()과 같은 값입니다.
  // top = 캔버스 위에 겹친 도구줄이 가리는 높이(캔버스 높이의 비율), below = 지하 깊이(m).
  // 예전 시점(40m 이하는 예전 값 그대로)이 도구줄 아래 가시 영역에 들어오면 그대로 쓰고, 안 들어오면
  // 건물 맨 위(H)와 맨 아래(-below)가 가시 영역 [-0.88, 0.88-2·top]에 들어오도록 물러서고 목표점을 올립니다.
  const FOV = .35, PITCH = .55;
  const viewFor = (site, H, asp, top = 0, below = 0, reach = 0) => {
    const t = Math.tan(FOV), c = Math.cos(PITCH), s = Math.sin(PITCH), hi = Math.max(.2, .88 - 2 * Math.min(.45, Math.max(0, top))), lo = -.88;
    const old = { dist: Math.max(Math.max(site.w, site.d) * 1.6 / Math.min(1, asp), H * 2.4), ty: Math.max(0, H - 40) * .4 };
    // 중심선 위 점(hf=0)에 더해, 꼭대기는 뒤쪽 모서리(hf=+reach)·바닥은 앞쪽 모서리(hf=-reach)를 기준으로 삼습니다. 40m 이하는 쓰지 않아 예전 시점을 지킵니다.
    const rc = H > 40 ? reach : 0, ndc = (v, y, hf = 0) => ((y - v.ty) * c + hf * s) / ((v.dist - (y - v.ty) * s + hf * c) * t);
    if (ndc(old, H, rc) <= hi && ndc(old, -below, -rc) >= lo) return old;
    // 거리를 조금씩 늘려 가며, 목표 높이 ty를 이분법으로 맞춰 위·아래 여유가 같아지게 합니다. 둘 다 0 이상이 되는 첫 거리를 씁니다.
    const slack = v => [hi - ndc(v, H, rc), ndc(v, -below, -rc) - lo];
    for (let dist = old.dist; ; dist *= 1.01) {
      let a = 0, b = H;
      for (let i = 0; i < 40; i++) { const m = (a + b) / 2, [st, sb] = slack({ dist, ty: m }); if (st < sb) a = m; else b = m; }
      const v = { dist, ty: (a + b) / 2 }, [st, sb] = slack(v);
      if ((st >= 0 && sb >= 0) || dist > 5000) return v;
    }
  };
  // 투영 앞·뒤 평면: 가까이는 5, 멀리 물러날수록 깊이 정밀도를 위해 거리의 2%까지 키우고, 먼 쪽은 부지·건물 높이까지 덮습니다.
  const clipFor = (dist, H) => ({ n: Math.max(5, dist * .02), f: Math.max(2000, dist + 2 * Math.hypot(SITE.w, SITE.d) + 2 * H) });
  const maxDist = () => Math.min(1800, Math.max(600, viewFor(SITE, heightOf([...BLDGS, ...CONNS]), 1).dist * 3));
  // 카메라의 눈 위치와 앞·오른쪽·위 방향.
  function basis(v) {
    const c = Math.cos(v.pitch), e = [v.tx + v.dist * c * Math.sin(v.yaw), v.ty + v.dist * Math.sin(v.pitch), v.tz + v.dist * c * Math.cos(v.yaw)];
    const f = norm([v.tx - e[0], v.ty - e[1], v.tz - e[2]]), r = norm(cross(f, [0, 1, 0]));
    return { e, f, r, u: cross(r, f) };
  }
  // 점들이 화면 가운데에 크게 차는 시점: 거리를 이분법으로 좁히고, 거리마다 목표점을 옮겨 좌우·위아래 여백을 맞춥니다.
  function frameView(pts, asp, v0 = { yaw: -.5, pitch: PITCH }) {
    const t = Math.tan(FOV), mx = .9, my = .84;
    const at = dist => {
      const v = { ...v0, dist, tx: (Math.min(...pts.map(p => p[0])) + Math.max(...pts.map(p => p[0]))) / 2, ty: 0, tz: (Math.min(...pts.map(p => p[2])) + Math.max(...pts.map(p => p[2]))) / 2 };
      let box;
      for (let i = 0; i < 12; i++) {
        const { e, f, r, u } = basis(v); box = [9, -9, 9, -9, false];
        for (const p of pts) {
          const d = [p[0] - e[0], p[1] - e[1], p[2] - e[2]], z = dot(d, f);
          if (z < 1) { box[4] = true; continue; }
          const x = dot(d, r) / z / t / asp, y = dot(d, u) / z / t;
          box = [Math.min(box[0], x), Math.max(box[1], x), Math.min(box[2], y), Math.max(box[3], y), box[4]];
        }
        const dx = (box[0] + box[1]) / 2 * dist * t * asp, dy = (box[2] + box[3]) / 2 * dist * t;
        v.tx += r[0] * dx; v.tz += r[2] * dx; v.ty += dy / Math.cos(v.pitch);
      }
      return { v, fits: !box[4] && (box[1] - box[0]) / 2 <= mx && (box[3] - box[2]) / 2 <= my };
    };
    let lo = 20, hi = 1800;
    for (let i = 0; i < 30; i++) { const m = (lo + hi) / 2; if (at(m).fits) hi = m; else lo = m; }
    return at(hi).v;
  }
  const boxCorners = (b, lo, hi) => [b.x, b.x + b.w].flatMap(x => [b.y, b.y + b.d].flatMap(z => [[x, lo, z], [x, hi, z]]));
  // 화면 좌표(-1~1)를 지나는 시선이 가장 먼저 닿는 건물과 벽. 지붕을 누르면 가장 가까운 가장자리의 벽입니다.
  function hitPart(v, nx, ny, asp, boxes) {
    const { e, f, r, u } = basis(v), t = Math.tan(FOV), d = norm([0, 1, 2].map(i => f[i] + r[i] * nx * t * asp + u[i] * ny * t));
    let best = null;
    for (const { b, lo, hi } of boxes) {
      const min = [b.x, lo, b.y], max = [b.x + b.w, hi, b.y + b.d];
      let near = -Infinity, far = Infinity, axis = -1;
      for (let i = 0; i < 3; i++) {
        if (Math.abs(d[i]) < 1e-9) { if (e[i] < min[i] || e[i] > max[i]) near = Infinity; continue; }
        const a = (min[i] - e[i]) / d[i], c = (max[i] - e[i]) / d[i], p = Math.min(a, c);
        if (p > near) { near = p; axis = i; }
        far = Math.min(far, Math.max(a, c));
      }
      if (near > far || near <= 0 || best && near >= best.t) continue;
      const x = e[0] + d[0] * near, z = e[2] + d[2] * near;
      let side = axis === 0 ? (d[0] > 0 ? 'w' : 'e') : axis === 2 ? (d[2] > 0 ? 'n' : 's') : null;
      if (!side) side = [['w', x - b.x], ['e', b.x + b.w - x], ['n', z - b.y], ['s', b.y + b.d - z]].sort((p, q) => p[1] - q[1])[0][0];
      best = { id: b.id, side, x, z, t: near };
    }
    return best;
  }
  const textWidth = (s, size) => [...String(s)].reduce((w, ch) => w + (ch.charCodeAt(0) > 0x2e80 ? size : size * .6), 0);
  const overlaps = (a, b) => a[0] < b[2] && b[0] < a[2] && a[1] < b[3] && b[1] < a[3];
  const boxAt = (x, y, w, h) => [x - w / 2, y - h / 2, x + w / 2, y + h / 2];
  // 앞선 것부터 자리를 잡습니다. 이미 있는 상자와 겹치면 그 실의 화면 높이(room) 안에서 위아래로 비켜 보고, 그래도 겹치면 뺍니다.
  // 확대하면 화면 간격이 벌어져 더 많이 보입니다.
  function placeLabels(list, taken) {
    const out = [];
    for (const l of list) for (const dy of [0, l.h + 2, -l.h - 2]) {
      if (Math.abs(dy) > (l.room || 0) / 2) continue;
      const box = boxAt(l.x, l.y + dy, l.w, l.h); if (taken.some(o => overlaps(o, box))) continue;
      taken.push(box); out.push({ ...l, y: l.y + dy }); break;
    }
    return out;
  }
  // SVG를 256×256 그림으로 바꿔 무늬 배열의 한 층에 올립니다. 화면 보안 규칙(img-src 'self' data:) 안에서 동작하도록 data: 주소로 읽습니다.
  function loadTextures() {
    const canvas = document.createElement('canvas'); canvas.width = canvas.height = TEX; const ctx = canvas.getContext('2d');
    let queue = Promise.resolve(), loaded = 0, mipTimer = 0;
    const mips = () => { clearTimeout(mipTimer); mipTimer = setTimeout(() => { if (!gl || !loaded) return; gl.bindTexture(gl.TEXTURE_2D_ARRAY, texArr); gl.generateMipmap(gl.TEXTURE_2D_ARRAY); dirty = true; }, 60); };
    // 첫 화면에서 열리므로 하나씩 받습니다. 한꺼번에 요청하면 학교 서버의 접속 대기열이 넘쳐 다른 요청까지 거절될 수 있습니다.
    LAYERS.forEach(([folder, name], i) => {
      queue = queue.then(() => fetch(`/props/${folder}/${name}.svg`, { credentials: 'same-origin' })).then(r => r.ok ? r.text() : Promise.reject(Error(r.status))).then(svg => new Promise((ok, no) => {
        const img = new Image(); img.onload = () => ok(img); img.onerror = no;
        img.src = 'data:image/svg+xml;charset=utf-8,' + encodeURIComponent(svg.replace(/<svg\b[^>]*>/, tag => tag.replace(/\s(width|height)="[^"]*"/g, '').replace('<svg', `<svg width="${TEX}" height="${TEX}"`)));
      })).then(img => {
        ctx.clearRect(0, 0, TEX, TEX); ctx.drawImage(img, 0, 0, TEX, TEX);
        gl.bindTexture(gl.TEXTURE_2D_ARRAY, texArr); gl.pixelStorei(gl.UNPACK_PREMULTIPLY_ALPHA_WEBGL, true);
        gl.texSubImage3D(gl.TEXTURE_2D_ARRAY, 0, 0, 0, i, TEX, TEX, 1, gl.RGBA, gl.UNSIGNED_BYTE, canvas);
        gl.pixelStorei(gl.UNPACK_PREMULTIPLY_ALPHA_WEBGL, false); loaded++; mips();
      }).catch(e => console.warn('입체 3D 무늬를 읽지 못해 단색으로 그립니다:', name, e && e.message));
    });
  }
  function shadowTarget() {
    const n = SHADOW[quality]; if (shadowTex) gl.deleteTexture(shadowTex); shadowSeen = null;
    shadowTex = gl.createTexture(); gl.bindTexture(gl.TEXTURE_2D, shadowTex); gl.texStorage2D(gl.TEXTURE_2D, 1, gl.DEPTH_COMPONENT24, n, n);
    for (const [k, v] of [[gl.TEXTURE_COMPARE_MODE, gl.COMPARE_REF_TO_TEXTURE], [gl.TEXTURE_MIN_FILTER, gl.LINEAR], [gl.TEXTURE_MAG_FILTER, gl.LINEAR], [gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE], [gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE]]) gl.texParameteri(gl.TEXTURE_2D, k, v);
    gl.bindFramebuffer(gl.FRAMEBUFFER, shadowFb); gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.DEPTH_ATTACHMENT, gl.TEXTURE_2D, shadowTex, 0); gl.drawBuffers([gl.NONE]); gl.bindFramebuffer(gl.FRAMEBUFFER, null);
  }
  // 고품질용 준비물. 만들지 못하는 그래픽이면 저품질로 돌아갑니다.
  function fineReady(w, h) {
    try {
      fine ??= { main: prog(VH, FH3(false), ['V', 'L', 'T', 'X', 'D', 'E', 'O', 'S', 'Z', 'Q', 'B', 'W']), ao: prog(AV, AF, ['G', 'C']), vao: gl.createVertexArray(), w: 0, h: 0 };
      const aw = Math.max(2, w >> 1), ah = Math.max(2, h >> 1); if (fine.w === aw && fine.h === ah) return true;
      for (const k of ['zTex', 'aoTex']) if (fine[k]) gl.deleteTexture(fine[k]); for (const k of ['zFb', 'aoFb']) if (fine[k]) gl.deleteFramebuffer(fine[k]);
      const target = (format, attach, filter) => { const t = gl.createTexture(), fb = gl.createFramebuffer(); gl.bindTexture(gl.TEXTURE_2D, t); gl.texStorage2D(gl.TEXTURE_2D, 1, format, aw, ah); for (const [k, v] of [[gl.TEXTURE_MIN_FILTER, filter], [gl.TEXTURE_MAG_FILTER, filter], [gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE], [gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE]]) gl.texParameteri(gl.TEXTURE_2D, k, v); gl.bindFramebuffer(gl.FRAMEBUFFER, fb); gl.framebufferTexture2D(gl.FRAMEBUFFER, attach, gl.TEXTURE_2D, t, 0); return [t, fb]; };
      [fine.zTex, fine.zFb] = target(gl.DEPTH_COMPONENT24, gl.DEPTH_ATTACHMENT, gl.NEAREST); gl.drawBuffers([gl.NONE]);
      [fine.aoTex, fine.aoFb] = target(gl.R8, gl.COLOR_ATTACHMENT0, gl.LINEAR); fine.w = aw; fine.h = ah; gl.bindFramebuffer(gl.FRAMEBUFFER, null); return true;
    } catch (err) { console.warn('고품질을 쓸 수 없어 저품질로 그립니다:', err && err.message); setQuality('low'); return false; }
  }
  function liteReady() { if (lite === null) try { lite = prog(VH, FH3(true), ['V', 'L', 'T', 'X', 'D', 'E', 'Z', 'Q', 'B', 'W']); } catch (err) { console.warn('재질을 쓸 수 없어 단순하게 그립니다:', err && err.message); lite = false; } return lite; }
  // user: 사용자가 직접 골랐는가. 직접 고른 값은 기억하고, 느려도 저절로 바꾸지 않습니다.
  function setQuality(v, user = false) {
    const next = v === 'low' ? 'low' : 'high', changed = next !== quality; quality = next; moving = 1; pace = 16;
    if (user) { chosen = true; try { localStorage.setItem(QUALITY_KEY, next); } catch { /* 저장이 막힌 브라우저에서는 이번에만 씁니다 */ } }
    syncQualityUI(); if (changed && gl) { shadowTarget(); if (active) { sig = ''; sync(); } dirty = true; } return quality;
  }
  function syncQualityUI() { if (typeof document === 'undefined') return; const el = document.getElementById('quality3d'); if (el) el.value = quality; }
  function init() {
    cv = document.getElementById('gl3d'); labels = document.getElementById('labels3d');
    gl = cv.getContext('webgl2', { antialias: true, alpha: true, premultipliedAlpha: true }); if (!gl) throw Error('webgl2');
    main = prog(VS, FS, ['V', 'L', 'T', 'X', 'D', 'A', 'Q', 'B', 'W']); fine = null; lite = null; depthCut = null; depth = prog(DS, DF, ['L']);
    shadowFb = gl.createFramebuffer(); gl.enable(gl.DEPTH_TEST); shadowTarget();
    gl.bindFramebuffer(gl.FRAMEBUFFER, null);
    texArr = gl.createTexture(); gl.bindTexture(gl.TEXTURE_2D_ARRAY, texArr); gl.texStorage3D(gl.TEXTURE_2D_ARRAY, Math.log2(TEX) + 1, gl.RGBA8, TEX, TEX, LAYERS.length);
    for (const [k, v] of [[gl.TEXTURE_MIN_FILTER, gl.LINEAR_MIPMAP_LINEAR], [gl.TEXTURE_MAG_FILTER, gl.LINEAR], [gl.TEXTURE_WRAP_S, gl.REPEAT], [gl.TEXTURE_WRAP_T, gl.REPEAT]]) gl.texParameteri(gl.TEXTURE_2D_ARRAY, k, v);
    loadTextures();
    bindInput();
  }
  function eye() { const c = Math.cos(view.pitch); return [view.tx + view.dist * c * Math.sin(view.yaw), view.ty + view.dist * Math.sin(view.pitch), view.tz + view.dist * c * Math.cos(view.yaw)]; }
  let camMesh = null, coneMesh = null;
  function frame(now = 0) {
    raf = requestAnimationFrame(frame); if (!active) return;
    // running: 바로 앞 몇 차례 안에도 그렸는가(돌리거나 옮기는 중). 멈추면 낮췄던 해상도를 되돌려 한 번 더 그립니다.
    const running = ++idle < 4; if (!dirty && lowRes && now - drawnAt > 160) { dirty = true; lowRes = false; } else if (dirty) lowRes = running && moving < 1;
    const r = Math.min(MAX_RATIO[quality], devicePixelRatio || 1) * (lowRes ? moving : 1), w = Math.round(cv.clientWidth * r), h = Math.round(cv.clientHeight * r); if (!w || !h) return;
    if (needFit) {
      const how = needFit, asp = cv.clientWidth / cv.clientHeight; needFit = false; dirty = true;
      if (room) flyTo(roomView(room, asp, view.yaw)); else if (how === 'back') flyTo(fitView(before)); else { fly = null; fit(how === 'focus'); }
    }
    if (fly) stepFly(now);
    if (cv.width !== w || cv.height !== h) { cv.width = w; cv.height = h; dirty = true; } if (!dirty) return; dirty = false; keepPace(now, running); idle = 0;
    const hi = quality === 'high' && fineReady(w, h);
    del(camMesh); del(coneMesh); const [cg, kg] = cameraGeo(visibleCameras()); camMesh = mesh(cg); coneMesh = mesh(kg);
    const list = items(), ce = [SITE.x + SITE.w / 2, 0, SITE.y + SITE.d / 2], sh = shadowFor(SITE, heightOf([...BLDGS, ...CONNS])), R = sh.R, lv = look(ce.map((v, i) => v + SUN[i] * sh.dist), ce);
    const L = mul(new Float32Array([1 / R, 0, 0, 0, 0, 1 / R, 0, 0, 0, 0, -2 / sh.span, 0, 0, 0, -1, 1]), lv);
    const pass = (pr, set) => { for (const [m] of set) { gl.bindVertexArray(m.vao); gl.drawArrays(gl.TRIANGLES, 0, m.n); } };
    // 그림자는 보이는 것과 CCTV 자리가 바뀐 때에만 다시 그립니다(돌리기만 할 때는 그대로).
    const gap = room ? roomCut(room, cutYaw(), fly ? room.p || 0 : 1) : NOCUT, cutFor = c => { if (!room) { gl.useProgram(depth.p); return depth; } depthCut ??= prog(DVC, DFC, ['L', 'Q', 'B', 'W']); gl.useProgram(depthCut.p); setCutUniforms(depthCut.u, c); return depthCut; };
    const cast = [...list.map(x => x[0]), sh.R, room ? JSON.stringify(gap.Q) : '', placing ? '' : JSON.stringify(markers.map(m => m.p))];
    if (!shadowSeen || cast.length !== shadowSeen.length || cast.some((x, i) => x !== shadowSeen[i])) {
      shadowSeen = cast; gl.bindFramebuffer(gl.FRAMEBUFFER, shadowFb); gl.viewport(0, 0, SHADOW[quality], SHADOW[quality]); gl.clear(gl.DEPTH_BUFFER_BIT); const dp = cutFor(room ? roomCut(room, cutYaw(), 1) : NOCUT); gl.uniformMatrix4fv(dp.u.L, false, L); gl.enable(gl.POLYGON_OFFSET_FILL); gl.polygonOffset(2, 3); pass(dp, [...list, [camMesh]]); gl.disable(gl.POLYGON_OFFSET_FILL);
    }
    const { n: n0, f } = clipFor(view.dist, heightOf([...BLDGS, ...CONNS])), n = Math.min(view.dist < 40 ? Math.max(.8, view.dist / 8) : n0, Math.max(.8, eye()[1] * .7)), t = 1 / Math.tan(FOV), asp = w / h;
    VP = mul(new Float32Array([t / asp, 0, 0, 0, 0, t, 0, 0, 0, 0, -(f + n) / (f - n), -1, 0, 0, -2 * f * n / (f - n), 0]), look(eye(), [view.tx, view.ty, view.tz]));
    if (hi) {
      gl.bindFramebuffer(gl.FRAMEBUFFER, fine.zFb); gl.viewport(0, 0, fine.w, fine.h); gl.clear(gl.DEPTH_BUFFER_BIT); const dp = cutFor(gap); gl.uniformMatrix4fv(dp.u.L, false, VP); pass(dp, list);
      gl.bindFramebuffer(gl.FRAMEBUFFER, fine.aoFb); gl.disable(gl.DEPTH_TEST); gl.useProgram(fine.ao.p); gl.uniform1i(fine.ao.u.G, 0); gl.activeTexture(gl.TEXTURE0); gl.bindTexture(gl.TEXTURE_2D, fine.zTex); gl.uniform4f(fine.ao.u.C, n, f, asp / t, 1 / t); gl.bindVertexArray(fine.vao); gl.drawArrays(gl.TRIANGLES, 0, 3); gl.enable(gl.DEPTH_TEST);
    }
    gl.bindFramebuffer(gl.FRAMEBUFFER, null); gl.viewport(0, 0, w, h); gl.clearColor(0, 0, 0, 0); gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);
    gl.useProgram(main.p); gl.uniformMatrix4fv(main.u.V, false, VP); gl.uniformMatrix4fv(main.u.L, false, L); gl.uniform3fv(main.u.D, SUN); gl.uniform1i(main.u.T, 0); gl.activeTexture(gl.TEXTURE0); gl.bindTexture(gl.TEXTURE_2D, shadowTex); gl.uniform1i(main.u.X, 1); gl.activeTexture(gl.TEXTURE1); gl.bindTexture(gl.TEXTURE_2D_ARRAY, texArr); gl.activeTexture(gl.TEXTURE0); gl.uniform1f(main.u.A, 1); setCutUniforms(main.u, gap);
    const look3 = hi ? fine.main : liteReady();
    if (look3) {
      const u = look3.u, half = Math.hypot(SITE.w, SITE.d) / 2; gl.useProgram(look3.p); gl.uniformMatrix4fv(u.V, false, VP); gl.uniformMatrix4fv(u.L, false, L); gl.uniform3fv(u.D, SUN); gl.uniform3fv(u.E, eye()); gl.uniform4f(u.Z, ce[0], ce[2], half * 1.15, half * 2.7); setCutUniforms(u, gap); gl.uniform1i(u.T, 0); gl.uniform1i(u.X, 1);
      if (hi) { gl.uniform2f(u.S, w, h); gl.uniform1i(u.O, 2); gl.activeTexture(gl.TEXTURE2); gl.bindTexture(gl.TEXTURE_2D, fine.aoTex); gl.activeTexture(gl.TEXTURE0); }
      pass(look3, list); gl.useProgram(main.p);   // CCTV·범위·편집 표시는 색이 달라지지 않게 늘 같은 셰이더로 그립니다
    } else pass(main, list);
    // CCTV 현황판이므로 벽·지붕·옥탑에 가려진 마커와 범위도 흐리게 보입니다(깊이 비교를 뒤집어 가려진 곳만). 마커를 깊이에 쓰기 전에 그려야 자기 뒷면이 겹치지 않습니다.
    const faded = (m, a) => { gl.uniform1f(main.u.A, a); pass(main, [[m]]); };
    gl.enable(gl.BLEND); gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_ALPHA); gl.depthMask(false); gl.depthFunc(gl.GREATER); faded(camMesh, .45); faded(coneMesh, .16);
    gl.depthFunc(gl.LESS); gl.depthMask(true); gl.disable(gl.BLEND); gl.uniform1f(main.u.A, 1); pass(main, [[camMesh]]);
    gl.enable(gl.BLEND); gl.depthMask(false); faded(coneMesh, .28); gl.depthMask(true); gl.disable(gl.BLEND);
    if (marks) drawMarks(faded);
    drawLabels(); placing?.frame();
  }
  function toScreen(p) { const v = [0, 1, 3].map(r => VP[r] * p[0] + VP[4 + r] * p[1] + VP[8 + r] * p[2] + VP[12 + r]); return v[2] <= 0 ? null : [(v[0] / v[2] * .5 + .5) * cv.clientWidth, (.5 - v[1] / v[2] * .5) * cv.clientHeight]; }
  // 장비 배지: devices-map.js가 묶어 준 기기 위치를 보이는 건물·층만 골라 그 층 눈높이에 띄웁니다.
  function deviceGroups() {
    const list = window.CampusDeviceMap?.badgeGroups?.() || [], maxF = maxFloor(), exp = exploding(), out = [];
    for (const g of list) {
      if (room && !inRoom(g.x, g.y, g.f)) continue;
      if (g.f < 0 && maxF > 0 && !exp && !exposed(partOf(g.b), g.f) || !belongsToBuilding(g.b || 'unknown', selectedBuilding())) continue;
      if (g.f >= 1 && g.f > maxF) continue;   // 고른 층보다 위(옥상 포함)의 배지는 숨깁니다.
      const part = [...BLDGS, ...CONNS].find(b => b.id === g.b && live(b)), roof = part ? Math.max(...part.fs) : 4;
      const y = g.f === 0 ? groundY(g.x, g.y) + 1.6 : (g.f === ROOF ? floorY(roof + 1) + 1 : floorY(g.f) + 1.6) + baseOf(part);
      out.push({ ...g, p: [g.x, y, g.y] });
    }
    return out;
  }
  // 지금 보이는 건물의 높이 범위(클릭 판정·표시에 씁니다).
  function spanOf(b) { const maxF = maxFloor(), z = baseOf(b); return maxF < 0 ? { lo: floorY(maxF) - .35 + z, hi: floorY(maxF) + LOW + z } : { lo: 0, hi: floorY(Math.min(maxF, Math.max(...b.fs)) + 1) + (maxF === 99 ? .5 : 0) + z }; }
  const pickable = () => BLDGS.filter(b => live(b) && shown(b) && (maxFloor() >= 0 || basementList(b).includes(maxFloor()))).flatMap(b => rectsOf(b).map(r => ({ b: b.pieces ? { ...r, id: b.id } : b, ...spanOf(b) })));
  function drawMarks(faded) {
    const solid = new Geo(), ghost = new Geo(), orange = rgb('#f59e0b'), blue = rgb('#2563eb');
    const sel = BLDGS.find(b => b.id === marks.select && live(b));
    if (sel && sel.pieces) {
      const y = spanOf(sel).hi + .4;
      for (const s of outline(sel)) solid.box((s.a[0] + s.b[0]) / 2, y, (s.a[1] + s.b[1]) / 2, s.n[0] ? .45 : segLength(s) + .45, .45, s.n[0] ? segLength(s) + .45 : .45, blue);
    } else if (sel) {
      const y = spanOf(sel).hi + .4, cx = sel.x + sel.w / 2, cz = sel.y + sel.d / 2;
      for (const [x, z, w, d] of [[cx, sel.y, sel.w + .6, .45], [cx, sel.y + sel.d, sel.w + .6, .45], [sel.x, cz, .45, sel.d + .6], [sel.x + sel.w, cz, .45, sel.d + .6]]) solid.box(x, y, z, w, .45, d, blue);
    }
    for (const { id, side, x, z } of marks.walls || []) {
      const part = BLDGS.find(b => b.id === id && live(b)); if (!part) continue;
      const b = part.pieces ? pieceAt(part, x, z, side) : part, { lo, hi } = spanOf(part), across = side === 'n' || side === 's';
      ghost.box(across ? b.x + b.w / 2 : side === 'w' ? b.x - .2 : b.x + b.w + .2, lo, across ? (side === 'n' ? b.y - .2 : b.y + b.d + .2) : b.y + b.d / 2, across ? b.w : .25, hi - lo, across ? .25 : b.d, orange);
    }
    for (const p of [marks.preview || []].flat()) ghost.box(p.x + p.w / 2, floorY(p.f) - .35 + (p.z || 0), p.y + p.d / 2, p.w, FH, p.d, orange);
    const a = mesh(solid), g = mesh(ghost);
    gl.uniform1f(main.u.A, 1); pass1(a);
    gl.enable(gl.BLEND); gl.depthMask(false); faded(g, .5); gl.depthFunc(gl.GREATER); faded(g, .25); gl.depthFunc(gl.LESS); gl.depthMask(true); gl.disable(gl.BLEND); gl.uniform1f(main.u.A, 1);
    del(a); del(g);
  }
  const pass1 = m => { gl.bindVertexArray(m.vao); gl.drawArrays(gl.TRIANGLES, 0, m.n); };
  const floorTag = f => f < 0 ? `B${-f}` : `${f}층`;
  // 층 벌리기 때 벌어진 각 층 옆에 작은 층 번호(B1, 1층, 2층…)를 붙입니다.
  function floorLabels() {
    const out = [];
    if (!exploding()) return out;
    for (const p of parts) {
      if (!shown(p.b) || p.conn) continue;
      const b = p.b;
      for (const fl of p.floors) {
        const y = floorY(fl.f) + baseOf(b) + .6;
        const pts = [b.x, b.x + b.w].flatMap(x => [b.y, b.y + b.d].map(z => toScreen([x, y, z]))).filter(Boolean);
        if (!pts.length) continue;
        const left = pts.reduce((a, c) => c[0] < a[0] ? c : a);
        const name = floorTag(fl.f), w = textWidth(name, 12) + 12;
        out.push({ name, f: fl.f, b: b.id, x: left[0] - w / 2 - 6, y: left[1], room: 0, w, h: 20 });
      }
    }
    return out;
  }
  // 한 층 단면(또는 층 벌리기)의 실 이름(출입문 제외). 넓은 실부터, 복도·계단은 나중에 자리를 잡습니다.
  function roomLabels() {
    const out = [], f = limitOf(floor), exp = exploding();
    if (room || !document.getElementById('labels').checked || (!exp && (!view.cut || f === 99))) return out;
    const openable = !roomBusy();
    for (const p of parts) {
      if (!shown(p.b)) continue;
      const fs = exp ? p.floors.map(x => x.f) : p.floors.some(x => x.f === f) ? [f] : [];
      for (const fl of fs) for (const r of roomsFor(partId(p.b), fl)) {
        if (r.type === 'door') continue;
        const q = rectOf(p.b, r), y = floorY(fl) + baseOf(p.b) + 1.2, s = toScreen([q.x + q.w / 2, y, q.z + q.d / 2]); if (!s) continue;
        const ys = [q.x, q.x + q.w].flatMap(x => [q.z, q.z + q.d].map(z => toScreen([x, y, z]))).filter(Boolean).map(c => c[1]);
        out.push({ name: r.name, f: fl, x: s[0], y: s[1], room: ys.length ? Math.max(...ys) - Math.min(...ys) : 0, w: textWidth(r.name, 13) + 14, h: 21, rank: (r.type === 'corridor' || r.type === 'stairs' ? 0 : 1e6) + q.w * q.d, key: openable ? `${partId(p.b)}|${fl}|${r.id}` : null });
      }
    }
    return out.sort((a, b) => b.rank - a.rank);
  }
  // 장비 배지는 CCTV 번호와 먼저 놓은 배지를 피해 가까운 빈자리로 비켜 섭니다. 빈자리가 없으면 제자리에 겹쳐 둡니다(빼지 않습니다).
  const STEPS = [0, 1, -1, 2, -2, 3, -3, 4, -4, 5].flatMap(y => [0, 1, -1, 2, -2].map(x => [x, y])).sort((a, b) => Math.abs(a[0]) * 2 + Math.abs(a[1]) - Math.abs(b[0]) * 2 - Math.abs(b[1]));
  function placeBadges(groups, taken) {
    for (const o of [...groups].sort((a, b) => a.s[0] - b.s[0] || a.s[1] - b.s[1])) {
      const w = 16 + (o.g.storage ? 20 : 0) + o.g.parts.slice(0, 3).reduce((n, it) => n + 24 + 8 * String(it.n).length, 0) + (o.g.parts.length > 3 ? 12 : 0), at = ([x, y]) => [o.s[0] + x * w * .55, o.s[1] - y * 15], box = q => boxAt(q[0], q[1] - 12, w, 26);
      const spot = STEPS.map(at).find(q => !taken.some(t => overlaps(t, box(q)))) || o.s; o.s = spot; taken.push(box(spot));
    }
  }
  function drawLabels() {
    const html = [], taken = [], cams = [], groups = [];
    // 누르는 표시(CCTV 번호·장비 배지)가 먼저 자리를 잡고, 건물 이름은 위로 비켜 서며, 층 번호와 실 이름은 남는 곳에만 보입니다.
    if (!placing && document.getElementById('numbers').checked) for (const { c, p } of markers) { const s = toScreen([p.x, p.y + .6, p.z]); if (s) { cams.push({ c, s }); taken.push(boxAt(s[0], s[1], Math.max(24, textWidth(c.number, 12) + 14), 24)); } }
    if (!placing) for (const g of deviceGroups()) { const s = toScreen(g.p); if (s) groups.push({ g, s }); }
    placeBadges(groups, taken);
    if (document.getElementById('labels').checked) for (const p of parts) {
      if (room || !shown(p.b) || p.conn || maxFloor() < 0 && !p.floors.some(x => x.f === maxFloor())) continue;
      const c = p.b.pieces ? coreRect(p.b) : p.b, s = toScreen([c.x + c.w / 2, floorY(Math.min(maxFloor(), p.top) + 1) + 1 + baseOf(p.b), c.y + c.d / 2]); if (!s) continue;
      const name = NAMES[p.b.id] || p.b.id, w = textWidth(name, 13) + 18;
      let y = s[1];
      for (let i = 0; i < 8 && taken.some(o => overlaps(o, boxAt(s[0], y, w, 24))); i++) y -= 13;
      taken.push(boxAt(s[0], y, w, 24));
      html.push(`<span class="g3d-name" style="left:${s[0]}px;top:${y}px">${esc(name)}</span>`);
    }
    for (const l of placeLabels(floorLabels(), taken)) html.push(`<span class="g3d-floor" style="left:${l.x}px;top:${l.y}px">${esc(l.name)}</span>`);
    for (const l of placeLabels(roomLabels(), taken)) {
      const at = `style="left:${l.x}px;top:${l.y}px"`;
      html.push(l.key ? `<button type="button" class="g3d-room" data-room3d="${esc(l.key)}" ${at} title="${esc(l.name)} · 정면으로 보기">${esc(l.name)}</button>` : `<span class="g3d-room" ${at}>${esc(l.name)}</span>`);
    }
    for (const { g, s } of groups) {
      const inner = g.parts.slice(0, 3).map(it => `<img src="${esc(it.href)}" alt="${esc(it.title)}"><b>${it.n}</b>`).join('') + (g.parts.length > 3 ? '<b>…</b>' : '');
      html.push(`<button type="button" class="g3d-dev${g.storage ? ' store' : ''}" data-dev="${esc(g.key)}" style="left:${s[0]}px;top:${s[1]}px" title="${esc(g.title)}" aria-label="${esc(g.title)} 기기">${g.storage ? '<img src="/props/icons/device/dev_box.svg" alt="보관">' : ''}${inner}</button>`);
    }
    for (const { c, s } of cams) html.push(`<button type="button" class="g3d-cam" data-cam="${esc(c.id)}" style="left:${s[0]}px;top:${s[1]}px;background:${esc(colorOf(c))}" title="${c.number}번 ${esc(c.name)}" aria-label="${c.number}번 ${esc(c.name)}">${c.number}</button>`);
    // 보이는 이름표가 같으면(회전·이동 중) 새로 만들지 않고 자리만 옮깁니다.
    const out = html.join(''); if (out === labels.dataset.h) return;
    const at = /style="left:(-?[\d.e+-]+px);top:(-?[\d.e+-]+px)/g, shape = out.replace(at, ''), spots = [...out.matchAll(at)];
    if (shape === labels.dataset.s && labels.children?.length === spots.length) spots.forEach((m, i) => { labels.children[i].style.left = m[1]; labels.children[i].style.top = m[2]; });
    else labels.innerHTML = out;
    labels.dataset.h = out; labels.dataset.s = shape;
  }

  // ---------------------------------------------------------------- 조작
  function syncExplodeUI() {
    if (typeof document === 'undefined') return;
    const el = document.getElementById('explode3d'), out = document.getElementById('explode3dVal');
    if (el) { el.value = String(view.explode); el.disabled = !!picker; }
    if (out) out.textContent = !view.explode || picker ? '꺼짐' : typeof floor !== 'undefined' && floor !== 'all' ? '전체에서' : `${view.explode}단계`;
  }
  function setExplode(v) {
    const next = picker ? 0 : Math.max(0, Math.min(EXPLODE_MAX, Math.round(Number(v) || 0)));
    const prevGap = explodeGap();
    view.explode = next;
    syncExplodeUI();
    const nextGap = explodeGap();
    if (active && nextGap !== prevGap) {
      sig = JSON.stringify([nextGap, BLDGS, CONNS, SITE, FACILITIES, INTERIORS, window.CampusFurniture?.rooms || null]);
      seen = ''; build(); needFit = 'focus'; dirty = true;
    }
    return view.explode;
  }
  function bindInput() {
    let drag = null;
    cv.addEventListener('pointerdown', e => { fly = null; drag = { x: e.clientX, y: e.clientY, x0: e.clientX, y0: e.clientY, moved: false, pan: e.shiftKey || e.button !== 0 }; cv.setPointerCapture(e.pointerId); });
    cv.addEventListener('pointermove', e => {
      if (!drag) return; const dx = e.clientX - drag.x, dy = e.clientY - drag.y; drag.x = e.clientX; drag.y = e.clientY;
      if (!drag.moved && Math.hypot(e.clientX - drag.x0, e.clientY - drag.y0) < 4) return; drag.moved = true;
      if (drag.pan) { const k = view.dist * .0016, sy = Math.sin(view.yaw), cy = Math.cos(view.yaw); view.tx += (-dx * cy + dy * sy) * k; view.tz += (dx * sy + dy * cy) * k; }
      else { view.yaw -= dx * .006; view.pitch = Math.max(.12, Math.min(1.45, view.pitch + dy * .005)); }
      dirty = true;
    });
    cv.addEventListener('pointerup', e => {
      const d = drag; drag = null; if (!d || d.moved || d.pan) return;
      if (placing?.tap(e.clientX, e.clientY)) return;
      const box = cv.getBoundingClientRect(), at = [(e.clientX - box.left) / box.width * 2 - 1, 1 - (e.clientY - box.top) / box.height * 2, box.width / box.height];
      if (!picker) { const key = roomBusy() ? null : roomAt(view, ...at); if (key && key !== room?.key) enterRoom(key); return; }
      const hit = hitPart(view, ...at, pickable());
      if (hit) picker(hit);
    });
    cv.addEventListener('pointercancel', () => { drag = null; });
    cv.addEventListener('contextmenu', e => e.preventDefault());
    const wheel = e => { e.preventDefault(); fly = null; view.dist = Math.max(room ? 5 : 20, Math.min(maxDist(), view.dist * (e.deltaY > 0 ? 1.12 : 1 / 1.12))); dirty = true; };
    cv.addEventListener('wheel', wheel, { passive: false }); labels.addEventListener('wheel', wheel, { passive: false }); document.getElementById('pins3d')?.addEventListener('wheel', wheel, { passive: false });
    labels.addEventListener('click', e => { const at = e.target.closest('[data-room3d]'); if (at) return void enterRoom(at.dataset.room3d); const dv = e.target.closest('[data-dev]'); if (dv && !draft && !layoutSession && !interiorSession && !siteSession) return window.CampusDeviceMap?.openSpot(dv.dataset.dev); const b = e.target.closest('[data-cam]'); if (b && typeof edit === 'function' && !draft && !layoutSession && !interiorSession && !siteSession) edit(b.dataset.cam); });
    document.getElementById('cut3d').addEventListener('change', e => { view.cut = e.target.checked; dirty = true; });
    document.getElementById('explode3d')?.addEventListener('input', e => { setExplode(e.target.value); });
    document.getElementById('quality3d')?.addEventListener('change', e => { setQuality(e.target.value, true); }); syncQualityUI();
    for (const [id, go] of [['room3dPrev', () => stepRoom(-1)], ['room3dNext', () => stepRoom(1)], ['room3dClose', leaveRoom], ['room3dMore', () => window.CampusRooms?.open({ key: room.key })], ['room3dPlan', () => window.CampusDeviceMap?.openRoom(room.key)]]) document.getElementById(id)?.addEventListener('click', () => { if (room) go(); });
    document.addEventListener?.('keydown', e => { if (e.key === 'Escape' && room && active && !document.querySelector('dialog[open]')) leaveRoom(); });
    document.getElementById('labels').addEventListener('change', () => { dirty = true; });
    for (const id of ['markers', 'coverage', 'numbers']) document.getElementById(id).addEventListener('change', () => { dirty = true; });
    new ResizeObserver(() => { dirty = true; }).observe(cv);
  }
  // 지금 고른 층·건물에서 보이는 대상의 모서리. 지하 층은 그 층이 있는 건물의 그 층만 담습니다.
  function focusPoints() {
    const f = maxFloor(), exp = exploding(), list = [...BLDGS, ...CONNS].filter(b => live(b) && shown(b));
    if (f < 0) return list.filter(b => basementList(b).includes(f)).flatMap(b => boxCorners(b, floorY(f) - .35 + baseOf(b), floorY(f) + FH + baseOf(b)));   // 바깥벽은 단면에서도 한 층 높이
    if (exp) return list.flatMap(b => {
      const bf = BLDGS.includes(b) ? basementList(b) : [], loF = bf.length ? bf[0] : Math.min(...b.fs);
      return boxCorners(b, floorY(loF) - .35 + baseOf(b), floorY(Math.max(...b.fs) + 1) + FH + baseOf(b));
    });
    return list.flatMap(b => boxCorners(b, (f === 99 ? -(Number.isInteger(b.bf) ? b.bf : 0) * FH : 0) + baseOf(b), (Math.min(f, Math.max(...b.fs)) + 1) * FH + baseOf(b)));
  }
  // 시점은 부지가 아니라 보이는 대상에 맞춥니다. 전체를 볼 때 운동장·스탠드·정문은 75% 넘게 물러서지 않아도 다 들어오면 함께 담습니다.
  // keep이면 사용자가 돌려 둔 방향은 그대로 두고 위치와 거리만 맞춥니다.
  function fit(keep) { Object.assign(view, fitView(keep ? view : null)); }
  function fitView(keep) {
    const outside = maxFloor() === 99 && !exploding(), asp = cv && cv.clientHeight ? cv.clientWidth / cv.clientHeight : 1.6, pts = focusPoints(), v0 = keep ? { yaw: keep.yaw, pitch: keep.pitch } : outside ? { yaw: -.5, pitch: .46 } : undefined;
    const yard = maxFloor() !== 99 || selectedBuilding() !== 'all' ? [] : FACILITIES.filter(f => !f.deleted && ['field', 'stands', 'gate'].includes(f.type)).flatMap(f => boxCorners(f, 0, f.type === 'gate' ? 4 : 1));
    const all = pts.length ? pts : boxCorners(SITE, 0, FH);
    let v = frameView(all, asp, v0);
    if (yard.length) { const wide = frameView([...all, ...yard], asp, v0); if (wide.dist <= v.dist * 1.75) v = wide; }
    return v;
  }
  const bar = () => document.getElementById('bar3d');

  // 첫 화면에서 저절로 여는 경우(auto)에는 안 되면 말없이 3D 구조도를 씁니다. 직접 「입체 3D」를 누르면 이유를 알립니다.
  // 이어서 그리는 동안의 속도를 재어, 느리면 움직이는 동안만 해상도를 낮춥니다. 그래도 느리고 직접 고른 적이 없으면 저품질로 바꿉니다.
  function keepPace(now, running) {
    const dt = Math.min((now - drawnAt) / idle, 400); drawnAt = now; if (!running) { slowSince = 0; return; }
    pace = pace * .85 + dt * .15; if (pace < 34) { slowSince = 0; return; }
    if (moving > .5) { moving = Math.max(.5, moving * .8); pace = 24; return; }
    slowSince ||= now; if (quality === 'high' && !chosen && now - slowSince > 1200) { setQuality('low'); toast('지도가 느려 저품질로 바꿨습니다. 지도 위 「보기 설정」에서 다시 고를 수 있습니다.'); }
  }
  let slowSince = 0, idle = 9;   // idle: 마지막으로 그린 뒤 지나간 차례 수
  function unavailable() {
    const root = ROOT(); ok = false; root.hidden = true; bar().hidden = true; root.parentElement.classList.remove('is3d');
    if (!auto) toast('이 PC에서는 입체 3D를 쓸 수 없습니다(WebGL2 필요). 2D·3D 구조도를 이용하세요.'); mode = 3; render();
  }
  function open() {
    if (active) { sync(); return; } const root = ROOT(); if (ok === false) return unavailable();
    root.hidden = false; bar().hidden = false; root.parentElement.classList.add('is3d');
    // 홈처럼 지도가 안 보이는 화면에서는 초기화와 무늬 내려받기를 미루고, 지도 칸이 나타나면 다시 엽니다.
    if (ok === null && root.parentElement.clientWidth === 0) {
      if (!watcher) { watcher = new ResizeObserver(() => { if (ok === null && !root.hidden && root.parentElement.clientWidth) open(); }); watcher.observe(root.parentElement); }
      return;
    }
    if (ok === null) { try { init(); ok = true; needFit = 'home'; } catch (err) { console.warn('입체 3D를 열지 못했습니다:', err && err.message); return unavailable(); } }
    active = true; sig = ''; sync(); if (!raf) frame();
  }
  // 첫 화면에 저절로 들어갈지: 소프트웨어로만 그려지는(느린) PC는 빼고, 시험용 컨텍스트는 바로 놓아 줍니다.
  function supported() {
    try {
      const probe = document.createElement('canvas').getContext('webgl2', { failIfMajorPerformanceCaveat: true }); if (!probe) return false;
      probe.getExtension('WEBGL_lose_context')?.loseContext(); return true;
    } catch { return false; }
  }
  // 첫 화면: WebGL2가 빠르게 되는 PC는 입체 3D로 시작합니다.
  function start() { if (typeof mode === 'undefined' || typeof document === 'undefined' || !supported()) return; auto = true; mode = 4; render(); }
  function close() { if (!active && ok !== null) return; const root = ROOT(); root.hidden = true; bar().hidden = true; root.parentElement.classList.remove('is3d'); active = false; }
  function sync() {
    if (!active) return; const gap = explodeGap(), s = JSON.stringify([gap, BLDGS, CONNS, SITE, FACILITIES, INTERIORS, window.CampusFurniture?.rooms || null]);
    const rebuilt = s !== sig; if (rebuilt) { sig = s; seen = ''; build(); }
    // 층·건물을 바꾸거나 편집을 시작하거나 실이 없어지면 들여다보기를 끝냅니다. 같은 실이면 새 자료로 다시 만듭니다.
    if (room) { const o = !roomBusy() && floor === String(room.f) && shown(room.b) ? roomFind(room.key) : null; if (!o) leaveRoom(); else if (rebuilt) setRoom({ ...o, p: room.p, mesh: null }); else drawCard(); }
    document.getElementById('cut3d').checked = followFloor(floor);
    syncExplodeUI();
    // 층·건물 선택이 바뀐 때에만 시점을 다시 맞춥니다. 그 밖의 갱신은 사용자가 돌리고 확대한 화면을 그대로 둡니다.
    const key = floor + '|' + selectedBuilding(); if (focus !== null && key !== focus && !needFit) needFit = 'focus'; focus = key;
    // 3초마다 오는 갱신에서 보이는 내용이 같으면 다시 그리지 않습니다.
    const next = JSON.stringify([key, view.cut, gap, needFit, visibleCameras().map(c => [c.id, c.number, c.name, c.x, c.y, c.f, c.b, c.angle, c.fov, c.range, colorOf(c)]), deviceGroups(),
      ['labels', 'numbers', 'coverage', 'markers', 'seatLayerToggle'].map(id => document.getElementById(id)?.checked), typeof NAMES === 'undefined' ? null : NAMES, typeof editBusy === 'function' && editBusy()]);
    if (next !== seen) { seen = next; dirty = true; }
  }
  function setEditing(fn, m) {
    labels?.classList.toggle('picking', !!fn);
    const wasExploding = exploding();
    const same = fn === picker && JSON.stringify(m) === JSON.stringify(marks);
    picker = fn; marks = m; if (fn) leaveRoom();
    if (fn && view.explode !== 0) view.explode = 0;
    syncExplodeUI();
    if (wasExploding && !exploding() && active) {
      sig = JSON.stringify([0, BLDGS, CONNS, SITE, FACILITIES, INTERIORS, window.CampusFurniture?.rooms || null]);
      seen = ''; build(); needFit = 'focus'; dirty = true;
      return;
    }
    if (!same) dirty = true;
  }
  // furnitureGeo·textureLayers는 자동 시험(tests/test_map3d.py)이 가구 모양을 확인할 때 씁니다.
  return { open, close, sync, start, supported, picked: () => { auto = false; }, refit: stay => { needFit = stay && room ? 'room' : 'home'; dirty = true; }, setEditing, setPlacing, placeHit, placeAt, snapMount, floorHit, devPoint, toScreen: p => VP && toScreen(p), redraw: () => { dirty = true; }, focusPoints, frameView, hitPart, placeLabels, placeBadges, get active() { return active; }, furnitureGeo: (kind, w, d) => furnitureGeo(kind, w, d).a, placeFurniture: (it, q) => { const g = new Geo(); putFurniture(g, it, q, 0); return g.a; }, textureLayers: LAYERS, mountOf: c => { const g = new Geo(); mountGeo(g, c, camPoint(c), rgb('#dc2626')); return g.a; }, stride: STRIDE, roomKind, kindGeo: (kind, w, d) => { const g = new Geo(); furnishKind(g, kind, 0, 0, w, d, 0); return g.a; }, heightOf, shadowFor, viewFor, clipFor, maxDist, floorY, partGeo: (b, c) => partGeo(b, c), floorGeo: (b, f, c) => { const g = floorGeo(b, f, c); return g.base.a.concat(g.full.a, g.low.a); }, wallGeo: (b, f, side, c) => wallGeo(b, f, typeof side === 'string' ? outline(b).find(s => s.side === side) : side, c).a,
    outline, openings, wallHidden, roofShown, followFloor, setCut: v => { view.cut = v; }, setQuality, getQuality: () => quality, setExplode, getExplode: () => view.explode, explodeGap, floorTag, floorLabels, roomLabels, camPoint, visibleCameras, partGeo, groundGeo, deviceGroups, getView: () => ({ ...view }), enterRoom, leaveRoom, stepRoom, roomAt, roomYaw, roomView, roomCut, getRoom: () => room && room.key };
})();
window.Map3D.start();

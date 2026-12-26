// 자동 생성: node design-kit/tools/sync-app.mjs — 직접 고치지 마세요. 원본은 design-kit/engine 과 design-kit/PROMPT.md 입니다.
'use strict';
window.CampusAISchool = (() => {
const route = (() => {
// 꺾인 연결통로: 두 건물의 벽에서 직각으로 나와, 다른 건물을 피해 가장 짧고 덜 꺾이는 길을 찾습니다.
// 결과는 서로 맞닿은 직사각형 구간들입니다(모서리 칸은 앞 구간이 가집니다). 안 되면 이유를 던집니다.
const NORMAL = { n: [0, -1], s: [0, 1], w: [-1, 0], e: [1, 0] }, r2 = v => Math.round(v * 100) / 100;
const hits = (p, q) => p.x < q.x + q.w - .01 && q.x < p.x + p.w - .01 && p.y < q.y + q.d - .01 && q.y < p.y + p.d - .01;
const NO_WAY = '통로가 지나갈 자리가 없습니다. 두 건물 사이를 더 띄우거나 다른 벽을 고르세요.';

// 벽 위의 붙는 점. at은 벽을 따라간 원하는 자리(없으면 상대 건물 쪽), 통로 폭이 벽을 벗어나지 않게 맞춥니다.
function anchor(b, side, at, h, other) {
  const ew = side === 'e' || side === 'w', lo = ew ? b.y : b.x, len = ew ? b.d : b.w, want = Number.isFinite(at) ? at : ew ? other.y + other.d / 2 : other.x + other.w / 2;
  const v = Math.max(lo + h, Math.min(lo + len - h, want));
  return ew ? [side === 'e' ? b.x + b.w : b.x, v] : [v, side === 's' ? b.y + b.d : b.y];
}
// 두 점 사이를 폭 2h로 훑은 자리. from·to는 양 끝에서 더 나가는 길이입니다.
function sweep(p, q, h, from, to) {
  const dx = Math.sign(q[0] - p[0]), dy = Math.sign(q[1] - p[1]), a = [p[0] - dx * from, p[1] - dy * from], b = [q[0] + dx * to, q[1] + dy * to];
  return dx ? { x: Math.min(a[0], b[0]), y: p[1] - h, w: Math.abs(b[0] - a[0]), d: 2 * h } : { x: p[0] - h, y: Math.min(a[1], b[1]), w: 2 * h, d: Math.abs(b[1] - a[1]) };
}
function solve(a, sideA, b, sideB, { atA, atB, avoid = [], site, width = 3 }) {
  const lenOf = (o, s) => s === 'e' || s === 'w' ? o.d : o.w, W = Math.min(width, lenOf(a, sideA), lenOf(b, sideB)), h = W / 2, nA = NORMAL[sideA], nB = NORMAL[sideB];
  if (W < 1) throw new Error('벽이 너무 짧아 통로를 붙일 수 없습니다.');
  const S = anchor(a, sideA, atA, h, b), E = anchor(b, sideB, atB, h, a), facing = nA[0] === -nB[0] && nA[1] === -nB[1], gap = (E[0] - S[0]) * nA[0] + (E[1] - S[1]) * nA[1];
  // 첫 구간은 모서리 칸을 가지므로 h, 마지막 구간은 모서리 다음에 1칸 이상 남아야 하므로 h + 1이 최소입니다.
  const outA = facing && gap > 0 ? Math.max(h, Math.min(h + 1, gap - h - 1)) : h + 1, P = [S[0] + nA[0] * outA, S[1] + nA[1] * outA], Q = [E[0] + nB[0] * (h + 1), E[1] + nB[1] * (h + 1)];
  const walls = [a, b, ...avoid], inSite = r => !site || r.x >= site.x - .001 && r.y >= site.y - .001 && r.x + r.w <= site.x + site.w + .001 && r.y + r.d <= site.y + site.d + .001;
  const free = r => inSite(r) && !walls.some(o => hits(r, o));
  const lines = (i, p, s) => [...new Set([P[i], Q[i], (P[i] + Q[i]) / 2, ...walls.flatMap(o => [o[p] - h - .5, o[p] - h, o[p] + o[s] + h, o[p] + o[s] + h + .5])].map(r2))].sort((x, y) => x - y);
  P[0] = r2(P[0]); P[1] = r2(P[1]); Q[0] = r2(Q[0]); Q[1] = r2(Q[1]);
  if (!free(sweep(S, P, h, 0, h)) || !free(sweep(E, Q, h, 0, h))) throw new Error(NO_WAY);
  const xs = lines(0, 'x', 'w'), ys = lines(1, 'y', 'd'), DIR = [[1, 0], [0, 1], [-1, 0], [0, -1]], id = (i, j, k) => (i * ys.length + j) * 4 + k, best = new Map(), from = new Map();
  const dirOf = v => DIR.findIndex(d => d[0] === v[0] && d[1] === v[1]), start = id(xs.indexOf(P[0]), ys.indexOf(P[1]), dirOf(nA)), goal = id(xs.indexOf(Q[0]), ys.indexOf(Q[1]), dirOf([-nB[0], -nB[1]]));
  // 다익스트라(이진 힙). 꺾을 때마다 6m만큼 손해로 쳐서 덜 꺾이는 길을 고릅니다.
  const heap = [[0, start]], push = v => { let i = heap.push(v) - 1; while (i && heap[(i - 1) >> 1][0] > heap[i][0]) { const p = (i - 1) >> 1; [heap[p], heap[i]] = [heap[i], heap[p]]; i = p; } };
  const pop = () => { const top = heap[0], last = heap.pop(); if (heap.length) { heap[0] = last; for (let i = 0; ;) { let m = i; for (const c of [2 * i + 1, 2 * i + 2]) if (c < heap.length && heap[c][0] < heap[m][0]) m = c; if (m === i) break; [heap[m], heap[i]] = [heap[i], heap[m]]; i = m; } } return top; };
  best.set(start, 0);
  while (heap.length) {
    const [cost, at] = pop(); if (cost > best.get(at)) continue; if (at === goal) break;
    const k = at % 4, j = (at >> 2) % ys.length, i = Math.floor((at >> 2) / ys.length);
    const go = (next, c) => { if (c < (best.get(next) ?? Infinity) - 1e-9) { best.set(next, c); from.set(next, at); push([c, next]); } };
    for (const t of [(k + 1) % 4, (k + 3) % 4]) go(id(i, j, t), cost + 6);
    const i2 = i + DIR[k][0], j2 = j + DIR[k][1]; if (i2 < 0 || j2 < 0 || i2 >= xs.length || j2 >= ys.length) continue;
    const p = [xs[i], ys[j]], q = [xs[i2], ys[j2]]; if (free(sweep(p, q, h, h, h))) go(id(i2, j2, k), cost + Math.abs(q[0] - p[0]) + Math.abs(q[1] - p[1]));
  }
  if (!best.has(goal)) throw new Error(NO_WAY);
  const path = [E]; for (let at = goal; at !== undefined; at = from.get(at)) path.unshift([xs[Math.floor((at >> 2) / ys.length)], ys[(at >> 2) % ys.length]]); path.unshift(S);
  const pts = path.filter((p, i) => !i || Math.hypot(p[0] - path[i - 1][0], p[1] - path[i - 1][1]) > .001), turn = pts.filter((p, i) => !i || i === pts.length - 1 || Math.abs((p[0] - pts[i - 1][0]) * (pts[i + 1][1] - p[1]) - (p[1] - pts[i - 1][1]) * (pts[i + 1][0] - p[0])) > .001);
  const rects = turn.slice(1).map((q, i) => { const r = sweep(turn[i], q, h, i ? -h : 0, i < turn.length - 2 ? h : 0), x = r2(r.x), y = r2(r.y); return { x, y, w: r2(r2(r.x + r.w) - x), d: r2(r2(r.y + r.d) - y), dir: turn[i][0] !== q[0] ? 'x' : 'z' }; });
  if (rects.some(r => r.w < 1 || r.d < 1 || !free(r))) throw new Error(NO_WAY);
  return { rects, cost: best.get(goal) };
}
function linkRoute(a, sideA, b, sideB, options = {}) {
  let found = null, why = null;
  // 고른 자리에서 안 되면 벽의 다른 자리도 봅니다.
  const spots = (o, s, at) => { const ew = s === 'e' || s === 'w', lo = ew ? o.y : o.x, len = ew ? o.d : o.w; return [at, undefined, lo, lo + len, lo + len / 2]; };
  for (const atA of spots(a, sideA, options.atA)) for (const atB of spots(b, sideB, options.atB)) {
    try { const s = solve(a, sideA, b, sideB, { ...options, atA, atB }); if (!found || s.cost < found.cost) found = s; } catch (e) { why ??= e; }
    if (found && Number.isFinite(options.atA)) return found.rects;   // 사람이 고른 자리와 가장 가까운 첫 답
  }
  if (!found) throw why; return found.rects;
}
// 벽을 정하지 않았을 때(AI 답변): 네 벽을 모두 견주어 가장 짧고 덜 꺾이는 길을 고릅니다.
function linkBuildings(a, b, options = {}) {
  let found = null;
  for (const all of [false, true]) {
    for (const sa of 'nesw') for (const sb of 'nesw') for (const spot of all ? [0, .5, 1] : [null]) {
      const at = (o, s) => spot === null ? undefined : s === 'e' || s === 'w' ? o.y + o.d * spot : o.x + o.w * spot;
      try { const s = solve(a, sa, b, sb, { ...options, atA: at(a, sa), atB: at(b, sb) }); if (!found || s.cost < found.cost) found = s; } catch { /* 다른 벽 */ }
    }
    if (found) return found.rects;
  }
  return null;
}
// 직사각형 구간의 네 변에서 다른 직사각형(이어지는 구간·건물)에 닿은 부분을 뺀 나머지 벽. [변, 시작, 끝]이고 시작·끝은 x(남·북) 또는 y(동·서) 좌표입니다.
function wallsLeft(r, others) {
  return ['n', 's', 'w', 'e'].flatMap(side => {
    const ew = side === 'e' || side === 'w', at = side === 'n' ? r.y : side === 's' ? r.y + r.d : side === 'w' ? r.x : r.x + r.w, lo = ew ? r.y : r.x, hi = lo + (ew ? r.d : r.w); let left = [[lo, hi]];
    for (const o of others) {
      const face = side === 'n' ? o.y + o.d : side === 's' ? o.y : side === 'w' ? o.x + o.w : o.x; if (Math.abs(face - at) > .05) continue;
      const a = ew ? o.y : o.x, b = a + (ew ? o.d : o.w); left = left.flatMap(([p, q]) => [[p, Math.min(q, a)], [Math.max(p, b), q]]).filter(([p, q]) => q - p > .05);
    }
    return left.map(([p, q]) => [side, p, q]);
  });
}
return { linkRoute, linkBuildings, wallsLeft };
})();
const spec = (() => {
// 학교 설계 JSON을 읽고 보정합니다. 화면(DOM)이 필요 없어 Node에서도 그대로 돕니다.
// 원칙: AI는 "무엇이 어디에 있는지"와 "고르는 이름"만 씁니다. 색·비례·디테일은 엔진이 정합니다.
const { linkBuildings } = route;
const PALETTES = {
  brick:  { name: '붉은 벽돌', wall: '#c4694a', wall2: '#fff0da', band: '#fff8ea', frame: '#ffffff', a: ['#ffc53d', '#2fb8ac', '#ff7a59'], roof: '#5fb58c', trim: '#7a3f33' },
  cream:  { name: '크림·민트', wall: '#ffe6bd', wall2: '#fff6e6', band: '#ffffff', frame: '#ffffff', a: ['#2fb8a6', '#ffb52e', '#ff7f6b'], roof: '#4fae97', trim: '#b98652' },
  sky:    { name: '하늘·노랑', wall: '#8ec5e8', wall2: '#f6fbff', band: '#ffffff', frame: '#ffffff', a: ['#ffcb3d', '#ff8562', '#3a7fd0'], roof: '#5c9fc9', trim: '#4a6f95' },
  coral:  { name: '코랄·크림', wall: '#f39a7c', wall2: '#fff1e2', band: '#fffaf2', frame: '#ffffff', a: ['#3fb7b0', '#ffd052', '#e85f5c'], roof: '#6bb594', trim: '#a5533f' },
  heritage: { name: '오래된 벽돌', wall: '#8a4a38', wall2: '#cfc3ae', band: '#c9beaa', frame: '#4a4d50', a: ['#9a7b45', '#4d6a68', '#7d4638'], roof: '#5d6f68', trim: '#4a2c26' },
  forest: { name: '숲·나무', wall: '#c99a66', wall2: '#f7f2e2', band: '#fffdf4', frame: '#fbf7ec', a: ['#5fae5b', '#ffc44a', '#e8794a'], roof: '#6fae72', trim: '#74512f' },
};
const TREES = ['cherry', 'green', 'ginkgo', 'autumn', 'mixed'];
const KINDS = ['class', 'gym'];
const FACADES = ['brick', 'panel', 'plaster'];
const ROOFS = ['flat', 'solar', 'garden'];
const CORRIDORS = ['south', 'north', 'center'];
const FACILITIES = ['field', 'stands', 'stairs', 'schoolpath', 'walk', 'road', 'gate', 'green'];

// 실 수에서 빼는 공간. 이름 전체가 그 공간일 때만 뺍니다("통로연구실"은 실로 셉니다).
const NONROOM = /(^|[\s·(])(계단실?|엘리베이터|승강기|복도|화장실|현관|통로)(\s*\d+)?\)?$/;
const isRoom = name => !NONROOM.test(name);

const clamp = (v, a, b) => Math.min(b, Math.max(a, v));
const pick = (v, list, d) => list.includes(v) ? v : d;
const num = (v, d) => Number.isFinite(+v) && v !== null && v !== '' ? +v : d;

// AI 답변을 통째로 붙여 넣어도 읽습니다: 앞뒤 설명, ```json 울타리, 주석, 꼬리 쉼표, 둥근 따옴표.
function enclosing(src, at) {
  let i = at; for (let d = 0; i >= 0 && !(src[i] === '{' && d-- === 0); i--) if (src[i] === '}') d++;
  if (i < 0) return null;
  for (let j = i, d = 0, str = false; j < src.length; j++) {
    const c = src[j]; if (str) { if (c === '\\') j++; else if (c === '"') str = false; continue; }
    if (c === '"') str = true; else if (c === '{') d++; else if (c === '}' && --d === 0) { try { return JSON.parse(src.slice(i, j + 1)); } catch { return null; } }
  }
  return null;
}
function parseLoose(text) {
  const src = String(text);
  try { return JSON.parse(src); } catch { /* 아래에서 다듬어 다시 읽습니다 */ }
  // AI가 웹 페이지나 코드로 답해도, 그 안에 든 학교 자료("buildings"가 있는 묶음)만 찾아 씁니다. 코드는 실행하지 않습니다.
  for (const m of src.matchAll(/"buildings"\s*:\s*\[/g)) { const o = enclosing(src, m.index); if (o) return o; }
  const fence = src.match(/```(?:json5?|javascript|js)?\s*([\s\S]*?)```/i);
  let s = fence ? fence[1] : src;
  const i = s.indexOf('{'), j = s.lastIndexOf('}');
  if (i < 0 || j <= i) throw new Error('JSON을 찾지 못했습니다. { 로 시작해 } 로 끝나는 부분을 붙여 넣어 주세요.');
  s = s.slice(i, j + 1);
  try { return JSON.parse(s); } catch { /* 계속 */ }
  // 문자열 안은 건드리지 않습니다("http://…"나 이름 속 쉼표).
  const keep = [];
  s = s.replace(/[“”]/g, '"').replace(/"(?:\\.|[^"\\])*"/g, m => `\u0001${keep.push(m) - 1}\u0001`)
    .replace(/\/\*[\s\S]*?\*\//g, '').replace(/\/\/[^\n]*/g, '').replace(/,(\s*[}\]])/g, '$1')
    .replace(/\u0001(\d+)\u0001/g, (_, k) => keep[k]);
  try { return JSON.parse(s); } catch (e) { throw new Error('JSON 문법이 맞지 않습니다: ' + e.message); }
}

// 층 번호는 본체와 같습니다. 지상 1~20, 지하 -1~-5, 옥상 99.
const MAX_FLOOR = 20, MAX_BASEMENT = 5, ROOF = 99, floorName = f => f < 0 ? `지하 ${-f}층` : `${f}층`;
const overlap = (a, b, gap) => a.x < b.x + b.w + gap && b.x < a.x + a.w + gap && a.y < b.y + b.d + gap && b.y < a.y + a.d + gap;

function normalize(input) {
  const notes = [], say = (level, text) => notes.push({ level, text });
  let raw = input && typeof input === 'object' ? input : {};
  // CampusView 자료(seed.json + school.js)의 structure 묶음도 그대로 받습니다.
  if (raw.structure) raw = { ...raw, ...raw.structure };
  const design = raw.design && typeof raw.design === 'object' ? raw.design : {};
  const site = { x: num(raw.site?.x, 0), y: num(raw.site?.y, 0), w: clamp(num(raw.site?.w, 100), 40, 400), d: clamp(num(raw.site?.d, 100), 40, 400) };
  const palette = pick(design.palette, Object.keys(PALETTES), 'heritage');
  if (design.palette && palette !== design.palette) say('fix', `색 묶음 "${design.palette}"은 없어서 "${palette}"으로 바꿨습니다.`);

  const buildings = [], used = new Set(), idMap = {};
  for (const [i, b] of (Array.isArray(raw.buildings) ? raw.buildings : []).entries()) {
    if (!b || typeof b !== 'object' || b.deleted) continue;
    let id = String(b.id ?? 'b' + (i + 1)); if (used.has(id)) { say('fix', `건물 id "${id}"가 겹쳐서 새로 붙였습니다.`); id = id + '-' + (i + 1); }
    used.add(id); idMap[b.id] ??= id;
    const names = (raw.rooms && typeof raw.rooms === 'object' && raw.rooms[b.id]) || b.rooms || {};
    const fromRooms = Object.keys(names).map(Number).filter(f => Number.isInteger(f) && f >= -MAX_BASEMENT && f <= MAX_FLOOR);
    let fs = Array.isArray(b.fs) ? b.fs.map(Number) : Number.isFinite(+b.floors) ? Array.from({ length: clamp(Math.round(+b.floors), 1, 20) }, (_, k) => k + 1) : [];
    const under = [...fs, ...fromRooms].filter(f => Number.isInteger(f) && f < 0), deep = clamp(Math.round(Math.max(num(b.bf, 0), ...under.map(f => -f), 0)), 0, MAX_BASEMENT);
    fs = [...new Set([...fs, ...fromRooms])].filter(f => Number.isInteger(f) && f > 0 && f <= MAX_FLOOR);
    const top = Math.max(1, ...fs); fs = Array.from({ length: top }, (_, k) => k + 1);
    // 이름 목록으로 배치하는 건물은 실이 들어갈 최소 크기를 지키고, 실 자리가 이미 정해진 자료는 크기를 건드리지 않습니다.
    const kind = pick(b.kind, KINDS, 'class'), listed = Object.values(names).some(v => v?.length);
    const o = {
      id, name: String(b.name ?? id), kind, fs, bs: Array.from({ length: deep }, (_, k) => -k - 1),
      x: num(b.x, NaN), y: num(b.y, NaN), w: clamp(num(b.w, 48), listed ? 8 : 2, 400), d: clamp(num(b.d, 14), listed ? 7 : 2, 400),
      facade: pick(b.facade, FACADES, i % 2 ? 'panel' : 'brick'), roof: pick(b.roof, ROOFS, i % 2 ? 'garden' : 'solar'),
      corridor: pick(b.corridor, CORRIDORS, 'south'), entrance: clamp(num(b.entrance, 50), 8, 92), clock: b.clock ?? i === 0,
      stairs: clamp(Math.round(num(b.stairs, kind === 'gym' ? 0 : 2)), 0, 4), elevator: b.elevator ?? (kind !== 'gym' && top > 1), restroom: b.restroom ?? kind !== 'gym',
      rooms: {},
    };
    for (const f of [...fs, ...o.bs]) {
      const list = names[f] ?? names[String(f)] ?? [];
      o.rooms[f] = (Array.isArray(list) ? list : [list]).map(n => String(n?.name ?? n).trim()).filter(Boolean);
    }
    const roof = [...(raw.interiors?.[`${b.id}:${ROOF}`] || []), ...(names[ROOF] || [])].map(r => String(r?.name ?? r)).filter(n => isRoom(n) && !/옥탑/.test(n));
    if (roof.length) say('warn', `${o.name}: 옥상 실 ${roof.length}개(${roof.slice(0, 3).join(', ')})는 이 키트에서 그리지 않아 실 수에서 빠집니다.`);
    buildings.push(o);
  }
  if (!buildings.length) say('error', '건물이 하나도 없습니다. buildings에 건물을 넣어 주세요.');

  // 자리가 없거나 겹친 건물은 옮깁니다. 
  // 맞닿은 건물은 그대로 둡니다(ㄱ자 건물은 두 동을 붙여 표현합니다).
  const placed = [];
  for (const b of buildings) {
    const auto = !Number.isFinite(b.x) || !Number.isFinite(b.y);
    if (auto) { b.x = site.x + (site.w - b.w) / 2; b.y = site.y + site.d * .2; }
    const start = { x: b.x, y: b.y };
    for (let n = 0; n < 60 && placed.some(p => overlap(b, p, -.05)); n++) {
      const hit = placed.find(p => overlap(b, p, -.05));
      if (hit.x + hit.w + 8 + b.w <= site.x + site.w - 3) { b.x = hit.x + hit.w + 8; } else { b.x = start.x; b.y = hit.y + hit.d + 8; }
    }
    if (auto) say('fix', `${b.name}: 위치가 없어 자동으로 놓았습니다.`);
    else if (b.x !== start.x || b.y !== start.y) say('fix', `${b.name}: 다른 건물과 겹쳐 옮겼습니다.`);
    placed.push(b);
  }
  // 부지는 건물을 모두 담도록 넓힙니다(건물을 줄이지 않습니다).
  const need = { x1: Math.min(site.x, ...buildings.map(b => b.x - 4)), y1: Math.min(site.y, ...buildings.map(b => b.y - 4)), x2: Math.max(site.x + site.w, ...buildings.map(b => b.x + b.w + 4)), y2: Math.max(site.y + site.d, ...buildings.map(b => b.y + b.d + 4)) };
  if (need.x1 < site.x || need.y1 < site.y || need.x2 > site.x + site.w || need.y2 > site.y + site.d) { Object.assign(site, { x: need.x1, y: need.y1, w: need.x2 - need.x1, d: need.y2 - need.y1 }); say('fix', '건물이 부지 밖으로 나가 부지를 넓혔습니다.'); }

  const facilities = [];
  for (const [i, f] of (Array.isArray(raw.facilities) ? raw.facilities : []).entries()) {
    if (!f || f.deleted) continue;
    if (!FACILITIES.includes(f.type)) { say('fix', `시설 "${f.name ?? f.type}"의 종류를 몰라 뺐습니다.`); continue; }
    const o = { id: String(f.id ?? 'f' + i), type: f.type, name: String(f.name ?? f.type), x: num(f.x, site.x), y: num(f.y, site.y), w: Math.max(1, num(f.w, 10)), d: Math.max(1, num(f.d, 6)) };
    if (f.type === 'field') {
      const hit = buildings.find(b => overlap(o, b, 1));
      if (hit) { const y = hit.y + hit.d + 9, d = site.y + site.d - y - 10; if (d >= 14) { o.d = Math.min(o.d, d); o.y = y; say('fix', `${o.name}이 ${hit.name}과 겹쳐 옮겼습니다.`); } else { say('warn', `${o.name}: 놓을 자리가 없어 뺐습니다.`); continue; } }
    }
    facilities.push(o);
  }
  if (!facilities.some(f => f.type === 'gate')) { facilities.push({ id: 'gate', type: 'gate', name: '정문', x: site.x + site.w * .56, y: site.y + site.d - 8, w: 12, d: 6 }); say('fix', '정문이 없어 남쪽에 놓았습니다.'); }

  const connections = [];
  for (const c of (Array.isArray(raw.connections) ? raw.connections : [])) {
    if (!c || c.deleted) continue;
    const a = buildings.find(b => b.id === (idMap[c.from] ?? c.from)), b = buildings.find(x => x.id === (idMap[c.to] ?? c.to));
    if (!a || !b || a === b) { say('fix', `연결통로 "${c.name ?? c.id}"의 양 끝 건물을 찾지 못해 뺐습니다.`); continue; }
    // 통로 위치는 두 건물의 마주 보는 벽에서 다시 계산합니다. AI가 좌표를 틀려도 벽에 붙습니다.
    let id = String(c.id ?? 'link' + connections.length); while (connections.some(o => o.id === id)) id += '-2';
    const [l, r] = a.x < b.x ? [a, b] : [b, a], [n, s] = a.y < b.y ? [a, b] : [b, a];
    const y1 = Math.max(l.y, r.y), y2 = Math.min(l.y + l.d, r.y + r.d), x1 = Math.max(n.x, s.x), x2 = Math.min(n.x + n.w, s.x + s.w);
    const floors = (Array.isArray(c.fs) ? c.fs : [num(c.floor, 1)]).map(Number).filter(f => a.fs.includes(f) && b.fs.includes(f));
    if (!floors.length) floors.push(1);
    if (y2 - y1 >= 2.4 && r.x > l.x + l.w) { const d = Math.min(clamp(num(c.d, 4), 2.4, 12), y2 - y1), y = clamp(num(c.y, (y1 + y2 - d) / 2), y1, y2 - d); connections.push({ id, name: String(c.name ?? '연결통로'), from: a.id, to: b.id, dir: 'x', x: l.x + l.w, y, w: r.x - l.x - l.w, d, fs: floors }); }
    else if (x2 - x1 >= 2.4 && s.y > n.y + n.d) { const w = Math.min(clamp(num(c.w, 4), 2.4, 12), x2 - x1), x = clamp(num(c.x, (x1 + x2 - w) / 2), x1, x2 - w); connections.push({ id, name: String(c.name ?? '연결통로'), from: a.id, to: b.id, dir: 'z', x, y: n.y + n.d, w, d: s.y - n.y - n.d, fs: floors }); }
    else {
      // 벽이 마주 보지 않으면 꺾어서 잇습니다. 다른 건물과 같은 층의 통로는 피합니다.
      const rects = linkBuildings(a, b, { site, avoid: [...buildings.filter(o => o !== a && o !== b), ...connections.filter(o => o.fs.some(f => floors.includes(f)))] }), name = String(c.name ?? '연결통로');
      if (rects) { for (const q of rects) connections.push({ id, name, from: a.id, to: b.id, ...q, fs: floors }); say('fix', `연결통로 "${name}": 두 건물의 벽이 마주 보지 않아 꺾어서 이었습니다. 실제 모양과 비교해 주세요.`); }
      else say('warn', `연결통로 "${name}": 두 건물 사이에 통로를 놓을 자리가 없어 뺐습니다.`);
    }
  }

  // 통로 안에 만든 실은 그리지 않으므로 알려 줍니다.
  const known = new Set(buildings.map(b => b.id)), lost = Object.entries(raw.interiors && typeof raw.interiors === 'object' ? raw.interiors : {}).filter(([k, v]) => Array.isArray(v) && !known.has(k.slice(0, k.lastIndexOf(':')))).flatMap(([, v]) => v).filter(r => r && !['door', 'corridor', 'stairs', 'restroom'].includes(r.type) && isRoom(String(r.name)));
  if (lost.length) say('warn', `건물이 아닌 곳(연결통로 등)의 실 ${lost.length}개는 그리지 않아 실 수에서 빠집니다.`);
  const spec = {
    name: String(raw.name ?? '우리 학교'), site, buildings, connections, facilities, interiors: raw.interiors && typeof raw.interiors === 'object' ? raw.interiors : {},
    design: { palette, trees: pick(design.trees, TREES, 'autumn') },
  };
  return { spec, notes };
}
return { PALETTES, TREES, KINDS, FACADES, ROOFS, CORRIDORS, isRoom, parseLoose, MAX_FLOOR, normalize, ROOF, floorName };
})();
const layout = (() => {
// 실 배치 계산. 2D 도면(SVG·바닥 도면), 3D, 구조 JSON이 모두 이 결과 하나에서 나옵니다.
const { isRoom, floorName } = spec;
const FH = 3.6;
const TYPES = [
  ['science', /과학|실험|생물|화학|물리/], ['computer', /컴퓨터|정보|전산|방송|서버/], ['music', /음악|밴드|합주/], ['art', /미술|가사|기술|목공|메이커|요리/],
  ['library', /도서|독서|열람/], ['health', /보건|상담|위클래스|Wee|휴게/i], ['meal', /급식|식당|조리|카페|매점/], ['gym', /강당|체육|무용|탁구|대피/],
  ['office', /교무|행정|교장|교감|숙직|당직|회의|연구|협의|인쇄|문서|학생회|자치/], ['class', /^\d+\s*-\s*[0-9A-Z가-힣]{1,3}$|반$|교실|학년|돌봄|학습|다목적/],
];
const TYPE_COLOR = { class: '#ffd35c', office: '#4fc7a4', science: '#6cc4f2', computer: '#8b9cf5', music: '#ff9ec4', art: '#ff9a63', library: '#d99a5b', health: '#ff8f8f', meal: '#ffb84d', gym: '#f0b26a', other: '#c3b2f2' };
const TYPE_NAME = { class: '교실·학습', office: '교무·행정', science: '과학', computer: '컴퓨터·방송', music: '음악', art: '미술·만들기', library: '도서관', health: '보건·상담', meal: '급식', gym: '체육', other: '기타' };
const roomType = name => (TYPES.find(([, re]) => re.test(name)) || ['other'])[0];
const coreType = name => /화장실/.test(name) ? 'restroom' : /엘리베이터|승강기/.test(name) ? 'elevator' : /계단/.test(name) ? 'stairs' : 'corridor';

// 한 층의 배치. 좌표는 건물 북서쪽 모서리가 원점인 m입니다.
// 반환 { rooms:[실], cores:[계단·엘리베이터·화장실], halls:[복도] } — 실 수에 세는 것은 rooms뿐입니다.
function layoutFloor(b, f, interiors = {}) {
  const own = interiors[`${b.id}:${f}`];
  if (Array.isArray(own)) {
    const out = { rooms: [], cores: [], halls: [] };
    for (const r of own) {
      const q = { name: String(r.name), x: b.w * r.x / 100, z: b.d * r.y / 100, w: b.w * r.w / 100, d: b.d * r.d / 100 };
      if (r.type === 'door') continue;
      if (r.type === 'corridor' || r.type === 'stairs' || r.type === 'restroom' || !isRoom(q.name)) (coreType(q.name) === 'corridor' && r.type !== 'stairs' && r.type !== 'restroom' ? out.halls : out.cores).push({ ...q, type: r.type === 'corridor' ? 'corridor' : r.type === 'stairs' || r.type === 'restroom' ? r.type : coreType(q.name) });
      else out.rooms.push({ ...q, type: roomType(q.name), door: q.z + q.d / 2 < b.d / 2 ? 's' : 'n' });
    }
    return out;
  }
  const all = b.rooms[f] || [], names = all.filter(isRoom), given = all.filter(n => !isRoom(n)).map(coreType);
  const out = { rooms: [], cores: [], halls: [] };
  if (b.kind === 'gym') {
    if (!names.length) return out;
    const side = names.length > 1 ? Math.min(6, b.w * .24) : 0, n = names.length - 1;
    out.rooms.push({ name: names[0], type: roomType(names[0]) === 'other' ? 'gym' : roomType(names[0]), x: 0, z: 0, w: b.w - side, d: b.d, door: 's' });
    names.slice(1).forEach((name, i) => out.rooms.push({ name, type: roomType(name), x: b.w - side, z: b.d * i / n, w: side, d: b.d / n, door: 'w' }));
    return out;
  }
  // 계단·승강기·화장실 폭. 실 하나가 너무 좁아지면 이 공간부터 줄입니다.
  const count = t => given.filter(x => x === t).length;
  const rows = b.corridor === 'center' && names.length > 1 ? 2 : 1;
  let cores = [...Array(Math.max(b.stairs, count('stairs'))).fill('stairs'), ...(b.restroom || count('restroom') ? ['restroom'] : []), ...(b.elevator || count('elevator') ? ['elevator'] : [])];
  const width = { stairs: 3.4, restroom: 4, elevator: 2.4 }, sum = () => cores.reduce((s, c) => s + width[c], 0);
  const back = rows === 2 ? Math.floor(names.length / 2) : names.length;
  while (cores.length && (b.w - sum()) / Math.max(1, back) < 3.4) cores.pop();
  const cd = Math.min(3.4, Math.max(2.2, b.d * (rows === 2 ? .2 : .24)));
  const rd = rows === 2 ? (b.d - cd) / 2 : b.d - cd;
  // 뒤쪽 줄: 계단은 양 끝부터, 화장실·승강기는 가운데.
  const st = cores.filter(c => c === 'stairs'), mid = cores.filter(c => c !== 'stairs');
  const seq = [], rooms = names.slice(names.length - back), half = Math.ceil(rooms.length / 2);
  if (st[0]) seq.push('stairs');
  seq.push(...rooms.slice(0, half).map(name => ({ name }))); if (st[2]) seq.push('stairs');
  seq.push(...mid); if (st[3]) seq.push('stairs');
  seq.push(...rooms.slice(half).map(name => ({ name }))); if (st[1]) seq.push('stairs');
  const put = (list, z, door) => {
    const fixed = list.reduce((s, q) => s + (typeof q === 'string' ? width[q] : 0), 0), nRooms = list.filter(q => typeof q !== 'string').length;
    const rw = nRooms ? (b.w - fixed) / nRooms : 0, k = nRooms ? 1 : b.w / Math.max(fixed, 1);
    let x = 0;
    for (const q of list) {
      const w = typeof q === 'string' ? width[q] * k : rw;
      if (typeof q === 'string') out.cores.push({ type: q, name: { stairs: '계단', restroom: '화장실', elevator: '승강기' }[q], x, z, w, d: rd, door });
      else out.rooms.push({ name: q.name, type: roomType(q.name), x, z, w, d: rd, door });
      x += w;
    }
  };
  if (rows === 2) { put(names.slice(0, names.length - back).map(name => ({ name })), rd + cd, 'n'); put(seq, 0, 's'); out.halls.push({ type: 'corridor', name: '복도', x: 0, z: rd, w: b.w, d: cd }); }
  else if (b.corridor === 'north') { put(seq, cd, 'n'); out.halls.push({ type: 'corridor', name: '복도', x: 0, z: 0, w: b.w, d: cd }); }
  else { put(seq, 0, 's'); out.halls.push({ type: 'corridor', name: '복도', x: 0, z: rd, w: b.w, d: cd }); }
  // 입력 순서를 지킵니다(남쪽 줄이 먼저 나온 이름).
  return out;
}

function layoutSchool(spec) {
  const buildings = spec.buildings.map(b => ({ ...b, floors: [...b.fs, ...b.bs].map(f => ({ f, ...layoutFloor(b, f, spec.interiors) })) }));
  return { ...spec, buildings };
}
const countRooms = L => L.buildings.reduce((s, b) => s + b.floors.reduce((t, x) => t + x.rooms.length, 0), 0);
// 입력 실 수: interiors가 있는 층은 그쪽을, 없으면 이름 목록을 셉니다.
function countInput(spec) {
  let n = 0;
  for (const b of spec.buildings) for (const f of [...b.fs, ...b.bs]) {
    const own = spec.interiors[`${b.id}:${f}`];
    n += Array.isArray(own) ? own.filter(r => !['door', 'corridor', 'stairs', 'restroom'].includes(r.type) && isRoom(String(r.name))).length : (b.rooms[f] || []).filter(isRoom).length;
  }
  return n;
}

const esc = s => String(s).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c]);
// 긴 이름은 두 줄로 나누고, 그래도 넘치면 …로 줄입니다. 전체 이름은 title에 남습니다.
function wrapName(name, max) {
  if (name.length <= max) return [name];
  const sp = name.lastIndexOf(' ', max), cut = sp > 1 ? sp : max, a = name.slice(0, cut).trim(), c = name.slice(cut).trim();
  return [a, c.length > max ? c.slice(0, Math.max(1, max - 1)) + '…' : c];
}
function planSVG(L) {
  const S = 10, gap = 34; let y = 30, W = 0, out = '';
  for (const b of L.buildings) for (const fl of b.floors) {
    out += `<text x="20" y="${y}" font-size="15" font-weight="700" fill="#17324f">${esc(b.name)} ${floorName(fl.f)}</text>`; y += 10;
    const cell = (r, fill, cls) => {
      const x = 20 + r.x * S, z = y + r.z * S, w = r.w * S, d = r.d * S, size = Math.min(12, Math.max(6.5, w / 6)), lines = wrapName(r.name, Math.max(2, Math.floor(w / size)));
      return `<g ${cls}><title>${esc(r.name)}</title><rect x="${x.toFixed(1)}" y="${z.toFixed(1)}" width="${w.toFixed(1)}" height="${d.toFixed(1)}" fill="${fill}" stroke="#17324f" stroke-width="1.6"/>${lines.map((t, i) => `<text x="${(x + w / 2).toFixed(1)}" y="${(z + d / 2 + (i - (lines.length - 1) / 2) * size * 1.15 + size * .35).toFixed(1)}" text-anchor="middle" font-size="${size.toFixed(1)}" fill="#17324f">${esc(t)}</text>`).join('')}</g>`;
    };
    out += fl.halls.map(r => cell(r, '#eef4f8', 'class="hall"')).join('') + fl.cores.map(r => cell(r, '#d9e2ea', 'class="core"')).join('') + fl.rooms.map(r => cell(r, TYPE_COLOR[r.type], 'class="room"')).join('');
    y += b.d * S + gap; W = Math.max(W, b.w * S + 40);
  }
  return `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${W} ${y}" font-family="Pretendard,'Malgun Gothic',sans-serif"><rect width="100%" height="100%" fill="#fff"/>${out}</svg>`;
}
return { FH, TYPE_COLOR, TYPE_NAME, roomType, layoutFloor, layoutSchool, countRooms, countInput, wrapName, planSVG };
})();
const campus = (() => {
// 보정한 학교 설계를 본체(CampusView) 구조도 자료로 바꿉니다. 화면이 필요 없어 Node에서도 돕니다.
// current = { structure, roomsFor(건물 id, 층) }: 지금 구조도. 이름이 같은 건물·실은 id를 이어받아 실 배치도(선생님 자리·가구)가 유지됩니다.
const { parseLoose, normalize, isRoom, ROOF } = spec;
const { layoutSchool, countInput, countRooms, roomType } = layout;

const EMPTY = /주차|기계실|전기실|보일러|발전기|창고|문서고|로비|무대|탈의|준비실|기구|서버|통신|확인 필요/, APP_TYPES = ['classroom', 'stairs', 'corridor', 'restroom', 'office', 'other'];
const kindFor = name => { const t = roomType(name); return t === 'office' ? 'office' : EMPTY.test(name) || t === 'gym' || t === 'other' || t === 'health' ? 'other' : 'classroom'; };
const CORE = { stairs: ['stairs', '계단'], restroom: ['restroom', '화장실'], elevator: ['other', '승강기'], corridor: ['corridor', '복도'] };
const cut = (s, d) => String(s).replace(/[\u0000-\u001f]/g, ' ').trim().slice(0, 60).trim() || d, r3 = v => Math.round(v * 1000) / 1000;
// 소수점 오차로도 끝(end)을 넘지 않게 크기를 맞춥니다. 서버가 같은 식으로 검사합니다.
const fit = (a, w, end) => { while (a + w > end) w = r3(w - .001); return w < 1 ? [r3(a - 1 + w), 1] : [a, w]; };

function toCampus(input, current, stamp) {
  const raw = typeof input === 'string' ? parseLoose(input) : input, { spec, notes: said } = normalize(raw);
  const errors = said.filter(n => n.level === 'error'); if (errors.length) throw new Error(errors[0].text);
  if (spec.buildings.length > 100) throw new Error('건물은 최대 100개까지 넣을 수 있습니다.');
  const L = layoutSchool(spec), notes = said.map(n => n.text), wanted = countInput(spec), drawn = countRooms(L);
  if (wanted !== drawn) throw new Error(`답변의 실 ${wanted}개 중 ${drawn}개만 배치되어 멈췄습니다. AI에 다시 요청해 주세요.`);
  if (!drawn) throw new Error('실 이름이 하나도 없습니다. AI에 층별 실 이름(rooms)까지 적어 달라고 하세요.');

  // 본체 부지는 한 변 100~300이고 원점이 -100~0입니다. 더 큰 학교는 비율을 지켜 줄입니다.
  const s = spec.site, k = Math.min(1, 300 / Math.max(s.w, s.d)), W = Math.max(100, s.w * k), D = Math.max(100, s.d * k);
  const site = { x: r3(Math.min(0, 200 - W)), y: r3(Math.min(0, 200 - D)), w: r3(W), d: r3(D) };
  if (k < 1) notes.push(`부지가 300m보다 커서 전체를 ${Math.round(k * 100)}%로 줄였습니다.`);
  const span = (v, size, o, oo, len) => { const w = Math.min(len, Math.max(1, size * k)), a = Math.min(oo + len - w, Math.max(oo, oo + (v - o) * k)); return fit(r3(a), r3(w), oo + len); };
  const box = q => { const [x, w] = span(q.x, q.w, s.x, site.x, site.w), [y, d] = span(q.y, q.d, s.y, site.y, site.d); return { x, y, w, d }; };

  const old = current?.structure || { buildings: [], connections: [] }, live = old.buildings.filter(b => !b.deleted), taken = new Set([...old.buildings, ...old.connections].map(p => p.id)), idOf = {};
  const buildings = [], interiors = {}; let made = 0, kept = 0, before = 0;
  const fresh = () => { let id; do id = `ai${stamp}-${++made}`; while (taken.has(id)); taken.add(id); return id; };
  for (const b of L.buildings) {
    const name = cut(b.name, '건물'), same = live.find(o => (o.name || '') === name && !Object.values(idOf).includes(o.id)), id = idOf[b.id] = same ? same.id : fresh();
    buildings.push({ ...(same?.fill ? { fill: same.fill } : {}), id, name, ...box(b), fs: [...b.fs], ...(b.bs.length ? { bf: b.bs.length } : {}) });
    interiors[`${id}:${ROOF}`] = [];
    for (const fl of b.floors) {
      const was = same ? (current.roomsFor?.(id, fl.f) || []).filter(r => r.type !== 'door') : [], ids = new Set(), pct = (v, size, len) => { const w = Math.min(100, Math.max(1, size / len * 100)), a = Math.min(100 - w, Math.max(0, v / len * 100)); return [r3(a), Math.min(r3(w), r3(100 - r3(a)))]; };
      const own = Array.isArray(spec.interiors[`${b.id}:${fl.f}`]) ? spec.interiors[`${b.id}:${fl.f}`] : [];
      interiors[`${id}:${fl.f}`] = [...fl.halls.map(r => [r, ...CORE.corridor]), ...fl.cores.map(r => [r, ...(CORE[r.type] || CORE.corridor)]), ...fl.rooms.map(r => [r])].map(([r, type, label]) => {
        const nm = cut(r.name, label || '실'), given = own.find(o => String(o.name) === r.name && APP_TYPES.includes(o.type)), hit = was.find(o => o.name === nm && !ids.has(o.id)), [x, w] = pct(r.x, r.w, b.w), [y, d] = pct(r.z, r.d, b.d);
        let rid = hit?.id; if (!rid) do rid = `ai${stamp}-${++made}`; while (was.some(o => o.id === rid)); else if (!type) kept++;
        ids.add(rid);
        return { id: rid, name: nm, type: given?.type || type || kindFor(r.name), x, y, w, d };
      });
      if (interiors[`${id}:${fl.f}`].length > 100) throw new Error(`${name}: 한 층에는 공간을 100개까지 넣을 수 있습니다.`);
    }
  }
  for (const b of live) for (const f of [...b.fs, ...Array.from({ length: b.bf || 0 }, (_, i) => -i - 1)]) before += (current.roomsFor?.(b.id, f) || []).filter(r => !['door', 'corridor', 'stairs', 'restroom'].includes(r.type) && isRoom(r.name)).length;
  const linkId = {}, connections = L.connections.map(c => ({ id: linkId[c.id] ??= fresh(), name: cut(c.name, '연결통로'), from: idOf[c.from], to: idOf[c.to], ...box(c), fs: c.fs.slice().sort((a, b) => a - b).filter((f, i, a) => i === 0 || f === a[0] + i) }));
  const facilities = spec.facilities.slice(0, 200).map((f, i) => ({ id: `ai${stamp}-f${i}`, type: f.type, name: cut(f.name, '시설'), ...box(f) }));
  // 없어지는 건물·통로는 지우지 않고 '삭제됨'으로 남깁니다(OpenAI 초안과 같은 방식).
  const used = new Set(buildings.map(b => b.id)), gone = p => ({ id: p.id, ...(p.name ? { name: p.name } : {}), deleted: true, x: 0, y: 0, w: 1, d: 1, fs: [1] });
  buildings.push(...old.buildings.filter(b => !used.has(b.id)).map(gone).slice(0, 100 - buildings.length));
  connections.push(...old.connections.map(gone).slice(0, Math.max(0, 300 - connections.length)));
  notes.push(kept ? `지금 구조도와 건물·층·이름이 같은 실 ${kept}개는 실 배치도(선생님 자리·가구)를 이어 씁니다.${before > kept ? ` 지금 있는 나머지 실 ${before - kept}개의 배치도는 새 구조도에서 보이지 않습니다.` : ''}` : before ? `지금 구조도의 실 ${before}개와 이름이 이어지는 실이 없어, 기존 실 배치도(선생님 자리·가구)는 새 구조도에서 보이지 않습니다.` : '');
  notes.push('출입문은 만들지 않습니다. 필요하면 실내 편집에서 넣어 주세요.', '지도에 놓은 프린터·정보화기기 위치는 예전 자리에 남으므로 새 구조도에서 다시 지정해야 합니다.');
  const unsure = L.buildings.flatMap(b => b.floors.flatMap(f => f.rooms)).filter(r => /확인 필요/.test(r.name)).length;
  if (unsure) notes.unshift(`이름을 읽지 못해 「확인 필요」로 적힌 실이 ${unsure}개 있습니다. 적용한 뒤 실내 편집에서 이름을 고쳐 주세요.`);
  return { name: spec.name, structure: { buildings, connections, site, facilities }, interiors, rooms: drawn, notes: notes.filter(Boolean) };
}
return { toCampus };
})();
return { toCampus: campus.toCampus, linkRoute: route.linkRoute, PROMPT: "당신은 학교 건물 배치 설계자입니다. 설명이나 첨부한 도면을 읽고 학교 배치를 JSON으로만 적으세요.\n\n**화면을 만들지 마세요.** HTML, JavaScript, React, three.js, SVG, 이미지, 캔버스(미리보기 앱)를 만들지 않습니다. 3D 그림은 이미 있는 전용 엔진이 그리고, 당신의 JSON은 그 엔진에 넣는 자료입니다. 색상값이나 3D 설명도 쓰지 않습니다. 답은 채팅 글로만 합니다.\n\n## 출력 순서\n1. 건물별·층별 실 이름과 개수, 전체 실 수를 짧은 목록으로 적습니다.\n2. 도면에서 흐리거나 가려 읽지 못한 이름은 짐작하지 말고 \"확인 필요 1\", \"확인 필요 2\"로 적고 목록에 표시합니다.\n3. 마지막에 JSON 하나를 코드 블록으로 출력합니다. 1번의 실 수와 같아야 합니다.\n\n도면을 첨부했다면 실의 순서와 건물 위치는 도면을 따르고, 북쪽 표시가 없으면 도면 위쪽을 북쪽으로 봅니다.\n\n## 좌표\n- 층은 1부터 셉니다. 지하는 rooms의 층을 \"-1\", \"-2\"로 씁니다.\n- 단위는 m. x는 동쪽, y는 남쪽으로 커집니다. 원점은 부지 북서쪽 모서리입니다.\n- 건물의 x, y는 북서쪽 모서리, w는 동서 폭, d는 남북 깊이입니다.\n- 건물은 북쪽에, 운동장과 정문은 남쪽에 둡니다. 건물끼리 6m 이상 띄웁니다. ㄱ자 건물은 두 건물의 벽을 딱 맞붙입니다.\n\n## 고를 수 있는 값(다른 값 금지)\n- design.palette: brick, cream, sky, coral, forest, heritage\n  (따로 말이 없으면 heritage)\n- design.trees: cherry, green, ginkgo, autumn, mixed (따로 말이 없으면 autumn)\n- 건물 kind: class, gym / facade: brick, panel, plaster / roof: flat, solar, garden\n- corridor: south, north(한쪽 복도), center(가운데 복도, 실이 양쪽)\n- 시설 type: field, stands, gate, green, walk, road, schoolpath, stairs\n\n## 치수 기준\n- 교실 한 칸은 폭 8m 안팎. 한쪽 복도 건물은 d 11~13, 가운데 복도 건물은 d 16~18.\n- 건물 폭 w = 한 줄에 놓이는 실 수 × 8 + 계단·화장실 12.\n- 체육관은 w 28~34, d 20~24, fs [1]. 운동장은 w 45~70, d 34~48.\n\n## 규칙\n1. 사용자가 준 실 이름을 빠짐없이, 고치지 말고 넣습니다. 같은 이름이 둘이면 두 번 씁니다. 주지 않은 실은 지어내지 않습니다.\n2. 계단, 화장실, 복도, 승강기는 rooms에 넣지 않습니다. 계단은 stairs(0~4), 승강기는 elevator(true/false)로 씁니다.\n3. rooms의 순서는 서쪽에서 동쪽입니다. center 복도는 앞 절반이 남쪽 줄, 뒤 절반이 북쪽 줄입니다.\n4. 모르는 치수는 위 기준으로 정합니다. 실제 학교 이름이나 사람 이름은 사용자가 준 것만 씁니다.\n5. 출력 전에 확인: 받은 실 수와 rooms에 적은 실 수가 같은가, 건물이 겹치지 않는가, 부지 안에 있는가.\n\n## 출력 예\n```json\n{\n  \"name\": \"새봄학교\",\n  \"design\": { \"palette\": \"heritage\", \"trees\": \"autumn\" },\n  \"site\": { \"x\": 0, \"y\": 0, \"w\": 120, \"d\": 105 },\n  \"buildings\": [\n    { \"id\": \"main\", \"name\": \"본관\", \"kind\": \"class\", \"x\": 16, \"y\": 16, \"w\": 44, \"d\": 17, \"fs\": [1, 2], \"facade\": \"brick\", \"roof\": \"solar\", \"corridor\": \"center\", \"entrance\": 50, \"stairs\": 2, \"elevator\": true },\n    { \"id\": \"annex\", \"name\": \"별관\", \"kind\": \"class\", \"x\": 70, \"y\": 16, \"w\": 28, \"d\": 12, \"fs\": [1], \"facade\": \"panel\", \"roof\": \"garden\", \"corridor\": \"north\", \"stairs\": 1, \"elevator\": false }\n  ],\n  \"connections\": [ { \"id\": \"link\", \"name\": \"연결통로\", \"from\": \"main\", \"to\": \"annex\", \"fs\": [1] } ],\n  \"facilities\": [\n    { \"id\": \"field\", \"type\": \"field\", \"name\": \"운동장\", \"x\": 10, \"y\": 50, \"w\": 56, \"d\": 40 },\n    { \"id\": \"gate\", \"type\": \"gate\", \"name\": \"정문\", \"x\": 74, \"y\": 97, \"w\": 12, \"d\": 6 }\n  ],\n  \"rooms\": {\n    \"main\": {\n      \"1\": [\"교무실\", \"행정실\", \"교장실\", \"보건실\", \"1학년 1반\", \"1학년 2반\"],\n      \"2\": [\"2학년 1반\", \"2학년 2반\", \"3학년 1반\", \"3학년 2반\", \"과학실\", \"음악실\"]\n    },\n    \"annex\": { \"1\": [\"도서관\", \"컴퓨터실\"] }\n  }\n}\n```\n\n## 마지막 확인\n답에는 짧은 실 목록과 JSON 코드 블록 하나만 있어야 합니다. 웹 페이지나 렌더러 코드를 쓰려 했다면 멈추고 JSON만 내세요.\n\n## 만들 학교\n(여기에 학교 이름, 건물, 층별 실 이름을 적거나 도면을 첨부하세요)\n" };
})();

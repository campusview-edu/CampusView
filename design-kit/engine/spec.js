// 학교 설계 JSON을 읽고 보정합니다. 화면(DOM)이 필요 없어 Node에서도 그대로 돕니다.
// 원칙: AI는 "무엇이 어디에 있는지"와 "고르는 이름"만 씁니다. 색·비례·디테일은 엔진이 정합니다.
import { linkBuildings } from './route.js';
export const PALETTES = {
  brick:  { name: '붉은 벽돌', wall: '#c4694a', wall2: '#fff0da', band: '#fff8ea', frame: '#ffffff', a: ['#ffc53d', '#2fb8ac', '#ff7a59'], roof: '#5fb58c', trim: '#7a3f33' },
  cream:  { name: '크림·민트', wall: '#ffe6bd', wall2: '#fff6e6', band: '#ffffff', frame: '#ffffff', a: ['#2fb8a6', '#ffb52e', '#ff7f6b'], roof: '#4fae97', trim: '#b98652' },
  sky:    { name: '하늘·노랑', wall: '#8ec5e8', wall2: '#f6fbff', band: '#ffffff', frame: '#ffffff', a: ['#ffcb3d', '#ff8562', '#3a7fd0'], roof: '#5c9fc9', trim: '#4a6f95' },
  coral:  { name: '코랄·크림', wall: '#f39a7c', wall2: '#fff1e2', band: '#fffaf2', frame: '#ffffff', a: ['#3fb7b0', '#ffd052', '#e85f5c'], roof: '#6bb594', trim: '#a5533f' },
  heritage: { name: '오래된 벽돌', wall: '#8a4a38', wall2: '#cfc3ae', band: '#c9beaa', frame: '#4a4d50', a: ['#9a7b45', '#4d6a68', '#7d4638'], roof: '#5d6f68', trim: '#4a2c26' },
  forest: { name: '숲·나무', wall: '#c99a66', wall2: '#f7f2e2', band: '#fffdf4', frame: '#fbf7ec', a: ['#5fae5b', '#ffc44a', '#e8794a'], roof: '#6fae72', trim: '#74512f' },
};
export const TREES = ['cherry', 'green', 'ginkgo', 'autumn', 'mixed'];
export const KINDS = ['class', 'gym'];
export const FACADES = ['brick', 'panel', 'plaster'];
export const ROOFS = ['flat', 'solar', 'garden'];
export const CORRIDORS = ['south', 'north', 'center'];
const FACILITIES = ['field', 'stands', 'stairs', 'schoolpath', 'walk', 'road', 'gate', 'green'];

// 실 수에서 빼는 공간. 이름 전체가 그 공간일 때만 뺍니다("통로연구실"은 실로 셉니다).
const NONROOM = /(^|[\s·(])(계단실?|엘리베이터|승강기|복도|화장실|현관|통로)(\s*\d+)?\)?$/;
export const isRoom = name => !NONROOM.test(name);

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
export function parseLoose(text) {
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
export const MAX_FLOOR = 20, MAX_BASEMENT = 5, ROOF = 99, floorName = f => f < 0 ? `지하 ${-f}층` : `${f}층`;
const overlap = (a, b, gap) => a.x < b.x + b.w + gap && b.x < a.x + a.w + gap && a.y < b.y + b.d + gap && b.y < a.y + a.d + gap;

export function normalize(input) {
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

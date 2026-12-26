// 실 배치 계산. 2D 도면(SVG·바닥 도면), 3D, 구조 JSON이 모두 이 결과 하나에서 나옵니다.
import { isRoom, floorName } from './spec.js';
export const FH = 3.6;
const TYPES = [
  ['science', /과학|실험|생물|화학|물리/], ['computer', /컴퓨터|정보|전산|방송|서버/], ['music', /음악|밴드|합주/], ['art', /미술|가사|기술|목공|메이커|요리/],
  ['library', /도서|독서|열람/], ['health', /보건|상담|위클래스|Wee|휴게/i], ['meal', /급식|식당|조리|카페|매점/], ['gym', /강당|체육|무용|탁구|대피/],
  ['office', /교무|행정|교장|교감|숙직|당직|회의|연구|협의|인쇄|문서|학생회|자치/], ['class', /^\d+\s*-\s*[0-9A-Z가-힣]{1,3}$|반$|교실|학년|돌봄|학습|다목적/],
];
export const TYPE_COLOR = { class: '#ffd35c', office: '#4fc7a4', science: '#6cc4f2', computer: '#8b9cf5', music: '#ff9ec4', art: '#ff9a63', library: '#d99a5b', health: '#ff8f8f', meal: '#ffb84d', gym: '#f0b26a', other: '#c3b2f2' };
export const TYPE_NAME = { class: '교실·학습', office: '교무·행정', science: '과학', computer: '컴퓨터·방송', music: '음악', art: '미술·만들기', library: '도서관', health: '보건·상담', meal: '급식', gym: '체육', other: '기타' };
export const roomType = name => (TYPES.find(([, re]) => re.test(name)) || ['other'])[0];
const coreType = name => /화장실/.test(name) ? 'restroom' : /엘리베이터|승강기/.test(name) ? 'elevator' : /계단/.test(name) ? 'stairs' : 'corridor';

// 한 층의 배치. 좌표는 건물 북서쪽 모서리가 원점인 m입니다.
// 반환 { rooms:[실], cores:[계단·엘리베이터·화장실], halls:[복도] } — 실 수에 세는 것은 rooms뿐입니다.
export function layoutFloor(b, f, interiors = {}) {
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

export function layoutSchool(spec) {
  const buildings = spec.buildings.map(b => ({ ...b, floors: [...b.fs, ...b.bs].map(f => ({ f, ...layoutFloor(b, f, spec.interiors) })) }));
  return { ...spec, buildings };
}
export const countRooms = L => L.buildings.reduce((s, b) => s + b.floors.reduce((t, x) => t + x.rooms.length, 0), 0);
// 입력 실 수: interiors가 있는 층은 그쪽을, 없으면 이름 목록을 셉니다.
export function countInput(spec) {
  let n = 0;
  for (const b of spec.buildings) for (const f of [...b.fs, ...b.bs]) {
    const own = spec.interiors[`${b.id}:${f}`];
    n += Array.isArray(own) ? own.filter(r => !['door', 'corridor', 'stairs', 'restroom'].includes(r.type) && isRoom(String(r.name))).length : (b.rooms[f] || []).filter(isRoom).length;
  }
  return n;
}

const esc = s => String(s).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c]);
// 긴 이름은 두 줄로 나누고, 그래도 넘치면 …로 줄입니다. 전체 이름은 title에 남습니다.
export function wrapName(name, max) {
  if (name.length <= max) return [name];
  const sp = name.lastIndexOf(' ', max), cut = sp > 1 ? sp : max, a = name.slice(0, cut).trim(), c = name.slice(cut).trim();
  return [a, c.length > max ? c.slice(0, Math.max(1, max - 1)) + '…' : c];
}
export function planSVG(L) {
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

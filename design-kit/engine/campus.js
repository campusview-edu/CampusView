// 보정한 학교 설계를 본체(CampusView) 구조도 자료로 바꿉니다. 화면이 필요 없어 Node에서도 돕니다.
// current = { structure, roomsFor(건물 id, 층) }: 지금 구조도. 이름이 같은 건물·실은 id를 이어받아 실 배치도(선생님 자리·가구)가 유지됩니다.
import { parseLoose, normalize, isRoom, ROOF } from './spec.js';
import { layoutSchool, countInput, countRooms, roomType } from './layout.js';

const EMPTY = /주차|기계실|전기실|보일러|발전기|창고|문서고|로비|무대|탈의|준비실|기구|서버|통신|확인 필요/, APP_TYPES = ['classroom', 'stairs', 'corridor', 'restroom', 'office', 'other'];
const kindFor = name => { const t = roomType(name); return t === 'office' ? 'office' : EMPTY.test(name) || t === 'gym' || t === 'other' || t === 'health' ? 'other' : 'classroom'; };
const CORE = { stairs: ['stairs', '계단'], restroom: ['restroom', '화장실'], elevator: ['other', '승강기'], corridor: ['corridor', '복도'] };
const cut = (s, d) => String(s).replace(/[\u0000-\u001f]/g, ' ').trim().slice(0, 60).trim() || d, r3 = v => Math.round(v * 1000) / 1000;
// 소수점 오차로도 끝(end)을 넘지 않게 크기를 맞춥니다. 서버가 같은 식으로 검사합니다.
const fit = (a, w, end) => { while (a + w > end) w = r3(w - .001); return w < 1 ? [r3(a - 1 + w), 1] : [a, w]; };

export function toCampus(input, current, stamp) {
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

// 설계 JSON 검사. 입력 실 수 = 2D 도면 실 수 = 3D 실 수인지 확인하고, 자동 보정한 내용을 알려 줍니다.
//   node design-kit/tools/check.mjs 내학교.json      파일 하나(AI 답변을 그대로 저장한 파일도 됩니다)
//   node design-kit/tools/check.mjs                 쇼케이스와 샘플 A·B·C
//   node design-kit/tools/check.mjs --fuzz 300      무작위로 망가뜨린 입력도 버티는지
import fs from 'node:fs'; import { registerHooks } from 'node:module';
const three = new URL('../vendor/three.module.min.js', import.meta.url).href;
registerHooks({ resolve: (s, c, next) => s === 'three' ? { url: three, shortCircuit: true, format: 'module' } : next(s, c) });
const { parseLoose, normalize, PALETTES, FACADES, ROOFS, CORRIDORS } = await import('../engine/spec.js'), { layoutSchool, countRooms, countInput, planSVG } = await import('../engine/layout.js'), { buildBuilding, PLINTH } = await import('../engine/building.js'), { World } = await import('../engine/world.js'), { Vector3 } = await import('three'), presets = (await import('../engine/presets.js')).default;
export function check(raw) {
  const { spec, notes } = normalize(raw), L = layoutSchool(spec), svg = planSVG(L), bad = [];
  const blds = L.buildings.map(b => buildBuilding(b, L, {}));
  const n = { input: countInput(spec), layout: countRooms(L), plan2d: (svg.match(/class="room"/g) || []).length, solid3d: blds.reduce((s, b) => s + b.rooms3d, 0) };
  if (blds.length) bad.push(...checkPick(blds));
  if (new Set(Object.values(n)).size > 1) bad.push('실 수가 서로 다릅니다: ' + JSON.stringify(n));
  for (const b of L.buildings) for (const f of b.floors) { const all = [...f.rooms, ...f.cores, ...f.halls]; for (const r of all) if (!(r.w > .5 && r.d > .5) || r.x < -.01 || r.z < -.01 || r.x + r.w > b.w + .01 || r.z + r.d > b.d + .01) bad.push(`${b.name} ${f.f}층 ${r.name}: 건물 밖이거나 너무 작습니다`); for (let i = 0; i < all.length; i++) for (let j = 0; j < i; j++) { const p = all[i], q = all[j]; if (p.x + .01 < q.x + q.w && q.x + .01 < p.x + p.w && p.z + .01 < q.z + q.d && q.z + .01 < p.z + p.d) bad.push(`${b.name} ${f.f}층: ${p.name}·${q.name} 겹침`); } }
  const B = L.buildings; for (let i = 0; i < B.length; i++) for (let j = 0; j < i; j++) if (B[i].x + .06 < B[j].x + B[j].w && B[j].x + .06 < B[i].x + B[i].w && B[i].y + .06 < B[j].y + B[j].d && B[j].y + .06 < B[i].y + B[i].d) bad.push(`건물 겹침: ${B[i].name}·${B[j].name}`);
  for (const x of notes) if (x.level === 'error') bad.push(x.text); return { name: spec.name, counts: n, notes, bad };
}
// 층을 골라 모든 실을 위에서 눌러 보고, 누른 실이 그 실인지 봅니다. 층을 끝까지 벌렸을 때 층이 겹치지 않는지도 봅니다.
function checkPick(blds) {
  const w = Object.create(World.prototype), bad = [], d = new Vector3(.01, -1, .01).normalize(); w.site = { growers: [] }; w.setup(blds, []);
  for (const f of w.floorList) { w.stepFloor(f, 1); w.setGrow(1).setExplode(0).applyFloor(); for (const l of w.labels) if (l.F.f === f) { const p = new Vector3(l.b.b.x + l.lx, PLINTH + l.F.group.position.y + .06, l.b.b.y + l.lz), got = w.pick(p.addScaledVector(d, -200), d); if (got?.l !== l) bad.push(`${l.b.b.name} ${f}층 ${l.text}: 눌러도 골라지지 않습니다`); } }
  w.stepFloor(null, 1); w.setGrow(1).setExplode(1).applyFloor(); for (const b of blds) { const y = b.floors.map(F => F.group.position.y).sort((p, q) => p - q); if (y[0] < -.01 || y.some((v, i) => i && v - y[i - 1] < 5.9)) bad.push(`${b.b.name}: 층 벌리기가 끝까지 벌어지지 않습니다 (${y.map(v => v.toFixed(2))})`); } return bad;
}
const arg = process.argv.slice(2), show = r => { console.log(`${r.bad.length ? '불합격' : '합격'}  ${r.name}  입력 ${r.counts.input} · 도면 ${r.counts.plan2d} · 3D ${r.counts.solid3d}실`); for (const x of r.notes) console.log(`   ${{ fix: '보정', warn: '주의', error: '오류' }[x.level]}: ${x.text}`); for (const x of r.bad) console.log('   문제: ' + x); return !r.bad.length; };
let ok = true;
if (arg[0] === '--fuzz') {
  let s = 11; const R = () => (s = s * 48271 % 2147483647) / 2147483647, pick = a => a[Math.floor(R() * a.length)], odd = v => R() < .1 ? pick([undefined, null, 'abc', -5, 9999]) : v, N = +arg[1] || 200, names = ['1학년 1반', '도서관', '행정실', '교무실', '과학실', '계단', '화장실', '통로연구실', '학생자치활동 및 동아리 지원 다목적 학습공간', '1학년 1반', '음악실'];
  for (let k = 0; k < N; k++) { const buildings = [], rooms = {}; for (let i = 0; i <= Math.floor(R() * 5); i++) { const id = R() < .08 ? 'b0' : 'b' + i, fl = 1 + Math.floor(R() * (R() < .1 ? 20 : 6)); buildings.push({ id, name: '동' + i, kind: odd(pick(['class', 'class', 'gym'])), x: odd(R() * 90), y: odd(R() * 60), w: odd(14 + R() * 60), d: odd(9 + R() * 14), floors: odd(fl), bf: odd(R() < .3 ? 1 + Math.floor(R() * 5) : 0), facade: odd(pick(FACADES)), roof: odd(pick(ROOFS)), corridor: odd(pick(CORRIDORS)), stairs: odd(Math.floor(R() * 5)) }); rooms[id] = {}; for (let f = 1; f <= fl; f++) rooms[id][f] = Array.from({ length: Math.floor(R() * 11) }, () => pick(names)); }
    const raw = { name: '시험 ' + k, design: { palette: odd(pick(Object.keys(PALETTES))) }, buildings, rooms, connections: [{ from: 'b0', to: 'b1', fs: [1, 2] }, { from: 'x', to: 'b0' }], facilities: [{ type: 'field', x: odd(R() * 60), y: odd(R() * 70), w: 45, d: 34 }] }; let r; try { r = check(parseLoose('설명입니다.\n```json\n' + JSON.stringify(raw, null, 1).replace(/\n\}$/, ',\n}') + '\n```\n끝')); } catch (e) { console.log(k, e.stack); ok = false; break; } if (r.bad.length) { show(r); ok = false; if (process.exitCode) break; process.exitCode = 1; } }
  console.log(ok ? `무작위 입력 ${N}개 모두 합격` : '무작위 입력에서 문제 발견');
} else if (arg[0]) ok = show(check(parseLoose(fs.readFileSync(arg[0], 'utf8')))); else for (const k in presets) ok = show(check(presets[k])) && ok;
process.exitCode = ok ? 0 : 1;

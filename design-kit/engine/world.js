// 학교 하나 = 배치 + 건물 + 부지. 화면 쪽은 grow(자라남)·explode(층 벌리기)만 조절합니다.
import * as T from 'three';
import { FH, layoutSchool, countRooms, countInput, TYPE_COLOR, TYPE_NAME } from './layout.js';
import { normalize } from './spec.js';
import { buildBuilding, roomFront, roomShell, PLINTH } from './building.js';
import { buildSite } from './site.js';
const clamp = x => Math.min(1, Math.max(0, x));
// 실 이름표 자료. 실 찾기·누르기·이름표가 모두 이것을 씁니다.
export const makeLabels = blds => blds.flatMap(b => b.floors.flatMap(F => F.layout.rooms.map(r => ({ text: r.name, color: TYPE_COLOR[r.type], b, F, lx: r.x + r.w / 2, lz: r.z + r.d / 2, kind: TYPE_NAME[r.type], r, area: r.w * r.d }))));
export class World {
  constructor(raw, pipe) {
    const { spec, notes } = normalize(raw); this.spec = spec; this.notes = notes; const L = this.layout = layoutSchool(spec); this.group = new T.Group();
    this.blds = L.buildings.map(b => buildBuilding(b, L, pipe.mat)); this.site = buildSite(L, pipe.mat, pipe.U, this.blds); this.group.add(this.site.root, ...this.blds.map(b => b.root));
    this.count = { input: countInput(spec), plan: countRooms(L), solid: this.blds.reduce((s, b) => s + b.rooms3d, 0) };
    const x1 = Math.min(...L.buildings.map(b => b.x)), x2 = Math.max(...L.buildings.map(b => b.x + b.w)), z1 = Math.min(...L.buildings.map(b => b.y)), z2 = Math.max(...L.buildings.map(b => b.y + b.d));
    this.box = { x1, x2, z1, z2, h: Math.max(...this.blds.map(b => b.height)), cx: (x1 + x2) / 2, cz: (z1 + z2) / 2 }; this.setup(this.blds, this.site.links);
  }
  setup(blds, links) {
    this.blds = blds; this.links = links; this.labels = makeLabels(blds); this.top = Math.max(...blds.map(b => b.b.fs.length)); this.under = Math.max(...blds.map(b => b.b.bs.length));
    this.gap = Math.min(6.2, Math.max(2.4, 36 / (this.top + this.under))); // 높은 건물은 층 사이를 좁혀 한 화면에 담습니다
    for (const b of this.blds) { b.hide = 0; for (const F of b.floors) F.hide = F.open = 0; } for (const m of links) m.userData.hide = 0; this.floorList = [...new Set(this.blds.flatMap(b => b.floors.map(F => F.f)))].sort((a, b) => b - a);
  }
  // 정면으로 볼 실. 온전한 벽을 세우고, 카메라와 실 사이를 막는 다른 건물·통로·나무는 잠시 치웁니다. l이 null이면 되돌립니다.
  lookInto(l, mats, dist = 0) {
    if (this.inside) { this.inside.mesh.removeFromParent(); this.inside.mesh.geometry.dispose(); this.inside = null; } for (const b of this.blds) b.root.visible = true; for (const m of this.site.growers) m.visible = true; if (!l) return null;
    const s = roomFront(l), { b } = l.b, x1 = b.x + l.r.x, x2 = x1 + l.r.w, z = s > 0 ? b.y + b.d : b.y, pad = dist * .6, inWay = q => q.x < x2 + pad && q.x + q.w > x1 - pad && (s > 0 ? q.y + q.d > z + .2 && q.y < z + dist + 4 : q.y < z - .2 && q.y + q.d > z - dist - 4);
    for (const o of this.blds) if (o !== l.b && inWay(o.b)) o.root.visible = false;
    this.inside = { l, mesh: roomShell(l, this.spec.design, mats), off: this.links.filter(m => m.userData.link.box && inWay(m.userData.link.box)), trees: l.F.f < 3 ? this.site.growers.filter(m => m.isInstancedMesh) : [] }; return s;
  }
  use() { this.site.use(); }
  // p: 0~1 건물 전체, 아래층부터 차례로
  setGrow(p, site = p) {
    let k = 0; const total = this.blds.reduce((s, b) => s + b.floors.length + 1, 0), one = 2.6 / total, at = i => clamp((p - i / total * (1 - one)) / one);
    for (const b of this.blds) { if (b.foot) b.foot.userData.grow = at(k); for (const F of b.floors) { const g = at(k++); F.base.userData.grow = g; F.shellGrow = g; if (F.shell) F.shell.userData.grow = g; } if (b.roof.mesh) b.roof.mesh.userData.grow = at(k++); }
    for (const m of this.site.growers) m.userData.grow = clamp(site); return this;
  }
  // e: 0~1 층 벌리기. 바깥벽이 접히고 층이 떠오르며 가구가 나타납니다.
  setExplode(e, gap = this.gap) {
    const { top, under } = this, lag = Math.min(.08, .45 / (top + under)), open = f => { const s = clamp(e * 1.5 - (top - f) * lag); return s * s * (3 - 2 * s); }, k = e;
    for (const b of this.blds) {
      for (const F of b.floors) { const n = F.f > 0 ? F.f - 1 : F.f, sh = clamp(1 - k * 1.7); F.group.position.y = F.y + open(F.f) * (n * gap + under * (gap + FH)); F.group.visible = F.f > 0 || k > 0 || F.open > 0; if (F.shell) F.shell.userData.grow = Math.min(F.shellGrow ?? 1, k > 0 ? sh : 1); F.shell.visible = F.shell.userData.grow > 0; F.furn && (F.furn.userData.grow = clamp(k * 1.8 - .5), F.furn.visible = k > .25); }
      for (const m of this.links) { const { f } = m.userData.link; m.position.y = open(f) * ((f - 1) * gap + under * (gap + FH)); }
      const s = clamp(k * 1.5), z = s * s * (3 - 2 * s); b.roof.group.position.y = b.roof.y + z * (b.b.fs.length * gap + under * (gap + FH) + 4); b.roof.mesh.visible = k < .8; if (k > 0) b.roof.mesh.userData.grow = Math.min(b.roof.mesh.userData.grow ?? 1, clamp(1 - (k - .15) * 2.2));
    }
    return this;
  }
  // 한 층 보기: 고른 층의 바깥벽을 걷고 그 위층과 지붕을 치웁니다. 아래층과, 그 층이 없는 건물은 그대로 둡니다.
  stepFloor(sel, d) {
    let move = false; const go = (o, k, to) => { if (o[k] === to) return; o[k] = to > o[k] ? Math.min(to, o[k] + d) : Math.max(to, o[k] - d); move = true; };
    for (const b of this.blds) { const has = b.floors.some(F => F.f === sel); go(b, 'hide', has ? 1 : 0); for (const F of b.floors) { go(F, 'hide', has && F.f > sel ? 1 : 0); go(F, 'open', has && F.f === sel ? 1 : 0); } }
    for (const m of this.links) { const { f, from, to } = m.userData.link; go(m.userData, 'hide', sel != null && f > sel && this.blds.some(b => (b.b.id === from || b.b.id === to) && b.floors.some(F => F.f === sel)) ? 1 : 0); } return move;
  }
  // setGrow·setExplode 다음에 부릅니다.
  applyFloor() {
    const min = (m, v) => { if (!m) return; m.userData.grow = Math.min(m.userData.grow ?? 1, v); m.visible = m.visible && m.userData.grow > 0; };
    for (const b of this.blds) {
      min(b.roof.mesh, 1 - b.hide);
      for (const F of b.floors) { if (F.f < 0) F.group.position.y = Math.max(F.group.position.y, F.y * (1 - F.open)); F.base.visible = true; // 지하층은 고르면 땅 위로 올립니다
        min(F.base, 1 - F.hide); min(F.shell, 1 - Math.max(F.hide, F.open)); if (F.furn && F.open > 0) { F.furn.userData.grow = Math.max(F.furn.userData.grow, F.open); F.furn.visible = true; } if (F.furn && F.hide > 0) min(F.furn, 1 - F.hide); }
    }
    for (const m of this.links) { m.visible = true; min(m, 1 - m.userData.hide); } if (this.inside) for (const m of [...this.inside.off, ...this.inside.trees]) m.visible = false; return this;
  }
  // 광선이 처음 만나는 층. 열린 층이면 그 자리의 실까지(l), 닫힌 층이면 층만 알려 줍니다. 보이는 상태(벌림 e, 층 보기)를 따릅니다.
  pick(o, d, e = 0) {
    let best = null;
    for (const b of this.blds) for (const F of b.floors) {
      if (F.hide > .5 || !F.group.visible || !b.root.visible) continue; const y = PLINTH + F.group.position.y, { x, y: z, w, d: dp } = b.b, open = e > .5 || F.open > .5; let t;
      if (open) { t = (y + .06 - o.y) / d.y; const px = o.x + d.x * t, pz = o.z + d.z * t; if (!(t > 0) || px < x || px > x + w || pz < z || pz > z + dp) continue; }
      else { let a = 0, c = Infinity; for (const [p, v, lo, hi] of [[o.x, d.x, x, x + w], [o.y, d.y, y, y + F.fh], [o.z, d.z, z, z + dp]]) { const m = (lo - p) / v, n = (hi - p) / v; if (v === 0) { if (p < lo || p > hi) c = -1; continue; } a = Math.max(a, Math.min(m, n)); c = Math.min(c, Math.max(m, n)); } if (c < a) continue; t = a; }
      if (best && t >= best.t) continue; const lx = o.x + d.x * t - x, lz = o.z + d.z * t - z;
      best = { t, b, F, l: open ? this.labels.find(l => l.F === F && lx >= l.r.x && lx <= l.r.x + l.r.w && lz >= l.r.z && lz <= l.r.z + l.r.d) || null : null };
    }
    return best;
  }
  labelPoint(l, v) { return v.set(l.b.b.x + l.lx, PLINTH + l.F.group.position.y + 1.7, l.b.b.y + l.lz); }
  dispose() { this.group.traverse(o => o.geometry?.dispose()); this.site.ground.dispose(); }
}

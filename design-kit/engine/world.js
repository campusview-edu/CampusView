// 학교 하나 = 배치 + 건물 + 부지. 화면 쪽은 grow(자라남)·explode(층 벌리기)만 조절합니다.
import * as T from 'three';
import { layoutSchool, countRooms, countInput, TYPE_COLOR } from './layout.js';
import { normalize } from './spec.js';
import { buildBuilding, PLINTH } from './building.js';
import { buildSite } from './site.js';
const clamp = x => Math.min(1, Math.max(0, x));
export class World {
  constructor(raw, pipe) {
    const { spec, notes } = normalize(raw); this.spec = spec; this.notes = notes; const L = this.layout = layoutSchool(spec); this.group = new T.Group();
    this.blds = L.buildings.map(b => buildBuilding(b, L, pipe.mat)); this.site = buildSite(L, pipe.mat, pipe.U, this.blds); this.group.add(this.site.root, ...this.blds.map(b => b.root));
    this.count = { input: countInput(spec), plan: countRooms(L), solid: this.blds.reduce((s, b) => s + b.rooms3d, 0) };
    const x1 = Math.min(...L.buildings.map(b => b.x)), x2 = Math.max(...L.buildings.map(b => b.x + b.w)), z1 = Math.min(...L.buildings.map(b => b.y)), z2 = Math.max(...L.buildings.map(b => b.y + b.d));
    this.box = { x1, x2, z1, z2, h: Math.max(...this.blds.map(b => b.height)), cx: (x1 + x2) / 2, cz: (z1 + z2) / 2 }; this.labels = [];
    for (const b of this.blds) for (const F of b.floors) for (const r of F.layout.rooms) this.labels.push({ text: r.name, color: TYPE_COLOR[r.type], b, F, lx: r.x + r.w / 2, lz: r.z + r.d / 2, area: r.w * r.d });
  }
  use() { this.site.use(); }
  // p: 0~1 건물 전체, 아래층부터 차례로
  setGrow(p, site = p) {
    let k = 0; const total = this.blds.reduce((s, b) => s + b.floors.length + 1, 0), one = 2.6 / total, at = i => clamp((p - i / total * (1 - one)) / one);
    for (const b of this.blds) { if (b.foot) b.foot.userData.grow = at(k); for (const F of b.floors) { const g = at(k++); F.base.userData.grow = g; F.shellGrow = g; if (F.shell) F.shell.userData.grow = g; } if (b.roof.mesh) b.roof.mesh.userData.grow = at(k++); }
    for (const m of this.site.growers) m.userData.grow = clamp(site); return this;
  }
  // e: 0~1 층 벌리기. 바깥벽이 접히고 층이 떠오르며 가구가 나타납니다.
  setExplode(e, gap = 6.2, only = null) {
    const top = Math.max(...this.blds.map(b => b.floors.length));
    for (const b of this.blds) {
      const on = !only || only === b.b.id, k = on ? e : 0;
      for (const F of b.floors) { const n = F.f - 1, s = clamp(k * 1.5 - (top - F.f) * .08), z = s * s * (3 - 2 * s), sh = clamp(1 - k * 1.7); F.group.position.y = F.y + z * n * gap; if (F.shell) F.shell.userData.grow = Math.min(F.shellGrow ?? 1, k > 0 ? sh : 1); F.shell.visible = F.shell.userData.grow > 0; F.furn && (F.furn.userData.grow = clamp(k * 1.8 - .5), F.furn.visible = k > .25); }
      const s = clamp(k * 1.5), z = s * s * (3 - 2 * s); b.roof.group.position.y = b.roof.y + z * (b.floors.length * gap + 4); b.roof.mesh.visible = k < .8; if (k > 0) b.roof.mesh.userData.grow = Math.min(b.roof.mesh.userData.grow ?? 1, clamp(1 - (k - .15) * 2.2));
    }
    return this;
  }
  labelPoint(l, v) { return v.set(l.b.b.x + l.lx, PLINTH + l.F.group.position.y + 1.7, l.b.b.y + l.lz); }
  dispose() { this.group.traverse(o => o.geometry?.dispose()); this.site.ground.dispose(); this.site.plan.dispose(); }
}

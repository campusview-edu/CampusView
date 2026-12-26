// 수천 개의 조각을 한 덩어리로 합칩니다. 조각마다 중심점과 순서를 넣어 두어, 셰이더가 "뽁뽁" 솟아나는 움직임을 만듭니다.
import * as T from 'three';
const SG = [-1, 1];
// 모서리를 둥글린 상자(꼭짓점 24개, 삼각형 44개)의 연결 관계
const CORNER = []; for (const x of SG) for (const y of SG) for (const z of SG) for (let a = 0; a < 3; a++) CORNER.push([[x, y, z], a]);
const BOX = (() => {
  const id = (s, a) => ((s[0] > 0) * 4 + (s[1] > 0) * 2 + (s[2] > 0)) * 3 + a, out = [], r = .2;
  const P = i => { const [s, a] = CORNER[i]; return s.map((v, k) => k === a ? v : v * (1 - r)); };
  const tri = (i, j, k) => { const [a, b, c] = [P(i), P(j), P(k)], u = b.map((v, n) => v - a[n]), w = c.map((v, n) => v - a[n]); const n = [u[1] * w[2] - u[2] * w[1], u[2] * w[0] - u[0] * w[2], u[0] * w[1] - u[1] * w[0]]; (n[0] * (a[0] + b[0] + c[0]) + n[1] * (a[1] + b[1] + c[1]) + n[2] * (a[2] + b[2] + c[2]) > 0) ? out.push(i, j, k) : out.push(i, k, j); };
  const quad = (a, b, c, d) => { tri(a, b, c); tri(a, c, d); };
  for (let a = 0; a < 3; a++) {
    const u = (a + 1) % 3, v = (a + 2) % 3, S = (sa, su, sv) => { const s = []; s[a] = sa; s[u] = su; s[v] = sv; return s; };
    for (const s of SG) quad(id(S(s, -1, -1), a), id(S(s, 1, -1), a), id(S(s, 1, 1), a), id(S(s, -1, 1), a));
    for (const su of SG) for (const sv of SG) quad(id(S(-1, su, sv), u), id(S(1, su, sv), u), id(S(1, su, sv), v), id(S(-1, su, sv), v));
  }
  for (const x of SG) for (const y of SG) for (const z of SG) tri(id([x, y, z], 0), id([x, y, z], 1), id([x, y, z], 2));
  return out;
})();
const cache = new Map();
export const lin = c => { if (Array.isArray(c)) return c; let v = cache.get(c); if (!v) { const k = new T.Color(c); cache.set(c, v = [k.r, k.g, k.b]); } return v; };
export const mix = (a, b, t) => { const x = lin(a), y = lin(b); return x.map((v, i) => v + (y[i] - v) * t); };

// mat = [거칠기, 금속성, 무늬 번호, 세기(발광·바람·난수)]
export const M = {
  paint: [.72, 0, 0, 0], satin: [.42, 0, 0, 0], gloss: [.2, 0, 0, 0], brick: [.85, 0, 1, 0], tile: [.5, 0, 2, 0], wood: [.5, 0, 3, 0], glass: [.06, 0, 4, 0], leaf: [.75, 0, 5, 1],
  skin: [.5, 0, 6, 0], metal: [.32, .9, 0, 0], solar: [.15, .3, 7, 0], panel: [.55, 0, 8, 0], cloud: [1, 0, 9, 0], grass: [.9, 0, 10, 1], cloth: [.85, 0, 11, 1], lamp: [.4, 0, 12, 1], eye: [.05, 0, 13, 0], cone: [1, 0, 14, 1], stone: [.8, 0, 15, 0], sign: [.45, 0, 16, 0],
};
export class Batch {
  constructor() { this.p = []; this.n = []; this.c = []; this.m = []; this.v = []; this.i = []; this.mx = null; this.piv = null; this.delay = 0; }
  // 이후 조각에 적용할 변환. 없애려면 at()
  at(m) { this.mx = m || null; this.nm = m ? new T.Matrix3().getNormalMatrix(m) : null; return this; }
  // 이후 조각들이 솟아나는 순서(0~1)
  when(d) { this.delay = d; return this; }
  _v(x, y, z, nx, ny, nz, c, m, pv) {
    if (this.mx) { const a = V.set(x, y, z).applyMatrix4(this.mx); x = a.x; y = a.y; z = a.z; a.set(nx, ny, nz).applyMatrix3(this.nm).normalize(); nx = a.x; ny = a.y; nz = a.z; }
    this.p.push(x, y, z); this.n.push(nx, ny, nz); this.c.push(c[0], c[1], c[2]); this.m.push(m[0], m[1], m[2], m[3]); this.v.push(pv[0], pv[1], pv[2], this.delay);
  }
  _pv(x, y, z) { if (this.piv) return this.piv; if (!this.mx) return [x, y, z]; const a = V.set(x, y, z).applyMatrix4(this.mx); return [a.x, a.y, a.z]; }
  // x,z는 가운데, y는 바닥
  box(x, y, z, w, h, d, col, mat = M.paint, r = .05) {
    const c = lin(col), H = [w / 2, h / 2, d / 2], R = Math.min(r, H[0] * .9, H[1] * .9, H[2] * .9), b = this.p.length / 3, pv = this._pv(x, y, z);
    for (const [s, a] of CORNER) { const q = s.map((v, k) => v * (k === a ? H[k] : H[k] - R)); this._v(x + q[0], y + h / 2 + q[1], z + q[2], a === 0 ? s[0] : 0, a === 1 ? s[1] : 0, a === 2 ? s[2] : 0, c, mat, pv); }
    for (const k of BOX) this.i.push(b + k); return this;
  }
  // 회전체. prof = [[반지름, 높이], …] 아래에서 위로
  lathe(x, y, z, prof, col, mat = M.paint, seg = 16, sx = 1, sz = 1) {
    const c = lin(col), b = this.p.length / 3, K = prof.length, pv = this._pv(x, y, z);
    for (let j = 0; j < K; j++) {
      const a = prof[Math.max(0, j - 1)], e = prof[Math.min(K - 1, j + 1)], dr = e[0] - a[0], dy = e[1] - a[1], l = Math.hypot(dr, dy) || 1, nr = dy / l, ny = -dr / l;
      for (let i = 0; i <= seg; i++) { const t = i / seg * Math.PI * 2, C = Math.cos(t), S = Math.sin(t); this._v(x + prof[j][0] * C * sx, y + prof[j][1], z + prof[j][0] * S * sz, nr * C / sx, ny, nr * S / sz, c, mat, pv); }
    }
    for (let j = 0; j < K - 1; j++) for (let i = 0; i < seg; i++) { const p = b + j * (seg + 1) + i, q = p + seg + 1; this.i.push(p, q, p + 1, p + 1, q, q + 1); }
    return this;
  }
  cyl(x, y, z, r, h, col, mat = M.paint, seg = 16, r2 = r) { const e = Math.min(.05, r * .3, r2 * .3 || .02, h * .3); return this.lathe(x, y, z, [[0, 0], [r - e, 0], [r, e], [r2, h - e], [Math.max(0, r2 - e), h], [0, h]], col, mat, seg); }
  ball(x, y, z, r, col, mat = M.paint, sy = 1, sz = 1, seg = 16) { const N = Math.max(6, seg >> 1), pr = []; for (let j = 0; j <= N; j++) { const t = j / N * Math.PI; pr.push([Math.sin(t) * r, -Math.cos(t) * r * sy]); } return this.lathe(x, y, z, pr, col, mat, seg, 1, sz); }
  // 두 점을 잇는 둥근 막대
  rod(a, b, r, col, mat = M.paint, seg = 10, r2 = r) {
    const A = new T.Vector3(...a), B = new T.Vector3(...b), d = B.clone().sub(A), L = d.length(), q = new T.Quaternion().setFromUnitVectors(new T.Vector3(0, 1, 0), d.divideScalar(L)), old = this.mx, m = new T.Matrix4().compose(A, q, new T.Vector3(1, 1, 1));
    if (old) m.premultiply(old); this.at(m);
    const pr = []; for (let j = 0; j <= 4; j++) { const t = j / 4 * Math.PI / 2; pr.push([Math.sin(t) * r, -Math.cos(t) * r]); } for (let j = 0; j <= 4; j++) { const t = j / 4 * Math.PI / 2; pr.push([Math.cos(t) * r2, L + Math.sin(t) * r2]); }
    this.lathe(0, 0, 0, pr, col, mat, seg); return this.at(old);
  }
  quad(a, b, c, d, col, mat = M.paint, two = false) {
    const u = [b[0] - a[0], b[1] - a[1], b[2] - a[2]], w = [d[0] - a[0], d[1] - a[1], d[2] - a[2]], n = [u[1] * w[2] - u[2] * w[1], u[2] * w[0] - u[0] * w[2], u[0] * w[1] - u[1] * w[0]], l = Math.hypot(...n) || 1, k = lin(col);
    const pv = this._pv((a[0] + c[0]) / 2, Math.min(a[1], b[1], c[1], d[1]), (a[2] + c[2]) / 2);
    for (const s of two ? [1, -1] : [1]) { const o = this.p.length / 3; for (const q of [a, b, c, d]) this._v(...q, s * n[0] / l, s * n[1] / l, s * n[2] / l, k, mat, pv); s > 0 ? this.i.push(o, o + 1, o + 2, o, o + 2, o + 3) : this.i.push(o, o + 2, o + 1, o, o + 3, o + 2); }
    return this;
  }
  get tris() { return this.i.length / 3; }
  geometry() {
    const g = new T.BufferGeometry(), f = (k, a, n) => g.setAttribute(k, new T.BufferAttribute(new Float32Array(a), n));
    f('position', this.p, 3); f('normal', this.n, 3); f('aCol', this.c, 3); f('aMat', this.m, 4); f('aPiv', this.v, 4); g.setIndex(this.p.length / 3 > 65535 ? new T.BufferAttribute(new Uint32Array(this.i), 1) : this.i); return g;
  }
}
const V = new T.Vector3();
export function rng(seed) { let a = typeof seed === 'number' ? seed : [...String(seed)].reduce((h, c) => Math.imul(h ^ c.charCodeAt(0), 16777619), 2166136261); return () => { a |= 0; a = a + 0x6D2B79F5 | 0; let t = Math.imul(a ^ a >>> 15, 1 | a); t = t + Math.imul(t ^ t >>> 7, 61 | t) ^ t; return ((t ^ t >>> 14) >>> 0) / 4294967296; }; }

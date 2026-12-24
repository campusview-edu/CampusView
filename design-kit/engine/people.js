// 사람과 종이비행기. 큰 머리·큰 눈·둥근 몸, 관절은 단순한 묶음으로 움직입니다. 모두 가상 인물입니다.
import * as T from 'three';
import { Batch, M, mix } from './batch.js';
import { bind } from './shaders.js';
const HAIR = { black: '#2b2230', brown: '#5a3524', dark: '#3b2a2a' };
export class Person {
  constructor(mats, o = {}) {
    const k = this.o = { skin: '#ffd0ab', hair: 'black', style: 'short', top: '#ff7a59', bottom: '#3a5688', shoe: '#ffffff', height: 1.45, bag: null, adult: false, glasses: false, badge: false, ...o }, g = this.root = new T.Group(), hc = HAIR[k.hair];
    const mk = (fn, parent, x = 0, y = 0, z = 0) => { const b = new Batch(); fn(b); const p = new T.Group(); p.position.set(x, y, z); const m = bind(new T.Mesh(b.geometry(), mats.main)); m.frustumCulled = false; p.add(m); parent.add(p); return p; };
    const leg = k.adult ? .62 : .44, tor = k.adult ? .62 : .46, S = this.scale = k.height / (leg + tor + .84); g.scale.setScalar(S); this.leg = leg;
    this.hip = mk(b => {
      if (k.skirt) b.lathe(0, -.24, 0, [[.0, 0], [.27, 0], [.26, .03], [.18, .28], [0, .3]], k.bottom, M.paint, 22, 1, .85); else b.ball(0, .02, 0, .175, k.bottom, M.paint, .75, .85);
      b.lathe(0, 0, 0, [[0, -.02], [.175, 0], [.2, .08], [.185, tor * .55], [.13, tor * .93], [.07, tor], [0, tor + .01]], k.top, M.paint, 22, 1, .82);
      b.lathe(0, tor - .05, 0, [[.095, 0], [.115, .03], [.1, .07], [.06, .08]], k.collar || '#ffffff', M.paint, 18, 1, .9); b.cyl(0, tor - .02, 0, .055, .12, k.skin, M.skin, 12);
      if (k.coat) { b.lathe(0, -.50, 0, [[0, .02], [.27, 0], [.275, .03], [.215, .30], [.19, .52], [.212, .78], [.20, .98], [.13, 1.09], [0, 1.1]], k.coat, M.paint, 26, 1, .80); b.box(0, -.46, -.212, .02, .5, .03, mix(k.coat, '#000000', .35), M.paint, .008).box(0, .04, 0, .405, .055, .335, mix(k.coat, '#000000', .3), M.satin, .02); b.rod([-.13, tor - .05, .06], [.17, .02, -.17], .02, '#5c4028', M.satin, 6).box(.22, -.20, -.10, .10, .24, .26, '#6b4a2d', M.satin, .04); b.lathe(0, tor - .06, 0, [[.13, 0], [.155, .04], [.13, .10], [.08, .12]], k.scarf || '#7d3b32', M.paint, 20, 1, .95); }
      if (k.bag) { b.box(0, .06, -.25, .32, .38, .17, k.bag, M.satin, .06).box(0, .08, -.35, .22, .16, .06, mix(k.bag, '#ffffff', .25), M.satin, .03); for (const s of [-1, 1]) { const q = [[.10, tor - .02, -.06], [.115, tor * .82, .085], [.13, tor * .5, .122], [.155, .12, .10]]; for (let i = 0; i < 3; i++) b.rod([s * q[i][0], q[i][1], q[i][2]], [s * q[i + 1][0], q[i + 1][1], q[i + 1][2]], .024, k.bag, M.satin, 8); } }
      if (k.badge) { b.rod([-.07, tor - .02, .1], [0, tor * .56, .19], .009, '#2fb8a6', M.satin, 5).rod([.07, tor - .02, .1], [0, tor * .56, .19], .009, '#2fb8a6', M.satin, 5).box(0, tor * .42, .185, .09, .12, .015, '#ffffff', M.satin, .005).box(0, tor * .42 + .02, .194, .06, .05, .004, '#2fb8a6', M.satin, .001); }
    }, g, 0, leg);
    // 머리: 목 관절에서 돕니다
    this.head = mk(b => {
      const y = .30, r = .29; b.ball(0, y, 0, r, k.skin, M.skin, .97, .94, 32);
      for (const s of [-1, 1]) {
        b.ball(s * .285, y - .015, 0, .058, k.skin, M.skin, 1.15, .6, 14);
        const ex = s * .108, ey = y + .012, ez = .232; b.ball(ex, ey, ez - .012, .074, '#ffffff', M.gloss, 1.18, .55, 24); // 흰자
        b.ball(ex - s * .008, ey - .002, ez + .012, .049, k.eye || '#5b3420', M.gloss, 1.12, .5, 22).ball(ex - s * .008, ey - .003, ez + .027, .031, '#0d090c', M.gloss, 1.12, .4, 18); b.ball(ex + .012, ey + .024, ez + .037, .0135, '#ffffff', [.2, 0, 14.0, 0], 1, .4, 10).ball(ex - .016, ey - .02, ez + .035, .006, '#ffffff', M.gloss, 1, .4, 8);
        b.rod([ex - s * .052, ey + .112, ez - .002], [ex + s * .052, ey + .106, ez - .022], .0125, hc, M.satin, 8, .008);
        b.ball(s * .172, y - .088, .196, .046, mix(k.skin, '#ff5a5a', .42), M.skin, .62, .32, 14);
      }
      b.ball(0, y - .048, .282, .024, mix(k.skin, '#ff8a70', .3), M.skin, .82, .8, 14);
      // 웃는 입: 벌린 입 + 윗니
      const N = 8; let p = null; for (let i = 0; i <= N; i++) { const a = (i / N - .5) * 2, q = [a * .062, y - .118 + a * a * .024, .262 - a * a * .012]; if (p) b.rod(p, q, .0075, '#8c3b33', M.satin, 6); p = q; }
      b.ball(0, y - .130, .252, .040, '#7d2230', M.satin, .55, .42, 16); b.ball(0, y - .119, .266, .029, '#ffffff', M.gloss, .28, .3, 12);
      // 머리카락: 큰 덩어리로
      b.ball(0, y + .075, -.062, r * 1.05, hc, M.satin, .96, .96, 30);
      const lock = (x, yy, z, rr, sy, sz) => b.ball(x, yy, z, rr, hc, M.satin, sy, sz, 16);
      if (k.style === 'short' || k.style === 'teacher') { for (const [x, yy, z, q] of [[-.17, .22, .15, .10], [-.06, .245, .19, .105], [.07, .245, .185, .105], [.175, .205, .14, .095]]) lock(x, y + yy + .012, z - .015, q, .62, .7); lock(.02, y + .335, .02, .08, .8, 1); for (const s of [-1, 1]) lock(s * .265, y + .06, .02, .06, 1.4, 1.2); }
      if (k.style === 'bob' || k.style === 'pony' || k.style === 'twin') { for (const [x, yy, z, q] of [[-.15, .19, .175, .10], [-.03, .205, .205, .10], [.10, .20, .19, .10], [.2, .17, .12, .08]]) lock(x, y + yy + .022, z - .02, q, .60, .62); }
      if (k.style === 'bob') { for (const s of [-1, 1]) lock(s * .245, y - .02, -.01, .098, 1.9, 1.25); lock(0, y - .06, -.16, .24, .95, .55); }
      if (k.style === 'pony') { b.lathe(0, y + .16, -.31, [[.045, 0], [.06, .02], [.045, .04]], '#ffcb3d', M.satin, 12); lock(0, y + .08, -.38, .095, 1.7, .9); lock(0, y - .06, -.40, .07, 1.5, .9); for (const s of [-1, 1]) lock(s * .262, y + .04, .03, .055, 1.4, 1); }
      if (k.style === 'twin') for (const s of [-1, 1]) { lock(s * .33, y + .1, -.06, .085, 1, 1); lock(s * .37, y - .04, -.06, .075, 1.5, .9); b.ball(s * .285, y + .13, -.05, .04, '#ff6f91', M.gloss, 1, 1, 10); lock(s * .262, y + .06, .03, .05, 1.3, 1); }
      if (k.glasses) for (const s of [-1, 1]) { const N2 = 20; let p2 = null; for (let i = 0; i <= N2; i++) { const a = i / N2 * 6.2832, q = [s * .112 + Math.cos(a) * .092, y + .008 + Math.sin(a) * .088, .283 - Math.abs(Math.cos(a)) * .010]; if (p2) b.rod(p2, q, .0078, '#3a2a35', M.gloss, 6); p2 = q; } b.rod([s * .2, y + .03, .27], [s * .285, y + .03, .03], .0075, '#3a2a35', M.gloss, 6); if (s > 0) b.rod([-.022, y + .02, .292], [.022, y + .02, .292], .0075, '#3a2a35', M.gloss, 6); }
    }, this.hip, 0, tor + .06);
    if (k.coat) this.head.scale.setScalar(.64);
    const arm = s => { const sh = mk(b => { b.rod([0, 0, 0], [0, -.17, 0], .062, k.top, M.paint, 12, .055); }, this.hip, s * .185, tor - .10, 0), el = mk(b => { b.rod([0, 0, 0], [0, -.13, 0], .05, k.sleeve === 'long' || k.adult ? k.top : k.skin, k.sleeve === 'long' || k.adult ? M.paint : M.skin, 12, .042); b.ball(0, -.185, 0, .056, k.skin, M.skin, 1.05, .8, 14).ball(-s * .035, -.165, .03, .022, k.skin, M.skin, 1.3, 1, 8); }, sh, 0, -.18, 0); return [sh, el]; };
    const lg = s => { const h = mk(b => b.rod([0, 0, 0], [0, -leg * .46, 0], .075, k.skirt ? k.skin : k.bottom, k.skirt ? M.skin : M.paint, 12, .062), g, s * .09, leg, 0), n = mk(b => { b.rod([0, 0, 0], [0, -leg * .36, 0], .06, k.skirt ? k.skin : k.bottom, k.skirt ? M.skin : M.paint, 12, .05); if (k.skirt) b.cyl(0, -leg * .42, 0, .053, .10, '#ffffff', M.paint, 12); b.ball(0, -leg * .5 + .055, .045, .082, k.shoe, M.satin, .72, 1.5, 16).box(0, -leg * .5 - .005, .045, .13, .03, .23, '#fff3e0', M.satin, .014); }, h, 0, -leg * .48, 0); return [h, n]; };
    this.arms = [arm(-1), arm(1)]; this.legs = [lg(-1), lg(1)]; this.reset();
  }
  reset() { this.hip.rotation.set(0, 0, 0); this.hip.position.y = this.leg; this.head.rotation.set(0, 0, 0); this.arms.forEach(([a, b], i) => { a.rotation.set(0, 0, (i ? 1 : -1) * .16); b.rotation.set(-.22, 0, 0); }); this.legs.forEach(([a, b]) => { a.rotation.set(0, 0, 0); b.rotation.set(0, 0, 0); }); this.root.position.y = 0; return this; }
  at(x, z, face = 0, y = 0) { this.root.position.set(x, y, z); this.root.rotation.y = face; this.gy = y; return this; }
  walk(ph, amp = 1) { this.reset(); const s = Math.sin(ph), c = Math.cos(ph); [s, -s].forEach((v, i) => { this.legs[i][0].rotation.x = -v * .62 * amp; this.legs[i][1].rotation.x = Math.max(0, i ? -c : c) * .95 * amp; this.arms[i][0].rotation.x = v * .6 * amp; this.arms[i][1].rotation.x = -.45 - Math.max(0, -v) * .5; }); this.hip.position.y = this.leg + Math.abs(c) * .045 * amp - .02; this.hip.rotation.set(.05 * amp, s * .10 * amp, s * .035 * amp); this.head.rotation.set(-.03, -s * .08, -s * .03 + Math.sin(ph * 2) * .02); this.root.position.y = this.gy || 0; return this; }
  idle(t, seed = 0) { this.reset(); const b = Math.sin(t * 2.1 + seed); this.hip.position.y = this.leg + b * .006; this.head.rotation.set(.02 * b, Math.sin(t * .7 + seed * 2) * .16, Math.sin(t * .9 + seed) * .05); this.root.position.y = this.gy || 0; return this; }
  wave(t, i = 1) { const [a, b] = this.arms[i], s = i ? 1 : -1; a.rotation.set(0, 0, s * 2.35); b.rotation.set(0, 0, s * (.25 + Math.sin(t * 11) * .42)); this.hip.rotation.z = -s * .05; this.head.rotation.z = s * .1; return this; }
  cheer(t) { this.arms.forEach(([a, b], i) => { const s = i ? 1 : -1; a.rotation.set(0, 0, s * (2.4 + Math.sin(t * 9 + i) * .16)); b.rotation.set(0, 0, s * .2); }); const h = Math.abs(Math.sin(t * 5.5)); this.root.position.y = (this.gy || 0) + h * .24 * this.scale * 1.4; this.legs.forEach(([a, b]) => { a.rotation.x = -.35 * h; b.rotation.x = .6 * h; }); return this; }
  lookUp(k = 1, yaw = 0) { this.head.rotation.x = -.42 * k; this.head.rotation.y = yaw; return this; }
}
// 도면을 접어 만든 종이비행기. 날개 윗면에 모눈이 보입니다.
export function makePlane(mats) {
  const b = new Batch(), P = '#fffaf0', B = '#bfe0f5', tip = [0, 0, 1.25], tail = -1.0, mat = M.satin;
  for (const s of [-1, 1]) { const w = [s * .98, .10, tail], inn = [s * .10, .05, tail], keel = [0, -.34, tail + .1];
    const q = (a, c, d, col) => b.quad(a, c, d, d, col, mat, true); q(tip, inn, w, P); q([0, .004, 1.25], [s * .10, .056, tail], [s * .50, .082, tail], B); q(tip, inn, keel, s > 0 ? '#ffe9cf' : P);
    for (let k = 1; k < 6; k++) { const t = k / 6, a = [s * .98 * t, .012 + .10 * t, 1.25 - 2.25 * t], c = [s * .10 * t, .010 + .05 * t, 1.25 - 2.25 * t]; b.rod(a, c, .0055, '#4f95cf', mat, 4); } b.rod([0, .01, 1.25], [s * .98, .112, tail], .008, '#4f95cf', mat, 4); }
  const g = new T.Group(), m = bind(new T.Mesh(b.geometry(), mats.main)); m.frustumCulled = false; g.add(m); g.mesh = m; return g;
}

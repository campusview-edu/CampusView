// 44초 프로모션. 시각 t 하나로 모든 것이 정해지므로 실시간 재생과 영상 내보내기가 같은 화면입니다.
// 카메라는 학교의 건물·교문·현관 위치에서 계산합니다. 다른 학교 JSON을 넣으면 그 학교의 영화가 됩니다.
import * as T from 'three';
import { World } from './world.js';
import { LIGHT, applyLight, blend } from './light.js';
import { Person, makePlane } from './people.js';
import { Batch, M, rng } from './batch.js';
import { instanced } from './site.js';
export const DURATION = 44;
const clamp = (x, a = 0, b = 1) => Math.min(b, Math.max(a, x)), ss = (a, b, x) => { const t = clamp((x - a) / (b - a)); return t * t * (3 - 2 * t); }, mixv = (a, b, t) => a.map((v, i) => v + (b[i] - v) * t);
const back = x => { x = clamp(x); return 1 + 2.7 * (x - 1) ** 3 + 1.7 * (x - 1) ** 2; };
// 키프레임 [[시각, 값…], …]을 부드럽게 잇습니다.
function kf(K, t) {
  if (t <= K[0][0]) return K[0].slice(1); const n = K.length - 1; if (t >= K[n][0]) return K[n].slice(1);
  let i = 0; while (t > K[i + 1][0]) i++; const a = K[i], b = K[i + 1], h = b[0] - a[0], u = (t - a[0]) / h, u2 = u * u, u3 = u2 * u;
  return a.slice(1).map((v, j) => { const k = j + 1, m0 = i ? (b[k] - K[i - 1][k]) / (b[0] - K[i - 1][0]) : 0, m1 = i < n - 1 ? (K[i + 2][k] - a[k]) / (K[i + 2][0] - a[0]) : 0; return (2 * u3 - 3 * u2 + 1) * v + (u3 - 2 * u2 + u) * h * m0 + (3 * u2 - 2 * u3) * b[k] + (u3 - u2) * h * m1; });
}
const CAST = [
  { adult: true, height: 1.68, style: 'bob', hair: 'brown', top: '#2fb8a6', bottom: '#39466b', glasses: true, badge: true },
  { style: 'twin', top: '#ffcb3d', bottom: '#e85f5c', skirt: true, bag: '#ff7a59', height: 1.34 },
  { style: 'short', hair: 'dark', top: '#4f9df0', bottom: '#36476b', bag: '#ffc53d', skin: '#f3bd93', height: 1.4 },
  { style: 'pony', hair: 'brown', top: '#ff8fb0', bottom: '#4a5f9a', bag: '#7d6be0', height: 1.42 },
  { style: 'short', top: '#7ccf6a', bottom: '#5b4a3f', bag: '#4f9df0', skin: '#ffd9bd', height: 1.3 },
  { style: 'bob', top: '#c9a2f2', bottom: '#3a5688', bag: '#ff8fb0', height: 1.36 },
];
export class Film {
  constructor(pipe, raw, presets, overlay) {
    this.p = pipe; this.ov = overlay; this.worlds = [new World(raw, pipe), ...['a', 'b', 'c'].map(k => new World(presets[k], pipe))]; this.root = new T.Group(); pipe.scene.add(this.root); for (const w of this.worlds) this.root.add(w.group);
    this.people = CAST.map(o => new Person(pipe.mat, o)); this.root.add(...this.people.map(q => q.root)); this.plane = makePlane(pipe.mat); this.root.add(this.plane);
    const b = new Batch(); b.quad([-.09, 0, -.06], [-.05, .02, .07], [.08, 0, .05], [.06, .02, -.07], '#ffc4d8', M.leaf, true); const R = rng(5); this.pt = Array.from({ length: 420 }, () => [R(), R(), R(), R(), R()]); this.petals = instanced(b.geometry(), pipe.mat.main, this.pt.map(() => ({ x: 0, z: 0, s: 1, v: .5 })), { noShadow: true }); this.root.add(this.petals); this.setup();
  }
  dispose() { this.p.scene.remove(this.root); this.worlds.forEach(w => w.dispose()); }
  setup() {
    const w = this.worlds[0], { cx, cz, h, x1, x2 } = w.box, W = Math.max(48, x2 - x1), [gx, gz] = w.site.gate, [ex, ez] = w.blds[0].entrance, C = w.site.center, far = w.site.far, b0 = [...w.blds].sort((a, b) => b.floors.length * 100 + b.b.w - a.floors.length * 100 - a.b.w)[0], bw = b0.b.w, bx = b0.b.x + bw / 2, bz = b0.b.y + b0.b.d / 2, gap = 6.2, nF = b0.floors.length, E = nF * b0.fh + (nF - 1) * gap, dir = gx >= ex ? 1 : -1;
    const front = F => { const z = Math.max(...F.layout.rooms.map(r => r.z), 0); return new Set(F.layout.rooms.filter(r => r.z >= z - .1).map(r => r.type)).size; }, Fd = [...b0.floors].sort((a, b) => front(b) - front(a) || b.f - a.f)[0], fy = .45 + (Fd.f - 1) * (b0.fh + gap), kx = ex + dir * 7.5, kz = ez + 8.6, D = Math.max(30, W * .62);
    this.A = { cx, cz, h, W, gx, gz, ex, ez, C, far, b0, bx, bz, bw, E, dir, fy, kx, kz, D, gap, Fd };
    const S = Math.max(bw, E * 1.5, 40);
    this.shots = [
      { t0: 0, t1: 6, pos: [[0, ex + 44, 5.2, ez + 62], [2, ex + 25, 6.5, ez + 42], [4, ex + 8, 17, ez + 36], [6, cx, W * .72 + 22, cz + W * .62 + 10]], at: [[0, ex + 24, 1.5, ez + 34], [2, ex + 6, 1, ez + 12], [4, cx, 0, cz + 4], [6, cx, 0, cz + 11]], fov: [[0, 46], [6, 38]], aper: [[0, .016], [3, .008], [5, 0]], follow: true },
      { t0: 6, t1: 13, pos: [[6, cx, W * .72 + 22, cz + W * .62 + 10], [8, cx + W * .52, 30, cz + W * .92], [10.5, cx + W * .28, 15, cz + W * .90 + 6], [13, cx - W * .30, 13, cz + W * .86 + 6]], at: [[6, cx, 0, cz + 11], [8, cx, 3, cz + 6], [10.5, cx, h * .5, cz + 2], [13, cx, h * .55, cz]], fov: [[6, 38], [13, 37]], aper: [[6, 0], [9, .008], [13, .01]] },
      { t0: 13, t1: 16, pos: [[13, gx + 2.2, 1.55, gz + 12.5], [16, gx + .8, 1.95, gz - 5]], at: [[13, gx + (ex - gx) * .28, 4.2, gz - 22], [16, gx + (ex - gx) * .40, 4.6, ez + 4]], fov: [[13, 42], [16, 40]], aper: [[13, .012], [16, .012]], focus: [[13, 16], [16, 15]] },
      { t0: 16, t1: 19, pos: [[16, kx - dir * 1.5, 1.05, kz + 5.4], [19, kx + dir * .5, 1.2, kz + 4.1]], at: [[16, kx, 1.32, kz], [19, kx + dir * .1, 1.42, kz]], fov: [[16, 40], [19, 38]], aper: [[16, .035], [19, .04]], focus: [[16, 5.2], [19, 4.1]], r: 24 },
      { t0: 19, t1: 26, pos: [[19, bx + S * .62, 20, bz + S * .92], [22, bx + S * .42, E * .62 + 22, bz + S * 1.02], [26, bx - S * .36, E * .60 + 20, bz + S * .98]], at: [[19, bx, h * .45, bz], [22, bx, E * .35, bz], [26, bx, E * .36, bz]], fov: [[19, 38], [26, 39]], aper: [[19, .006], [26, .006]] },
      { t0: 26, t1: 31, pos: [[26, bx - bw * .46, fy + 6.6, bz + b0.b.d / 2 + 8.5], [31, bx + bw * .26, fy + 5.4, bz + b0.b.d / 2 + 7.4]], at: [[26, bx - bw * .26, fy + .4, bz + b0.b.d * .12], [31, bx + bw * .40, fy + .4, bz + b0.b.d * .16]], fov: [[26, 44], [31, 42]], aper: [[26, .022], [31, .022]], r: 48 },
      ...[1, 2, 3].map(i => { const q = this.worlds[i].box, Q = Math.max(46, q.x2 - q.x1), t = 29 + i * 2, s = i % 2 ? 1 : -1; return { t0: t, t1: t + 2, world: i, pos: [[t, q.cx + s * Q * .62, q.h + 19, q.cz + Q * 1.02], [t + 2, q.cx + s * Q * .34, q.h + 9, q.cz + Q * .98]], at: [[t, q.cx, q.h * .3, q.cz + 3], [t + 2, q.cx, q.h * .42, q.cz + 1]], fov: [[t, 40], [t + 2, 37]], aper: [[t, .008], [t + 2, .010]] }; }),
      { t0: 37, t1: 44, pos: [[37, cx - 25, 2.1, ez + D * .86], [40, cx - 21, 2.5, ez + D * 1.0], [44, cx - 17, 3.1, ez + D * 1.14]], at: [[37, cx - 9, h * .52, ez], [40, cx - 9, h * .78, ez], [44, cx - 9, h * 1.02, ez]], fov: [[37, 46], [44, 50]], aper: [[37, .010], [44, .008]], focus: [[37, D * .8], [44, D]] },
    ];
    this.path = [
      [[-1, ex + 62, 9, ez + 84], [0, ex + 39, 4.3, ez + 54], [1.2, ex + 24, 2.7, ez + 36], [2.4, ex + 8, 2.2, ez + 16], [3.4, ex - 9, 4.5, ez + 1], [4.5, ex - 24, 14, ez + 8], [6, cx - 12, 40, cz + 36], [7.5, cx + W * .5, 24, cz + W * .45], [9, cx + W * .30, 17, cz + W * .34], [10.4, cx - 4, h + 7, cz + 14], [11.8, cx - W * .36, h + 3, cz + 22], [13.2, cx - W * .4, 14, cz + W * .7]],
      [[12.6, gx + 5, 6, gz + 26], [13.5, gx + 2.6, 2.7, gz + 4], [14.6, gx - .6, 3.2, gz - 12], [16.2, ex + dir * 8, 6, ez + 14]],
      [[15.8, kx - dir * 9, 3.4, kz + 1], [16.9, kx - dir * 2.8, 2.35, kz + 1.5], [17.8, kx + dir * .9, 2.55, kz + 1.2], [18.6, kx + dir * 3.8, 3.6, kz - 1.5], [19.4, kx + dir * 9, 7, kz - 6]],
      [[19, bx + S * .34, 10, bz + S * .5], [21, bx + 4, E * .5, bz + S * .42], [23, bx - bw * .5, E * .75, bz + 22], [25, bx - bw * .1, E + 5, bz + 16], [26.4, bx + bw * .4, E + 9, bz + 20]],
      [[25.6, bx - bw * .5, fy + 5.4, bz + 9], [27.5, bx - bw * .16, fy + 3.0, bz + 5.6], [29.2, bx + bw * .10, fy + 2.7, bz + 5.2], [31.4, bx + bw * .52, fy + 4.6, bz + 7]],
      [[36.6, ex - 14, 1.8, ez + D * .62], [38, ex - 3, 4.5, ez + D * .46], [39.5, ex + 13, 10, ez + D * .36], [41, ex + 7, h + 5, ez + D * .22], [42.6, ex - 15, h + 11, ez + D * .1], [44.5, ex - 25, h + 19, ez - 20]],
    ];
    this.flat = {};
  }
  shot(t) { return this.shots.find(s => t >= s.t0 && t < s.t1) || this.shots.at(-1); }
  seek(t) {
    t = clamp(t, 0, DURATION - 1e-4); this.t = t; const { p, A } = this, s = this.shot(t), i = s.world || 0, w = this.worlds[i], cam = p.cam, U = p.U; this.w = w;
    this.worlds.forEach((q, k) => { q.group.visible = k === i; }); if (this.used !== w) { w.use(); this.used = w; } U.uTime.value = t;
    // 카메라(아주 약한 손떨림 포함)
    const pos = kf(s.pos, t), at = kf(s.at, t), hx = Math.sin(t * 1.3) * .5 + Math.sin(t * 2.9 + 1) * .25, hy = Math.sin(t * 1.7 + 2) * .4 + Math.sin(t * 3.7) * .2, dist = Math.hypot(...pos.map((v, k) => v - at[k])); cam.position.set(...pos); cam.up.set(Math.sin(t * .9) * .004, 1, 0); cam.lookAt(at[0] + hx * dist * .0022, at[1] + hy * dist * .0022, at[2]);
    const wide = cam.aspect < 1.2 ? 1.2 / cam.aspect : 1; cam.fov = Math.min(95, 2 * Math.atan(Math.tan(kf(s.fov, t)[0] * Math.PI / 360) * (wide ** .8)) * 180 / Math.PI); cam.updateProjectionMatrix(); cam.updateMatrixWorld();
    p.look.focus = s.focus ? kf(s.focus, t)[0] : dist; p.look.aper = kf(s.aper, t)[0];
    // 빛
    if (i === 0) applyLight(p, t < 37 ? LIGHT.morning : blend(LIGHT.sunset, LIGHT.night, ss(38.2, 41.6, t))); else applyLight(p, [0, LIGHT.noon, LIGHT.morning, LIGHT.noon][i]);
    p.focusArea.c.set(at[0], 0, at[2]); p.focusArea.r = s.r || (i ? 78 : t < 13 ? 85 : 80); if (s.t0 === 26) p.focusArea.c.y = A.fy; if (s.t0 === 19) p.focusArea.c.y = A.E * .3;
    // 자라남
    U.uPaper.value = 0; if (i === 0 && t < 13) { U.uPlanDraw.value = kf([[.2, 2], [4.4, A.far + 24], [6, 400]], Math.max(.2, t))[0]; U.uReveal.value = t < 7.2 ? -12 : (A.far + 60) * ss(7.2, 12.2, t) ** 1.25 * 1.9 - 8; U.uPaper.value = 1 - ss(7, 10.5, t); w.setGrow(ss(5.95, 12.2, t) * .35 + clamp((t - 5.95) / 6) * .65, clamp((t - 8) / 4.8)); w.site.hills.visible = w.site.clouds.visible = t > 8.6; } else { U.uPlanDraw.value = 1e4; U.uReveal.value = 1e4; const g = i ? clamp((t - s.t0 + .12) / 1.45) : 1; w.setGrow(g, i ? clamp((t - s.t0 + .35) / 1.4) : 1); w.site.hills.visible = w.site.clouds.visible = true; }
    if (i === 0) w.setExplode(t < 19 || t >= 31 ? 0 : t >= 26 ? 1 : clamp((t - 19.35) / 1.9), A.gap); else w.setExplode(0);
    // 종이비행기: 길의 기울기에서 방향과 기울임을 구합니다
    const near = [[0, 13], [13, 16], [16, 19], [19, 26], [26, 31], [37, 44]].findIndex(([a, b]) => t >= a && t < b), pl = this.plane; pl.visible = near >= 0;
    if (pl.visible) { const K = this.path[near], P0 = kf(K, t), P1 = kf(K, t + .06), P2 = kf(K, t + .30), v = P1.map((x, k) => x - P0[k]), yaw = Math.atan2(v[0], v[2]), yaw2 = Math.atan2(P2[0] - P1[0], P2[2] - P1[2]); let d = yaw2 - yaw; d = Math.atan2(Math.sin(d), Math.cos(d)); pl.position.set(P0[0], P0[1] + Math.sin(t * 3.1) * .10, P0[2]); pl.rotation.set(-Math.atan2(v[1], Math.hypot(v[0], v[2])) * .75, yaw, clamp(-d * 1.5, -.95, .95) + Math.sin(t * 4.3) * .05, 'YXZ'); pl.scale.setScalar(near === 2 ? .42 : near === 1 ? .8 : near === 3 ? 2.2 : near === 4 ? 1.1 : near === 5 ? 1.5 : 2.1 + ss(5.2, 7, t) * .7); pl.mesh.userData.glow = near === 5 ? .35 * ss(38.5, 41, t) : 0; }
    if (s.follow) p.look.focus = dist + (cam.position.distanceTo(pl.position) - dist) * (1 - ss(3, 4.4, t));
    this.act(t, s); this.fall(t, i);
    // 장면이 바뀔 때 짧은 빛
    let fade = 0; for (const c of [13, 19, 31, 33, 35, 37]) fade = Math.max(fade, .42 * (1 - clamp(Math.abs(t - c) / .16)) ); p.look.fadeCol = [1, .97, .90]; if (t < .5) fade = 1 - ss(0, .5, t); if (t > 43.55) { fade = ss(43.55, 44, t); p.look.fadeCol = [.05, .08, .2]; } p.look.fade = fade;
  }
  act(t, s) {
    const { A, people: Q } = this, on = s.t0 === 13 || s.t0 === 16 || s.t0 === 37; Q.forEach(q => { q.root.visible = on; }); if (!on) return;
    if (s.t0 === 13) { const lane = [[.2, -11.5, 1.2], [-1.7, -3.2, 1.45], [1.55, -5.2, 1.5], [-.5, -6.6, 1.4], [2.3, -1.4, 1.5], [-2.6, -8.2, 1.35]]; Q.forEach((q, i) => { const [x, z, v] = lane[i], ph = t * (i ? 8.4 : 7) + i * 1.7; if (i === 0) { q.at(A.gx + 1.9, A.gz - 14, .25).idle(t).wave(t, 0); return; } q.at(A.gx + x, A.gz + z + 4 - (t - 13) * v * 1.15, Math.PI + Math.sin(i * 3) * .06).walk(ph); if (i === 2) q.head.rotation.y = .5 * Math.sin(t * 1.4); }); }
    else if (s.t0 === 16) { const px = this.plane.position, o = [[-.35, -.25], [.72, .32], [-1.28, .38], [1.62, -.12], [-2.2, -.35], [2.55, -.6]]; Q.forEach((q, i) => { const x = A.kx + o[i][0] * A.dir, z = A.kz + o[i][1]; q.at(x, z, (A.kx - x) * .10).idle(t, i); const yaw = clamp(Math.atan2(px.x - x, px.z - z + 1.6), -.75, .75), k = ss(16.2, 16.8, t); if (t < 17.55 + i * .07) q.lookUp(.62 * k, yaw * k); else if (i === 0) q.wave(t, 1); else q.cheer(t + i * .13); }); }
    else { const c = kf(s.pos, 44), o = [[-3.4, 0], [-2.3, .5], [-4.5, .45], [4.2, .2], [5.2, .55], [6.2, .05]]; Q.forEach((q, i) => { q.at(c[0] + o[i][0], c[2] - 11.5 + o[i][1], Math.PI + (o[i][0] > 0 ? .12 : -.12)).idle(t, i); if (t > 39.5 + i * .2) (i % 2 ? q.wave(t + i, i % 4 === 1 ? 1 : 0) : q.lookUp(.7, 0)); }); if (t < 38.6) Q.forEach(q => { q.root.visible = t > 37 && q.root.position.z < this.p.cam.position.z - 3; }); }
  }
  fall(t, i) {
    const on = (i === 0 && ((t > 10 && t < 19) || t >= 37)); this.petals.visible = on; if (!on) return; const c = this.p.cam.position, close = t >= 13 && t < 19, B = close ? [16, 7, 18] : [60, 26, 60], m = this._m ??= new T.Matrix4(), q = this._q ??= new T.Quaternion(), e = this._e ??= new T.Euler(), v = new T.Vector3(), k = new T.Vector3(), mod = (a, n) => ((a % n) + n) % n;
    const dir = this._d ??= new T.Vector3(); this.p.cam.getWorldDirection(dir); const ox = c.x + dir.x * B[0] * .5, oz = c.z + dir.z * B[2] * .5, n = Math.floor(this.pt.length * (t > 41 ? .5 : 1));
    this.pt.forEach((r, j) => { const x = ox + mod(r[0] * B[0] + t * (1.1 + r[3]) - ox, B[0]) - B[0] / 2, z = oz + mod(r[2] * B[2] + t * .5 + Math.sin(t * 1.3 + r[4] * 9) * .5 - oz, B[2]) - B[2] / 2, y = mod(r[1] * B[1] - t * (.55 + r[3] * .5), B[1]) + .05; e.set(t * (1 + r[3] * 2) + r[0] * 6, t * 1.2 + r[1] * 6, r[2] * 6); m.compose(v.set(x, y, z), q.setFromEuler(e), k.setScalar(j < n && Math.hypot(x - c.x, y - c.y, z - c.z) > 1.4 ? (close ? .55 : 1.8) : 0)); this.petals.setMatrixAt(j, m); }); this.petals.instanceMatrix.needsUpdate = true;
  }
  // 글자: 모두 여기서 그려 내보낸 영상에도 똑같이 들어갑니다
  overlay(t = this.t) {
    const cv = this.ov, c = cv.getContext('2d'), W = cv.width, H = cv.height, u = Math.min(H, W * .72); c.clearRect(0, 0, W, H); const n = this.worlds.slice(1).map(w => w.count.solid);
    const LINES = [[.7, 3.0, '실 이름을 적으면', 1], [3.3, 5.9, '도면이 그려지고', 1], [6.6, 10.6, '학교가 자랍니다', 0], [13.5, 15.9, '매일 걷는 그 길까지', 0], [20.2, 25.7, '층을 벌리면, 모든 실이 한눈에', 0], [31.1, 32.95, `본관 하나, ${n[0]}실`, 0], [33.1, 34.95, `본관과 별동, ${n[1]}실`, 0], [35.1, 36.9, `작은 학교도, ${n[2]}실`, 0]];
    for (const [a, b, s, ink] of LINES) if (t >= a && t < b) pop(c, s, W / 2, H * .865, u * .076, t - a, b - t, ink);
    if (t >= 20 && t < 31) labels(c, this, this.worlds[0], t < 26 ? t - 20.6 : 9, W, H, t < 26 ? u * .0235 : u * .037, t < 26 ? null : this.A.Fd, 1 - ss(30.6, 31, t));
    if (t >= 22 && t < 25.8) { const N = this.worlds[0].count.solid, k = ss(22, 23.6, t), a = back((t - 22) / .4) * (1 - ss(25.5, 25.8, t)); c.save(); c.translate(W * .055 + u * .16, H * .15); c.scale(a, a); c.fillStyle = '#ffcb3d'; c.beginPath(); c.roundRect(-u * .16, -u * .075, u * .32, u * .15, u * .075); c.fill(); c.fillStyle = '#2a2442'; c.textAlign = 'center'; c.textBaseline = 'middle'; c.font = `${u * .09}px Jua`; c.fillText(`${Math.round(N * k)}실`, 0, u * .008); c.restore(); }
    if (t >= 40.4) { const d = t - 40.4, out = 1 - ss(43.5, 43.9, t); c.globalAlpha = out; pop(c, this.worlds[0].spec.design.slogan || '우리 학교가, 한눈에.', W / 2, H * .235, u * .125, d, 9, 0); const e = ss(1, 1.5, d); c.globalAlpha = e * out; c.textAlign = 'center'; c.textBaseline = 'middle'; c.font = `${u * .058}px Jua`; c.fillStyle = '#ffd65a'; c.fillText('CampusView', W / 2, H * .235 + u * .125); c.globalAlpha = e * out * .85; c.font = `${Math.max(11, u * .021)}px Jua`; c.fillStyle = '#ffffff'; c.shadowColor = 'rgba(10,15,50,.8)'; c.shadowBlur = 8; c.fillText('구조도 설계 키트로 그린 가상의 학교입니다. 제품의 실제 화면과 다릅니다.', W / 2, H * .955); c.shadowBlur = 0; c.globalAlpha = 1; }
  }
}
function pop(c, s, x, y, size, a, b, ink) {
  c.save(); c.font = `${size}px Jua`; c.textAlign = 'left'; c.textBaseline = 'middle'; const max = c.canvas.width * .92, tw = c.measureText(s).width; if (tw > max) { size *= max / tw; c.font = `${size}px Jua`; } const chars = [...s], w = chars.map(k => c.measureText(k).width), W = w.reduce((p, q) => p + q, 0); let X = x - W / 2; const al = c.globalAlpha; c.lineJoin = 'round';
  chars.forEach((k, i) => { const e = back((a - i * .035) / .38), o = clamp((b - .02) / .22), sc = e * (.7 + .3 * o); if (sc > .01) { c.save(); c.globalAlpha = al * clamp(e * 1.4) * o; c.translate(X + w[i] / 2, y + (1 - e) * size * .5); c.scale(sc, sc); if (ink) { c.lineWidth = size * .16; c.strokeStyle = 'rgba(255,252,244,.95)'; c.strokeText(k, -w[i] / 2, 0); c.fillStyle = '#1f4f86'; } else { c.shadowColor = 'rgba(20,18,60,.45)'; c.shadowBlur = size * .25; c.shadowOffsetY = size * .05; c.lineWidth = size * .17; c.strokeStyle = '#2b2650'; c.strokeText(k, -w[i] / 2, 0); c.shadowColor = 'transparent'; c.fillStyle = '#ffffff'; } c.fillText(k, -w[i] / 2, 0); c.restore(); } X += w[i]; }); c.restore();
}
const V = new T.Vector3();
// 실 이름표. 가까운 것부터 자리를 잡고 겹치면 뺍니다(개수는 따로 표시).
export function labels(c, film, world, age, W, H, size, only = null, alpha = 1) {
  const cam = film.p.cam, L = world.labels, taken = film.flat ??= {}, out = []; c.font = `${size}px Jua`;
  L.forEach((l, i) => { if (only && l.F !== only) return; world.labelPoint(l, V); const d = V.distanceTo(cam.position); V.project(cam); if (V.z > 1 || Math.abs(V.x) > 1.05 || Math.abs(V.y) > 1.05 || (!only && V.y < -.58)) return; const x = (V.x * .5 + .5) * W, y = (.5 - V.y * .5) * H, w = c.measureText(l.text).width + size * 1.9; out.push({ l, i, x, y, w, h: size * 1.65, d: d - (taken[i] ? 6 : 0) }); });
  out.sort((a, b) => a.d - b.d); const ok = []; for (const q of out) { const hit = ok.some(k => Math.abs(k.x - q.x) < (k.w + q.w) / 2 + 3 && Math.abs(k.y - q.y) < (k.h + q.h) / 2 + 2); taken[q.i] = !hit; if (!hit) ok.push(q); }
  c.save(); c.textBaseline = 'middle'; c.textAlign = 'left'; for (const q of ok.reverse()) { const e = back((age - (q.i % 13) * .07 - q.l.F.f * .1) / .4); if (e <= .01) continue; c.save(); c.globalAlpha = alpha; c.translate(q.x, q.y); c.scale(e, e); c.shadowColor = 'rgba(30,20,60,.35)'; c.shadowBlur = size * .5; c.shadowOffsetY = size * .15; c.fillStyle = '#fffdf6'; c.beginPath(); c.roundRect(-q.w / 2, -q.h / 2, q.w, q.h, q.h / 2); c.fill(); c.shadowColor = 'transparent'; c.fillStyle = q.l.color; c.beginPath(); c.arc(-q.w / 2 + q.h * .5, 0, size * .38, 0, 7); c.fill(); c.fillStyle = '#2b2650'; c.fillText(q.l.text, -q.w / 2 + size * 1.42, size * .05); c.restore(); } c.restore();
}

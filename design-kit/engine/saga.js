// 진중한 콘솔 RPG 오프닝. 52초, 여섯 컷.
// 카메라 원칙: 한 컷에 한 가지 의도, 움직임에는 이유(인물·층·빛), 컷마다 앞을 스치는 물체 하나, 끝은 멈춘 화면.
import * as T from 'three';
import { World } from './world.js';
import { LIGHT, applyLight, blend } from './light.js';
import { Person } from './people.js';
import { instanced } from './site.js';
import { Batch, M, rng } from './batch.js';
export const SAGA_DURATION = 52;
const clamp = (x, a = 0, b = 1) => Math.min(b, Math.max(a, x)), lerp = (a, b, t) => a + (b - a) * t, mv = (a, b, t) => a.map((v, i) => lerp(v, b[i], t));
const ease = x => { x = clamp(x); return x * x * x * (x * (x * 6 - 15) + 10); }, ss = (a, b, x) => { const t = clamp((x - a) / (b - a)); return t * t * (3 - 2 * t); };
// 크레인: 출발과 도착이 모두 느린 하나의 긴 움직임
const crane = (a, b, u, arc = [0, 0, 0]) => { const e = ease(u), k = Math.sin(e * Math.PI); return mv(a, b, e).map((v, i) => v + arc[i] * k); };
export class Saga {
  constructor(pipe, raw, overlay) {
    this.p = pipe; this.ov = overlay; this.w = new World({ ...raw, design: { ...raw.design, palette: 'heritage', trees: 'autumn' } }, pipe); this.root = new T.Group(); pipe.scene.add(this.root); this.root.add(this.w.group); this.w.use(); this.w.setGrow(1); this.site = this.w.site.root.children; this.v3 = new T.Vector3();
    this.hero = new Person(pipe.mat, { adult: true, height: 1.74, style: 'teacher', hair: 'dark', coat: '#3a4148', scarf: '#8a4a38', top: '#3a4148', bottom: '#2c2f36', shoe: '#33261e', skin: '#e8b48f' }); this.root.add(this.hero.root);
    const b = new Batch(); b.quad([-.09, 0, -.05], [-.03, .03, .07], [.10, 0, .04], [.05, .03, -.07], '#b98445', M.leaf, true); const R = rng(9); this.pt = Array.from({ length: 170 }, () => [R(), R(), R(), R(), R()]); this.leaves = instanced(b.geometry(), pipe.mat.main, this.pt.map(() => ({ x: 0, z: 0, s: 1, v: .5 })), { noShadow: true }); this.root.add(this.leaves); this.setup();
  }
  dispose() { this.p.scene.remove(this.root); this.w.dispose(); this.p.U.uReal.value = this.p.U.uMist.value = 0; this.p.look.rays = 0; }
  setup() {
    const w = this.w, { cx, cz, h, x1, x2 } = w.box, W = Math.max(44, x2 - x1), [gx, gz] = w.site.gate, [ex, ez] = w.blds[0].entrance, b = [...w.blds].sort((p, q) => q.floors.length * 100 + q.b.w - p.floors.length * 100 - p.b.w)[0], n = b.floors.length, gap = 6.2, bx = b.b.x + b.b.w / 2, bz = b.b.y + b.b.d / 2, S = b.b.y + b.b.d, E = n * b.fh + (n - 1) * gap;
    // 복도가 있는 층 중 실 종류가 많은 층
    const F = [...b.floors].sort((p, q) => new Set(q.layout.rooms.map(r => r.type)).size - new Set(p.layout.rooms.map(r => r.type)).size)[0], hall = F.layout.halls[0] || { x: 0, z: b.b.d * .4, w: b.b.w, d: 3 };
    this.A = { cx, cz, h, W, gx, gz, ex, ez, b, n, gap, bx, bz, S, E, F, hallZ: b.b.y + hall.z + hall.d / 2, side: Math.sign(ex - gx) || 1 };
  }
  // 주인공 위치: 교문에서 현관까지 광장을 돌아 걷습니다.
  hero_(t) { const { gx, gz, ex, ez } = this.A; const u = (t - 9) * 1.32, z0 = gz - 5, s = z0 - (ez + 4), a = Math.min(u, s); return { x: gx, z: z0 - a, ph: t * 6.1 }; }
  cut(t) { return t < 9 ? 0 : t < 18 ? 1 : t < 25 ? 2 : t < 35 ? 3 : t < 43 ? 4 : 5; }
  seek(t) {
    t = clamp(t, 0, SAGA_DURATION - 1e-4); this.t = t; const { p, A, w } = this, U = p.U, L = p.look, k = this.cut(t); let pos, at, fov = 32, aper = .008, focus = null, area = 80, roll = 0; U.uTime.value = t;
    const { cx, h, W, gx, gz, ex, ez, bx, S, E, gap, n } = A, H = this.hero, open = k === 3 || k === 4; H.root.visible = k === 1 || k === 2; w.setGrow(1).setExplode(open ? (k === 3 ? ease((t - 25.4) / 3.6) : 1) : 0, gap);
    if (k === 0) { // 1. 기둥 뒤에서 올라오는 크레인: 가려져 있던 학교가 드러남
      const u = t / 9; pos = crane([gx - 9.2, .55, gz + 5.2], [gx - 5.6, 8.2, gz + 12.5], u, [.6, 0, 1]); at = crane([gx - 5, 1.5, gz - 14], [lerp(gx, cx, .55), h * .62, ez], u); fov = lerp(34, 30, ease(u)); aper = lerp(.022, .005, ease(u)); focus = lerp(9, gz - ez, ease(u * 1.3));
    } else if (k === 1) { // 2. 어깨 너머 따라가기: 인물보다 0.5초 늦게 반응하고, 오른쪽 어깨에서 왼쪽 어깨로 넘어감
      const q = this.hero_(t), lag = this.hero_(t - .5), u = (t - 9) / 9, sw = lerp(1, -1, ease((t - 11.5) / 5)); H.at(q.x, q.z, Math.PI).walk(q.ph, .72); H.head.rotation.x = -.10; const br = Math.sin(q.ph * .5) * .012;
      pos = [lag.x + sw * 1.05, lerp(1.72, 1.35, ease(u)) + br, lag.z + lerp(3.0, 4.4, ease(u))]; at = [q.x + lerp(-.3, A.side * 2.6, ease((t - 12) / 5)), lerp(.7, 3.6, ease((t - 11) / 6.5)), q.z - 14]; fov = lerp(38, 42, ease(u)); aper = .016; focus = lerp(3, 16, ss(13.5, 16.5, t)); area = 55;
    } else if (k === 2) { // 3. 현관 앞 저각: 제자리에서 물러나며 당겨 찍기(돌리 줌). 인물 크기는 그대로, 건물이 다가옴
      const u = (t - 18) / 7, e = ease(u), d = lerp(4.6, 17, e), hz = ez + 9.5, hx = ex - A.side * 7.2; H.at(hx, hz, Math.PI).idle(t * .7); H.lookUp(.62 * ss(18.6, 20.5, t)); pos = [hx + lerp(.9, 1.6, e), lerp(.62, .95, e), hz + d]; at = [hx + A.side * lerp(1.3, 3.1, e), lerp(1.75, 2.35, e), hz]; fov = 2 * Math.atan(Math.tan(30 * Math.PI / 180) * 4.6 / d) * 180 / Math.PI * 1.02; aper = .006; focus = d; area = 45;
    } else if (k === 3) { // 4. 층 지도: 위에서 아래로 내려가는 승강기 시점. 층마다 잠깐 머묾
      const u = clamp((t - 27.4) / 7.2) * (n - 1), i = Math.floor(u), f = i + ease((u - i) * 1.35 - .1), fy = (n - 1 - Math.min(n - 1, f)) * (A.b.fh + gap), R = A.b.b.w; this.fl = n - Math.round(Math.min(n - 1, f)); const intro = 1 - ease((t - 25) / 3), a = lerp(.50, -.30, ease((t - 25) / 10)), r = lerp(R * .70 + 14, R * .98 + 16, intro);
      at = [bx + R * .05, lerp(fy + 1.5, h * .55, intro), A.bz + 2]; pos = [at[0] + Math.sin(a) * r, at[1] + lerp(15, 13, intro), at[2] + Math.cos(a) * r]; fov = 34; aper = .012; area = 62;
    } else if (k === 4) { // 5. 복도 원테이크: 사람 눈높이로 미끄러지며 시선이 양옆 실을 번갈아 봄
      const u = (t - 35) / 8, B = A.b.b, x = lerp(B.x + 3, B.x + B.w * .80, u * .6 + ease(u) * .4), y = .45 + (A.F.f - 1) * (A.b.fh + gap), look = Math.sin(u * Math.PI * 2.4) * 2.3 * ss(0, .12, u); pos = [x, y + 1.86, A.hallZ + Math.sin(u * 9) * .10]; at = [x + 7, y + 1.12, A.hallZ + look]; fov = 52; aper = .010; focus = 7; roll = -look * .006; area = 42; this.hx = x + 3.2;
    } else { // 6. 옥상 난간에서 뒤로 물러나 전경으로. 마지막 3초는 거의 멈춤
      const u = clamp((t - 43) / 7.4); pos = crane([ex + 6, h + 2.4, S + 5], [lerp(cx, gx, .75), h * .55 + 5, S + W * 1.02], u, [3, 7, 0]); at = crane([ex - 12, h + .6, A.bz], [cx, h * 1.02, A.bz], u); fov = lerp(40, 36, ease(u)); aper = lerp(.012, .004, ease(u));
    }
    const m = [.0016, .0032, .0010, .0008, .0022, .0012][k], c = p.cam; c.position.set(...pos); c.up.set(roll, 1, 0); const d = Math.hypot(...pos.map((v, i) => v - at[i])); c.lookAt(at[0] + (Math.sin(t * .83) + .5 * Math.sin(t * 2.1 + 1)) * d * m, at[1] + (Math.sin(t * 1.07 + 2) + .4 * Math.sin(t * 2.7)) * d * m, at[2]);
    // 가로는 2.39:1 안전 영역. 세로 화면에서는 시야를 넓힘
    c.fov = Math.min(88, 2 * Math.atan(Math.tan(fov * Math.PI / 360) * (c.aspect < 1.5 ? (1.5 / c.aspect) ** .75 : 1)) * 180 / Math.PI); c.updateProjectionMatrix(); c.updateMatrixWorld();
    applyLight(p, blend(LIGHT.dawn, LIGHT.day, k < 3 ? ss(0, 25, t) * .30 : k < 5 ? 1 : .55 - .4 * ss(43, 51, t))); if (k >= 3 && k < 5) { U.uSunDir.value.set(-.52, .62, .58).normalize(); } if (k === 2) U.uSunDir.value.set(.62, .34, .52).normalize();
    // 층 지도·복도: 주변을 어둠에 묻고 건물만 남깁니다
    const dim = k === 3 ? ss(25.4, 27.6, t) : k === 4 ? 1 : 0; for (const m of this.site) (m.userData.tint ??= new T.Vector3()).set(lerp(1, .10, dim), lerp(1, .125, dim), lerp(1, .17, dim));
    if (dim) { const D = LIGHT.night, g = (n, v) => U[n].value.lerp(this.v3.fromArray(v), dim); g('uFogCol', [.010, .015, .024]); g('uHorizon', [.085, .11, .15]); g('uZenith', [.12, .17, .24]); g('uGround', [.05, .055, .06]); g('uSunCol', [2.9, 2.1, 1.25]); U.uFog.value = lerp(U.uFog.value, k === 4 ? .010 : .0042, dim); L.exp = lerp(L.exp, .84, dim); void D; }
    U.uReal.value = 1; U.uMist.value = [.018, .012, .007, .0015, 0, .008][k]; L.rays = [.55, .5, .1, 0, 0, .6][k]; L.aper = aper; L.focus = focus ?? d; p.focusArea.c.set(at[0], open ? at[1] : 0, k === 4 ? pos[2] : at[2]); if (k === 1) p.focusArea.c.set(pos[0], 0, pos[2] - 18); p.focusArea.r = area;
    this.drift(t, !open);
    let f = 1 - ss(.2, 2.6, t); for (const x of [9, 18, 25, 35, 43]) f = Math.max(f, 1 - clamp(Math.abs(t - x) / .38)); if (t > 51.2) f = Math.max(f, 0); L.fade = ease(f); L.fadeCol = [.012, .014, .018];
  }
  drift(t, on) { this.leaves.visible = on; if (!on) return; const c = this.p.cam, d = new T.Vector3(); c.getWorldDirection(d); const B = [20, 7, 22], ox = c.position.x + d.x * 10, oz = c.position.z + d.z * 10, m = new T.Matrix4(), q = new T.Quaternion(), e = new T.Euler(), v = new T.Vector3(), s = new T.Vector3(), mod = (a, n) => ((a % n) + n) % n; this.pt.forEach((r, i) => { const x = ox + mod(r[0] * B[0] + t * (.8 + r[3] * .7) - ox, B[0]) - B[0] / 2, z = oz + mod(r[2] * B[2] + t * .3 - oz, B[2]) - B[2] / 2, y = mod(r[1] * B[1] - t * (.35 + r[3] * .3), B[1]) + .04; v.set(x, y, z); m.compose(v, q.setFromEuler(e.set(t * (.8 + r[4]), r[1] * 6 + t * .7, r[2] * 6)), s.setScalar(v.distanceTo(c.position) > 1.6 ? .8 : 0)); this.leaves.setMatrixAt(i, m); }); this.leaves.instanceMatrix.needsUpdate = true; }
  overlay(t = this.t) {
    const cv = this.ov, c = cv.getContext('2d'), W = cv.width, H = cv.height, u = Math.min(H, W * .62), bar = clamp((H - W / 2.39) / 2, 0, H * .13), k = this.cut(t), name = this.w.spec.name, A = this.A; c.clearRect(0, 0, W, H); c.fillStyle = '#030405'; c.fillRect(0, 0, W, bar); c.fillRect(0, H - bar, W, bar);
    const txt = (s, x, y, z, a, al = 'left', col = '#f1ead9', sp = 0) => { if (a <= .004) return; c.save(); c.globalAlpha = a; c.font = `700 ${z}px Batang5, serif`; c.textAlign = al; c.textBaseline = 'middle'; try { c.letterSpacing = sp + 'px'; } catch { /* 옛 브라우저 */ } c.shadowColor = 'rgba(0,0,0,.75)'; c.shadowBlur = z * .45; c.fillStyle = col; c.fillText(s, x, y); c.restore(); };
    const rule = (x, y, w, a, col = '#c8a96a') => { c.save(); c.globalAlpha = a; const g = c.createLinearGradient(x - w / 2, 0, x + w / 2, 0); g.addColorStop(0, 'transparent'); g.addColorStop(.5, col); g.addColorStop(1, 'transparent'); c.fillStyle = g; c.fillRect(x - w / 2, y, w, Math.max(1, H / 720)); c.restore(); };
    const io = (a, b, f = .9) => ss(a, a + f, t) * (1 - ss(b - f, b, t)), px = Math.max(W * .055, 16), base = (bar > u * .075 ? H - bar / 2 : H - bar - u * .09) - u * .035;
    { const a = io(3.4, 8.7), s = lerp(.10, .04, ss(3.4, 7, t)) * u * .09; txt(name, W / 2, H * .47, u * .096, a, 'center', '#f6efdf', s + u * .012); rule(W / 2, H * .47 + u * .075, W * .42 * ss(3.6, 6, t), a); txt('동틀 무렵', W / 2, H * .47 + u * .125, u * .036, io(4.4, 8.7), 'center', '#efdcae', u * .008); }
    txt('아무도 없는 길에도, 매일의 발소리가 남아 있다.', W / 2, base + u * .035, u * .037, io(10.4, 14.6), 'center'); txt('이 학교를 처음 걷는 사람에게', W / 2, base + u * .035, u * .037, io(19.4, 22), 'center'); txt('필요한 것은, 한 장의 지도.', W / 2, base + u * .035, u * .037, io(22, 24.8, .6), 'center');
    if (k === 3) { const a = io(26.2, 34.8, .7) * .8; for (const [x, d] of [[0, 1], [W, -1]]) { const g = c.createLinearGradient(x, 0, x + d * W * .27, 0); g.addColorStop(0, `rgba(4,7,11,${a})`); g.addColorStop(1, 'rgba(4,7,11,0)'); c.fillStyle = g; c.fillRect(d > 0 ? 0 : W * .73, bar, W * .27, H - bar * 2); } }
    if (k === 3) { // 층 목록. 지금 카메라가 머무는 층이 커짐
      const a = io(26.6, 34.8, .7), fs = [...A.b.floors].reverse(); fs.forEach((F, i) => { const on = F.f === this.fl, y = H * .5 + (i - (fs.length - 1) / 2) * u * .105, x = px + (on ? u * .03 : 0); if (fs.length > 7 && Math.abs(F.f - this.fl) > 3) return; txt(`${F.f}층`, x, y, u * (on ? .062 : .036), a * (on ? 1 : .55), 'left', on ? '#f6efdf' : '#cfc6b2'); if (on) { rule(x + u * .16, y + u * .046, u * .36, a); txt(`${F.layout.rooms.length}실`, x + u * .155, y + u * .006, u * .032, a, 'left', '#d9b56c'); } });
      const cur = A.b.floors.find(F => F.f === this.fl); if (cur && W > H) cur.layout.rooms.forEach((r, i) => txt(r.name, W - px, H * .5 + (i - (cur.layout.rooms.length - 1) / 2) * u * .05, u * .029, a * .92, 'right', '#e8dfca')); }
    if (k === 4) { // 지나가는 실 이름: 두 줄(양옆)
      const a = io(35.4, 42.8, .5), near = A.F.layout.rooms.filter(r => this.hx - A.b.b.x >= r.x && this.hx - A.b.b.x < r.x + r.w).sort((p, q) => p.z - q.z), y = bar + u * .12; txt(`${A.b.b.name} ${A.F.f}층`, px, y, u * .032, a, 'left', '#d9b56c'); const s = near.map(r => r.name).join('  ·  ') || '복도'; if (s !== this.last) { this.lastAt = this.last === undefined ? t - 1 : t; this.last = s; } if (t < this.lastAt || t - this.lastAt > 9) this.lastAt = t - 1; txt(s, px + (1 - ss(0, .5, t - this.lastAt)) * u * .03, y + u * .062, u * .058, a * clamp((t - this.lastAt) / .35, .0, 1)); rule(px + u * .3, y + u * .105, u * .6, a); }
    if (t > 46.8) { const a = ss(46.8, 48.6, t), y = bar + (H - bar * 2) * .25; txt('CAMPUSVIEW', W / 2, y, u * .112, a, 'center', '#f6efdf', lerp(u * .034, u * .020, ss(46.8, 51, t))); rule(W / 2, y + u * .08, W * .46 * ss(47, 50, t), a); txt('우리 학교의 지도', W / 2, y + u * .128, u * .04, ss(48, 49.6, t), 'center', '#efdcae', u * .008); }
  }
}
// 느린 현악·피아노·종. 모두 계산으로 만든 소리입니다.
export function renderSaga(rate = 32000) {
  const dur = SAGA_DURATION, N = rate * (dur + 3), L = new Float32Array(N), R = new Float32Array(N), S = new Float32Array(N), TAU = 6.283185, hz = m => 440 * 2 ** ((m - 69) / 12); let sd = 3; const rnd = () => (sd = sd * 16807 % 2147483647) / 1073741823 - 1;
  const add = (t, len, g, pan, send, fn) => { const o = Math.floor(t * rate), n = Math.min(Math.floor(len * rate), N - o), a = Math.cos((pan + 1) * .785) * g, b = Math.sin((pan + 1) * .785) * g; for (let i = 0; i < n; i++) { const v = fn(i / rate); L[o + i] += v * a; R[o + i] += v * b; S[o + i] += v * g * send; } };
  const string = (t, m, len, g, pan) => { const f = hz(m); let lp = 0; const p = [rnd(), rnd(), rnd()]; add(t, len + 1.6, g, pan, .8, x => { let v = 0; for (let k = 0; k < 3; k++) { const q = f * x * (1 + (k - 1) * .0022) + .0016 * Math.sin(TAU * 5 * x + k) * 3 + p[k]; v += 2 * (q - Math.floor(q)) - 1; } const e = Math.min(1, x / 1.3) * (x > len ? Math.max(0, 1 - (x - len) / 1.6) : 1); lp += (v / 3 - lp) * (.05 + .07 * e); return lp * e; }); };
  const piano = (t, m, g = .2, pan = 0) => { const f = hz(m); add(t, 4, g, pan, .7, x => { let v = 0; for (let k = 1; k < 7; k++) v += Math.sin(TAU * f * k * Math.sqrt(1 + .0004 * k * k) * x) * Math.exp(-x * (.9 + k * .75)) / k ** 1.35; return v * Math.min(1, x * 350); }); };
  const drum = (t, g) => add(t, 2.4, g, 0, .7, x => Math.sin(TAU * (41 * x + 5 * (1 - Math.exp(-x * 18)))) * Math.exp(-x * 2.6)); const wind = (t, len, g) => { let a = 0, b = 0; add(t, len, g, 0, .4, x => { a += (rnd() - a) * (.02 + .012 * Math.sin(x * .9)); b += (a - b) * .2; return b * Math.sin(Math.PI * x / len) * 5; }); };
  // 4초마다 화음: D단조에서 F장조로 풀림
  const CH = [[38, 57, 62, 65], [34, 58, 62, 65], [41, 57, 60, 65], [36, 55, 60, 64], [38, 57, 62, 65], [34, 58, 62, 65], [43, 58, 62, 67], [45, 57, 61, 64], [34, 58, 62, 65], [41, 57, 60, 69], [36, 55, 64, 67], [34, 58, 65, 70], [41, 57, 65, 72]];
  const mel = [[3.5, 69], [5, 74], [6, 72], [7, 69], [9, 70], [10.5, 74], [12, 72], [13.5, 69], [15, 67], [17, 69], [18.5, 74], [20, 77], [22, 76], [23, 74], [24.5, 70], [26, 74], [28, 73], [30, 69], [32, 70], [33, 74], [34, 77], [36, 81], [38, 79], [39, 77], [40, 76], [42, 72], [44, 74], [45, 77], [46, 82], [48, 81], [49.5, 77]];
  wind(0, 20, .09); wind(40, 13, .06); CH.forEach((c, i) => { const t = i * 4, g = i < 2 ? .10 : i < 6 ? .15 : i < 8 ? .19 : .23; c.forEach((m, k) => string(t, m, 3.9, k ? g * .8 : g * 1.3, (k - 1.5) * .4)); if (i > 6) string(t, c[3] + 12, 3.9, g * .45, .5); [0, 1, 2, 3, 2, 1, 2, 3].forEach((n, k) => { if (i > 1) piano(t + k * .5, c[n] + (n ? 12 : 12), .055, (k % 3 - 1) * .4); }); }); for (const [t, m] of mel) piano(t, m, .17, .1); [2.6, 9, 18, 25, 29, 33, 35, 39, 43, 46.8].forEach((t, i) => drum(t, i < 3 ? .35 : .5));
  const wet = new Float32Array(N); for (const [d, g] of [[.0397, .87], [.0471, .86], [.0533, .85], [.0617, .84]]) { const D = Math.floor(d * rate), b = new Float32Array(D); let k = 0, lp = 0; for (let i = 0; i < N; i++) { const v = b[k]; lp += (v - lp) * .4; b[k] = S[i] + lp * g; k = (k + 1) % D; wet[i] += v * .22; } }
  const lag = Math.floor(.017 * rate); for (let i = 0; i < N; i++) { const e = clamp((dur + 3 - i / rate) / 3); L[i] = Math.tanh((L[i] + wet[i] * .5) * 1.1) * e; R[i] = Math.tanh((R[i] + (wet[i - lag] || 0) * .5) * 1.1) * e; } return [L, R];
}

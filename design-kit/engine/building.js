// 배치 결과(layout.js) → 건물 입체. 한국 학교 건물의 요소(붉은 벽돌, 창대, 필로티 현관, 초록 옥상 방수, 시계)를 코드로만 만듭니다.
import * as T from 'three';
import { Batch, M, mix, rng } from './batch.js';
import { FH, TYPE_COLOR } from './layout.js';
import { PALETTES } from './spec.js';
import { furnish } from './furniture.js';
import { bind } from './shaders.js';

export const PLINTH = .45, SILL = .95, HEAD = 2.95;
const matOf = { brick: M.brick, panel: M.panel, plaster: M.paint };

// 고른 실의 온전한 벽 세 면(가까운 쪽은 비움)과 문. 정면에서 방 안을 볼 때만 만들어 붙입니다. 문은 배치에 있는 자리 그대로입니다.
// 창가 쪽에서 복도 쪽을 봅니다. 그쪽이 건물 바깥이라 다른 실이 앞을 가리지 않습니다.
export const roomFront = l => l.r.door === 's' || l.r.door !== 'n' && l.r.z < 1 ? -1 : 1;
export function roomShell(l, design, mats) {
  const { r, F } = l, pal = PALETTES[design.palette], q = new Batch(), front = roomFront(l), h = Math.min(F.fh - .5, r.type === 'gym' ? 5 : 3), t = .2, c = mix(pal.wall2, '#ffffff', .45), rail = mix(TYPE_COLOR[r.type], '#6b4a2f', .45), z = front > 0 ? r.z : r.z + r.d, door = r.door === 's' || r.door === 'n', dw = Math.min(1.1, r.w * .3), dx = r.x + r.w - .3 - dw / 2, dh = 2.15;
  const back = (x0, x1, y, k) => { if (x1 - x0 > .02) q.box((x0 + x1) / 2, y, z, x1 - x0, k, t, c, M.paint, .02); }, a = r.x - t / 2, b = r.x + r.w + t / 2;
  q.when(0); if (door) { back(a, dx - dw / 2, .02, h); back(dx + dw / 2, b, .02, h); back(dx - dw / 2, dx + dw / 2, dh, h - dh + .02); q.box(dx, .04, z, dw - .06, dh - .06, .1, mix(TYPE_COLOR[r.type], '#8a4b22', .35), M.satin, .03).box(dx - dw * .32, 1, z + front * .08, .05, .2, .06, '#e8e2d4', M.metal, .01); } else back(a, b, .02, h);
  for (const x of [r.x, r.x + r.w]) q.box(x, .02, r.z + r.d / 2, t, h, r.d, c, M.paint, .02);
  const f = z + front * (t / 2 + .015), end = door ? dx - dw / 2 - .05 : r.x + r.w - t / 2; q.box((r.x + end) / 2, .06, f, end - r.x, .14, .03, rail, M.satin, .005); // 걸레받이
  if (r.type === 'class' && end - r.x > 4) q.box((r.x + end) / 2, 1.15, f, Math.min(3.6, (end - r.x) * .5), 1.1, .04, '#b98a55', M.wood, .01).box((r.x + end) / 2, 1.22, f + front * .02, Math.min(3.6, (end - r.x) * .5) - .14, .96, .03, '#4e7a5e', M.paint, .005);
  const m = bind(new T.Mesh(q.geometry(), mats.main)); m.userData.kind = 'room'; m.userData.grow = 0; F.group.add(m); return m;
}
export function buildBuilding(b, spec, mats) {
  const pal = PALETTES[spec.design.palette], R = rng(spec.name + b.id), gym = b.kind === 'gym', fh = gym && b.fs.length === 1 ? 8.6 : FH;
  const root = new T.Group(); root.position.set(b.x, PLINTH, b.y);
  const wall = b.facade === 'brick' ? pal.wall : b.facade === 'panel' ? pal.wall2 : mix(pal.wall2, pal.wall, .6), wm = matOf[b.facade];
  const top = b.fs.length, W = b.w, D = b.d, ex = W * b.entrance / 100, nb = Math.max(2, Math.round(W / 4)), bw = W / nb, eb = gym ? -1 : Math.min(nb - 2, Math.max(0, Math.round(ex / bw - 1)));
  const out = { b, root, floors: [], fh, height: top * fh + PLINTH, rooms3d: 0, entrance: [b.x + (gym ? W / 2 : (eb + 1) * bw), b.y + D] };
  const mesh = (batch, parent, kind) => { if (!batch.i.length) return null; const m = bind(new T.Mesh(batch.geometry(), mats.main)); m.userData.kind = kind; parent.add(m); return m; };

  // 바깥벽 한 칸. put(u, y, out, 폭, 높이, 두께)로 어느 면이든 같은 코드로 만듭니다.
  const side = (batch, s) => {
    const L = s === 's' || s === 'n' ? W : D;
    const xf = (u, o) => s === 's' ? [u, D + o] : s === 'n' ? [W - u, -o] : s === 'e' ? [W + o, D - u] : [-o, u];
    const put = (u, y, o, w, h, t, c, m, r) => { const [x, z] = xf(u, o); s === 's' || s === 'n' ? batch.box(x, y, z, w, h, t, c, m, r) : batch.box(x, y, z, t, h, w, c, m, r); };
    const ball = (u, y, o, r, c, m, k = .3) => { const [x, z] = xf(u, o); s === 's' || s === 'n' ? batch.ball(x, y, z, r, c, m, 1, k, 24) : batch.at(new T.Matrix4().makeRotationY(Math.PI / 2).setPosition(x, y, z)).ball(0, 0, 0, r, c, m, 1, k, 24).at(); };
    return { L, put, ball, xf };
  };
  const ds = i => .1 + .55 * i, accent = (f, i) => pal.a[(f + i) % pal.a.length];

  for (const fl of b.floors) {
    const f = fl.f, low = f < 0, y0 = low ? f * FH : (f - 1) * fh, g = new T.Group(); g.position.y = y0; root.add(g);
    const base = new Batch(), shell = new Batch(), furn = new Batch();
    // 바닥판과 실
    base.when(0).box(W / 2, -.34, D / 2, W + .36, .34, D + .36, pal.band, M.paint, .08);
    const cells = [...fl.halls, ...fl.cores, ...fl.rooms];
    cells.forEach((r, i) => {
      base.when(.1 + .4 * (r.x / W));
      const isRoom = fl.rooms.includes(r), c = isRoom ? mix(TYPE_COLOR[r.type], '#ffffff', .12) : r.type === 'corridor' ? '#e9dcc3' : r.type === 'restroom' ? '#bfe3ea' : '#cfd4da';
      base.box(r.x + r.w / 2, 0, r.z + r.d / 2, r.w - .1, .06, r.d - .1, c, r.type === 'gym' ? [.28, 0, 3, 0] : isRoom && r.type !== 'computer' && r.type !== 'health' ? [.38, 0, 3, 0] : [.3, 0, 2, 0], .02);
      if (isRoom) out.rooms3d++;
      // 칸막이(허리 높이): 실의 복도 쪽(문 자리 비움)과 오른쪽 면
      if (r.type === 'corridor' || r.type === 'gym') return;
      const pw = mix(pal.wall2, '#ffffff', .3), ph = 1.25, t = .14;
      if (r.x + r.w < W - .3) base.box(r.x + r.w, .02, r.z + r.d / 2, t, ph, r.d, pw, M.paint, .04);
      if (r.door === 's' || r.door === 'n') {
        const z = r.door === 's' ? r.z + r.d : r.z, dw = Math.min(1.1, r.w * .3); if (z < .3 || z > D - .3) return;
        base.box(r.x + (r.w - dw) / 2 - .15, .02, z, r.w - dw - .3, ph, t, pw, M.paint, .04); base.box(r.x + r.w - .07, .02, z, .3, ph, t, pw, M.paint, .04);
        if (isRoom) base.box(r.x + r.w - .3 - dw / 2, .02, z, dw - .1, ph + .55, .08, mix(TYPE_COLOR[r.type], '#8a4b22', .25), M.satin, .03);
      } else if (r.door === 'w') base.box(r.x, .02, r.z + r.d / 2 + .5, t, ph, r.d - 1.2, pw, M.paint, .04);
    });
    // 바깥벽
    for (const s of ['s', 'n', 'e', 'w']) {
      const lo = side(base, s), hi = side(shell, s), L = lo.L, long = s === 's' || s === 'n';
      if (low) { // 지하층: 창 없는 콘크리트 벽
        base.when(.1); shell.when(.1); lo.put(L / 2, 0, -.14, L, 1.3, .34, '#b9b6ae', M.stone); hi.put(L / 2, 1.3, -.14, L, FH - 1.64, .34, '#b9b6ae', M.stone); continue; }
      if (gym) { gymWall(s, lo, hi, L, f, base, shell); continue; }
      const n = long ? nb : Math.max(1, Math.round(L / 5)), w = L / n;
      const link = spec.connections.filter(c => c.fs.includes(f) && ((s === 'e' && c.dir === 'x' && Math.abs(c.x - b.x - W) < .1) || (s === 'w' && c.dir === 'x' && Math.abs(c.x + c.w - b.x) < .1) || (s === 's' && c.dir === 'z' && Math.abs(c.y - b.y - D) < .1) || (s === 'n' && c.dir === 'z' && Math.abs(c.y + c.d - b.y) < .1)));
      const uOf = c => s === 's' ? c.x + c.w / 2 - b.x : s === 'n' ? W - (c.x + c.w / 2 - b.x) : s === 'e' ? D - (c.y + c.d / 2 - b.y) : c.y + c.d / 2 - b.y;
      for (let i = 0; i < n; i++) {
        const u = (i + .5) * w, o = -.14, dl = ds(i / n); base.when(dl * .7); shell.when(dl);
        const door = s === 's' && f === 1 && (i === eb || i === eb + 1), lk = link.some(c => Math.abs(uOf(c) - u) < w / 2 + 1.2);
        const z = s === 's' || s === 'w' ? u : L - u, core = s === 'n' && fl.cores.find(c => c.z < .1 && W - u >= c.x && W - u < c.x + c.w);
        if (door) { entranceBay(i - eb, hi, shell); continue; }
        if (lk) { hi.put(u, HEAD, o, w, fh - HEAD, .34, wall, wm); continue; }
        // 옆면은 가운데만 세로창, 나머지는 막힌 벽(학교 건물 특유의 옆면)
        const mid = (n - 1) / 2, solid = !long && Math.abs(i - mid) > .6 && L > 9;
        const ground = f === 1 && b.facade !== 'brick', wc = ground ? mix(pal.wall, pal.trim, .08) : wall, wmm = ground ? M.tile : wm;
        lo.put(u, 0, o, w, solid ? 1.3 : SILL, .34, wc, wmm);
        if (solid) { hi.put(u, 1.3, o, w, fh - 1.3, .34, wc, wmm); continue; }
        hi.put(u, HEAD, o, w, fh - HEAD, .34, wc, wmm);
        const stair = core && core.type === 'stairs', ww = w * (long ? .80 : .62), jw = (w - ww) / 2, y0 = SILL, h = HEAD - SILL;
        for (const k of [-1, 1]) hi.put(u + k * (ww + jw) / 2, y0, o, jw + .02, h, .34, long && !stair && (i + f) % 4 === 0 ? accent(f, i) : wc, long && !stair && (i + f) % 4 === 0 ? M.satin : wmm);
        windowUnit(hi, u, y0, ww, h, stair ? accent(0, 1) : pal.frame, long ? 4 : 2, R);
        lo.put(u, SILL - .06, .1, ww + .25, .1, .24, pal.band, M.satin, .03);
        if (s === 's' && f > 1 && (i === eb || i === eb + 1)) { // 현관 위 색 액자: 층마다 이어져 정면의 얼굴이 됩니다
          const k = i === eb ? -1 : 1; hi.put(u + k * w / 2, -.36, .34, .42, fh + .02, 1.05, pal.a[0], M.satin, .1); hi.put(u, HEAD - .02, .2, w - .3, .34, .5, pal.a[f % 2 ? 2 : 1], M.satin, .06);
        } else if (s === 's' && (i + f * 2) % 5 === 0) hi.put(u, HEAD - .02, .32, ww + .2, .1, .75, accent(f, i + 1), M.satin, .04); // 색 차양
        if (s === 'n' && !stair && i % 3 === 1) { hi.put(u + ww * .2, .1, .42, .95, .8, .42, '#eef0ee', M.satin, .08); hi.put(u + ww * .2 - .12, .24, .64, .5, .5, .03, '#5c6670', M.satin, .01); } // 실외기
      }
      // 층 사이 흰 띠와 기둥
      shell.when(.72); hi.put(L / 2, fh - .42, .06, L + .42, .26, .3, pal.band, M.paint, .06);
      if (long) for (let i = 0; i <= n; i += 2) { if (s === 's' && f === 1 && i > eb && i < eb + 2) continue; shell.when(ds(i / n)); hi.put(Math.min(L - .12, Math.max(.12, i * w)), 0, .1, .34, fh - .36, .34, pal.band, M.paint, .07); }
      // 옆면 큰 그림: 층마다 다른 색 띠가 이어져 무지개가 됩니다
      if (!long && L > 9) { shell.when(.8); pal.a.forEach((c, k) => { const v = L * (.10 + k * .055); hi.put(s === 'w' ? L - v : v, 0, .06, L * .038, fh - (f === top ? 1.2 + k * .5 : .02), .1, c, M.satin, .04); }); }
    }
    if (!gym || low) for (const c of fl.cores) stairsAndCo(base.when(.4), c, low ? FH : fh, f < top);
    for (const r of fl.rooms) if (!/주차|기계실|전기실|보일러|발전기|창고|문서고|로비|무대|탈의|준비|기구|확인 필요/.test(r.name)) furnish(furn, r, rng(b.id + f + r.name + r.x), pal);
    const F = { f, group: g, base: mesh(base, g, 'base'), shell: mesh(shell, g, 'shell'), furn: mesh(furn, g, 'furn'), y: y0, fh: low ? FH : fh, layout: fl };
    if (F.furn) F.furn.userData.grow = 0;
    out.floors.push(F);
  }

  // 지붕
  const roof = new Batch(), rg = new T.Group(); rg.position.y = top * fh; root.add(rg);
  if (gym) barrel(roof); else flatRoof(roof);
  out.roof = { group: rg, mesh: mesh(roof, rg, 'roof'), y: top * fh };
  // 기단과 현관 계단은 층이 올라가도 땅에 남습니다.
  const foot = new Batch(); foot.when(0).box(W / 2, -PLINTH, D / 2, W + .8, PLINTH - .3, D + .8, '#cfc3b2', M.stone, .06);
  const e = out.entrance[0] - b.x; for (let k = 0; k < 3; k++) foot.when(.2 + k * .1).box(e, -PLINTH, D + (gym ? 1.1 : 2.2) - k * .0 + (2 - k) * .36, (gym ? 5 : bw * 2 + 1.2) + (2 - k) * .7, .15 * (k + 1), (gym ? 2.4 : 4.6) + (2 - k) * .1, '#e4dacb', M.stone, .04);
  out.foot = mesh(foot, root, 'foot'); return out;

  function windowUnit(q, u, y, w, h, fc, n, R2) {
    q.put(u, y, -.2, w, h, .06, '#ffffff', M.glass, .01);
    const t = .075; q.put(u, y, -.06, w, t, .16, fc, M.satin, .02); q.put(u, y + h - t, -.06, w, t, .16, fc, M.satin, .02);
    for (let k = 0; k <= n; k++) q.put(u - w / 2 + t / 2 + (w - t) * k / n, y, -.06, k === 0 || k === n ? t : .05, h, .16, fc, M.satin, .02);
    q.put(u, y + h * .68, -.07, w, .05, .13, fc, M.satin, .015);
  }
  function entranceBay(k, hi, shell) {
    const c = (eb + 1) * bw, F = pal.frame;
    if (k) return; // 두 칸을 한 번에 만듭니다
    const ww = bw * 2; shell.when(.3);
    hi.put(c, HEAD, -.14, ww, fh - HEAD, .34, wall, wm);
    for (let i = 0; i < 4; i++) { const x = c - ww / 2 + ww * (i + .5) / 4; hi.put(x, .04, -.2, ww / 4 - .1, HEAD - .04, .06, '#ffffff', M.glass, .01); hi.put(x - ww / 8, 0, -.08, .12, HEAD, .2, F, M.satin, .03); hi.put(x + (i % 2 ? -1 : 1) * (ww / 8 - .28), .95, .08, .05, .8, .06, '#d8b25a', M.metal, .02); }
    hi.put(c + ww / 2, 0, -.08, .12, HEAD, .2, F, M.satin, .03); hi.put(c, 2.25, -.07, ww, .09, .18, F, M.satin, .02);
    // 캐노피: 색 테두리 지붕 + 둥근 기둥
    shell.when(.55); const cw = ww + 1.6, cd = 4.2;
    shell.box(c, HEAD + .12, D + cd / 2, cw, .42, cd, pal.a[0], M.satin, .16); shell.box(c, HEAD + .03, D + cd / 2, cw - .3, .12, cd - .3, '#fffaf0', M.paint, .04);
    shell.box(c, HEAD + .5, D + cd / 2, cw - .35, .06, cd - .35, mix(pal.a[0], '#ffffff', .35), M.paint, .02);
    for (const s of [-1, 1]) { shell.when(.4).cyl(c + s * (cw / 2 - .55), -.1, D + cd - .55, .24, HEAD + .2, '#fffaf0', M.satin, 18); shell.cyl(c + s * (cw / 2 - .55), -.1, D + cd - .55, .32, .5, pal.a[1], M.satin, 18); }
    for (let i = -1; i <= 1; i++) shell.when(.7).cyl(c + i * ww * .3, HEAD - .02, D + cd / 2, .2, .07, '#ffe9b8', M.lamp, 14);
    for (const s of [-1, 1]) planter(shell.when(.8), c + s * (cw / 2 + .5), -.45, D + 1.2, pal.a[2]);
  }
  function flatRoof(q) {
    q.when(0).box(W / 2, -.34, D / 2, W + .36, .34, D + .36, pal.band, M.paint, .08); q.box(W / 2, 0, D / 2, W - .3, .08, D - .3, b.roof === 'garden' ? '#8fc36c' : pal.roof, b.roof === 'garden' ? M.stone : M.tile, .02);
    const h = 1.0, t = .3;
    for (const [x, z, w, d] of [[W / 2, D + .02, W + .4, t], [W / 2, -.02, W + .4, t], [-.02, D / 2, t, D + .4], [W + .02, D / 2, t, D + .4]]) { q.when(.1).box(x, 0, z, w, h, d, wall, wm, .05); q.when(.2).box(x, h, z, w + .14, .14, d + .16, pal.band, M.paint, .05); }
    // 옥탑 계단실
    const st = b.floors[top - 1].cores.filter(c => c.type === 'stairs');
    st.forEach((c, i) => { const cx = Math.min(W - 2.6, Math.max(2.6, c.x + c.w / 2)), cz = Math.min(D - 2.6, Math.max(2.6, c.z + c.d / 2)); q.when(.3 + i * .1).box(cx, 0, cz, 4.4, 2.8, 4.2, pal.wall2, M.panel, .08).box(cx, 2.8, cz, 4.9, .24, 4.7, pal.a[i % 3], M.satin, .08).box(cx, .1, cz + 2.12, 1.1, 2.1, .1, pal.a[1], M.satin, .03); });
    const free = [6.5, W - 6.5], len = free[1] - free[0];
    if (b.roof === 'solar' && len > 8) {
      const n = Math.floor(len * .56 / 2.3);
      for (let r = 0; r < (D > 13 ? 2 : 1); r++) for (let i = 0; i < n; i++) { const x = free[0] + 1.6 + i * 2.3, z = D * (D > 13 ? .36 + r * .32 : .5); q.when(.35 + .5 * i / n).at(new T.Matrix4().makeRotationX(.42).setPosition(x, .55, z)); q.piv = [x, 0, z]; q.box(0, 0, 0, 2.16, .08, 2.7, '#15306a', M.solar, .03); q.at().box(x, 0, z - .8, .1, 1, .1, '#cfd6dd', M.metal, .02); q.box(x, 0, z + .9, .1, .3, .1, '#cfd6dd', M.metal, .02); q.piv = null; }
    }
    if (len > 8) { // 물탱크와 실외기
      const x = free[1] - 2, z = D * .5; q.when(.6).box(x, 0, z, 2.8, .3, 2.8, '#d8d2c6', M.stone, .05).cyl(x, .3, z, 1.15, 1.7, '#f6d365', M.satin, 24).lathe(x, 2, z, [[1.2, 0], [1.15, .12], [.7, .38], [.2, .48], [0, .5]], '#eabf3f', M.satin, 24);
      for (let i = 0; i < 3; i++) q.when(.7 + i * .06).box(x - 4.4 - i * 1.7, 0, z - 1.4, 1.3, 1.25, 1.1, '#eef1f0', M.satin, .1).cyl(x - 4.4 - i * 1.7, 1.24, z - 1.4, .42, .06, '#56616b', M.satin, 18);
    }
    if (b.roof === 'garden') for (let i = 0; i < W / 3; i++) { const x = 2 + R() * (W - 4), z = 1.6 + R() * (D - 3.2); if (st.some(c => Math.abs(c.x + c.w / 2 - x) < 4 && Math.abs(c.z + c.d / 2 - z) < 4)) continue; q.when(.3 + R() * .5).box(x, 0, z, 1.8, .42, 1, '#b98652', M.wood, .05); for (let k = 0; k < 4; k++) q.ball(x - .6 + k * .4, .55, z + (R() - .5) * .3, .3, mix('#5fae5b', '#a3d468', R()), M.leaf, .85, 1, 10); }
    // 정면 큰 액자(현관 위 색 테두리)와 시계
    const c = (eb + 1) * bw;
    if (b.clock) { q.when(.5).box(c, -.36, D + .36, bw * 2 + .42, 3.5, 1.08, pal.a[0], M.satin, .2); clock(q.when(.75), c, 1.55, D + .92, 1.2); }
    if (b.clock && top > 1) for (const f of b.floors.slice(1)) void f;
  }
  function clock(q, x, y, z, r) {
    const rot = new T.Matrix4().makeRotationX(Math.PI / 2).setPosition(x, y, z); q.piv = [x, y - r, z];
    q.at(rot).cyl(0, 0, 0, r, .16, '#ffffff', M.satin, 32).cyl(0, .1, 0, r * .88, .08, '#fff8e8', M.satin, 32); q.at();
    for (let i = 0; i < 12; i++) { const a = i * Math.PI / 6; q.box(x + Math.sin(a) * r * .72, y + Math.cos(a) * r * .72 - .05, z + .2, .08, .1, .04, '#3a3f58', M.satin, .02); }
    const hand = (a, l, w) => q.at(new T.Matrix4().makeRotationZ(-a).setPosition(x, y, z + .23)).box(0, 0, 0, w, l, .04, '#3a3f58', M.satin, .02).at(); hand(4.36, r * .5, .1); hand(1.05, r * .7, .07); q.ball(x, y, z + .25, .09, pal.a[2], M.gloss); q.piv = null;
  }
  function gymWall(s, lo, hi, L, f, base, shell) {
    const n = Math.max(3, Math.round(L / 4)), w = L / n, long = s === 's' || s === 'n';
    for (let i = 0; i < n; i++) {
      const u = (i + .5) * w, dl = ds(i / n), gate = s === 's' && (i === Math.floor(n / 2) || (n % 2 === 0 && i === n / 2 - 1)); base.when(dl * .7); shell.when(dl);
      if (gate) { for (const k of [-.25, .25]) { hi.put(u + k * w, .04, -.18, w * .46, 2.7, .08, '#ffffff', M.glass, .01); hi.put(u + k * w, 1.2, -.08, w * .46, .08, .12, pal.a[0], M.satin, .02); } hi.put(u, 2.74, -.14, w, fh - 2.74, .34, wall, wm); hi.put(u, 2.85, 1.1, w + .4, .28, 2.4, pal.a[0], M.satin, .1); continue; }
      lo.put(u, 0, -.14, w, 1.25, .34, pal.wall, M.brick); hi.put(u, 1.25, -.14, w, 3.6, .34, wall, wm);
      if (s === 'e' && b.floors[0].rooms.length > 1) { hi.put(u, 1.5, .02, w * .5, 1.3, .1, '#ffffff', M.glass, .01); }
      windowUnit(hi, u, 4.85, w * .84, 1.9, pal.frame, 3, R); for (const k of [-1, 1]) hi.put(u + k * w * .46, 4.85, -.14, w * .09, 1.9, .34, wall, wm); hi.put(u, 6.75, -.14, w, fh - 6.75, .34, wall, wm);
      hi.put(i * w, 0, .16, .42, fh, .5, long ? pal.a[(i + 1) % 3] : pal.band, M.satin, .1);
    }
    hi.put(L / 2, fh - .3, .1, L + .5, .3, .5, pal.band, M.paint, .08);
  }
  function barrel(q) {
    const rise = Math.min(4, W * .13), N = 22, P = t => { const a = (t - .5) * 2; return [W / 2 + a * (W / 2 + .7), rise * (1 - a * a) + .05]; }, mc = mix(pal.a[1], '#ffffff', .12);
    for (let i = 0; i < N; i++) {
      const [x0, y0] = P(i / N), [x1, y1] = P((i + 1) / N); q.when(.05 + .7 * i / N); q.piv = [(x0 + x1) / 2, 0, D / 2];
      q.quad([x0, y0, D + .8], [x1, y1, D + .8], [x1, y1, -.8], [x0, y0, -.8], i % 2 ? mc : mix(mc, '#ffffff', .2), M.satin, true);
      const L = Math.hypot(x1 - x0, y1 - y0), a = Math.atan2(y1 - y0, x1 - x0); q.at(new T.Matrix4().makeRotationZ(a).setPosition(x0, y0, D / 2)).box(0, 0, 0, .1, .1, D + 1.6, pal.band, M.satin, .03).at();
      for (const z of [D + .8, -.8]) { q.at(new T.Matrix4().makeRotationZ(a).setPosition((x0 + x1) / 2, (y0 + y1) / 2 - .1, z)).box(0, 0, 0, L + .06, .26, .2, pal.band, M.satin, .05).at(); }
      for (const z of [D, 0]) q.quad([x0, 0, z], [x1, 0, z], [x1, y1, z], [x0, y0, z], pal.wall2, M.panel, true);
      q.piv = null;
    }
    q.when(.85); for (const [k, r] of [[0, 1.05], [1, .72], [2, .4]]) q.ball(W / 2, rise * .45, D + .12, r, k === 1 ? '#ffffff' : pal.a[k ? 2 : 0], M.satin, 1, .16, 28);
  }
}
export function planter(q, x, y, z, c) { q.lathe(x, y, z, [[0, 0], [.34, 0], [.46, .62], [.5, .7], [.42, .72], [0, .66]], c, M.satin, 18); for (let i = 0; i < 7; i++) { const a = i * 2.4; q.ball(x + Math.cos(a) * .22 * (i > 0), y + .92 + (i % 3) * .14, z + Math.sin(a) * .22 * (i > 0), .26, mix('#4f9c4c', '#9cce5e', (i % 4) / 4), M.leaf, 1, 1, 10); } }
function stairsAndCo(q, c, fh, more) {
  if (c.type === 'stairs') { const n = 9, w = c.w / 2 - .25, L = Math.min(c.d - 1.6, 4), z0 = c.z + (c.d - L) / 2; for (let i = 0; i < n; i++) q.box(c.x + .2 + w / 2, .05, z0 + L * (i + .5) / n, w, .16 * (i + 1), L / n + .01, '#f3e6cf', M.stone, .02); if (more) for (let i = 0; i < 4; i++) q.box(c.x + c.w - .2 - w / 2, 0.05, z0 + L * (n - i - .5) / n, w, 1.6 + .16 * i, L / n + .01, '#e6d6ba', M.stone, .02); }
  else if (c.type === 'elevator') { q.box(c.x + c.w / 2, .05, c.z + c.d - 1.4, c.w - .5, 1.9, 1.7, '#aebdcc', M.metal, .08); q.box(c.x + c.w / 2, .1, c.z + c.d - .54, 1, 1.75, .05, '#e8eef4', M.satin, .02); }
  else if (c.type === 'restroom') { const n = Math.max(2, Math.floor((c.d - 1) / 1.3)); for (let i = 0; i < n; i++) { q.box(c.x + .9, .05, c.z + .5 + i * 1.3, 1.3, 1.15, .07, '#7fc6d3', M.satin, .02); q.ball(c.x + .7, .3, c.z + 1.1 + i * 1.3, .24, '#ffffff', M.gloss, .9, 1.2, 12); } q.box(c.x + c.w - .55, .5, c.z + c.d * .45, .5, .22, c.d * .5, '#ffffff', M.gloss, .06); }
}

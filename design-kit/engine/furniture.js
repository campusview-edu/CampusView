// 실 종류별 가구. 실 크기에 맞춰 개수를 정하므로 좁은 실에서는 자동으로 줄어듭니다.
import { M, mix } from './batch.js';
const WOOD = '#e8b777', LEG = '#8d98a6', WHITE = '#fbfaf5';
const desk = (q, x, z, c) => { q.box(x, .62, z, .82, .07, .56, WOOD, M.satin, .03); for (const s of [-1, 1]) q.box(x + s * .34, .05, z, .05, .58, .4, LEG, M.satin, .02); chair(q, x, z + .56, c); };
const chair = (q, x, z, c) => { q.box(x, .38, z, .44, .07, .42, c, M.satin, .03).box(x, .5, z + .2, .44, .42, .06, c, M.satin, .03).box(x, .05, z, .3, .34, .28, LEG, M.satin, .02); };
const pc = (q, x, y, z, c = '#3d7dff') => q.box(x, y, z, .16, .14, .12, '#cfd6de', M.satin, .02).box(x, y + .12, z, .62, .42, .05, '#20283a', M.satin, .02).box(x, y + .15, z + .03, .56, .36, .015, c, [.3, 0, 12, .55], .005);
export function furnish(q, r, R, pal) {
  const x0 = r.x + .5, z0 = r.z + .5, w = r.w - 1, d = r.d - 1; if (w < 1.4 || d < 1.4) return;
  const back = r.door === 's' ? r.z + .22 : r.z + r.d - .22, col = pal.a, grid = (nx, nz, ax, az, aw, ad, fn) => { for (let j = 0; j < nz; j++) for (let i = 0; i < nx; i++) { q.when(.05 + .6 * (i + j) / (nx + nz)); fn(ax + aw * (i + .5) / nx, az + ad * (j + .5) / nz, i, j); } };
  const n = (len, step, max) => Math.max(1, Math.min(max, Math.floor(len / step)));
  const board = () => { q.when(0).box(r.x + .2, .75, r.z + r.d / 2, .09, 1.15, Math.min(3.8, d * .8), '#2f7a5a', M.satin, .02).box(r.x + .2, .68, r.z + r.d / 2, .16, .08, Math.min(4, d * .84), WOOD, M.satin, .02); };
  const shelf = (x, z, rot) => { const [a, b] = rot ? [.4, 1.7] : [1.7, .4]; q.box(x, .05, z, a, 1.7, b, '#c98d50', M.wood, .03); for (let k = 0; k < 3; k++) for (let i = 0; i < 8; i++) { const o = -.72 + i * .2, h = .3 + R() * .12, c = ['#ff6f61', '#ffd052', '#4fb8c9', '#6aa7ff', '#8bcf6a', '#fff0d4'][Math.floor(R() * 6)]; rot ? q.box(x + .1, .22 + k * .52, z + o, .32, h, .14, c, M.satin, .01) : q.box(x + o, .22 + k * .52, z + .1, .14, h, .32, c, M.satin, .01); } };
  const plant = (x, z) => { q.when(.6).cyl(x, .05, z, .2, .36, '#fff3e0', M.satin, 12, .25); for (let i = 0; i < 5; i++) q.ball(x + Math.cos(i * 2.4) * .14, .62 + i * .09, z + Math.sin(i * 2.4) * .14, .22, mix('#4f9c4c', '#9cce5e', i / 5), M.leaf, 1, 1, 8); };
  switch (r.type) {
    case 'class': case 'other':
      board(); q.when(.05); if (w > 4) q.box(x0 + 1.05, .05, r.z + r.d / 2, .6, .85, 1.3, '#d79a5a', M.wood, .05);
      grid(n(w - 1.8, 1.25, 5), n(d, 1.3, 5), x0 + 1.9, z0, w - 1.9, d - .3, (x, z, i, j) => desk(q, x, z, col[(i + j) % 3])); break;
    case 'office':
      grid(n(w, 2.2, 6), n(d, 2.3, 3), x0, z0, w, d, (x, z) => { q.box(x, .62, z, 1.5, .08, .75, WHITE, M.satin, .03).box(x - .6, .05, z, .3, .58, .6, '#c9d3dd', M.satin, .03).box(x + .66, .05, z, .06, .58, .6, LEG, M.satin, .02).box(x, .62, z - .4, 1.5, .5, .05, col[1], M.cloth.slice(0, 3).concat(0), .02); pc(q, x, .7, z - .12); chair(q, x, z + .65, '#3f4d6d'); }); plant(r.x + r.w - .5, back + (r.door === 's' ? .35 : -.35)); break;
    case 'computer':
      grid(n(w, 1.4, 6), n(d, 1.6, 4), x0, z0, w, d, (x, z, i) => { q.box(x, .62, z, 1.25, .07, .65, WHITE, M.satin, .03).box(x, .05, z - .2, 1.1, .57, .05, LEG, M.satin, .02); pc(q, x, .69, z - .1, ['#46c6ff', '#7d8bff', '#4fe0b0'][i % 3]); chair(q, x, z + .6, col[2]); }); break;
    case 'science':
      board(); grid(n(w - 1, 2.4, 3), n(d, 2, 3), x0 + 1, z0, w - 1, d, (x, z, i) => { q.box(x, .05, z, 1.9, .8, .9, WHITE, M.satin, .05).box(x, .85, z, 2, .07, 1, '#38444f', M.satin, .02); q.lathe(x - .4, .92, z, [[0, 0], [.16, .01], [.15, .06], [.05, .24], [.05, .34]], ['#5fe0c0', '#ff8fb1', '#ffd34f'][i % 3], M.gloss, 12).cyl(x + .3, .92, z + .1, .06, .3, '#7cc8ff', M.gloss, 10); for (const s of [-1, 1]) q.cyl(x + s * .5, .05, z + .8, .19, .5, col[0], M.satin, 12); }); break;
    case 'music':
      q.when(.1).box(x0 + w * .3, .3, z0 + d * .35, 1.7, .5, 1.5, '#23202b', M.gloss, .12).box(x0 + w * .3, .72, z0 + d * .35 + .85, 1.4, .08, .3, '#ffffff', M.gloss, .02); for (const [a, b] of [[-.6, -.5], [.6, -.5], [0, .5]]) q.cyl(x0 + w * .3 + a, .05, z0 + d * .35 + b, .06, .3, '#23202b', M.gloss, 8);
      q.when(.4).at().cyl(x0 + w * .74, .3, z0 + d * .4, .42, .5, '#ff5d5d', M.gloss, 20).cyl(x0 + w * .74, .8, z0 + d * .4, .43, .04, '#fff7e8', M.satin, 20).cyl(x0 + w * .74 + .6, .5, z0 + d * .4 + .3, .25, .25, '#ffcb3d', M.gloss, 18).cyl(x0 + w * .74 - .55, .95, z0 + d * .4 + .3, .32, .03, '#e8c25a', M.metal, 20);
      grid(n(w, 1.1, 5), 1, x0, z0 + d * .75, w, d * .2, (x, z) => chair(q, x, z, col[0])); break;
    case 'art':
      grid(n(w, 1.7, 4), n(d, 1.9, 3), x0, z0, w, d, (x, z, i, j) => { q.rod([x - .35, .05, z + .2], [x, 1.35, z], .035, WOOD, M.satin, 8).rod([x + .35, .05, z + .2], [x, 1.35, z], .035, WOOD, M.satin, 8).box(x, .6, z + .08, .8, .65, .05, '#ffffff', M.satin, .02).ball(x - .12, .95, z + .12, .16, col[(i + j) % 3], M.satin, 1, .15, 12).ball(x + .16, .85, z + .12, .1, '#4fa9e8', M.satin, 1, .15, 12); q.cyl(x, .05, z + .75, .18, .42, WOOD, M.satin, 12); }); break;
    case 'library':
      for (let i = 0; i < n(w, 1.9, 6); i++) { q.when(.1 * i); shelf(x0 + 1 + i * 1.85, back + (r.door === 's' ? .2 : -.2), 0); }
      grid(n(w, 2.5, 3), n(d - 1.4, 2, 2), x0, z0 + (r.door === 's' ? 1.3 : 0), w, d - 1.4, (x, z, i) => { q.cyl(x, .05, z, .08, .55, LEG, M.satin, 10).cyl(x, .6, z, .68, .08, WOOD, M.satin, 24); for (let k = 0; k < 4; k++) { const a = k * 1.57 + .5; q.cyl(x + Math.cos(a) * .95, .05, z + Math.sin(a) * .95, .23, .4, col[(k + i) % 3], M.satin, 14); } }); break;
    case 'health':
      grid(n(w, 2.2, 3), 1, x0, z0, w, Math.min(d, 2.4), (x, z) => q.box(x, .05, z, 1.05, .42, 2, '#cfe6ee', M.satin, .06).box(x, .45, z, 1, .16, 1.95, '#ffffff', M.satin, .07).box(x, .6, z - .7, .7, .13, .4, '#fff6e6', M.satin, .06).box(x, .56, z + .35, 1.05, .1, 1.1, '#8fd3c8', M.satin, .04)); if (d > 4) q.when(.5).box(x0 + w * .3, .05, z0 + d - .8, 1.8, .45, .8, col[2], M.satin, .15).box(x0 + w * .3, .4, z0 + d - .45, 1.8, .5, .25, col[2], M.satin, .1); plant(x0 + w - .3, z0 + d - .4); break;
    case 'meal':
      grid(n(w, 2.3, 4), n(d, 2, 3), x0, z0, w, d, (x, z, i) => { q.box(x, .6, z, 1.8, .08, .8, '#fff3dc', M.satin, .04).box(x, .05, z, .2, .56, .5, LEG, M.satin, .03); for (const s of [-1, 1]) q.box(x, .34, z + s * .68, 1.7, .08, .32, col[i % 3], M.satin, .04).box(x, .05, z + s * .68, .15, .3, .2, LEG, M.satin, .02); for (let k = -1; k <= 1; k++) q.cyl(x + k * .55, .68, z + .15, .16, .03, '#e6ecef', M.metal, 14); }); break;
    case 'gym': {
      const cx = r.x + r.w / 2, cz = r.z + r.d / 2, L = r.w * .84, Wd = r.d * .78, line = (x, z, a, b) => q.box(x, .06, z, a, .012, b, '#ffffff', M.satin, .001);
      q.when(0).box(cx, .055, cz, L, .008, Wd, '#ffb866', [.3, 0, 3, 0], .001); line(cx, cz - Wd / 2, L, .09); line(cx, cz + Wd / 2, L, .09); line(cx - L / 2, cz, .09, Wd); line(cx + L / 2, cz, .09, Wd); line(cx, cz, .09, Wd); q.lathe(cx, .066, cz, [[1.75, 0], [1.75, .01], [1.86, .01], [1.86, 0]], '#ffffff', M.satin, 40);
      for (const s of [-1, 1]) { const x = cx + s * (L / 2 - .2); q.when(.3).rod([x + s * .6, .05, cz], [x + s * .6, 3, cz], .1, col[1], M.satin).rod([x + s * .6, 3, cz], [x - s * .4, 3.3, cz], .07, col[1], M.satin).box(x - s * .45, 2.9, cz, .07, 1.05, 1.7, '#ffffff', M.satin, .02).box(x - s * .5, 3.05, cz, .03, .45, .6, '#ff6a3d', M.satin, .01); q.at().lathe(x - s * .85, 3.0, cz, [[.23, 0], [.26, .03], [.23, .06]], '#ff6a3d', M.satin, 20); }
      for (let i = 0; i < 3; i++) q.when(.5 + i * .1).ball(cx - 3 + i * 2.6, .3, cz + 2 - i, .24, ['#ff8a3d', '#ffd052', '#58b8ff'][i], M.satin); break;
    }
  }
}

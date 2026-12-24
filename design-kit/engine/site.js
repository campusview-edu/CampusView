// 부지: 바닥 그림(운동장·길·도로)과 나무·교문·깃대·동네. 모두 설정 자료의 위치에서 계산합니다.
import * as T from 'three';
import { Batch, M, mix, rng } from './batch.js';
import { TYPE_COLOR, wrapName } from './layout.js';
import { PALETTES } from './spec.js';
import { bind } from './shaders.js';
import { planter } from './building.js';

const PAD = 34; // 부지 밖으로 더 그리는 폭(m)
export function groundRect(s) { return [s.x - PAD, s.y - PAD, s.w + PAD * 2, s.d + PAD * 2]; }
export function paintGround(L, entrances) {
  const s = L.site, [gx, gy, gw, gd] = groundRect(s), S = Math.min(22, 4096 / Math.max(gw, gd)), cv = document.createElement('canvas'); cv.width = gw * S; cv.height = gd * S;
  const c = cv.getContext('2d'); c.scale(S, S); c.translate(-gx, -gy);
  const rr = (x, y, w, h, r, f) => { c.fillStyle = f; c.beginPath(); c.roundRect(x, y, w, h, Math.min(r, w / 2, h / 2)); c.fill(); };
  c.fillStyle = '#6fae45'; c.fillRect(gx, gy, gw, gd); rr(s.x, s.y, s.w, s.d, 3, '#7dbb4a');
  const gate = L.facilities.find(f => f.type === 'gate'), g = [gate.x + gate.w / 2, gate.y + gate.d / 2];
  // 바깥 도로(교문이 있는 쪽)
  const ry = s.y + s.d + 3; rr(gx, ry - 2.6, gw, 2.6, 0, '#d9cfc0'); rr(gx, ry, gw, 9, 0, '#6b6f7c'); rr(gx, ry + 9, gw, 2.6, 0, '#d9cfc0');
  c.fillStyle = '#ffd65a'; for (let x = gx; x < gx + gw; x += 4) c.fillRect(x, ry + 4.4, 2.2, .16); for (let k = 0; k < 9; k++) { c.fillStyle = '#f7f4ec'; c.fillRect(g[0] - 4.5 + k, ry + .5, .55, 8); }
  // 교문에서 각 현관까지 길
  const paver = '#dcc7a6', edge = '#f0e4cd', bld = L.buildings, north = Math.max(...bld.filter(b => b.kind !== 'gym').map(b => b.y + b.d), ...(bld.every(b => b.kind === 'gym') ? [bld[0].y + bld[0].d] : []));
  const plaza = { x: Math.min(...bld.map(b => b.x)) - 2, y: north, w: Math.max(...bld.map(b => b.x + b.w)) - Math.min(...bld.map(b => b.x)) + 4, h: 8 };
  const path = (pts, w) => { for (const [k, col] of [[w + .7, edge], [w, paver]]) { c.strokeStyle = col; c.lineWidth = k; c.lineJoin = c.lineCap = 'round'; c.beginPath(); pts.forEach((p, i) => i ? c.lineTo(...p) : c.moveTo(...p)); c.stroke(); } };
  path([[g[0], s.y + s.d + 1], [g[0], plaza.y + 4]], 6.5); path([[g[0], plaza.y + 4], [Math.min(...entrances.map(e => e[0])), plaza.y + 4]], 6); for (const e of entrances) path([[g[0], plaza.y + 4], [e[0], plaza.y + 4], [e[0], e[1] + 1]], 4.4);
  for (const b of bld) rr(b.x - 2, b.y - 2, b.w + 4, b.d + 4, 1.5, edge), rr(b.x - 1.6, b.y - 1.6, b.w + 3.2, b.d + 3.2, 1.2, '#d3bd9b');
  for (const f of L.facilities) {
    const { x, y, w, d } = f;
    if (f.type === 'field') {
      const R = Math.min(d / 2, w / 2) * .98; rr(x, y, w, d, R, '#f3e2c4'); rr(x + .4, y + .4, w - .8, d - .8, R, '#d2603f'); c.strokeStyle = '#fff6ea'; c.lineWidth = .12; for (let k = 1; k < 5; k++) { c.beginPath(); c.roundRect(x + .4 + k * 1.15, y + .4 + k * 1.15, w - .8 - k * 2.3, d - .8 - k * 2.3, Math.max(1, R - k * 1.15)); c.stroke(); }
      const m = Math.min(6, d * .16), ix = x + m, iy = y + m, iw = w - m * 2, id = d - m * 2; c.save(); c.beginPath(); c.roundRect(ix, iy, iw, id, Math.max(1, R - m)); c.clip(); for (let k = 0, n = 10; k < n; k++) { c.fillStyle = k % 2 ? '#5c9f42' : '#72b350'; c.fillRect(ix + iw * k / n, iy, iw / n + .05, id); }
      c.restore(); const px = x + w * .2, pw = w * .6, py = iy + 1.4, ph = id - 2.8; c.strokeStyle = '#fbfff4'; c.lineWidth = .16; c.strokeRect(px, py, pw, ph); c.beginPath(); c.moveTo(px + pw / 2, py); c.lineTo(px + pw / 2, py + ph); c.stroke(); c.beginPath(); c.arc(px + pw / 2, py + ph / 2, Math.min(4.5, ph * .2), 0, 7); c.stroke(); for (const k of [0, 1]) c.strokeRect(k ? px + pw - 5 : px, py + ph * .25, 5, ph * .5);
    } else if (f.type === 'green') { rr(x, y, w, d, 1.5, '#8a5f3c'); for (let k = 0; k < Math.floor(d / 2); k++) rr(x + 1, y + .6 + k * 2, w - 2, 1.1, .5, k % 2 ? '#7cc04a' : '#69ad42'); }
    else if (f.type === 'road') rr(x, y, w, d, .6, '#6b6f7c'); else if (f.type === 'walk' || f.type === 'schoolpath') { rr(x - .3, y - .3, w + .6, d + .6, .8, edge); rr(x, y, w, d, .6, paver); }
  }
  // 놀이 바닥 그림: 광장의 사방치기
  c.save(); c.translate(g[0] + 5.5, plaza.y + 3.2); const pal = PALETTES[L.design.palette].a; [[0, 0], [1, 0], [2, -.5], [2, .5], [3, 0], [4, -.5], [4, .5]].forEach(([a, b], i) => { c.fillStyle = [...pal, '#ffffff'][i % 4]; c.beginPath(); c.roundRect(a * 1.05, b * 1.05, 1, 1, .14); c.fill(); }); c.restore();
  // 보도 줄눈
  c.globalAlpha = .1; c.strokeStyle = '#6b4a2b'; c.lineWidth = .05; c.globalAlpha = 1;
  const t = new T.CanvasTexture(cv); t.colorSpace = T.SRGBColorSpace; t.flipY = false; t.anisotropy = 8; t.generateMipmaps = true; t.minFilter = T.LinearMipmapLinearFilter; t.userData = { at: sampler(c, gx, gy, S, cv) }; return t;
}
function sampler(c, gx, gy, S, cv) { const d = c.getImageData(0, 0, cv.width, cv.height).data; return (x, z) => { const i = Math.floor((x - gx) * S), j = Math.floor((z - gy) * S); if (i < 0 || j < 0 || i >= cv.width || j >= cv.height) return null; const k = (j * cv.width + i) * 4; return [d[k], d[k + 1], d[k + 2]]; }; }
// 땅바닥에 펼친 1층 도면. 3D와 같은 배치 결과를 그립니다.
export function paintPlan(L) {
  const s = L.site, [gx, gy, gw, gd] = groundRect(s), S = Math.min(24, 4096 / Math.max(gw, gd)), cv = document.createElement('canvas'); cv.width = gw * S; cv.height = gd * S; const c = cv.getContext('2d'); c.scale(S, S); c.translate(-gx, -gy);
  const ink = '#1f5f96'; c.strokeStyle = ink; c.lineJoin = 'round'; const box = (x, y, w, d, lw, r = 0) => { c.lineWidth = lw; c.beginPath(); c.roundRect(x, y, w, d, r); c.stroke(); };
  box(s.x, s.y, s.w, s.d, .22, 3); c.setLineDash([1, .7]); for (const f of L.facilities) box(f.x, f.y, f.w, f.d, .16, f.type === 'field' ? Math.min(f.w, f.d) / 2 : .5); c.setLineDash([]);
  for (const f of L.facilities) if (f.w > 6) { c.fillStyle = ink; c.font = `${Math.min(3, f.w / 7)}px Jua`; c.textAlign = 'center'; c.textBaseline = 'middle'; c.fillText(f.name, f.x + f.w / 2, f.y + f.d / 2); }
  for (const b of L.buildings) {
    for (const r of [...b.floors[0].halls, ...b.floors[0].cores, ...b.floors[0].rooms]) {
      const x = b.x + r.x, y = b.y + r.z; if (r.type !== 'corridor' && TYPE_COLOR[r.type]) { c.globalAlpha = .62; c.fillStyle = TYPE_COLOR[r.type]; c.fillRect(x, y, r.w, r.d); c.globalAlpha = 1; } box(x, y, r.w, r.d, .16);
      if (r.type === 'stairs') for (let k = 1; k < 9; k++) { c.lineWidth = .08; c.beginPath(); c.moveTo(x, y + r.d * k / 9); c.lineTo(x + r.w, y + r.d * k / 9); c.stroke(); }
      else { const fs = Math.min(1.35, r.w / 4.2, r.d / 3), ls = wrapName(r.name, Math.max(2, Math.floor(r.w / fs * .95))); c.fillStyle = '#123e66'; c.font = `${fs}px Jua`; c.textAlign = 'center'; c.textBaseline = 'middle'; ls.forEach((t, i) => c.fillText(t, x + r.w / 2, y + r.d / 2 + (i - (ls.length - 1) / 2) * fs * 1.15)); }
    }
    box(b.x, b.y, b.w, b.d, .42); c.fillStyle = ink; c.font = '2px Jua'; c.textAlign = 'left'; c.textBaseline = 'alphabetic'; c.fillText(b.name, b.x, b.y - 1); c.lineWidth = .1; c.beginPath(); c.moveTo(b.x, b.y + b.d + 1.6); c.lineTo(b.x + b.w, b.y + b.d + 1.6); c.stroke(); c.font = '1.4px Jua'; c.textAlign = 'center'; c.fillText(`${Math.round(b.w * 1000).toLocaleString('en')}`, b.x + b.w / 2, b.y + b.d + 3.2);
  }
  for (const k of L.connections) box(k.x, k.y, k.w, k.d, .22);
  const t = new T.CanvasTexture(cv); t.colorSpace = T.SRGBColorSpace; t.flipY = false; t.anisotropy = 8; t.premultiplyAlpha = false; return t;
}

// 간판 글자 한 장. 위 절반은 현관, 아래 절반은 교문에 씁니다.
function paintSign(name, pal, serif) {
  const cv = document.createElement('canvas'); cv.width = 1024; cv.height = 256; const c = cv.getContext('2d'); c.textAlign = 'center'; c.textBaseline = 'middle';
  for (const [y, fill, edge] of [[64, '#ffffff', '#5a2a24'], [192, '#fffaf0', '#6d3a2c']]) { let s = 112; do { c.font = serif ? `700 ${s}px Batang5, serif` : `${s}px Jua`; s -= 4; } while (c.measureText(name).width > 980 && s > 24); c.lineJoin = 'round'; c.lineWidth = serif ? 5 : 20; c.strokeStyle = serif ? '#2a1c12' : edge; c.strokeText(name, 512, y + 6); c.fillStyle = serif ? '#d8b878' : fill; c.fillText(name, 512, y + 4); }
  const t = new T.CanvasTexture(cv); t.colorSpace = T.SRGBColorSpace; t.anisotropy = 8; return t;
}
const LEAF = { autumn: ['#a8763a', '#c79a4e', '#6f4a2a'], cherry: ['#ffb3cc', '#ffd6e2', '#ff8fb4'], green: ['#6fb53f', '#a2d657', '#4d9440'], ginkgo: ['#ffc93c', '#ffe070', '#f2a62a'] };
// 나무: 가지 + 수천 장의 잎. 잎의 법선을 덩어리 바깥으로 두어 솜사탕처럼 부드럽게 빛을 받습니다.
function treeGeometry(kind, seed, lod = 1) {
  const b = new Batch(), R = rng(seed), H = 2.3 + R() * .5, blobs = [[0, H + 1.7, 0, 1.75]]; for (let i = 0; i < 7; i++) { const a = i * .9 + R() * .5, r = 1.1 + R() * .6; blobs.push([Math.cos(a) * r, H + .9 + R() * 1.7, Math.sin(a) * r, .85 + R() * .55]); }
  const bark = kind === 'cherry' ? '#6d4a3f' : '#8a5f3e'; b.rod([0, -.1, 0], [.08, H, .05], .24, bark, M.stone, 10, .15); for (const q of blobs.slice(1, 5)) b.rod([.05, H * .72, 0], [q[0] * .8, q[1], q[2] * .8], .1, bark, M.stone, 7, .04); b.lathe(0, -.02, 0, [[.5, 0], [.3, .12], [.22, .4]], bark, M.stone, 10);
  const pal = LEAF[kind];
  for (const [x, y, z, r] of blobs) {
    b.ball(x, y, z, r * .74, mix(pal[2], '#5a3040', kind === 'cherry' ? .12 : 0), M.leaf, .9, 1, 12);
    const n = Math.floor(250 * r * r * lod);
    for (let i = 0; i < n; i++) { const v = 1 - 2 * (i + .5) / n, q = Math.sqrt(1 - v * v), a = i * 2.39996 + R() * .4, nx = Math.cos(a) * q, nz = Math.sin(a) * q, k = r * (.74 + R() * .34), px = x + nx * k, py = y + v * k * .92, pz = z + nz * k, s = (.11 + R() * .10) / Math.sqrt(lod);
      const u = new T.Vector3(R() - .5, R() - .5, R() - .5).normalize(), w = new T.Vector3(nx, v, nz).lerp(new T.Vector3(R() - .5, R() - .5, R() - .5), .55).cross(u).normalize().multiplyScalar(s); u.crossVectors(w, new T.Vector3(nx, v, nz)).normalize().multiplyScalar(s * .8);
      const c = mix(mix(pal[2], pal[0], Math.min(1, .35 + (v + 1) * .4)), pal[1], R() * .6 * (v * .5 + .5)), o = b.p.length / 3; for (const [e, f] of [[-1, 0], [0, -1], [1, 0], [0, 1]]) b._v(px + w.x * e + u.x * f, py + w.y * e + u.y * f, pz + w.z * e + u.z * f, nx, v * .9 + .15, nz, c, M.leaf, [0, 0, 0]); b.i.push(o, o + 1, o + 2, o, o + 2, o + 3); }
  }
  return b.geometry();
}
const trees = new Map(); const treeGeo = (k, i, lod = 1) => { const key = k + i + ':' + lod; if (!trees.has(key)) trees.set(key, treeGeometry(k, k + i, lod)); return trees.get(key); };
export function instanced(geo, mat, list, user = {}) {
  const g = geo.clone(), m = new T.InstancedMesh(g, mat, list.length), M4 = new T.Matrix4(), q = new T.Quaternion(), up = new T.Vector3(0, 1, 0), a = new Float32Array(list.length * 4);
  list.forEach((t, i) => { q.setFromAxisAngle(up, t.r || 0); M4.compose(new T.Vector3(t.x, t.y || 0, t.z), q, new T.Vector3(t.s, t.sy || t.s, t.s)); m.setMatrixAt(i, M4); a.set([t.dl || 0, t.v ?? .5, 0, 0], i * 4); });
  g.setAttribute('aInst', new T.InstancedBufferAttribute(a, 4)); Object.assign(m.userData, user); bind(m); m.frustumCulled = false; return m;
}
const flagCache = {}; 
function flag(q, x, y, z, kind, pal) { // 천을 잘게 나눠 물결칩니다
  const W = 2.7, H = 1.8, NX = 54, NY = 36, art = flagCache[kind] ??= flagArt(kind, NX, NY, pal);
  q.piv = [x, y, z]; for (let i = 0; i < NX; i++) for (let j = 0; j < NY; j++) q.quad([x + W * i / NX, y - H * (j + 1) / NY, z], [x + W * (i + 1) / NX, y - H * (j + 1) / NY, z], [x + W * (i + 1) / NX, y - H * j / NY, z], [x + W * i / NX, y - H * j / NY, z], art[j * NX + i], M.cloth); q.piv = null;
}
function flagArt(kind, nx, ny, pal) {
  const cv = document.createElement('canvas'); cv.width = nx * 8; cv.height = ny * 8; const c = cv.getContext('2d', { willReadFrequently: true }), W = cv.width, H = cv.height; c.fillStyle = '#ffffff'; c.fillRect(0, 0, W, H);
  if (kind === 'kr') { // 태극기: 지름은 세로의 1/2, 괘는 대각선 위
    const r = H / 4, a = Math.atan2(H, W); c.save(); c.translate(W / 2, H / 2); c.save(); c.rotate(a); c.fillStyle = '#cd2e3a'; c.beginPath(); c.arc(0, 0, r, Math.PI, 0); c.fill(); c.fillStyle = '#0047a0'; c.beginPath(); c.arc(0, 0, r, 0, Math.PI); c.fill(); c.fillStyle = '#cd2e3a'; c.beginPath(); c.arc(-r / 2, 0, r / 2, 0, 7); c.fill(); c.fillStyle = '#0047a0'; c.beginPath(); c.arc(r / 2, 0, r / 2, 0, 7); c.fill(); c.restore();
    c.fillStyle = '#111'; const D = r * 2, off = D * .9; for (const [sx, sy, bars] of [[-1, -1, '111'], [1, 1, '000'], [1, -1, '010'], [-1, 1, '101']]) { c.save(); const an = Math.atan2(sy * H, sx * W); c.rotate(an); for (let k = 0; k < 3; k++) { const X = off + (k - 1) * D / 9 - (0), bw = D / 12, bl = D / 2, kk = bars[sx < 0 ? 2 - k : k]; if (kk === '1') c.fillRect(X - bw / 2, -bl / 2, bw, bl); else { c.fillRect(X - bw / 2, -bl / 2, bw, bl * .46); c.fillRect(X - bw / 2, bl * .04, bw, bl * .46); } } c.restore(); } c.restore();
  } else { c.fillStyle = pal.a[1]; c.fillRect(0, 0, W, H); c.fillStyle = '#ffffff'; c.beginPath(); c.arc(W / 2, H / 2, H * .3, 0, 7); c.fill(); c.fillStyle = pal.a[0]; c.beginPath(); for (let i = 0; i < 10; i++) { const a = i * Math.PI / 5 - Math.PI / 2, r = H * (i % 2 ? .11 : .24); c.lineTo(W / 2 + Math.cos(a) * r, H / 2 + Math.sin(a) * r); } c.fill(); }
  const d = c.getImageData(0, 0, W, H).data, out = []; for (let j = 0; j < ny; j++) for (let i = 0; i < nx; i++) { let s = [0, 0, 0]; for (let y = 0; y < 8; y++) for (let x = 0; x < 8; x++) { const k = ((j * 8 + y) * W + i * 8 + x) * 4; for (let n = 0; n < 3; n++) s[n] += (d[k + n] / 255) ** 2.2 / 64; } out.push(s); } return out;
}

export function buildSite(L, mats, U, blds) {
  const s = L.site, R = rng(L.name + 'site'), pal = PALETTES[L.design.palette], root = new T.Group(), gate = L.facilities.find(f => f.type === 'gate'), gx = gate.x + gate.w / 2, gz = s.y + s.d - .6, C = [s.x + s.w / 2, s.y + s.d / 2], far = Math.hypot(s.w, s.d) / 2 + 8;
  const when = (x, z) => Math.min(.98, .02 + .9 * Math.hypot(x - C[0], z - C[1]) / far);
  const ground = paintGround(L, blds.map(b => b.entrance)), plan = paintPlan(L), rect = groundRect(s);
  const pg = new Batch(); const E = 420; pg.quad([C[0] - E, 0, C[1] + E], [C[0] + E, 0, C[1] + E], [C[0] + E, 0, C[1] - E], [C[0] - E, 0, C[1] - E], '#6fae45'); const gm = new T.Mesh(pg.geometry(), mats.main); gm.userData.ground = true; bind(gm); gm.userData.noShadow = true; root.add(gm);
  const q = new Batch(), at = (x, z) => q.when(when(x, z));
  const clear = (x, z, m) => !L.buildings.some(b => x > b.x - m && x < b.x + b.w + m && z > b.y - m && z < b.y + b.d + m + 1) && !L.facilities.some(f => f.type !== 'walk' && x > f.x - m * .5 && x < f.x + f.w + m * .5 && z > f.y - m * .5 && z < f.y + f.d + m * .5) && !L.connections.some(c => x > c.x - m && x < c.x + c.w + m && z > c.y - m && z < c.y + c.d + m);
  const isGrass = (x, z) => { const c = ground.userData.at(x, z); return c && c[1] > c[0] * 1.12 && c[1] > c[2] * 1.3; };
  // 담장: 낮은 벽돌 + 철제 살
  const fence = (x0, z0, x1, z1) => { const len = Math.hypot(x1 - x0, z1 - z0), n = Math.max(1, Math.round(len / 3)), hor = z0 === z1; for (let i = 0; i < n; i++) { const t = (i + .5) / n, x = x0 + (x1 - x0) * t, z = z0 + (z1 - z0) * t, l = len / n; at(x, z); hor ? q.box(x, 0, z, l - .32, .55, .26, pal.wall, M.brick, .04) : q.box(x, 0, z, .26, .55, l - .32, pal.wall, M.brick, .04); for (const y of [.75, 1.35]) hor ? q.box(x, y, z, l, .06, .06, '#ffffff', M.satin, .02) : q.box(x, y, z, .06, .06, l, '#ffffff', M.satin, .02); for (let k = 0; k < 7; k++) { const o = (k + .5) / 7 * l - l / 2; q.box(hor ? x + o : x, .55, hor ? z : z + o, .05, .95, .05, '#ffffff', M.satin, .02); } q.box(hor ? x - l / 2 : x, 0, hor ? z : z - l / 2, .34, 1.6, .34, pal.band, M.paint, .06); } };
  const gw = Math.min(5.2, gate.w / 2); fence(s.x, s.y, s.x, s.y + s.d); fence(s.x + s.w, s.y, s.x + s.w, s.y + s.d); fence(s.x, s.y, s.x + s.w, s.y); fence(s.x, s.y + s.d, gx - gw - 1.5, s.y + s.d); fence(gx + gw + 1.5, s.y + s.d, s.x + s.w, s.y + s.d);
  // 교문
  for (const k of [-1, 1]) { const x = gx + k * (gw + .6); at(x, gz); q.box(x, 0, gz, 1.7, 3.2, 1.7, pal.wall, M.brick, .08).box(x, 3.2, gz, 2, .26, 2, pal.band, M.paint, .08).box(x, 0, gz, 1.95, .5, 1.95, '#d9cdb9', M.stone, .06).ball(x, 3.8, gz, .42, '#ffe2a0', M.lamp); planter(q, x + k * 2, 0, gz + .3, pal.a[k > 0 ? 0 : 1]); }
  { at(gx, gz); const N = 14, h = 3.9, rad = gw + 1.4; let p = null; pal.a.forEach((c, j) => { p = null; for (let i = 0; i <= N; i++) { const a = Math.PI * i / N, o = [gx + Math.cos(a) * (rad - j * .34), h - .4 + Math.sin(a) * (1.9 - j * .34), gz]; if (p) { q.piv = [gx, 3.2, gz]; q.rod(p, o, .17, c, M.gloss, 10); q.piv = null; } p = o; } }); }
  // 간판: 현관 지붕 위와 교문 기둥 사이
  const sg = new Batch(), sign = (x, y, z, w, v) => { const h = w / 8, o = sg.p.length / 3; [[0, 0], [1, 0], [1, 1], [0, 1]].forEach(([a, b]) => sg._v(x + (a - .5) * w, y + b * h, z, 0, 0, 1, [a, v + b * .5, 0], M.sign, [x, y, z])); sg.i.push(o, o + 1, o + 2, o, o + 2, o + 3); };
  blds.forEach((b, i) => { if (i === 0 && b.b.kind !== 'gym') sg.when(.97), sign(b.entrance[0], 3.95, b.entrance[1] + 4.28, 10.5, .5); }); sg.when(when(gx, gz)); sign(gx, 3.35, gz + .4, 7.2, 0);
  const signs = bind(new T.Mesh(sg.geometry(), mats.main)); signs.frustumCulled = false; signs.userData.noShadow = true; root.add(signs); const signMap = paintSign(L.name, pal, L.design.palette === 'heritage');
  // 깃대
  const fx = L.buildings[0].x + L.buildings[0].w * L.buildings[0].entrance / 100, e0 = blds[0].entrance, px = e0[0] + (e0[0] + 14 < L.buildings[0].x + L.buildings[0].w ? 9 : -14), pz = e0[1] + 4.2;
  at(px, pz); q.box(px + 1.6, 0, pz, 6.4, .35, 1.4, '#e9dfce', M.stone, .06); [['kr', 9.6, 0], ['school', 8.8, 3.2]].forEach(([k, h, o]) => { at(px, pz); q.cyl(px + o, .3, pz, .07, h, '#f4f6f8', M.metal, 12, .05).ball(px + o, h + .4, pz, .15, '#e8c25a', M.metal); q.when(Math.min(.98, when(px, pz) + .1)); flag(q, px + o + .06, h + .2, pz, k, pal); });
  void fx;
  for (const f of L.facilities) {
    if (f.type === 'field') { const m = Math.min(6, f.d * .16), py = f.y + f.d / 2, x0 = f.x + f.w * .2, x1 = f.x + f.w * .8; for (const [x, k] of [[x0, -1], [x1, 1]]) { at(x, py); q.rod([x, 0, py - 2.4], [x, 2.2, py - 2.4], .08, '#ffffff', M.satin).rod([x, 0, py + 2.4], [x, 2.2, py + 2.4], .08, '#ffffff', M.satin).rod([x, 2.2, py - 2.4], [x, 2.2, py + 2.4], .08, '#ffffff', M.satin); for (let i = 0; i <= 10; i++) q.rod([x, 2.2, py - 2.4 + i * .48], [x + k * 1.5, 0, py - 2.4 + i * .48], .015, '#eef3f7', M.satin, 4); for (let i = 1; i < 5; i++) q.rod([x + k * 1.5 * i / 5, 2.2 - 2.2 * i / 5, py - 2.4], [x + k * 1.5 * i / 5, 2.2 - 2.2 * i / 5, py + 2.4], .015, '#eef3f7', M.satin, 4); } at(f.x + f.w * .55, py); q.ball(f.x + f.w * .47, .2, py + 1.5, .2, '#ffffff', M.satin); void m; }
    if (f.type === 'stands') for (let k = 0; k < 3; k++) { at(f.x, f.y); q.box(f.x + f.w / 2, 0, f.y + f.d - f.d / 3 * (k + .5), f.w, .4 * (k + 1), f.d / 3, k % 2 ? '#efe3cd' : pal.a[1], M.satin, .05); }
    if (f.type === 'stands') { const cx = f.x + f.w / 2; at(cx, f.y); q.when(when(cx, f.y) + .05); for (const a of [-3, 3]) for (const b of [.5, f.d - .5]) q.cyl(cx + a, .8, f.y + b, .1, 3.1, '#ffffff', M.satin, 12); q.box(cx, 3.9, f.y + f.d / 2, 7.4, .28, f.d + 1, pal.a[0], M.satin, .12).box(cx, .8, f.y + f.d / 2, 6.6, .4, f.d, '#fff4de', M.wood, .05); }
    if (f.type === 'green') for (let i = 0; i < f.w * f.d / 6; i++) { const x = f.x + 1.4 + R() * (f.w - 2.8), z = f.y + 1.15 + 2 * Math.floor(R() * Math.floor(f.d / 2)); at(x, z); q.ball(x, .22, z, .28 + R() * .16, mix('#4c9a45', '#a9d65a', R()), M.leaf, .85, 1, 10); if (R() > .55) q.ball(x + .12, .5, z + .1, .11, ['#ff5f57', '#ffb52e', '#ff8ab0'][i % 3], M.gloss, 1, 1, 8); }
  }
  // 벤치·가로등·자전거 보관대 대신 볼라드
  for (const k of [-1, 1]) for (let i = 0; i < 6; i++) { const z = gz - 8 - i * Math.max(5, (gz - e0[1] - 16) / 6), x = gx + k * 4.6; if (z < e0[1] + 9 || !clear(x, z, .6)) continue; at(x, z); if (i % 2) { q.box(x, .42, z, .5, .1, 1.8, '#d99a5b', M.wood, .03).box(x + k * .26, .5, z, .08, .5, 1.8, '#d99a5b', M.wood, .03); for (const o of [-.7, .7]) q.box(x, 0, z + o, .4, .42, .1, '#55606e', M.satin, .02); } else { q.cyl(x, 0, z, .07, 3.2, '#4b5a6c', M.satin, 12).cyl(x, 0, z, .16, .4, '#4b5a6c', M.satin, 14).ball(x, 3.4, z, .28, '#ffe2a0', M.lamp); } }
  // 연결통로
  for (const c of L.connections) for (const f of c.fs) {
    const y = .45 + (f - 1) * 3.6, cx = c.x + c.w / 2, cz = c.y + c.d / 2, x = c.dir === 'x'; q.when(.9); q.box(cx, y - .34, cz, c.w + .1, .36, c.d, pal.band, M.paint, .05).box(cx, y + 2.9, cz, c.w + .1, .34, c.d + .5, pal.a[1], M.satin, .1);
    for (const k of [-1, 1]) { x ? q.box(cx, y, c.y + c.d / 2 + k * (c.d / 2 - .1), c.w, 2.9, .06, '#ffffff', M.glass, .01) : q.box(c.x + c.w / 2 + k * (c.w / 2 - .1), y, cz, .06, 2.9, c.d, '#ffffff', M.glass, .01); const len = x ? c.w : c.d, n = Math.max(1, Math.round(len / 1.4)); for (let i = 0; i <= n; i++) { const o = -len / 2 + len * i / n; x ? q.box(cx + o, y, cz + k * (c.d / 2 - .06), .09, 2.9, .14, '#ffffff', M.satin, .02) : q.box(cx + k * (c.w / 2 - .06), y, cz + o, .14, 2.9, .09, '#ffffff', M.satin, .02); } x ? q.box(cx, y + 1, cz + k * (c.d / 2 - .04), c.w, .1, .14, pal.a[0], M.satin, .03) : q.box(cx + k * (c.w / 2 - .04), y + 1, cz, .14, .1, c.d, pal.a[0], M.satin, .03); }
    if (f > 1 && (x ? c.w : c.d) > 5) for (const k of [-1, 1]) q.cyl(cx + (x ? 0 : k * 1.2), 0, cz + (x ? k * 1.2 : 0), .22, y - .3, '#fffaf0', M.satin, 16);
  }
  const props = bind(new T.Mesh(q.geometry(), mats.main)); props.frustumCulled = false; root.add(props);

  // 나무 자리: 담장 안쪽 줄 + 건물 앞 + 바깥 동네
  const spots = [], put = (x, z, sc = 1) => { if (clear(x, z, 2.6) && Math.abs(x - gx) > 6.2 && isGrass(x, z) && !spots.some(p => Math.hypot(p.x - x, p.z - z) < 3.4) && Math.hypot(x - px - 1.6, z - pz) > 5) spots.push({ x, z, s: sc * (.85 + R() * .4), r: R() * 6.3, v: R(), dl: when(x, z) }); };
  for (let x = s.x + 4; x < s.x + s.w - 2; x += 6.4) { put(x + R(), s.y + s.d - 3.2); put(x + R(), s.y + 3.2, 1.1); } for (let z = s.y + 8; z < s.y + s.d - 5; z += 6.6) { put(s.x + 3.2, z + R()); put(s.x + s.w - 3.2, z + R()); }
  for (const k of [-1, 1]) for (let z = e0[1] + 12; z < gz - 4; z += 6.5) put(gx + k * 7, z); for (let i = 0; i < 60; i++) put(s.x + 4 + R() * (s.w - 8), s.y + 4 + R() * (s.d - 8), .9);
  const kinds = L.design.trees === 'mixed' ? ['cherry', 'green', 'ginkgo'] : L.design.trees === 'cherry' ? ['cherry', 'cherry', 'green'] : L.design.trees === 'autumn' ? ['autumn', 'autumn', 'green'] : [L.design.trees, L.design.trees, 'green'];
  const outer = []; for (let i = 0; i < 230; i++) { const a = R() * 6.283, r = far + 14 + R() * R() * 150, x = C[0] + Math.cos(a) * r, z = C[1] + Math.sin(a) * r; if (z > s.y + s.d && z < s.y + s.d + 18 || (x > s.x - 5 && x < s.x + s.w + 5 && z > s.y - 5 && z < s.y + s.d + 16)) continue; outer.push({ x, z, s: 1 + R() * .9, r: R() * 6, v: R(), dl: .6 + R() * .38 }); }
  const treeMeshes = []; for (const [list, ks, lod] of [[spots, kinds, 1], [outer, ['green', 'green', kinds[0]], .16]]) for (let v = 0; v < 3; v++) { const l = list.filter((_, i) => i % 3 === v); if (l.length) { const m = instanced(treeGeo(ks[v], v, lod), mats.main, l); treeMeshes.push(m); root.add(m); } }
  // 화단 관목(건물 앞) + 풀잎
  const bush = new Batch(); for (let i = 0; i < 5; i++) bush.ball((i - 2) * .34, .3 + (i % 2) * .1, (i % 2) * .15, .42, mix('#4f9c44', '#8cc653', i / 5), M.leaf, .9, 1, 12); for (let i = 0; i < 9; i++) bush.ball((R() - .5) * 1.6, .55 + R() * .25, .1 + R() * .35, .07, ['#ff7f9f', '#ffd24a', '#ffffff'][i % 3], M.satin, 1, 1, 6);
  const bl = []; for (const b of L.buildings) for (let x = b.x + 1; x < b.x + b.w - 1; x += 1.75) { const e = blds.find(k => k.b.id === b.id).entrance; if (Math.abs(x - e[0]) > 7) bl.push({ x, z: b.y + b.d + 1.15, s: .8 + R() * .3, r: (R() - .5) * .5, v: R(), dl: when(x, b.y + b.d) }); } if (bl.length) root.add(instanced(bush.geometry(), mats.main, bl));
  const tuft = new Batch(); for (let i = 0; i < 5; i++) { const a = i * 1.3, x = Math.cos(a) * .07, z = Math.sin(a) * .07, h = .16 + (i % 3) * .05, w = .018, c = mix('#5da23a', '#a6d95a', i / 5), dx = Math.cos(a) * .07, dz = Math.sin(a) * .07, o = tuft.p.length / 3; for (const [X, Y, Z] of [[x - w * dz * 14, 0, z + w * dx * 14], [x + w * dz * 14, 0, z - w * dx * 14], [x + dx, h, z + dz]]) tuft._v(X, Y, Z, 0, 1, 0, c.map((v, k) => v), M.grass, [0, 0, 0]); tuft.i.push(o, o + 1, o + 2); }
  const gl = []; for (let i = 0; i < 90000 && gl.length < 26000; i++) { const x = s.x + R() * s.w, z = s.y + R() * s.d; if (isGrass(x, z) && !L.facilities.some(f => f.type === 'field' && x > f.x && x < f.x + f.w && z > f.y && z < f.y + f.d)) gl.push({ x, z, s: .8 + R() * .9, r: R() * 6.3, v: R(), dl: Math.min(.98, when(x, z)) }); }
  if (gl.length) { const m = instanced(tuft.geometry(), mats.main, gl, { noShadow: true }); root.add(m); }

  // 동네: 낮은 집, 먼 아파트, 산, 구름
  const t = new Batch(), hood = ['#ffe0b8', '#ffd0bf', '#cfe8dc', '#fff0d8', '#d7e3f4']; const free = [];
  for (let i = 0; i < 80; i++) { const a = i / 80 * 6.283 + R() * .06, r = far + 24 + R() * 46, x = C[0] + Math.cos(a) * r, z = C[1] + Math.sin(a) * r, w = 7 + R() * 5, d = 7 + R() * 4, h = 4 + Math.floor(R() * 3) * 2.8; if ((x > s.x - 9 && x < s.x + s.w + 9 && z > s.y - 9 && z < s.y + s.d + 21) || free.some(p => Math.hypot(p[0] - x, p[1] - z) < 13)) continue; free.push([x, z]); t.when(.55 + R() * .4); t.piv = [x, 0, z]; const c = hood[i % 5]; t.box(x, 0, z, w, h, d, c, M.paint, .25);
    if (i % 3) { const rc = ['#e8734f', '#4f9fb8', '#c65a4a'][i % 3]; for (const k of [-1, 1]) t.quad([x - w / 2 - .5, h - .2, z + k * (d / 2 + .5)], [x + w / 2 + .5, h - .2, z + k * (d / 2 + .5)], [x + w / 2 + .5, h + 2.4, z], [x - w / 2 - .5, h + 2.4, z], rc, M.tile, true); for (const k of [-1, 1]) t.quad([x + k * w / 2, h - .2, z + d / 2], [x + k * w / 2, h - .2, z - d / 2], [x + k * w / 2, h + 2.2, z], [x + k * w / 2, h + 2.2, z], c, M.paint, true); } else t.box(x, h, z, w + .3, .4, d + .3, '#ffffff', M.paint, .1);
    t.piv = null; for (let y = 1.2; y < h - 1; y += 2.8) for (let k = -1; k <= 1; k++) for (const zz of [d / 2, -d / 2]) { t.when(.95); t.box(x + k * w * .29, y, z + zz, w * .17, 1.3, .14, '#ffffff', M.glass, .02); } }
  for (let i = 0; i < 26; i++) { const a = -2.9 + i * .105 + R() * .05, r = far + 125 + R() * 80, x = C[0] + Math.cos(a) * r, z = C[1] + Math.sin(a) * r, h = 24 + R() * 24; t.when(.7 + R() * .28); t.piv = [x, 0, z]; t.box(x, 0, z, 20, h, 9, mix(hood[i % 5], '#ffffff', .4), M.panel, .3).box(x, 0, z + 4.4, 3, h + 2, 1, [pal.a[1], pal.a[0], '#7fb6de'][i % 3], M.paint, .2); for (let y = 3; y < h - 2; y += 3.2) for (const k of [-1, 1]) t.box(x + k * 5.6, y, z + 4.5, 6.6, 1.5, .2, '#ffffff', M.glass, .02); t.piv = null; }
  const town = bind(new T.Mesh(t.geometry(), mats.main)); town.frustumCulled = false; root.add(town);
  const h2 = new Batch(); for (let i = 0; i < 15; i++) { const a = -3.4 + i * .27, r = 330 + (i % 3) * 30, w = 85 + R() * 55; h2.at(new T.Matrix4().makeScale(1, .13 + R() * .15, 1).setPosition(C[0] + Math.cos(a) * r, -4, C[1] + Math.sin(a) * r)).ball(0, 0, 0, w, mix('#6fae58', '#4d9a7a', R()), M.stone, 1, 1, 40).at(); }
  const hills = bind(new T.Mesh(h2.geometry(), mats.main)); hills.frustumCulled = false; hills.userData.noShadow = true; root.add(hills);
  const cb = new Batch(); for (let i = 0; i < 12; i++) { // 구름: 바닥은 납작하고 위로 몽글몽글
    const a = -3.3 + i * .33 + R() * .12, r = 230 + R() * 140, y = 58 + R() * 62, cx = C[0] + Math.cos(a) * r, cz = C[1] + Math.sin(a) * r, k = 8 + R() * 8, dx = -Math.sin(a), dz = Math.cos(a);
    for (let j = 0; j < 17; j++) { const u = j < 5 ? (j - 2) / 3.2 : R() * 2 - 1, e = 1 - u * u, h = j < 5 ? 0 : R() * e, rr = k * (j < 5 ? .62 * e + .22 : (.26 + .32 * e) * (.7 + R() * .5)), o = u * k * 1.9, f = (R() - .5) * k * .7; cb.ball(cx + dx * o + Math.cos(a) * f, y + rr * .5 + h * k * .85, cz + dz * o + Math.sin(a) * f, rr, '#ffffff', M.cloud, .78, 1, 26); }
  }
  const clouds = bind(new T.Mesh(cb.geometry(), mats.main)); clouds.frustumCulled = false; clouds.userData.noShadow = true; root.add(clouds);
  const growers = [props, town, signs, ...root.children.filter(o => o.isInstancedMesh)];
  return { root, ground, plan, rect, center: C, far, growers, gate: [gx, gz], clouds, hills, spots, flagpole: [px, pz], use() { U.uSignMap.value = signMap; U.uGroundMap.value = ground; U.uPlanMap.value = plan; U.uGroundRect.value.set(...rect); U.uRevealC.value.set(C[0], 0, C[1]); } };
}

'use strict';
// 입체 3D 구조도: 외부 라이브러리 없이 WebGL2로 그립니다. 자료는 기존 구조도(BLDGS·CONNS·SITE·FACILITIES·INTERIORS·cameras)를 그대로 읽고,
// 지도 한 칸을 1m로 봅니다(x 동쪽, y 위, z 남쪽). 층 높이 3.6m. 편집은 2D에서 하고 여기서는 보기만 합니다.
window.Map3D = (() => {
  const FH = 3.6, WALL = 0.3;
  const rgb = h => [1, 3, 5].map(i => parseInt(h.slice(i, i + 2), 16) / 255);
  const C = Object.fromEntries(Object.entries({ wall: '#efe7da', wallIn: '#f6f1e8', slab: '#b9b3a8', glass: '#6f93b5', frame: '#f8fafc', roof: '#46566b', desk: '#d9a566', chair: '#6b7f97',
    metal: '#8b98a8', dark: '#27313f', white: '#f7f8fa', board: '#3f6b57', grass: '#a3c285', soil: '#a58a6c', trunk: '#8a6a4b', leaf: '#6f9e5a', leaf2: '#88b36d', stand: '#cbd3dd',
    base: '#cfc8bb', conn: '#a9cbe8', pole: '#e5e9ef' }).map(([k, v]) => [k, rgb(v)]));
  const ROOT = () => document.getElementById('stage3d');
  let gl, cv, labels, main, depth, shadowTex, shadowFb, ok = null, active = false, dirty = true, raf = 0, sig = '', parts = [], ground = null, VP = null, cones = null, markers = [];
  const view = { cut: true, yaw: -0.5, pitch: 0.55, dist: 150, tx: 50, ty: 0, tz: 50 };
  const SM = 2048;

  class Geo {
    constructor() { this.a = []; }
    tri(p, q, r, c) { const u = [q[0] - p[0], q[1] - p[1], q[2] - p[2]], v = [r[0] - p[0], r[1] - p[1], r[2] - p[2]]; let n = [u[1] * v[2] - u[2] * v[1], u[2] * v[0] - u[0] * v[2], u[0] * v[1] - u[1] * v[0]]; const l = Math.hypot(...n) || 1; n = n.map(x => x / l); for (const t of [p, q, r]) this.a.push(...t, ...n, ...c); }
    quad(p, q, r, s, c) { this.tri(p, q, r, c); this.tri(p, r, s, c); }
    box(x, y, z, w, h, d, c) { const l = x - w / 2, r = x + w / 2, n = z - d / 2, s = z + d / 2, t = y + h, v = [[l, y, s], [r, y, s], [r, y, n], [l, y, n], [l, t, s], [r, t, s], [r, t, n], [l, t, n]]; const [a, b, e, f, g, h2, i, j] = v; this.quad(a, e, f, b, c); this.quad(g, h2, i, j, c); this.quad(a, b, h2, g, c); this.quad(b, e, i, h2, c); this.quad(e, f, j, i, c); this.quad(f, a, g, j, c); return this; }
    ball(x, y, z, r, c) { const N = 8, M = 5, P = (i, j) => { const a = i / N * 6.283, b = j / M * 3.1416; return [x + r * Math.sin(b) * Math.cos(a), y + r * .92 * Math.cos(b), z + r * Math.sin(b) * Math.sin(a)]; }; for (let i = 0; i < N; i++) for (let j = 0; j < M; j++) this.quad(P(i, j), P(i + 1, j), P(i + 1, j + 1), P(i, j + 1), c); }
  }

  // ---------------------------------------------------------------- 자료 읽기
  const live = b => !b.deleted && b.fs && b.fs.length;
  const partId = b => interiorPartId(b);
  const shown = b => belongsToBuilding(b.id, selectedBuilding());
  const floorY = f => (f - 1) * FH;
  function maxFloor() { return floor === 'all' || ['-1', '0', 'unknown', '5'].includes(floor) ? 99 : +floor; }

  function furnish(g, type, x0, z0, w, d, y) {
    const desk = (x, z) => { g.box(x, y + .62, z, .9, .07, .6, C.desk); g.box(x - .38, y, z, .06, .62, .5, C.metal); g.box(x + .38, y, z, .06, .62, .5, C.metal); g.box(x, y + .38, z + .55, .42, .05, .4, C.chair); };
    const cx = x0 + w / 2, cz = z0 + d / 2;
    if (type === 'classroom' && w > 4 && d > 4) {
      const nx = Math.max(1, Math.min(6, Math.floor((w - 1.2) / 1.5))), nz = Math.max(1, Math.min(5, Math.floor((d - 3) / 1.4)));
      for (let i = 0; i < nx; i++) for (let j = 0; j < nz; j++) desk(x0 + .6 + (w - 1.2) * (i + .5) / nx, z0 + 2.2 + (d - 3.2) * (j + .3) / nz);
      g.box(cx, y + 1, z0 + .2, Math.min(w * .6, 4.5), 1.2, .06, C.board); g.box(x0 + .9, y, z0 + 1, 1.2, .9, .55, C.desk);
    } else if (type === 'office' && w > 4 && d > 4) {
      for (const i of [-.25, .25]) for (const j of [-.22, .22]) desk(cx + w * i, cz + d * j);
      g.box(x0 + .4, y, cz, .4, 1.5, Math.min(d * .5, 3), C.metal);
    }
  }
  function rectOf(b, r) { return { x: b.x + b.w * r.x / 100, z: b.y + b.d * r.y / 100, w: b.w * r.w / 100, d: b.d * r.d / 100 }; }
  function floorGeo(b, f, conn) {
    const g = new Geo(), y = floorY(f), cx = b.x + b.w / 2, cz = b.y + b.d / 2;
    g.box(cx, y - .35, cz, b.w + .3, .35, b.d + .3, conn ? C.conn : C.slab);
    for (const r of roomsFor(partId(b), f)) {
      const t = ROOM_TYPES[r.type] || ROOM_TYPES.other, q = rectOf(b, r);
      if (r.type === 'door') { const th = Math.max(.4, Math.min(q.w, q.d)); g.box(q.x + q.w / 2, y, q.z + q.d / 2, q.w >= q.d ? q.w : th, 2.2, q.d > q.w ? q.d : th, rgb(t.color)); continue; }
      g.box(q.x + q.w / 2, y, q.z + q.d / 2, q.w, .05, q.d, rgb(t.color));
      if (r.type !== 'corridor') for (const [px, pz, pw, pd] of [[q.x + q.w / 2, q.z, q.w, .14], [q.x + q.w / 2, q.z + q.d, q.w, .14], [q.x, q.z + q.d / 2, .14, q.d], [q.x + q.w, q.z + q.d / 2, .14, q.d]]) g.box(px, y, pz, pw, 2.9, pd, C.wallIn);
      if (r.type === 'stairs') { const along = q.w >= q.d, n = 8; for (let i = 0; i < n; i++) { const h = .38 * (i + 1); along ? g.box(q.x + q.w * (i + .5) / n, y, q.z + q.d / 2, q.w / n, h, q.d * .8, C.slab) : g.box(q.x + q.w / 2, y, q.z + q.d * (i + .5) / n, q.w * .8, h, q.d / n, C.slab); } }
      else furnish(g, r.type, q.x + .2, q.z + .2, q.w - .4, q.d - .4, y);
    }
    return g;
  }
  function wallGeo(b, f, side, conn) {
    const g = new Geo(), y = floorY(f), H = FH - .35, long = side === 'n' || side === 's', L = long ? b.w : b.d, sg = side === 's' || side === 'e' ? 1 : -1, cx = b.x + b.w / 2, cz = b.y + b.d / 2, off = (long ? b.d : b.w) / 2 - WALL / 2;
    const put = (u, yy, w, h, t, c) => long ? g.box(cx + u, y + yy, cz + sg * off, w, h, t, c) : g.box(cx + sg * off, y + yy, cz + u, t, h, w, c);
    put(0, 0, L, H, WALL, conn ? rgb('#d6e8f6') : C.wall);
    const n = Math.max(2, Math.round(L / 4.1)), s = L / n;
    for (let i = 0; i < n; i++) { const u = -L / 2 + s * (i + .5); put(u, 1, s * .74, 1.65, WALL + .1, C.frame); for (const k of [-1, 1]) put(u + k * s * .18, 1.1, s * .32, 1.45, WALL + .16, C.glass); }
    return g;
  }
  function roofGeo(b, top) {
    const g = new Geo(), y = floorY(top + 1) - .35, cx = b.x + b.w / 2, cz = b.y + b.d / 2;
    g.box(cx, y, cz, b.w + .6, .5, b.d + .6, C.wall); g.box(cx, y + .5, cz, b.w, .06, b.d, C.roof);
    for (const [x, z, w, d] of [[cx, b.y - .25, b.w + .6, .3], [cx, b.y + b.d + .25, b.w + .6, .3], [b.x - .25, cz, .3, b.d + .6], [b.x + b.w + .25, cz, .3, b.d + .6]]) g.box(x, y + .5, z, w, .8, d, C.wall);
    return g;
  }
  const rnd = (i => () => (i = (i * 16807) % 2147483647) / 2147483647)(11);
  function groundGeo() {
    const g = new Geo(), S = SITE, cx = S.x + S.w / 2, cz = S.y + S.d / 2;
    g.box(cx, -1.3, cz, S.w, 1.26, S.d, C.soil); g.box(cx, -.04, cz, S.w, .04, S.d, C.grass);
    for (const f of FACILITIES) {
      if (f.deleted) continue; const col = rgb((FACILITY_TYPES[f.type] || { color: '#cccccc' }).color), x = f.x + f.w / 2, z = f.y + f.d / 2;
      if (f.type === 'stands') for (let i = 0; i < 3; i++) g.box(x, 0, f.y + f.d * (i + .5) / 3, f.w, .5 * (i + 1), f.d / 3, i % 2 ? C.stand : C.white);
      else if (f.type === 'gate') { for (const s of [-1, 1]) g.box(f.x + (s < 0 ? .7 : f.w - .7), 0, z, 1.2, 4, 1.2, C.wall); g.box(x, 3.4, z, f.w, .6, 1.2, C.wall); }
      else g.box(x, 0, z, f.w, f.type === 'field' || f.type === 'green' ? .03 : .06, f.d, col);
    }
    for (let i = 0; i < 34; i++) { const x = S.x + 2 + rnd() * (S.w - 4), z = S.y + 2 + rnd() * (S.d - 4), r = 1.2 + rnd() * 1.2; if ([...BLDGS, ...CONNS].some(b => live(b) && x > b.x - 3 && x < b.x + b.w + 3 && z > b.y - 3 && z < b.y + b.d + 3) || FACILITIES.some(f => !f.deleted && x > f.x - 1 && x < f.x + f.w + 1 && z > f.y - 1 && z < f.y + f.d + 1)) continue; g.box(x, 0, z, .35, 2, .35, C.trunk); g.ball(x, 1.8 + r, z, r, C.leaf); g.ball(x + r * .4, 1.6 + r * 1.7, z, r * .65, C.leaf2); }
    return g;
  }

  // ---------------------------------------------------------------- 장면 만들기
  function build() {
    for (const p of parts) { p.floors.forEach(f => { del(f.floor); Object.values(f.walls).forEach(del); }); del(p.roof); }
    del(ground); parts = [];
    ground = mesh(groundGeo());
    for (const [list, conn] of [[BLDGS, false], [CONNS, true]]) for (const b of list) {
      if (!live(b)) continue;
      const fs = [...b.fs].filter(f => f >= 1).sort((a, c) => a - c), top = Math.max(...fs), floors = [];
      for (const f of fs) floors.push({ f, floor: mesh(floorGeo(b, f, conn)), walls: Object.fromEntries('nsew'.split('').map(s => [s, mesh(wallGeo(b, f, s, conn))])) });
      const base = fs[0] > 1 ? mesh(new Geo().box(b.x + b.w / 2, -.04, b.y + b.d / 2, b.w - .4, floorY(fs[0]) - .35 + .04, b.d - .4, C.base)) : null;
      parts.push({ b, conn, floors, top, base, roof: mesh(roofGeo(b, top)) });
    }
    dirty = true;
  }
  const NORMAL = { n: [0, -1], s: [0, 1], e: [1, 0], w: [-1, 0] };
  const I4 = new Float32Array([1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1]);
  function items() {
    const out = [[ground, I4]], cx = Math.sin(view.yaw), cz = Math.cos(view.yaw), maxF = maxFloor();
    for (const p of parts) {
      if (!shown(p.b)) continue;
      const topShown = Math.min(maxF, p.top); if (p.base) out.push([p.base, I4]);
      for (const f of p.floors) {
        if (f.f > topShown) continue; out.push([f.floor, I4]);
        const open = view.cut;
        for (const s of 'nsew') { const [u, v] = NORMAL[s]; if (open && u * cx + v * cz > .12) continue; out.push([f.walls[s], I4]); }
      }
      if (!view.cut && topShown === p.top) out.push([p.roof, I4]);
    }
    return out;
  }
  const colorOf = c => { try { return cameraColor(c, false); } catch { return '#dc2626'; } };
  function camPoint(c) {
    const b = BLDGS.find(b => b.id === c.b) || CONNS.find(b => b.id === c.b);
    const y = c.f === 0 || c.f === null || c.f === undefined ? 3 : c.f === 5 ? (b ? Math.max(...b.fs) : 4) * FH + 1 : floorY(c.f) + 2.6, ground = c.f === 0 || c.f === null || c.f === undefined ? .15 : c.f === 5 ? y - 1 : floorY(c.f) + .2;
    return { x: c.x, y, z: c.y, ground };
  }
  function visibleCameras() {
    if (!document.getElementById('markers').checked) return [];
    return filtered().filter(c => c.x !== null && c.y !== null && c.f !== -1 && c.f !== undefined);
  }
  function cameraGeo(list) {
    const g = new Geo(), cg = new Geo(); markers = [];
    for (const c of list) {
      const p = camPoint(c), col = rgb(colorOf(c).length === 7 ? colorOf(c) : '#dc2626'); markers.push({ c, p });
      g.box(p.x, p.y - .15, p.z, .7, .35, .7, col); g.box(p.x, p.y - .45, p.z, .12, .3, .12, C.metal);
      if (document.getElementById('coverage').checked && c.angle !== null && c.angle !== undefined) {
        const a = c.angle * Math.PI / 180, half = (c.fov ?? 70) * Math.PI / 360, len = c.range ?? 6, N = 14;
        const pt = t => [p.x + len * Math.sin(t), p.ground, p.z - len * Math.cos(t)];
        for (let i = 0; i < N; i++) cg.tri([p.x, p.ground, p.z], pt(a - half + 2 * half * i / N), pt(a - half + 2 * half * (i + 1) / N), col);
      }
    }
    return [g, cg];
  }

  // ---------------------------------------------------------------- WebGL
  const VS = `#version 300 es
layout(location=0) in vec3 p;layout(location=1) in vec3 n;layout(location=2) in vec3 c;uniform mat4 V,L;out vec3 N,K;out vec4 H;void main(){N=n;K=c;H=L*vec4(p,1.);gl_Position=V*vec4(p,1.);}`;
  const FS = `#version 300 es
precision highp float;precision highp sampler2DShadow;in vec3 N,K;in vec4 H;uniform sampler2DShadow T;uniform vec3 D;uniform float A;out vec4 o;
void main(){vec3 n=normalize(N);float d=max(dot(n,D),0.);vec3 h=H.xyz*.5+.5;float s=0.;for(int i=-1;i<=1;i++)for(int j=-1;j<=1;j++)s+=texture(T,vec3(h.xy+vec2(i,j)*1.4/2048.,h.z-.0015));s/=9.;
if(h.x<0.||h.x>1.||h.y<0.||h.y>1.)s=1.;vec3 amb=mix(vec3(.50,.48,.47),vec3(.66,.70,.76),n.y*.5+.5);o=vec4(K*(amb+vec3(.52,.48,.41)*d*s)*A,A);}`;
  const DS = `#version 300 es
layout(location=0) in vec3 p;uniform mat4 L;void main(){gl_Position=L*vec4(p,1.);}`, DF = `#version 300 es
precision mediump float;void main(){}`;
  function prog(v, f, names) { const p = gl.createProgram(); for (const [t, s] of [[gl.VERTEX_SHADER, v], [gl.FRAGMENT_SHADER, f]]) { const h = gl.createShader(t); gl.shaderSource(h, s); gl.compileShader(h); if (!gl.getShaderParameter(h, gl.COMPILE_STATUS)) throw Error(gl.getShaderInfoLog(h)); gl.attachShader(p, h); } gl.linkProgram(p); const u = {}; for (const k of names) u[k] = gl.getUniformLocation(p, k); return { p, u }; }
  function mesh(g) { const vao = gl.createVertexArray(), buf = gl.createBuffer(); gl.bindVertexArray(vao); gl.bindBuffer(gl.ARRAY_BUFFER, buf); gl.bufferData(gl.ARRAY_BUFFER, new Float32Array(g.a), gl.STATIC_DRAW); for (let i = 0; i < 3; i++) { gl.enableVertexAttribArray(i); gl.vertexAttribPointer(i, 3, gl.FLOAT, false, 36, i * 12); } gl.bindVertexArray(null); return { vao, buf, n: g.a.length / 9 }; }
  function del(m) { if (m) { gl.deleteBuffer(m.buf); gl.deleteVertexArray(m.vao); } }
  const mul = (a, b) => { const o = new Float32Array(16); for (let c = 0; c < 4; c++) for (let r = 0; r < 4; r++) for (let k = 0; k < 4; k++) o[c * 4 + r] += a[k * 4 + r] * b[c * 4 + k]; return o; };
  const norm = v => { const l = Math.hypot(...v); return v.map(x => x / l); }, cross = (a, b) => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]], dot = (a, b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
  function look(e, t) { const z = norm([0, 1, 2].map(i => e[i] - t[i])), x = norm(cross([0, 1, 0], z)), y = cross(z, x); return new Float32Array([x[0], y[0], z[0], 0, x[1], y[1], z[1], 0, x[2], y[2], z[2], 0, -dot(x, e), -dot(y, e), -dot(z, e), 1]); }
  const SUN = norm([-.42, .78, .55]);
  function init() {
    cv = document.getElementById('gl3d'); labels = document.getElementById('labels3d');
    gl = cv.getContext('webgl2', { antialias: true, alpha: true, premultipliedAlpha: true }); if (!gl) throw Error('webgl2');
    main = prog(VS, FS, ['V', 'L', 'T', 'D', 'A']); depth = prog(DS, DF, ['L']);
    shadowTex = gl.createTexture(); gl.bindTexture(gl.TEXTURE_2D, shadowTex); gl.texStorage2D(gl.TEXTURE_2D, 1, gl.DEPTH_COMPONENT24, SM, SM);
    for (const [k, v] of [[gl.TEXTURE_COMPARE_MODE, gl.COMPARE_REF_TO_TEXTURE], [gl.TEXTURE_MIN_FILTER, gl.LINEAR], [gl.TEXTURE_MAG_FILTER, gl.LINEAR], [gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE], [gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE]]) gl.texParameteri(gl.TEXTURE_2D, k, v);
    shadowFb = gl.createFramebuffer(); gl.bindFramebuffer(gl.FRAMEBUFFER, shadowFb); gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.DEPTH_ATTACHMENT, gl.TEXTURE_2D, shadowTex, 0); gl.drawBuffers([gl.NONE]); gl.enable(gl.DEPTH_TEST);
    bindInput();
  }
  function eye() { const c = Math.cos(view.pitch); return [view.tx + view.dist * c * Math.sin(view.yaw), view.ty + view.dist * Math.sin(view.pitch), view.tz + view.dist * c * Math.cos(view.yaw)]; }
  let camMesh = null, coneMesh = null;
  function frame() {
    raf = requestAnimationFrame(frame); if (!active) return;
    const r = Math.min(2, devicePixelRatio || 1), w = Math.round(cv.clientWidth * r), h = Math.round(cv.clientHeight * r); if (!w || !h) return;
    if (cv.width !== w || cv.height !== h) { cv.width = w; cv.height = h; dirty = true; } if (!dirty) return; dirty = false;
    del(camMesh); del(coneMesh); const [cg, kg] = cameraGeo(visibleCameras()); camMesh = mesh(cg); coneMesh = mesh(kg);
    const list = items(), ce = [SITE.x + SITE.w / 2, 0, SITE.y + SITE.d / 2], R = Math.hypot(SITE.w, SITE.d) * .62, lv = look(ce.map((v, i) => v + SUN[i] * 150), ce);
    const L = mul(new Float32Array([1 / R, 0, 0, 0, 0, 1 / R, 0, 0, 0, 0, -2 / 320, 0, 0, 0, -1, 1]), lv);
    const pass = (pr, set) => { for (const [m] of set) { gl.bindVertexArray(m.vao); gl.drawArrays(gl.TRIANGLES, 0, m.n); } };
    gl.bindFramebuffer(gl.FRAMEBUFFER, shadowFb); gl.viewport(0, 0, SM, SM); gl.clear(gl.DEPTH_BUFFER_BIT); gl.useProgram(depth.p); gl.uniformMatrix4fv(depth.u.L, false, L); gl.enable(gl.POLYGON_OFFSET_FILL); gl.polygonOffset(2, 3); pass(depth, [...list, [camMesh]]); gl.disable(gl.POLYGON_OFFSET_FILL);
    const n = 5, f = 2000, t = 1 / Math.tan(.35), asp = w / h;
    VP = mul(new Float32Array([t / asp, 0, 0, 0, 0, t, 0, 0, 0, 0, -(f + n) / (f - n), -1, 0, 0, -2 * f * n / (f - n), 0]), look(eye(), [view.tx, view.ty, view.tz]));
    gl.bindFramebuffer(gl.FRAMEBUFFER, null); gl.viewport(0, 0, w, h); gl.clearColor(0, 0, 0, 0); gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);
    gl.useProgram(main.p); gl.uniformMatrix4fv(main.u.V, false, VP); gl.uniformMatrix4fv(main.u.L, false, L); gl.uniform3fv(main.u.D, SUN); gl.uniform1i(main.u.T, 0); gl.activeTexture(gl.TEXTURE0); gl.bindTexture(gl.TEXTURE_2D, shadowTex); gl.uniform1f(main.u.A, 1); pass(main, [...list, [camMesh]]);
    gl.enable(gl.BLEND); gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_ALPHA); gl.depthMask(false); gl.uniform1f(main.u.A, .28); pass(main, [[coneMesh]]); gl.depthMask(true); gl.disable(gl.BLEND);
    drawLabels();
  }
  function toScreen(p) { const v = [0, 1, 3].map(r => VP[r] * p[0] + VP[4 + r] * p[1] + VP[8 + r] * p[2] + VP[12 + r]); return v[2] <= 0 ? null : [(v[0] / v[2] * .5 + .5) * cv.clientWidth, (.5 - v[1] / v[2] * .5) * cv.clientHeight]; }
  function drawLabels() {
    const html = [];
    if (document.getElementById('labels').checked) for (const p of parts) { if (!shown(p.b) || p.conn) continue; const s = toScreen([p.b.x + p.b.w / 2, floorY(Math.min(maxFloor(), p.top) + 1) + 1, p.b.y + p.b.d / 2]); if (s) html.push(`<span class="g3d-name" style="left:${s[0]}px;top:${s[1]}px">${esc(NAMES[p.b.id] || p.b.id)}</span>`); }
    if (document.getElementById('numbers').checked) for (const { c, p } of markers) { const s = toScreen([p.x, p.y + .6, p.z]); if (s) html.push(`<button type="button" class="g3d-cam" data-cam="${esc(c.id)}" style="left:${s[0]}px;top:${s[1]}px;background:${esc(colorOf(c))}" aria-label="${c.number}번 ${esc(c.name)}">${c.number}</button>`); }
    const out = html.join(''); if (out !== labels.dataset.h) { labels.dataset.h = out; labels.innerHTML = out; }
  }

  // ---------------------------------------------------------------- 조작
  function bindInput() {
    let drag = null;
    cv.addEventListener('pointerdown', e => { drag = { x: e.clientX, y: e.clientY, pan: e.shiftKey || e.button !== 0 }; cv.setPointerCapture(e.pointerId); });
    cv.addEventListener('pointermove', e => {
      if (!drag) return; const dx = e.clientX - drag.x, dy = e.clientY - drag.y; drag.x = e.clientX; drag.y = e.clientY;
      if (drag.pan) { const k = view.dist * .0016, sy = Math.sin(view.yaw), cy = Math.cos(view.yaw); view.tx += (-dx * cy + dy * sy) * k; view.tz += (dx * sy + dy * cy) * k; }
      else { view.yaw -= dx * .006; view.pitch = Math.max(.12, Math.min(1.45, view.pitch + dy * .005)); }
      dirty = true;
    });
    cv.addEventListener('pointerup', () => { drag = null; }); cv.addEventListener('pointercancel', () => { drag = null; });
    cv.addEventListener('contextmenu', e => e.preventDefault());
    cv.addEventListener('wheel', e => { e.preventDefault(); view.dist = Math.max(20, Math.min(600, view.dist * (e.deltaY > 0 ? 1.12 : 1 / 1.12))); dirty = true; }, { passive: false });
    labels.addEventListener('click', e => { const b = e.target.closest('[data-cam]'); if (b && typeof edit === 'function' && !draft && !layoutSession && !interiorSession && !siteSession) edit(b.dataset.cam); });
    document.getElementById('cut3d').addEventListener('change', e => { view.cut = e.target.checked; dirty = true; });
    document.getElementById('reset3d').addEventListener('click', () => { fit(); dirty = true; });
    new ResizeObserver(() => { dirty = true; }).observe(cv);
  }
  function fit() { const asp = cv && cv.clientHeight ? cv.clientWidth / cv.clientHeight : 1.6; Object.assign(view, { yaw: -.5, pitch: .55, dist: Math.max(SITE.w, SITE.d) * 1.6 / Math.min(1, asp), tx: SITE.x + SITE.w / 2, ty: 0, tz: SITE.y + SITE.d / 2 }); }

  function open() {
    if (active) { sync(); return; } const root = ROOT(); if (ok === false) return;
    root.hidden = false; root.parentElement.classList.add('is3d');
    if (ok === null) { try { init(); ok = true; fit(); } catch (err) { ok = false; root.hidden = true; root.parentElement.classList.remove('is3d'); toast('이 PC에서는 입체 3D를 쓸 수 없습니다(WebGL2 필요). 2D·3D 구조도를 이용하세요.'); mode = 3; render(); return; } }
    active = true; sig = ''; sync(); if (!raf) frame();
  }
  function close() { if (!active && ok !== null) return; const root = ROOT(); root.hidden = true; root.parentElement.classList.remove('is3d'); active = false; }
  function sync() {
    if (!active) return; const s = JSON.stringify([BLDGS, CONNS, SITE, FACILITIES, INTERIORS]);
    if (s !== sig) { sig = s; build(); } dirty = true;
  }
  return { open, close, sync, get active() { return active; } };
})();

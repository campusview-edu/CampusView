// 자유 시점 화면. 목표 시점(goal)을 조작하면 실제 시점(view)이 부드럽게 따라갑니다.
import { Pipeline } from './engine/pipeline.js';
import { World } from './engine/world.js';
import { applyLight } from './engine/light.js';
import { drawLabels } from './engine/labels.js';
import { parseLoose, floorName } from './engine/spec.js';
import { PLINTH } from './engine/building.js';
import { Raycaster, Vector2 } from 'three';
import PRESETS from './engine/presets.js';
const QKEY = 'campusview-kit-quality', $ = id => document.getElementById(id), cv = $('gl'), ov = $('ov'), g = ov.getContext('2d'), still = matchMedia('(prefers-reduced-motion: reduce)'), clamp = (x, a, b) => Math.min(b, Math.max(a, x));
const back = { yaw: 0 }, near = (a, to) => a + Math.round((to - a) / 6.28318531) * 6.28318531; // near: 가장 짧게 도는 쪽
let pipe, world, view = {}, goal = {}, home = {}, last = 0, time = 0, scale = 1, slow = 0, dirty = true, floor = null, room = null, shown = []; const kept = new Set(), ray = new Raycaster();
function size() { const d = Math.min(devicePixelRatio || 1, pipe.fast ? .8 : 1.5) * scale, o = Math.min(devicePixelRatio || 1, 2); pipe.resize(Math.max(320, Math.round(innerWidth * d)), Math.max(200, Math.round(innerHeight * d))); ov.width = innerWidth * o; ov.height = innerHeight * o; dirty = true; }
function setWorld(w) {
  if (world) { pipe.scene.remove(world.group); world.dispose(); } world = w; pipe.scene.add(w.group); w.use(); kept.clear(); $('ex').value = 0; floor = room = null; buildLists(); const b = w.box, W = Math.max(46, b.x2 - b.x1);
  home = { yaw: .52, pitch: .20, dist: Math.max(W * 1.12 * wide(), b.h * 2.3), x: b.cx, y: b.h * .5, z: b.cz + 6, ex: 0, dim: 0 }; goal = { ...home }; view = { ...home }; $('name').textContent = w.spec.name; $('info').textContent = `${w.spec.buildings.length}개 동, ${w.count.solid}실. 화면은 제품의 실제 지도와 다릅니다.`; dirty = true; show();
}
function draw() {
  const e = view.ex, k = Math.max(clamp(e * 2, 0, 1), view.dim), pt = Math.min(1.5, view.pitch + e * .24), q = Math.cos(pt), c = pipe.cam, { top, under, gap } = world, ty = view.y + e * ((top - 1 + under) * gap + under * 3.6) / 2, far = view.dist + e * (top + under) * gap * 1.5; world.setGrow(1).setExplode(e).applyFloor(); if (world.inside) world.inside.mesh.userData.grow = clamp((view.dim - .4) * 2, 0, 1); applyLight(pipe, world, k, far); world.site.clouds.visible = k < .6; pipe.U.uTime.value = time;
  c.position.set(view.x + Math.sin(view.yaw) * q * far, Math.max(1.1, ty + Math.sin(pt) * far), view.z + Math.cos(view.yaw) * q * far); c.up.set(0, 1, 0); c.lookAt(view.x, ty, view.z); c.fov = 36; c.updateProjectionMatrix(); c.updateMatrixWorld();
  pipe.look.focus = far; pipe.look.aper = pipe.fast ? 0 : .004; if (pipe.fast) pipe.look.rays = 0; for (const m of world.site.root.children) if (m.userData.tuft) m.visible = !pipe.fast; pipe.focusArea.c.set(view.x, k * ty, view.z); pipe.focusArea.r = clamp(far * .95, 38, 95); pipe.render(); shown = drawLabels(g, c, world, { size: Math.max(13, innerHeight * .0165) * ov.height / innerHeight, alpha: Math.max(clamp((e - .55) * 4, 0, 1), clamp((view.dim - .6) * 3, 0, 1)), kept, only: floor, sel: room });
}
function loop(now) {
  const dt = Math.min(.1, (now - last) / 1000); last = now; let move = 0; const k = still.matches ? 1 : 1 - Math.exp(-dt * 7); for (const n in goal) { const d = goal[n] - view[n]; if (Math.abs(d) > 1e-4) { view[n] += d * k; move = 1; } } if (world.stepFloor(floor, still.matches ? 1 : dt * 1.7)) move = 1;
  if (!still.matches && !document.hidden) { time += dt; dirty = true; } if ((dirty || move) && !$('dlg').open) { dirty = false; draw(); slow = dt > .042 ? slow + 1 : Math.max(0, slow - .5); if (slow > 24 && scale > .45) { scale *= .8; slow = 0; size(); } } requestAnimationFrame(loop); // 느린 컴퓨터에서는 해상도를 단계적으로 낮춤
}
// ---- 층과 실 고르기
function buildLists() {
  $('floors').replaceChildren(...[null, ...world.floorList].map(f => { const b = document.createElement('button'); b.textContent = f == null ? '전체' : floorName(f); b.dataset.f = f ?? ''; b.onclick = () => pickFloor(f); return b; }));
  const groups = new Map(); world.labels.forEach((l, i) => { const k = `${l.b.b.name} ${floorName(l.F.f)}`; if (!groups.has(k)) { const o = document.createElement('optgroup'); o.label = k; groups.set(k, o); } groups.get(k).append(new Option(l.text, i)); }); $('find').replaceChildren(new Option('실 찾기', ''), ...groups.values());
}
function show() {
  for (const b of $('floors').children) b.setAttribute('aria-pressed', b.dataset.f === String(floor ?? '')); $('find').value = room ? world.labels.indexOf(room) : ''; $('card').hidden = !room; dirty = true; if (!room) return;
  $('cName').textContent = room.text; $('cWhere').textContent = `${room.b.b.name} ${floorName(room.F.f)}, ${room.kind}`; $('cSize').textContent = `가로 ${room.r.w.toFixed(1)}m, 세로 ${room.r.d.toFixed(1)}m, 약 ${Math.round(room.area)}㎡ (배치로 계산한 값)`; const one = mates().length < 2; $('cPrev').disabled = $('cNext').disabled = one;
}
const wide = () => Math.max(1, 1.25 / (innerWidth / innerHeight)), mates = () => world.labels.filter(l => l.b === room.b && l.F === room.F);
function pickFloor(f, b) {
  if (room) { goal.yaw = back.yaw; world.lookInto(null); } floor = f; room = null; goal.ex = 0; $('ex').value = 0; goal.dim = f == null ? 0 : 1; if (f == null) Object.assign(goal, { y: home.y, x: home.x, z: home.z, dist: home.dist, pitch: home.pitch });
  else { const on = b ? [b] : world.blds.filter(b => b.floors.some(F => F.f === f)), F = on[0].floors.find(F => F.f === f), x1 = Math.min(...on.map(b => b.b.x)), x2 = Math.max(...on.map(b => b.b.x + b.b.w)), z1 = Math.min(...on.map(b => b.b.y)), z2 = Math.max(...on.map(b => b.b.y + b.b.d)); // 그 층이 있는 건물만 화면에 맞춥니다
    Object.assign(goal, { y: PLINTH + Math.max(0, F.y) + 1, x: (x1 + x2) / 2, z: (z1 + z2) / 2, dist: Math.max(38, Math.max(x2 - x1, (z2 - z1) * 1.3) * 1.3 * wide()), pitch: .72 }); } show();
}
// 실을 정면에서 들여다봅니다. 실의 너비와 벽 높이가 화면에 꽉 차는 거리를 화각(36도)에서 계산합니다.
function pickRoom(l) {
  if (!room) back.yaw = goal.yaw; pickFloor(l.F.f, l.b); room = l; const t = Math.tan(Math.PI / 10), h = l.r.type === 'gym' ? 5 : 3, dist = Math.max((l.r.w + .8) / 2 / (t * innerWidth / innerHeight), (h + 2.6) / 2 / t) + l.r.d / 2, s = world.lookInto(l, pipe.mat, dist);
  Object.assign(goal, { x: l.b.b.x + l.lx, z: l.b.b.y + l.lz, y: PLINTH + Math.max(0, l.F.y) + h * .30, dist, pitch: .46, yaw: near(s > 0 ? 0 : Math.PI, view.yaw) }); show();
}
function step(d) { const m = mates(); pickRoom(m[(m.indexOf(room) + d + m.length) % m.length]); }
function closeRoom() { const { b, F } = room; pickFloor(F.f, b); }
function tap(e) {
  const o = ov.width / innerWidth, x = e.clientX * o, y = e.clientY * o, hit = shown.find(q => Math.abs(q.x - x) < q.w / 2 + 4 && Math.abs(q.y - y) < q.h / 2 + 4); if (hit) return pickRoom(hit.l);
  ray.setFromCamera(new Vector2(e.clientX / innerWidth * 2 - 1, 1 - e.clientY / innerHeight * 2), pipe.cam); const p = world.pick(ray.ray.origin, ray.ray.direction, view.ex); if (p?.l) pickRoom(p.l); else if (p && !p.F.open && view.ex < .5) pickFloor(p.F.f, p.b); else if (room) closeRoom();
}
const turn = (dx, dy) => { goal.yaw -= dx * .005; goal.pitch = clamp(goal.pitch + dy * .004, .015, 1.5); }, zoom = f => { goal.dist = clamp(goal.dist * f, 9, Math.max(230, home.dist * 1.6)); };
const pan = (dx, dy) => { const k = goal.dist * .0011, s = Math.sin(goal.yaw), c = Math.cos(goal.yaw), b = world.spec.site, up = goal.pitch < .5; goal.x = clamp(goal.x - (dx * c + (up ? 0 : dy * s)) * k, b.x, b.x + b.w); goal.z = clamp(goal.z + (dx * s - (up ? 0 : dy * c)) * k, b.y, b.y + b.d); if (up) goal.y = clamp(goal.y + dy * k, 1.4, world.box.h + 12); };
let press = null; const ptr = new Map(); cv.onpointerdown = e => { cv.setPointerCapture(e.pointerId); ptr.set(e.pointerId, e); press = ptr.size === 1 && e.button === 0 && !e.shiftKey ? e : null; }; cv.onpointercancel = e => { ptr.delete(e.pointerId); press = null; };
cv.onpointerup = e => { ptr.delete(e.pointerId); if (press) { press = null; tap(e); } };
cv.onpointermove = e => { const p = ptr.get(e.pointerId); if (!p) return; if (press) { if (Math.hypot(e.clientX - press.clientX, e.clientY - press.clientY) < 6) return; press = null; } const dx = e.clientX - p.clientX, dy = e.clientY - p.clientY; if (ptr.size === 2) { const o = [...ptr].find(([k]) => k !== e.pointerId)[1], d = q => Math.hypot(q.clientX - o.clientX, q.clientY - o.clientY); zoom(d(p) / Math.max(1, d(e))); pan(dx / 2, dy / 2); } else if (e.buttons === 2 || e.shiftKey) pan(dx, dy); else turn(dx, dy); ptr.set(e.pointerId, e); };
cv.oncontextmenu = e => e.preventDefault(); cv.addEventListener('wheel', e => { e.preventDefault(); zoom(Math.exp(e.deltaY * .001)); }, { passive: false });
cv.onkeydown = e => { const a = { ArrowLeft: [40, 0], ArrowRight: [-40, 0], ArrowUp: [0, 40], ArrowDown: [0, -40] }[e.key]; if (a) (e.shiftKey ? pan : turn)(...a); else if (e.key === '+' || e.key === '=') zoom(.88); else if (e.key === '-') zoom(1.14); else if (e.key === 'Escape' && room) closeRoom(); else if (e.key === 'Escape' && floor != null) pickFloor(null); else return; e.preventDefault(); };
$('quality').onchange = e => { pipe.fast = e.target.value === 'low'; scale = 1; slow = 0; size(); try { localStorage.setItem(QKEY, e.target.value); } catch { /* 이번에만 적용 */ } };
$('ex').oninput = e => { const v = +e.target.value; if (floor != null) pickFloor(null); e.target.value = v; goal.ex = v; }; $('home').onclick = () => { view.yaw = Math.atan2(Math.sin(view.yaw - home.yaw), Math.cos(view.yaw - home.yaw)) + home.yaw; if (room) world.lookInto(null); floor = room = null; goal = { ...home }; $('ex').value = 0; show(); };
$('find').onchange = e => { if (e.target.value !== '') pickRoom(world.labels[+e.target.value]); else if (room) closeRoom(); }; $('cPrev').onclick = () => step(-1); $('cNext').onclick = () => step(1); $('cClose').onclick = () => { closeRoom(); cv.focus({ preventScroll: true }); };
const fill = k => { $('json').value = JSON.stringify(PRESETS[k], null, 2); }; fill('showcase'); $('sample').onchange = e => fill(e.target.value); $('edit').onclick = () => $('dlg').showModal(); $('file').onchange = async e => { const f = e.target.files[0]; if (!f) return; $('json').value = await f.text(); $('msg').textContent = `${f.name}을 읽었습니다. 「이 학교로 보기」를 누르세요. 파일은 이 컴퓨터 밖으로 나가지 않습니다.`; e.target.value = ''; }; $('close').onclick = () => $('dlg').close();
$('copy').onclick = async () => { try { await navigator.clipboard.writeText(await (await fetch('./PROMPT.md')).text()); $('msg').textContent = '복사했습니다. GPT나 Gemini에 붙여 넣고 학교를 설명하세요.'; } catch { $('msg').textContent = '복사하지 못했습니다. design-kit/PROMPT.md를 열어 직접 복사하세요.'; } };
$('apply').onclick = () => { let w; try { w = new World(parseLoose($('json').value), pipe); if (!w.blds.length) throw new Error('건물이 없습니다. buildings에 건물을 넣어 주세요.'); } catch (e) { $('msg').textContent = '이 학교를 만들지 못했습니다. ' + e.message; return; } setWorld(w); $('msg').textContent = [`입력 ${w.count.input}실, 도면 ${w.count.plan}실, 3D ${w.count.solid}실`, ...w.notes.map(n => n.text)].join('\n'); if (!w.notes.length) $('dlg').close(); };
(async () => { try {
  if (!document.createElement('canvas').getContext('webgl2')) throw new Error('이 브라우저는 WebGL2를 쓸 수 없습니다. 최신 크롬이나 엣지에서 열어 주세요.');
  await document.fonts.load('700 20px Batang5', '가Aa'); await new Promise(r => setTimeout(r, 30)); pipe = new Pipeline(cv, { shadow: innerWidth > 700 ? 4096 : 2048 }); try { pipe.fast = localStorage.getItem(QKEY) === 'low'; } catch { /* 저장이 막히면 고품질로 시작 */ } $('quality').value = pipe.fast ? 'low' : 'high'; size(); setWorld(new World(PRESETS.showcase, pipe)); draw(); $('load').hidden = true; addEventListener('resize', size); requestAnimationFrame(loop);
} catch (e) { $('load').textContent = '화면을 열지 못했습니다. ' + e.message; } })();

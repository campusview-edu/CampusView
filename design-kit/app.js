// 자유 시점 화면. 목표 시점(goal)을 조작하면 실제 시점(view)이 부드럽게 따라갑니다.
import { Pipeline } from './engine/pipeline.js';
import { World } from './engine/world.js';
import { applyLight } from './engine/light.js';
import { drawLabels } from './engine/labels.js';
import { parseLoose } from './engine/spec.js';
import PRESETS from './engine/presets.js';
const $ = id => document.getElementById(id), cv = $('gl'), ov = $('ov'), g = ov.getContext('2d'), still = matchMedia('(prefers-reduced-motion: reduce)'), clamp = (x, a, b) => Math.min(b, Math.max(a, x));
let pipe, world, view = {}, goal = {}, home = {}, last = 0, time = 0, scale = 1, slow = 0, dirty = true; const kept = new Set();
function size() { const d = Math.min(devicePixelRatio || 1, 1.5) * scale, o = Math.min(devicePixelRatio || 1, 2); pipe.resize(Math.max(320, Math.round(innerWidth * d)), Math.max(200, Math.round(innerHeight * d))); ov.width = innerWidth * o; ov.height = innerHeight * o; dirty = true; }
function setWorld(w) {
  if (world) { pipe.scene.remove(world.group); world.dispose(); } world = w; pipe.scene.add(w.group); w.use(); kept.clear(); $('ex').value = 0; const b = w.box, W = Math.max(46, b.x2 - b.x1);
  home = { yaw: .52, pitch: .20, dist: W * 1.12 * Math.max(1, 1.25 / (innerWidth / innerHeight)), x: b.cx, y: b.h * .5, z: b.cz + 6, ex: 0 }; goal = { ...home }; view = { ...home }; $('name').textContent = w.spec.name; $('info').textContent = `${w.spec.buildings.length}개 동, ${w.count.solid}실. 화면은 제품의 실제 지도와 다릅니다.`; dirty = true;
}
function draw() {
  const e = view.ex, k = clamp(e * 2, 0, 1), top = Math.max(...world.blds.map(b => b.floors.length)), pt = Math.min(1.5, view.pitch + e * .24), q = Math.cos(pt), c = pipe.cam, ty = view.y + e * (top - 1) * 3.1, far = view.dist * (1 + e * .10 * top); world.setGrow(1).setExplode(e); applyLight(pipe, world, k); world.site.clouds.visible = k < .6; pipe.U.uTime.value = time;
  c.position.set(view.x + Math.sin(view.yaw) * q * far, Math.max(1.1, ty + Math.sin(pt) * far), view.z + Math.cos(view.yaw) * q * far); c.up.set(0, 1, 0); c.lookAt(view.x, ty, view.z); c.fov = 36; c.updateProjectionMatrix(); c.updateMatrixWorld();
  pipe.look.focus = far; pipe.look.aper = .004; pipe.focusArea.c.set(view.x, k * ty, view.z); pipe.focusArea.r = clamp(far * .95, 38, 95); pipe.render(); drawLabels(g, c, world, Math.max(13, innerHeight * .0165) * ov.height / innerHeight, clamp((e - .55) * 4, 0, 1), kept);
}
function loop(now) {
  const dt = Math.min(.1, (now - last) / 1000); last = now; let move = 0; const k = still.matches ? 1 : 1 - Math.exp(-dt * 7); for (const n in goal) { const d = goal[n] - view[n]; if (Math.abs(d) > 1e-4) { view[n] += d * k; move = 1; } }
  if (!still.matches && !document.hidden) { time += dt; dirty = true; } if ((dirty || move) && !$('dlg').open) { dirty = false; draw(); slow = dt > .042 ? slow + 1 : Math.max(0, slow - .5); if (slow > 24 && scale > .45) { scale *= .8; slow = 0; size(); } } requestAnimationFrame(loop); // 느린 컴퓨터에서는 해상도를 단계적으로 낮춤
}
const turn = (dx, dy) => { goal.yaw -= dx * .005; goal.pitch = clamp(goal.pitch + dy * .004, .015, 1.5); }, zoom = f => { goal.dist = clamp(goal.dist * f, 9, 230); };
const pan = (dx, dy) => { const k = goal.dist * .0011, s = Math.sin(goal.yaw), c = Math.cos(goal.yaw), b = world.spec.site, up = goal.pitch < .5; goal.x = clamp(goal.x - (dx * c + (up ? 0 : dy * s)) * k, b.x, b.x + b.w); goal.z = clamp(goal.z + (dx * s - (up ? 0 : dy * c)) * k, b.y, b.y + b.d); if (up) goal.y = clamp(goal.y + dy * k, 1.4, world.box.h + 12); };
const ptr = new Map(); cv.onpointerdown = e => { cv.setPointerCapture(e.pointerId); ptr.set(e.pointerId, e); }; cv.onpointerup = cv.onpointercancel = e => ptr.delete(e.pointerId);
cv.onpointermove = e => { const p = ptr.get(e.pointerId); if (!p) return; const dx = e.clientX - p.clientX, dy = e.clientY - p.clientY; if (ptr.size === 2) { const o = [...ptr].find(([k]) => k !== e.pointerId)[1], d = q => Math.hypot(q.clientX - o.clientX, q.clientY - o.clientY); zoom(d(p) / Math.max(1, d(e))); pan(dx / 2, dy / 2); } else if (e.buttons === 2 || e.shiftKey) pan(dx, dy); else turn(dx, dy); ptr.set(e.pointerId, e); };
cv.oncontextmenu = e => e.preventDefault(); cv.addEventListener('wheel', e => { e.preventDefault(); zoom(Math.exp(e.deltaY * .001)); }, { passive: false });
cv.onkeydown = e => { const a = { ArrowLeft: [40, 0], ArrowRight: [-40, 0], ArrowUp: [0, 40], ArrowDown: [0, -40] }[e.key]; if (a) (e.shiftKey ? pan : turn)(...a); else if (e.key === '+' || e.key === '=') zoom(.88); else if (e.key === '-') zoom(1.14); else return; e.preventDefault(); };
$('ex').oninput = e => { goal.ex = +e.target.value; }; $('home').onclick = () => { view.yaw = Math.atan2(Math.sin(view.yaw - home.yaw), Math.cos(view.yaw - home.yaw)) + home.yaw; goal = { ...home }; $('ex').value = 0; };
const fill = k => { $('json').value = JSON.stringify(PRESETS[k], null, 2); }; fill('showcase'); $('sample').onchange = e => fill(e.target.value); $('edit').onclick = () => $('dlg').showModal(); $('close').onclick = () => $('dlg').close();
$('copy').onclick = async () => { try { await navigator.clipboard.writeText(await (await fetch('./PROMPT.md')).text()); $('msg').textContent = '복사했습니다. GPT나 Gemini에 붙여 넣고 학교를 설명하세요.'; } catch { $('msg').textContent = '복사하지 못했습니다. design-kit/PROMPT.md를 열어 직접 복사하세요.'; } };
$('apply').onclick = () => { let w; try { w = new World(parseLoose($('json').value), pipe); if (!w.blds.length) throw new Error('건물이 없습니다. buildings에 건물을 넣어 주세요.'); } catch (e) { $('msg').textContent = '이 학교를 만들지 못했습니다. ' + e.message; return; } setWorld(w); $('msg').textContent = [`입력 ${w.count.input}실, 도면 ${w.count.plan}실, 3D ${w.count.solid}실`, ...w.notes.map(n => n.text)].join('\n'); if (!w.notes.length) $('dlg').close(); };
(async () => { try {
  if (!document.createElement('canvas').getContext('webgl2')) throw new Error('이 브라우저는 WebGL2를 쓸 수 없습니다. 최신 크롬이나 엣지에서 열어 주세요.');
  await document.fonts.load('700 20px Batang5', '가Aa'); await new Promise(r => setTimeout(r, 30)); pipe = new Pipeline(cv, { shadow: innerWidth > 700 ? 4096 : 2048 }); size(); setWorld(new World(PRESETS.showcase, pipe)); draw(); $('load').hidden = true; addEventListener('resize', size); requestAnimationFrame(loop);
} catch (e) { $('load').textContent = '화면을 열지 못했습니다. ' + e.message; } })();

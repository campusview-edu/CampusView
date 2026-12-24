// 화면: 재생·장면 이동·자유 시점·학교 바꾸기. 그리는 일은 engine/ 이 합니다.
import { Pipeline } from './engine/pipeline.js';
import { Film, DURATION } from './engine/film.js';
import { Saga, SAGA_DURATION, renderSaga } from './engine/saga.js';
import { renderScore } from './engine/score.js';
import { World } from './engine/world.js';
import { LIGHT, applyLight } from './engine/light.js';
import { parseLoose } from './engine/spec.js';
import PRESETS from './engine/presets.js';
const $ = id => document.getElementById(id), cv = $('gl'), ov = $('ov'), tick = () => new Promise(r => setTimeout(r, 30));
const CUTS = { saga: [0, 9, 18, 25, 35, 43], film: [0, 6, 13, 16, 19, 26, 31, 33, 35, 37] }, LEN = { saga: SAGA_DURATION, film: DURATION };
let pipe, raw = PRESETS.showcase, mode = 'saga', show = {}, t = 0, playing = false, last = 0, scale = 1, sound = true, ac, src, buf = {}, slow = 0, wake = 0;
const view = { yaw: .55, pitch: .42, dist: 110, tx: 60, ty: 6, tz: 34 };
function size() { const w = innerWidth, h = innerHeight, d = Math.min(devicePixelRatio || 1, 1.5) * scale; pipe.resize(Math.max(320, Math.round(w * d)), Math.max(200, Math.round(h * d))); const o = Math.min(devicePixelRatio || 1, 2); ov.width = w * o; ov.height = h * o; }
function current() {
  if (!show[mode]) { if (mode === 'saga') show.saga = new Saga(pipe, raw, ov); else if (mode === 'film') show.film = new Film(pipe, raw, PRESETS, ov); else { const w = new World(raw, pipe); pipe.scene.add(w.group); w.setGrow(1); const b = w.box; Object.assign(view, { tx: b.cx, ty: b.h * .5, tz: b.cz + 8, dist: Math.max(55, (b.x2 - b.x1) * 1.35) }); show.free = { root: w.group, w, dispose() { pipe.scene.remove(w.group); w.dispose(); } }; } }
  for (const k in show) show[k].root.visible = k === mode; const s = show[mode]; if (mode !== 'saga') { pipe.U.uReal.value = pipe.U.uMist.value = 0; pipe.look.rays = 0; }
  if (mode === 'film') s.used = null; else s.w.use(); return s;
}
function draw() {
  const s = show[mode]; if (mode !== 'free') { s.seek(t); pipe.render(); s.overlay(t); $('seek').value = t; return; }
  const c = pipe.cam, q = Math.cos(view.pitch); applyLight(pipe, LIGHT.morning); Object.assign(pipe.look, { fade: 0, aper: 0 }); pipe.U.uReveal.value = pipe.U.uPlanDraw.value = 1e4; pipe.U.uPaper.value = 0; c.up.set(0, 1, 0); c.position.set(view.tx + Math.sin(view.yaw) * q * view.dist, Math.max(1.2, view.ty + Math.sin(view.pitch) * view.dist), view.tz + Math.cos(view.yaw) * q * view.dist); c.lookAt(view.tx, view.ty, view.tz); c.fov = 36; c.updateProjectionMatrix(); c.updateMatrixWorld(); pipe.focusArea.c.set(view.tx, 0, view.tz); pipe.focusArea.r = 85;
  s.w.setGrow(1).setExplode(+$('ex').value); pipe.render(); const g = ov.getContext('2d'); g.clearRect(0, 0, ov.width, ov.height); if (+$('ex').value > .55) import('./engine/film.js').then(m => m.labels(g, (s.p = pipe, s), s.w, 9, ov.width, ov.height, Math.max(13, innerHeight * .017) * ov.height / innerHeight));
}
let dirty = true;
function loop(now) {
  const dt = Math.min(.1, (now - last) / 1000); last = now; if (playing && mode !== 'free') { t = src && ac?.state === 'running' && !document.hidden ? Math.max(t, ac.currentTime - src.zero) : t + dt; if (t >= LEN[mode] - .02) { t = LEN[mode] - .02; stop(); } dirty = true;
    // 느린 컴퓨터에서는 해상도를 단계적으로 낮춥니다
    slow = dt > .042 ? slow + 1 : Math.max(0, slow - .5); if (slow > 24 && scale > .45) { scale *= .8; slow = 0; size(); } }
  if (dirty) { dirty = false; draw(); } $('bar').classList.toggle('idle', playing && mode !== 'free' && now - wake > 2600 && !$('bar').contains(document.activeElement?.matches(':focus-visible') ? document.activeElement : null)); requestAnimationFrame(loop);
}
function stopSound() { if (src) { try { src.stop(); } catch { /* 이미 끝남 */ } src = null; } }
function startSound() { stopSound(); if (!sound || mode === 'free') return; ac ??= new AudioContext(); ac.resume(); const rate = mode === 'saga' ? 32000 : 44100; if (!buf[mode]) { const [l, r] = mode === 'saga' ? renderSaga(rate) : renderScore(rate), b = ac.createBuffer(2, l.length, rate); b.copyToChannel(l, 0); b.copyToChannel(r, 1); buf[mode] = b; } const n = ac.createBufferSource(); n.buffer = buf[mode]; n.connect(ac.destination); n.start(0, t); n.zero = ac.currentTime - t; src = n; }
function stop() { playing = false; stopSound(); label(); }
function play() { if (t >= LEN[mode] - .1) t = 0; playing = true; startSound(); label(); }
function label() { $('play').textContent = playing ? '멈춤' : t >= (LEN[mode] || 1) - .1 ? '다시 보기' : '재생'; $('snd').setAttribute('aria-pressed', sound); const f = mode === 'free'; for (const k of ['play', 'seek', 'prev', 'next', 'snd']) $(k).hidden = f; $('exl').hidden = !f; $('seek').max = LEN[mode] || 1; $('mode').value = mode; dirty = true; }
function enter(m) { stop(); mode = m; t = 0; current(); $('title').hidden = true; $('bar').hidden = $('note').hidden = false; label(); }
const jump = v => { t = Math.min(LEN[mode] - .02, Math.max(0, v)); if (playing) startSound(); label(); };
$('go').onclick = () => { enter('saga'); play(); }; $('mute').onclick = () => { sound = false; enter('saga'); play(); }; $('roam').onclick = () => enter('free');
$('play').onclick = () => playing ? stop() : play(); $('seek').oninput = e => { const p = playing; if (p) { stopSound(); } t = +e.target.value; dirty = true; }; $('seek').onchange = () => jump(t); $('next').onclick = () => jump((CUTS[mode].find(c => c > t + .05) ?? LEN[mode] - .1)); $('prev').onclick = () => jump([...CUTS[mode]].reverse().find(c => c < t - 1) ?? 0);
$('snd').onclick = () => { sound = !sound; if (playing) sound ? startSound() : stopSound(); label(); }; $('mode').onchange = e => { enter(e.target.value); if (mode !== 'free') play(); }; $('ex').oninput = () => { dirty = true; };
const fill = k => { $('json').value = JSON.stringify(PRESETS[k], null, 2); }; fill('showcase'); $('sample').onchange = e => fill(e.target.value); $('edit').onclick = () => { if (playing) stop(); $('dlg').showModal(); }; $('close').onclick = () => $('dlg').close();
$('copy').onclick = async () => { try { const p = await (await fetch('./PROMPT.md')).text(); await navigator.clipboard.writeText(p); $('msg').textContent = '복사했습니다. GPT나 Gemini에 붙여 넣고 학교를 설명하세요.'; } catch { $('msg').textContent = '복사하지 못했습니다. design-kit/PROMPT.md를 열어 직접 복사하세요.'; } };
$('apply').onclick = () => { let w; try { const next = parseLoose($('json').value); w = new World(next, pipe); if (!w.blds.length) throw new Error('건물이 없습니다. buildings에 건물을 넣어 주세요.'); w.dispose(); raw = next; } catch (e) { $('msg').textContent = '이 학교를 만들지 못했습니다. ' + e.message; return; } for (const k in show) show[k].dispose(); show = {}; const m = mode; enter(m); $('msg').textContent = [`입력 ${w.count.input}실, 도면 ${w.count.plan}실, 3D ${w.count.solid}실`, ...w.notes.map(n => n.text)].join('\n'); if (!w.notes.length) { $('dlg').close(); if (m !== 'free') play(); } };
addEventListener('resize', () => { if (pipe) { size(); dirty = true; } }); for (const e of ['pointermove', 'pointerdown', 'keydown']) addEventListener(e, () => { wake = performance.now(); });
addEventListener('keydown', e => { if ($('dlg').open || $('bar').hidden || /INPUT|SELECT|TEXTAREA|BUTTON/.test(e.target.tagName) || mode === 'free') return; if (e.code === 'Space') { e.preventDefault(); $('play').click(); } if (e.code === 'ArrowRight') $('next').click(); if (e.code === 'ArrowLeft') $('prev').click(); });
document.addEventListener('visibilitychange', () => { if (document.hidden && playing) stop(); });
const ptr = new Map(); cv.style.touchAction = 'none'; cv.onpointerdown = e => { cv.setPointerCapture(e.pointerId); ptr.set(e.pointerId, e); }; cv.onpointerup = cv.onpointercancel = e => ptr.delete(e.pointerId);
cv.onpointermove = e => { const p = ptr.get(e.pointerId); if (!p || mode !== 'free') return; const dx = e.clientX - p.clientX, dy = e.clientY - p.clientY; if (ptr.size === 2) { const o = [...ptr].find(([k]) => k !== e.pointerId)[1], a = Math.hypot(p.clientX - o.clientX, p.clientY - o.clientY), b = Math.hypot(e.clientX - o.clientX, e.clientY - o.clientY); view.dist = Math.min(240, Math.max(12, view.dist * a / Math.max(b, 1))); } else if (e.shiftKey || e.buttons === 2) { const k = view.dist * .0012, s = Math.sin(view.yaw), c = Math.cos(view.yaw); view.tx -= (dx * c + dy * s) * k; view.tz += (dx * s - dy * c) * k; } else { view.yaw -= dx * .005; view.pitch = Math.min(1.5, Math.max(.03, view.pitch + dy * .004)); } ptr.set(e.pointerId, e); dirty = true; };
cv.oncontextmenu = e => e.preventDefault(); cv.addEventListener('wheel', e => { if (mode !== 'free') return; e.preventDefault(); view.dist = Math.min(240, Math.max(12, view.dist * Math.exp(e.deltaY * .001))); dirty = true; }, { passive: false });
(async () => { try {
  if (!document.createElement('canvas').getContext('webgl2')) throw new Error('이 브라우저는 WebGL2를 쓸 수 없습니다. 최신 크롬이나 엣지에서 열어 주세요.');
  await Promise.all(['700 20px Batang5', '20px Jua'].map(f => document.fonts.load(f, '가Aa'))); await tick();
  pipe = new Pipeline(cv, { shadow: Math.min(devicePixelRatio, 2) * innerWidth > 1000 ? 4096 : 2048, samples: 4 }); size(); current(); t = 7; draw(); t = 0; $('load').textContent = '여섯 컷, 52초. 음악은 이 화면에서 바로 만들어집니다.'; for (const k of ['go', 'mute', 'roam']) $(k).hidden = false; $('go').focus({ preventScroll: true }); requestAnimationFrame(loop);
} catch (e) { $('load').textContent = '화면을 열지 못했습니다. ' + e.message; } })();
Object.assign(window, { __kit: { jump: v => { jump(v); stop(); }, state: () => ({ mode, t, playing }) } });

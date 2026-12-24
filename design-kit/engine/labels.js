// 실 이름표와 고른 실의 테두리. 가까운 것부터 자리를 잡고, 겹치면 뺍니다(가까이 가면 나타남).
import * as T from 'three';
import { PLINTH } from './building.js';
const V = new T.Vector3();
// opt { size, alpha, kept: 지난번에 보인 이름표, only: 보일 층(없으면 전부), sel: 고른 이름표 } → 그린 이름표의 자리(누른 곳을 찾을 때 씀)
export function drawLabels(c, cam, world, { size, alpha, kept, only = null, sel = null }) {
  const W = c.canvas.width, H = c.canvas.height, all = [], ok = []; c.clearRect(0, 0, W, H); if (alpha <= .01) return ok; c.save(); c.globalAlpha = alpha; c.font = `700 ${size}px Batang5, serif`;
  if (sel) {
    const { r } = sel, y = PLINTH + sel.F.group.position.y + .12, pts = [[0, 0], [1, 0], [1, 1], [0, 1]].map(([u, v]) => V.set(sel.b.b.x + r.x + r.w * u, y, sel.b.b.y + r.z + r.d * v).project(cam).clone());
    if (pts.every(p => p.z < 1)) { c.beginPath(); for (const p of pts) c.lineTo((p.x * .5 + .5) * W, (.5 - p.y * .5) * H); c.closePath(); c.fillStyle = 'rgba(217,181,108,.16)'; c.fill(); c.lineWidth = Math.max(2, size * .16); c.lineJoin = 'round'; c.strokeStyle = '#e9c57c'; c.stroke(); }
  }
  world.labels.forEach((l, i) => { if (only != null && l.F.f !== only) return; world.labelPoint(l, V); const d = l === sel ? -1 : V.distanceTo(cam.position) - (kept.has(i) ? 5 : 0); V.project(cam); if (V.z > 1 || Math.abs(V.x) > 1.02 || Math.abs(V.y) > 1.02) return; all.push({ l, i, d, x: (V.x * .5 + .5) * W, y: (.5 - V.y * .5) * H, w: c.measureText(l.text).width + size * 1.5, h: size * 1.75 }); });
  all.sort((a, b) => a.d - b.d); for (const q of all) if (!ok.some(k => Math.abs(k.x - q.x) < (k.w + q.w) / 2 + 4 && Math.abs(k.y - q.y) < (k.h + q.h) / 2 + 3)) ok.push(q); kept.clear(); for (const q of ok) kept.add(q.i);
  c.textAlign = 'center'; c.textBaseline = 'middle'; for (const q of [...ok].reverse()) { const x = q.x - q.w / 2, y = q.y - q.h / 2, on = q.l === sel; c.fillStyle = on ? '#d9b56c' : 'rgba(8,11,15,.82)'; c.fillRect(x, y, q.w, q.h); if (!on) { c.fillStyle = '#c8a96a'; c.fillRect(x, y + q.h - Math.max(1, size * .09), q.w, Math.max(1, size * .09)); } c.fillStyle = on ? '#14100a' : '#f1ead9'; c.fillText(q.l.text, q.x, q.y); } c.restore(); return ok;
}

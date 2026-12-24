// 실 이름표. 가까운 것부터 자리를 잡고, 겹치면 뺍니다(가까이 가면 나타남).
import * as T from 'three';
const V = new T.Vector3();
export function drawLabels(c, cam, world, size, alpha, kept) {
  const W = c.canvas.width, H = c.canvas.height, all = [], ok = []; c.clearRect(0, 0, W, H); if (alpha <= .01) return; c.font = `700 ${size}px Batang5, serif`;
  world.labels.forEach((l, i) => { world.labelPoint(l, V); const d = V.distanceTo(cam.position) - (kept.has(i) ? 5 : 0); V.project(cam); if (V.z > 1 || Math.abs(V.x) > 1.02 || Math.abs(V.y) > 1.02) return; all.push({ l, i, d, x: (V.x * .5 + .5) * W, y: (.5 - V.y * .5) * H, w: c.measureText(l.text).width + size * 1.5, h: size * 1.75 }); });
  all.sort((a, b) => a.d - b.d); for (const q of all) if (!ok.some(k => Math.abs(k.x - q.x) < (k.w + q.w) / 2 + 4 && Math.abs(k.y - q.y) < (k.h + q.h) / 2 + 3)) ok.push(q); kept.clear(); for (const q of ok) kept.add(q.i);
  c.save(); c.globalAlpha = alpha; c.textAlign = 'center'; c.textBaseline = 'middle'; for (const q of ok.reverse()) { const x = q.x - q.w / 2, y = q.y - q.h / 2; c.fillStyle = 'rgba(8,11,15,.82)'; c.fillRect(x, y, q.w, q.h); c.fillStyle = '#c8a96a'; c.fillRect(x, y + q.h - Math.max(1, size * .09), q.w, Math.max(1, size * .09)); c.fillStyle = '#f1ead9'; c.fillText(q.l.text, q.x, q.y); } c.restore();
}

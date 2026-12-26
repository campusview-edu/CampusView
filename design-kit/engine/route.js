// 꺾인 연결통로: 두 건물의 벽에서 직각으로 나와, 다른 건물을 피해 가장 짧고 덜 꺾이는 길을 찾습니다.
// 결과는 서로 맞닿은 직사각형 구간들입니다(모서리 칸은 앞 구간이 가집니다). 안 되면 이유를 던집니다.
const NORMAL = { n: [0, -1], s: [0, 1], w: [-1, 0], e: [1, 0] }, r2 = v => Math.round(v * 100) / 100;
const hits = (p, q) => p.x < q.x + q.w - .01 && q.x < p.x + p.w - .01 && p.y < q.y + q.d - .01 && q.y < p.y + p.d - .01;
const NO_WAY = '통로가 지나갈 자리가 없습니다. 두 건물 사이를 더 띄우거나 다른 벽을 고르세요.';

// 벽 위의 붙는 점. at은 벽을 따라간 원하는 자리(없으면 상대 건물 쪽), 통로 폭이 벽을 벗어나지 않게 맞춥니다.
function anchor(b, side, at, h, other) {
  const ew = side === 'e' || side === 'w', lo = ew ? b.y : b.x, len = ew ? b.d : b.w, want = Number.isFinite(at) ? at : ew ? other.y + other.d / 2 : other.x + other.w / 2;
  const v = Math.max(lo + h, Math.min(lo + len - h, want));
  return ew ? [side === 'e' ? b.x + b.w : b.x, v] : [v, side === 's' ? b.y + b.d : b.y];
}
// 두 점 사이를 폭 2h로 훑은 자리. from·to는 양 끝에서 더 나가는 길이입니다.
function sweep(p, q, h, from, to) {
  const dx = Math.sign(q[0] - p[0]), dy = Math.sign(q[1] - p[1]), a = [p[0] - dx * from, p[1] - dy * from], b = [q[0] + dx * to, q[1] + dy * to];
  return dx ? { x: Math.min(a[0], b[0]), y: p[1] - h, w: Math.abs(b[0] - a[0]), d: 2 * h } : { x: p[0] - h, y: Math.min(a[1], b[1]), w: 2 * h, d: Math.abs(b[1] - a[1]) };
}
function solve(a, sideA, b, sideB, { atA, atB, avoid = [], site, width = 3 }) {
  const lenOf = (o, s) => s === 'e' || s === 'w' ? o.d : o.w, W = Math.min(width, lenOf(a, sideA), lenOf(b, sideB)), h = W / 2, nA = NORMAL[sideA], nB = NORMAL[sideB];
  if (W < 1) throw new Error('벽이 너무 짧아 통로를 붙일 수 없습니다.');
  const S = anchor(a, sideA, atA, h, b), E = anchor(b, sideB, atB, h, a), facing = nA[0] === -nB[0] && nA[1] === -nB[1], gap = (E[0] - S[0]) * nA[0] + (E[1] - S[1]) * nA[1];
  // 첫 구간은 모서리 칸을 가지므로 h, 마지막 구간은 모서리 다음에 1칸 이상 남아야 하므로 h + 1이 최소입니다.
  const outA = facing && gap > 0 ? Math.max(h, Math.min(h + 1, gap - h - 1)) : h + 1, P = [S[0] + nA[0] * outA, S[1] + nA[1] * outA], Q = [E[0] + nB[0] * (h + 1), E[1] + nB[1] * (h + 1)];
  const walls = [a, b, ...avoid], inSite = r => !site || r.x >= site.x - .001 && r.y >= site.y - .001 && r.x + r.w <= site.x + site.w + .001 && r.y + r.d <= site.y + site.d + .001;
  const free = r => inSite(r) && !walls.some(o => hits(r, o));
  const lines = (i, p, s) => [...new Set([P[i], Q[i], (P[i] + Q[i]) / 2, ...walls.flatMap(o => [o[p] - h - .5, o[p] - h, o[p] + o[s] + h, o[p] + o[s] + h + .5])].map(r2))].sort((x, y) => x - y);
  P[0] = r2(P[0]); P[1] = r2(P[1]); Q[0] = r2(Q[0]); Q[1] = r2(Q[1]);
  if (!free(sweep(S, P, h, 0, h)) || !free(sweep(E, Q, h, 0, h))) throw new Error(NO_WAY);
  const xs = lines(0, 'x', 'w'), ys = lines(1, 'y', 'd'), DIR = [[1, 0], [0, 1], [-1, 0], [0, -1]], id = (i, j, k) => (i * ys.length + j) * 4 + k, best = new Map(), from = new Map();
  const dirOf = v => DIR.findIndex(d => d[0] === v[0] && d[1] === v[1]), start = id(xs.indexOf(P[0]), ys.indexOf(P[1]), dirOf(nA)), goal = id(xs.indexOf(Q[0]), ys.indexOf(Q[1]), dirOf([-nB[0], -nB[1]]));
  // 다익스트라(이진 힙). 꺾을 때마다 6m만큼 손해로 쳐서 덜 꺾이는 길을 고릅니다.
  const heap = [[0, start]], push = v => { let i = heap.push(v) - 1; while (i && heap[(i - 1) >> 1][0] > heap[i][0]) { const p = (i - 1) >> 1; [heap[p], heap[i]] = [heap[i], heap[p]]; i = p; } };
  const pop = () => { const top = heap[0], last = heap.pop(); if (heap.length) { heap[0] = last; for (let i = 0; ;) { let m = i; for (const c of [2 * i + 1, 2 * i + 2]) if (c < heap.length && heap[c][0] < heap[m][0]) m = c; if (m === i) break; [heap[m], heap[i]] = [heap[i], heap[m]]; i = m; } } return top; };
  best.set(start, 0);
  while (heap.length) {
    const [cost, at] = pop(); if (cost > best.get(at)) continue; if (at === goal) break;
    const k = at % 4, j = (at >> 2) % ys.length, i = Math.floor((at >> 2) / ys.length);
    const go = (next, c) => { if (c < (best.get(next) ?? Infinity) - 1e-9) { best.set(next, c); from.set(next, at); push([c, next]); } };
    for (const t of [(k + 1) % 4, (k + 3) % 4]) go(id(i, j, t), cost + 6);
    const i2 = i + DIR[k][0], j2 = j + DIR[k][1]; if (i2 < 0 || j2 < 0 || i2 >= xs.length || j2 >= ys.length) continue;
    const p = [xs[i], ys[j]], q = [xs[i2], ys[j2]]; if (free(sweep(p, q, h, h, h))) go(id(i2, j2, k), cost + Math.abs(q[0] - p[0]) + Math.abs(q[1] - p[1]));
  }
  if (!best.has(goal)) throw new Error(NO_WAY);
  const path = [E]; for (let at = goal; at !== undefined; at = from.get(at)) path.unshift([xs[Math.floor((at >> 2) / ys.length)], ys[(at >> 2) % ys.length]]); path.unshift(S);
  const pts = path.filter((p, i) => !i || Math.hypot(p[0] - path[i - 1][0], p[1] - path[i - 1][1]) > .001), turn = pts.filter((p, i) => !i || i === pts.length - 1 || Math.abs((p[0] - pts[i - 1][0]) * (pts[i + 1][1] - p[1]) - (p[1] - pts[i - 1][1]) * (pts[i + 1][0] - p[0])) > .001);
  const rects = turn.slice(1).map((q, i) => { const r = sweep(turn[i], q, h, i ? -h : 0, i < turn.length - 2 ? h : 0), x = r2(r.x), y = r2(r.y); return { x, y, w: r2(r2(r.x + r.w) - x), d: r2(r2(r.y + r.d) - y), dir: turn[i][0] !== q[0] ? 'x' : 'z' }; });
  if (rects.some(r => r.w < 1 || r.d < 1 || !free(r))) throw new Error(NO_WAY);
  return { rects, cost: best.get(goal) };
}
export function linkRoute(a, sideA, b, sideB, options = {}) {
  let found = null, why = null;
  // 고른 자리에서 안 되면 벽의 다른 자리도 봅니다.
  const spots = (o, s, at) => { const ew = s === 'e' || s === 'w', lo = ew ? o.y : o.x, len = ew ? o.d : o.w; return [at, undefined, lo, lo + len, lo + len / 2]; };
  for (const atA of spots(a, sideA, options.atA)) for (const atB of spots(b, sideB, options.atB)) {
    try { const s = solve(a, sideA, b, sideB, { ...options, atA, atB }); if (!found || s.cost < found.cost) found = s; } catch (e) { why ??= e; }
    if (found && Number.isFinite(options.atA)) return found.rects;   // 사람이 고른 자리와 가장 가까운 첫 답
  }
  if (!found) throw why; return found.rects;
}
// 벽을 정하지 않았을 때(AI 답변): 네 벽을 모두 견주어 가장 짧고 덜 꺾이는 길을 고릅니다.
export function linkBuildings(a, b, options = {}) {
  let found = null;
  for (const all of [false, true]) {
    for (const sa of 'nesw') for (const sb of 'nesw') for (const spot of all ? [0, .5, 1] : [null]) {
      const at = (o, s) => spot === null ? undefined : s === 'e' || s === 'w' ? o.y + o.d * spot : o.x + o.w * spot;
      try { const s = solve(a, sa, b, sb, { ...options, atA: at(a, sa), atB: at(b, sb) }); if (!found || s.cost < found.cost) found = s; } catch { /* 다른 벽 */ }
    }
    if (found) return found.rects;
  }
  return null;
}
// 직사각형 구간의 네 변에서 다른 직사각형(이어지는 구간·건물)에 닿은 부분을 뺀 나머지 벽. [변, 시작, 끝]이고 시작·끝은 x(남·북) 또는 y(동·서) 좌표입니다.
export function wallsLeft(r, others) {
  return ['n', 's', 'w', 'e'].flatMap(side => {
    const ew = side === 'e' || side === 'w', at = side === 'n' ? r.y : side === 's' ? r.y + r.d : side === 'w' ? r.x : r.x + r.w, lo = ew ? r.y : r.x, hi = lo + (ew ? r.d : r.w); let left = [[lo, hi]];
    for (const o of others) {
      const face = side === 'n' ? o.y + o.d : side === 's' ? o.y : side === 'w' ? o.x + o.w : o.x; if (Math.abs(face - at) > .05) continue;
      const a = ew ? o.y : o.x, b = a + (ew ? o.d : o.w); left = left.flatMap(([p, q]) => [[p, Math.min(q, a)], [Math.max(p, b), q]]).filter(([p, q]) => q - p > .05);
    }
    return left.map(([p, q]) => [side, p, q]);
  });
}

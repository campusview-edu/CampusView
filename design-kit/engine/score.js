// 음악과 효과음을 계산으로 만듭니다(녹음·샘플 없음). 브라우저와 Node에서 같은 소리가 납니다.
export const BPM = 120;
export function renderScore(rate = 44100, dur = 44) {
  const N = Math.ceil(rate * (dur + .5)), L = new Float32Array(N), R = new Float32Array(N), S = new Float32Array(N); let seed = 7; const rnd = () => (seed = (seed * 16807) % 2147483647) / 2147483647 * 2 - 1, hz = m => 440 * 2 ** ((m - 69) / 12), TAU = Math.PI * 2;
  const add = (t, len, g, pan, send, fn) => { const o = Math.floor(t * rate), n = Math.min(Math.floor(len * rate), N - o), l = g * Math.cos((pan + 1) * Math.PI / 4), r = g * Math.sin((pan + 1) * Math.PI / 4); for (let i = Math.max(0, -o); i < n; i++) { const v = fn(i / rate, i); L[o + i] += v * l; R[o + i] += v * r; S[o + i] += v * g * send; } };
  // 악기
  const uke = (t, m, g = .2, pan = -.25) => { const P = Math.max(2, Math.round(rate / hz(m))), b = new Float32Array(P); for (let i = 0; i < P; i++) b[i] = rnd() * .7 + Math.sin(i / P * TAU) * .5; let k = 0, last = 0; add(t, .9, g, pan, .25, () => { const v = b[k], w = (v + b[(k + 1) % P]) * .4965; b[k] = w; k = (k + 1) % P; last += (v - last) * .55; return last; }); };
  const marimba = (t, m, g = .24, pan = .15) => { const f = hz(m); add(t, .8, g, pan, .4, x => (Math.sin(TAU * f * x) * Math.exp(-x * 6.5) + .32 * Math.sin(TAU * f * 3.93 * x) * Math.exp(-x * 17) + .1 * Math.sin(TAU * f * 9.2 * x) * Math.exp(-x * 40)) * Math.min(1, x * 600)); };
  const bell = (t, m, g = .1, pan = .3) => { const f = hz(m); add(t, 1.8, g, pan, .8, x => (Math.sin(TAU * f * x) * Math.exp(-x * 3) + .45 * Math.sin(TAU * f * 2.76 * x) * Math.exp(-x * 6) + .2 * Math.sin(TAU * f * 5.4 * x) * Math.exp(-x * 12)) * Math.min(1, x * 900)); };
  const whistle = (t, m, len, g = .1) => { const f = hz(m); let ph = 0; add(t, len + .12, g, .05, .6, x => { ph += TAU * f * (1 + .006 * Math.sin(TAU * 5.6 * x) * Math.min(1, x * 5) - .03 * Math.exp(-x * 40)) / rate; return (Math.sin(ph) + .12 * Math.sin(ph * 2) + .02 * rnd()) * Math.min(1, x * 28) * (x > len ? Math.max(0, 1 - (x - len) / .12) : 1); }); };
  const bass = (t, m, len = .4, g = .3) => { const f = hz(m); add(t, len, g, 0, .05, x => Math.tanh((Math.sin(TAU * f * x) + .35 * Math.sin(TAU * 2 * f * x) * Math.exp(-x * 9)) * 1.3) * Math.min(1, x * 300) * Math.exp(-x * 2.6) * Math.min(1, (len - x) * 30)); };
  const kick = (t, g = .5) => add(t, .3, g, 0, .05, x => Math.sin(TAU * (48 * x + 9 * (1 - Math.exp(-x * 34)))) * Math.exp(-x * 13));
  const clap = (t, g = .2) => { let a = 0, b = 0; add(t, .25, g, .1, .5, x => { const n = rnd(); a += (n - a) * .5; b += (a - b) * .12; return (a - b) * (Math.exp(-x * 24) + .7 * Math.exp(-Math.abs(x - .012) * 500)); }); };
  const shake = (t, g = .05) => { let a = 0; add(t, .08, g, -.4, .1, x => { const n = rnd(), v = n - a; a = n; return v * Math.min(1, x * 200) * Math.exp(-x * 48); }); };
  const pad = (t, notes, len, g = .035) => notes.forEach((m, i) => { const f = hz(m); add(t, len + .6, g, i % 2 ? .6 : -.6, .7, x => { let v = 0; for (let k = 1; k < 5; k++) v += Math.sin(TAU * f * k * x * (1 + .0012 * (i - 1))) / k / k; return v * Math.min(1, x * 2.2) * (x > len ? Math.max(0, 1 - (x - len) / .6) : 1); }); });
  // 효과음
  const whoosh = (t, len = .9, g = .12, dir = 1) => { let a = 0, b = 0; add(t, len, g, 0, .4, x => { const p = x / len, k = .02 + .22 * Math.sin(Math.PI * p) ** 2, n = rnd(); a += (n - a) * k; b += (a - b) * k * .3; return (a - b) * Math.sin(Math.PI * p) ** 1.5 * 3 * (dir > 0 ? .5 + p * .5 : 1 - p * .5); }); };
  const pop = (t, f = 500, g = .12, pan = 0) => add(t, .11, g, pan, .3, x => Math.sin(TAU * (f * x + f * 3.2 * x * x)) * Math.exp(-x * 34) * Math.min(1, x * 900));
  const boom = (t, g = .4) => add(t, 1.2, g, 0, .5, x => Math.sin(TAU * (36 * x + 12 * (1 - Math.exp(-x * 14)))) * Math.exp(-x * 4.5));

  const CH = { C: [60, 64, 67, 72], G: [59, 62, 67, 71], Am: [57, 60, 64, 69], F: [57, 60, 65, 69], Dm: [57, 62, 65, 69], E7: [56, 59, 62, 64] }, RT = { C: 36, G: 43, Am: 45, F: 41, Dm: 38, E7: 40 };
  //          0    2    4    6    8   10   12   14   16   18   20   22   24   26   28   30   32   34   36   38   40   42
  const bars = ['C', 'F', 'G', 'C', 'G', 'Am', 'F', 'C', 'G', 'Am', 'F', 'C', 'E7', 'Am', 'F', 'G', 'C', 'G', 'F', 'C', 'Am', 'C'];
  const lead = { 3: [[0, 76], [.5, 79], [1, 84], [2, 83], [2.5, 84], [3, 79]], 4: [[0, 74], [.5, 79], [1, 83], [2, 81], [3, 79]], 5: [[0, 76], [.5, 81], [1, 84], [2, 83], [2.5, 81], [3, 76]], 6: [[0, 77], [1, 81], [1.5, 79], [2, 77], [3, 74]], 7: [[0, 76], [.5, 79], [1, 84], [2, 88], [3, 84]], 8: [[0, 86], [1, 83], [2, 79], [2.5, 81], [3, 83]], 9: [[0, 84], [1, 81], [2, 76], [3, 81]], 10: [[0, 81], [.5, 79], [1, 77], [2, 79], [3, 83]],
    11: [[0, 84], [.5, 79], [1, 76], [1.5, 79], [2, 84], [3, 86]], 12: [[0, 83], [1, 80], [2, 76], [3, 80]], 13: [[0, 81], [.5, 84], [1, 88], [2, 86], [2.5, 84], [3, 81]], 14: [[0, 81], [1, 84], [2, 79], [3, 77]], 15: [[0, 79], [.5, 81], [1, 83], [1.5, 86], [2, 91]], 16: [[0, 88], [.5, 84], [1, 79], [2, 84]], 17: [[0, 86], [.5, 83], [1, 79], [2, 83]], 18: [[0, 84], [1, 81], [2, 77], [3, 79]], 19: [[0, 76], [1.5, 79], [2, 84]], 20: [[0, 83], [1, 81], [2, 76]], 21: [[0, 84]] };
  bars.forEach((c, b) => {
    const t = b * 2, ch = CH[c], full = b >= 3 && b < 18, soft = b >= 18, q = .5;
    pad(t, ch.slice(0, 3), 2, soft || b < 3 ? .05 : .026);
    if (b < 3) [0, 1, 2, 3, 2, 1, 2, 3].forEach((n, i) => { if (b || i > 1) uke(t + i * q / 2 * 2 * .5, ch[n] + 12, .13); });
    else if (full) for (const [bt, up] of [[0, 0], [1, 0], [1.5, 1], [2.5, 1], [3, 0], [3.5, 1]]) (up ? [...ch].reverse() : ch).forEach((n, i) => uke(t + bt * q + i * .013, n + 12, up ? .085 : .115));
    else if (b < 21) [0, 1, 2, 3, 2, 1].forEach((n, i) => uke(t + i * q * .66, ch[n] + 12, .13));
    if (full) { bass(t, RT[c], .42); bass(t + 1.5 * q, RT[c] + 12, .2, .18); bass(t + 2 * q, RT[c] + 7, .4, .26); bass(t + 3.5 * q, RT[c] + 12, .2, .18); for (let i = 0; i < 8; i++) shake(t + i * q / 2, i % 2 ? .075 : .04); }
    if (b >= 4 && b < 18) { kick(t); kick(t + 2 * q, .42); if (b % 2) kick(t + 3.5 * q, .25); clap(t + q); clap(t + 3 * q, .22); }
    if (soft && b < 21) bass(t, RT[c], 1.6, .2);
    for (const [bt, m] of lead[b] || []) { if (b < 18) { marimba(t + bt * q, m, .2); if (b >= 7) whistle(t + bt * q, m, .3, .035); } else bell(t + bt * q, m, .1); if (b >= 11 && b < 16) bell(t + bt * q, m + 12, .022); }
  });
  // 화면에 맞춘 소리
  whoosh(.3, 1.6, .16); [1.2, 1.55, 1.9, 2.25, 2.6, 2.95, 3.3, 3.65].forEach((t, i) => pop(t, 620 + i * 60, .05, (i % 3 - 1) * .5)); whoosh(4.9, 1.1, .2);
  boom(6, .42); for (let i = 0; i < 26; i++) pop(6.1 + i * .19, 300 + (i * 137) % 420, .085, Math.sin(i * 2)); whoosh(12.4, .9, .16); whoosh(16.6, 1, .14); bell(17.2, 91, .06);
  whoosh(18.9, 1.4, .24); [0, 4, 7, 12].forEach((n, i) => { bell(19.5 + i * .25, 84 + n, .055); pop(19.5 + i * .25, 340 + i * 90, .12); }); whoosh(25.4, 1, .16);
  [31, 33, 35].forEach((t, i) => { boom(t, .36); whoosh(t - .35, .6, .16); for (let k = 0; k < 7; k++) pop(t + .06 + k * .09, 380 + k * 70 + i * 50, .08, (k % 3 - 1) * .6); }); whoosh(36.6, 1.3, .16);
  for (let i = 0; i < 14; i++) bell(38.4 + i * .17, [72, 76, 79, 84, 88][(i * 3) % 5] + 12, .018, Math.sin(i * 1.7)); [72, 76, 79, 84].forEach((m, i) => bell(42 + i * .07, m, .1)); boom(42, .22);
  // 울림: 되먹임 지연 4개와 전역통과 2개
  const wet = new Float32Array(N); for (const [d, g] of [[.0297, .80], [.0371, .78], [.0411, .765], [.0437, .75]]) { const D = Math.floor(d * rate), b = new Float32Array(D); let k = 0, lp = 0; for (let i = 0; i < N; i++) { const v = b[k]; lp += (v - lp) * .5; b[k] = S[i] + lp * g; k = (k + 1) % D; wet[i] += v * .25; } }
  for (const d of [.0051, .0127]) { const D = Math.floor(d * rate), b = new Float32Array(D); let k = 0; for (let i = 0; i < N; i++) { const v = b[k], x = wet[i] + v * .6; b[k] = x; wet[i] = v - x * .6; k = (k + 1) % D; } }
  const lag = Math.floor(.011 * rate); for (let i = 0; i < N; i++) { const e = Math.min(1, Math.max(0, (dur - i / rate) / 1.2)); L[i] = Math.tanh((L[i] + wet[i] * .42) * 1.15) * e; R[i] = Math.tanh((R[i] + (wet[i - lag] || 0) * .42) * 1.15) * e; }
  return [L, R];
}

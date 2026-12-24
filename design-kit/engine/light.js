// 시간대별 빛. 값 사이를 부드럽게 섞어 아침에서 노을까지 이어집니다.
import * as T from 'three';
const c = h => { const k = new T.Color(h); return [k.r, k.g, k.b]; };
export const LIGHT = {
  // RPG 톤: 새벽 역광 → 해 뜬 뒤
  dawn: { az: 2.62, el: .17, sun: [3.0, 1.72, .88], zenith: c('#3f5878'), horizon: c('#c9a184'), ground: c('#4a4a44'), shade: [.78, .88, 1.10], fog: c('#a99a92'), night: .55, fogk: .0055, exp: .82, lift: [.010, .014, .022], sat: .92 },
  day: { az: 2.10, el: .42, sun: [3.0, 2.2, 1.4], zenith: c('#4a7298'), horizon: c('#c4c0b4'), ground: c('#6a6a58'), shade: [.82, .90, 1.06], fog: c('#b3b6b2'), night: .15, fogk: .0040, exp: .70, lift: [.010, .012, .016], sat: .94 },
  morning: { az: .72, el: .60, sun: [2.55, 1.98, 1.22], zenith: c('#3f97e6'), horizon: c('#b4dcf2'), ground: c('#a9b27c'), shade: [.80, .86, 1.12], fog: c('#b9dcf0'), night: 0, fogk: .0021, exp: .66, lift: [.012, .008, .02], sat: 1.2 },
  noon: { az: .35, el: .95, sun: [2.6, 2.25, 1.65], zenith: c('#2f8ae6'), horizon: c('#c4e6fa'), ground: c('#a5b482'), shade: [.82, .9, 1.1], fog: c('#c6e3f5'), night: 0, fogk: .0018, exp: .64, lift: [.01, .01, .02], sat: 1.2 },
  sunset: { az: -.95, el: .20, sun: [3.3, 1.42, .50], zenith: c('#5a6fc4'), horizon: c('#ffb27d'), ground: c('#94705f'), shade: [.86, .74, 1.10], fog: c('#ffb488'), night: .62, fogk: .0026, exp: .74, lift: [.03, .012, .035], sat: 1.12 },
  night: { az: -1.15, el: .42, sun: [.42, .55, 1.0], zenith: c('#142a63'), horizon: c('#4f62a6'), ground: c('#2c3557'), shade: [.8, .85, 1.15], fog: c('#46589a'), night: 1, fogk: .0034, exp: 1.05, lift: [.012, .016, .04], sat: 1.12 },
};
const lerp = (a, b, t) => Array.isArray(a) ? a.map((v, i) => v + (b[i] - v) * t) : a + (b - a) * t;
export const blend = (a, b, t) => Object.fromEntries(Object.keys(a).map(k => [k, lerp(a[k], b[k], t)]));
export function applyLight(p, L) {
  const U = p.U, s = (k, v) => U[k].value.fromArray(v); U.uSunDir.value.set(Math.sin(L.az) * Math.cos(L.el), Math.sin(L.el), Math.cos(L.az) * Math.cos(L.el)).normalize();
  s('uSunCol', L.sun); s('uZenith', L.zenith); s('uHorizon', L.horizon); s('uGround', L.ground); s('uShade', L.shade); s('uFogCol', L.fog); U.uNight.value = L.night; U.uFog.value = L.fogk; Object.assign(p.look, { exp: L.exp, lift: L.lift, sat: L.sat });
}

// 이른 아침의 낮은 빛. 층을 벌리면 주변을 어둠에 묻고 건물만 남깁니다.
import * as T from 'three';
const c = h => { const k = new T.Color(h); return [k.r, k.g, k.b]; }, lerp = (a, b, t) => Array.isArray(a) ? a.map((v, i) => v + (b[i] - v) * t) : a + (b - a) * t;
const OUT = { sun: [3.0, 1.86, 1.02], zenith: c('#42607f'), horizon: c('#c8a88f'), ground: c('#53534c'), shade: [.79, .88, 1.09], fog: c('#aca19a'), night: .42, fogk: .0046, exp: .80, mist: .0065, rays: .45, tint: [1, 1, 1] };
const MAP = { sun: [2.9, 2.1, 1.25], zenith: [.12, .17, .24], horizon: [.085, .11, .15], ground: [.05, .055, .06], shade: [.82, .90, 1.06], fog: [.010, .015, .024], night: .2, fogk: .0036, exp: .84, mist: 0, rays: 0, tint: [.10, .125, .17] };
// far: 카메라 거리. 멀리 물러날수록(큰 학교·세로 화면) 안개를 옅게 해 건물이 묻히지 않게 합니다.
export function applyLight(p, world, k, far = 95) {
  const U = p.U, L = Object.fromEntries(Object.keys(OUT).map(n => [n, lerp(OUT[n], MAP[n], k)])), az = 1.12, el = lerp(.36, .85, k);
  U.uSunDir.value.set(Math.sin(az) * Math.cos(el), Math.sin(el), Math.cos(az) * Math.cos(el)).normalize();
  for (const [u, n] of [['uSunCol', 'sun'], ['uZenith', 'zenith'], ['uHorizon', 'horizon'], ['uGround', 'ground'], ['uShade', 'shade'], ['uFogCol', 'fog']]) U[u].value.fromArray(L[n]);
  U.uNight.value = L.night; U.uFog.value = L.fogk * Math.min(1, 95 / far); U.uMist.value = L.mist; U.uReal.value = 1; Object.assign(p.look, { exp: L.exp, rays: L.rays, sat: .94, lift: [.010, .013, .019], fade: 0 });
  for (const m of world.site.root.children) if (!m.userData.link) (m.userData.tint ??= new T.Vector3()).fromArray(L.tint);
}

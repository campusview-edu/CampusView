// 렌더링 순서: 그림자 → 장면(HDR) → AO → 합성·심도 → 블룸 → 필름 색감.
// 내보낼 때는 한 프레임을 여러 번 조금씩 흔들어 그려 평균 냅니다(계단·그림자 입자가 사라지고 움직임이 번짐).
import * as T from 'three';
import { makeUniforms, makeMaterials } from './shaders.js';
const Q = 'varying vec2 vUv;void main(){vUv=uv;gl_Position=vec4(position.xy,0.,1.);}';
const H = 'precision highp float;varying vec2 vUv;layout(location=0) out vec4 o;';
const AO = H + /* glsl */`uniform sampler2D tD;uniform mat4 uInv;uniform vec2 uRes;uniform float uProj,uJit,uNear,uFar;
float lz(float d){float z=d*2.-1.;return 2.*uNear*uFar/(uFar+uNear-z*(uFar-uNear));}
vec3 vp(vec2 u){float d=texture(tD,u).r;vec4 p=uInv*vec4(u*2.-1.,d*2.-1.,1.);return p.xyz/p.w;}
void main(){float d=texture(tD,vUv).r;if(d>=.99999){o=vec4(1.);return;}vec3 p=vp(vUv);vec2 e=1./uRes;
 vec3 r=vp(vUv+vec2(e.x,0.))-p,l=p-vp(vUv-vec2(e.x,0.)),t=vp(vUv+vec2(0.,e.y))-p,b=p-vp(vUv-vec2(0.,e.y));
 vec3 n=normalize(cross(abs(r.z)<abs(l.z)?r:l,abs(t.z)<abs(b.z)?t:b));float a=(fract(52.9829189*fract(dot(gl_FragCoord.xy,vec2(.06711056,.00583715))))+uJit)*6.2832,s=0.;
 for(int j=0;j<2;j++){float R=j==0?.55:2.6;float pr=clamp(R*uProj/-p.z,3./uRes.y,.22);float c=0.;
  for(int i=0;i<10;i++){float q=(float(i)+.6)/10.,g=a+float(i)*2.39996;vec2 u=vUv+vec2(cos(g)*uRes.y/uRes.x,sin(g))*q*pr;vec3 v=vp(u)-p;float vv=dot(v,v),vn=dot(v,n)-.012*-p.z*.12;c+=max(0.,vn)/(vv+.02*R)*sqrt(vv+1e-4)*smoothstep(R*R*2.2,0.,vv);}
  s+=c/10.*(j==0?1.5:1.7);}
 o=vec4(clamp(1.-s,0.,1.));}`;
const COMP = H + /* glsl */`uniform sampler2D tC,tD,tA;uniform vec2 uRes;uniform vec3 uAoCol;uniform float uFocus,uAper,uNear,uFar,uJit;
float lz(float d){float z=d*2.-1.;return 2.*uNear*uFar/(uFar+uNear-z*(uFar-uNear));}
float coc(float z){return clamp(abs(z-uFocus)/z*uAper,0.,.020);}
float ao(vec2 u,float z){vec2 e=2./uRes;float s=0.,w=0.;for(int y=-1;y<=1;y++)for(int x=-1;x<=1;x++){vec2 q=u+vec2(x,y)*e;float k=exp(-abs(lz(texture(tD,q).r)-z)*2.5/(1.+z*.03));s+=texture(tA,q).r*k;w+=k;}return s/max(w,1e-3);}
vec3 col(vec2 u){return min(texture(tC,u).rgb,vec3(9.));}
void main(){float z=lz(texture(tD,vUv).r);float a=z>uFar*.98?1.:ao(vUv,z);vec3 c=col(vUv);
 float r=coc(z);vec3 s=c;float w=1.;float an=(fract(52.9829189*fract(dot(gl_FragCoord.xy,vec2(.06711056,.00583715))))+uJit)*6.2832;
 if(uAper>.0001)for(int i=1;i<30;i++){float q=sqrt(float(i)/30.)*.020,g=an+float(i)*2.39996;vec2 u=vUv+vec2(cos(g)*uRes.y/uRes.x,sin(g))*q;float z2=lz(texture(tD,u).r),r2=coc(z2);float k=smoothstep(q*.85,q*1.15+1e-4,z2<z-.3?r2:min(r2,r));vec3 t=col(u);k*=1.+max(0.,dot(t,vec3(.33))-1.)*.6;s+=t*k;w+=k;}
 c=s/w;c*=mix(uAoCol,vec3(1.),a);o=vec4(c,clamp(r*uRes.y/6.,0.,1.));}`;
// 심도 입자 정리: 흐린 곳만 이웃과 섞습니다.
const FILL = H + 'uniform sampler2D tC;uniform vec2 uRes;void main(){vec2 e=1.6/uRes;vec4 c=texture(tC,vUv);vec3 s=c.rgb;float w=1.;for(int y=-1;y<=1;y++)for(int x=-1;x<=1;x++){if(x==0&&y==0)continue;vec4 t=texture(tC,vUv+vec2(x,y)*e);float k=t.a*c.a;s+=t.rgb*k;w+=k;}o=vec4(s/w,1.);}';
const DOWN = H + 'uniform sampler2D tC;uniform vec2 uRes;uniform float uTh;void main(){vec2 e=1./uRes;vec3 c=vec3(0.);for(int y=-1;y<=1;y++)for(int x=-1;x<=1;x++)c+=min(texture(tC,vUv+vec2(x,y)*e).rgb,vec3(12.))*(x==0?2.:1.)*(y==0?2.:1.)/16.;float l=max(c.r,max(c.g,c.b));if(uTh>0.)c*=smoothstep(uTh,uTh+1.1,l);o=vec4(c,1.);}';
const UP = H + 'uniform sampler2D tC,tB;uniform vec2 uRes;void main(){vec2 e=1./uRes;vec3 c=vec3(0.);for(int y=-1;y<=1;y++)for(int x=-1;x<=1;x++)c+=texture(tC,vUv+vec2(x,y)*e).rgb*(x==0?2.:1.)*(y==0?2.:1.)/16.;o=vec4(texture(tB,vUv).rgb+c*.86,1.);}';
const COPY = H + 'uniform sampler2D tC;uniform float uK;void main(){o=vec4(texture(tC,vUv).rgb,uK);}';
const FINAL = H + /* glsl */`uniform sampler2D tC,tB;uniform vec2 uRes;uniform float uExp,uTime,uFade,uSat;uniform vec3 uFadeCol,uLift,uSunS,uRayCol;uniform float uRays;
vec3 film(vec3 x){return clamp((x*(2.35*x+.06))/(x*(2.2*x+.62)+.16),0.,1.);}
void main(){vec2 q=vUv-.5;float r2=dot(q,q);vec2 ca=q*r2*.0035;vec3 c=vec3(texture(tC,vUv+ca).r,texture(tC,vUv).g,texture(tC,vUv-ca).b);
 c+=texture(tB,vUv).rgb*.05;if(uRays>0.){vec2 d=(uSunS.xy-vUv)/32.;vec2 u=vUv+d*fract(52.98*fract(dot(gl_FragCoord.xy,vec2(.0671,.00584))));float w=1.,s=0.;for(int i=0;i<30;i++){u+=d;vec3 t=texture(tC,clamp(u,0.,1.)).rgb;s+=smoothstep(.75,1.9,dot(t,vec3(.333)))*w;w*=.955;}c+=uRayCol*s/30.*uRays*uSunS.z;}c*=uExp*(1.-r2*.55);float l=dot(c,vec3(.2126,.7152,.0722));vec3 f=mix(film(c),c*film(vec3(l)).r/max(l,1e-4),.38);
 float g=dot(f,vec3(.2126,.7152,.0722));f=mix(vec3(g),f,uSat);f=f+uLift*(1.-f)*(1.-f);f=clamp(f,0.,1.);f=pow(f,vec3(1./2.2));f=mix(f,f*f*(3.-2.*f),.16);
 float n=fract(sin(dot(gl_FragCoord.xy+fract(uTime)*91.7,vec2(12.9898,78.233)))*43758.5453)-.5;f+=n*.012;f=mix(f,uFadeCol,uFade);o=vec4(f,1.);}`;

export class Pipeline {
  constructor(canvas, { shadow = 4096, samples = 4 } = {}) {
    const r = this.r = new T.WebGLRenderer({ canvas, antialias: false, powerPreference: 'high-performance', preserveDrawingBuffer: true });
    r.outputColorSpace = T.LinearSRGBColorSpace; r.toneMapping = T.NoToneMapping; r.autoClear = false; r.info.autoReset = false;
    this.U = makeUniforms(); this.mat = makeMaterials(this.U); this.samples = samples;
    this.scene = new T.Scene(); this.scene.matrixWorldAutoUpdate = true;
    this.cam = new T.PerspectiveCamera(35, 16 / 9, .3, 900); this.sun = new T.OrthographicCamera(-1, 1, 1, -1, 1, 600);
    const s = this.shadow = new T.WebGLRenderTarget(shadow, shadow, { depthTexture: new T.DepthTexture(shadow, shadow, T.UnsignedIntType), minFilter: T.NearestFilter, magFilter: T.NearestFilter }); s.depthTexture.minFilter = s.depthTexture.magFilter = T.NearestFilter;
    this.U.uShadow.value = s.depthTexture;
    this.sky = new T.Mesh(new T.IcosahedronGeometry(1, 3), this.mat.sky); this.sky.frustumCulled = false; this.sky.renderOrder = -9; this.scene.add(this.sky); this.sky.userData.noShadow = true;
    const q = (f, u) => new T.ShaderMaterial({ glslVersion: T.GLSL3, vertexShader: Q, fragmentShader: f, depthTest: false, depthWrite: false, uniforms: Object.fromEntries(Object.entries(u).map(([k, v]) => [k, { value: v }])) });
    const v2 = () => new T.Vector2(), v3 = () => new T.Vector3();
    this.q = { ao: q(AO, { tD: null, uInv: new T.Matrix4(), uRes: v2(), uProj: 1, uJit: 0, uNear: .3, uFar: 900 }), comp: q(COMP, { tC: null, tD: null, tA: null, uRes: v2(), uAoCol: v3(), uFocus: 20, uAper: 0, uNear: .3, uFar: 900, uJit: 0 }), fill: q(FILL, { tC: null, uRes: v2() }), down: q(DOWN, { tC: null, uRes: v2(), uTh: 0 }), up: q(UP, { tC: null, tB: null, uRes: v2() }), copy: q(COPY, { tC: null, uK: 1 }), final: q(FINAL, { tC: null, tB: null, uRes: v2(), uExp: 1, uTime: 0, uFade: 0, uFadeCol: v3(), uSat: 1.16, uLift: v3(), uSunS: v3(), uRayCol: v3(), uRays: 0 }) };
    this.q.copy.transparent = true; this.q.copy.blending = T.NormalBlending;
    this.tri = new T.Mesh(new T.PlaneGeometry(2, 2)); this.tri.frustumCulled = false; this.qs = new T.Scene(); this.qs.add(this.tri); this.qc = new T.Camera();
    this.look = { exp: 1, aper: .0, focus: 30, fade: 0, fadeCol: [1, 1, 1], sat: 1.16, lift: [0, 0, 0], aoCol: [.30, .22, .36] };
    this.focusArea = { c: new T.Vector3(50, 0, 50), r: 90 };
  }
  resize(w, h) {
    this.w = w; this.h = h; this.r.setSize(w, h, false); this.cam.aspect = w / h; this.cam.updateProjectionMatrix();
    for (const t of this.targets || []) t.dispose();
    const o = { type: T.HalfFloatType, minFilter: T.LinearFilter, magFilter: T.LinearFilter, depthBuffer: false }, rt = (a, b, x) => new T.WebGLRenderTarget(Math.max(2, a | 0), Math.max(2, b | 0), { ...o, ...x });
    const dt = new T.DepthTexture(w, h, T.UnsignedIntType); dt.minFilter = dt.magFilter = T.NearestFilter;
    this.rt = rt(w, h, { depthBuffer: true, depthTexture: dt, samples: this.fast ? 0 : this.samples }); this.ao = rt(w / 2, h / 2); this.cmp = rt(w, h); this.pre = rt(w, h); this.acc = rt(w, h, { type: T.FloatType, minFilter: T.NearestFilter, magFilter: T.NearestFilter });
    this.bl = [2, 4, 8, 16, 32, 64].map(k => rt(w / k, h / k)); this.bu = this.bl.map(b => rt(b.width, b.height)); this.targets = [this.rt, this.ao, this.pre, this.cmp, this.acc, ...this.bl, ...this.bu];
  }
  pass(m, set, target) { const u = m.uniforms; for (const k in set) { const v = set[k]; if (Array.isArray(v)) u[k].value.fromArray(v); else u[k].value = v; } this.tri.material = m; this.r.setRenderTarget(target); this.r.render(this.qs, this.qc); }
  shadowPass(jx = 0, jy = 0) {
    const { c, r } = this.focusArea, U = this.U, d = U.uSunDir.value, s = this.sun, px = 2 * r / this.shadow.width;
    s.left = s.bottom = -r; s.right = s.top = r; s.near = 1; s.far = 700; s.updateProjectionMatrix();
    s.position.copy(c).addScaledVector(d, 330); s.up.set(0, 1, 0); s.lookAt(c);
    // 그림자 격자에 맞춰 옮겨 카메라가 움직여도 가장자리가 떨리지 않게 합니다.
    s.updateMatrixWorld(); const o = new T.Vector3().setFromMatrixPosition(s.matrixWorldInverse.copy(s.matrixWorld).invert()); const ax = new T.Vector3().setFromMatrixColumn(s.matrixWorld, 0), ay = new T.Vector3().setFromMatrixColumn(s.matrixWorld, 1);
    s.position.addScaledVector(ax, (o.x % px) + jx * px).addScaledVector(ay, (o.y % px) + jy * px); s.updateMatrixWorld();
    U.uShadowMat.value.multiplyMatrices(s.projectionMatrix, s.matrixWorldInverse); U.uShadowInfo.value.set(700 * .055 / .28, Math.max(.025, px * 1.6), .0001 * r / 90 + .00008, .28 / (2 * r));
    const hid = []; this.scene.traverse(x => { if (x.userData.noShadow && x.visible) { x.visible = false; hid.push(x); } });
    U.uShadow.value = null; this.scene.overrideMaterial = this.mat.depth; this.r.setRenderTarget(this.shadow); this.r.clear(); this.r.render(this.scene, s); this.scene.overrideMaterial = null; U.uShadow.value = this.shadow.depthTexture; for (const x of hid) x.visible = true;
  }
  one(jit = 0) {
    const { r, cam, q, w, h } = this, L = this.look; this.U.uJit.value = jit;
    r.setRenderTarget(this.rt); r.clear(); r.render(this.scene, cam);
    const tD = this.rt.depthTexture, base = { uNear: cam.near, uFar: cam.far, uJit: jit };
    if (this.fast) { r.setRenderTarget(this.ao); r.setClearColor(0xffffff, 1); r.clear(); r.setClearColor(0, 0); } // 저품질: 구석 음영 없음
    else this.pass(q.ao, { tD, uInv: cam.projectionMatrixInverse, uRes: [w / 2, h / 2], uProj: cam.projectionMatrix.elements[5] * .5, ...base }, this.ao);
    this.pass(q.comp, { tC: this.rt.texture, tD, tA: this.ao.texture, uRes: [w, h], uAoCol: L.aoCol, uFocus: L.focus, uAper: L.aper, ...base }, this.pre);
    this.pass(q.fill, { tC: this.pre.texture, uRes: [w, h] }, this.cmp);
  }
  sunScreen() { const v = this.cam.position.clone().addScaledVector(this.U.uSunDir.value, 500), f = new T.Vector3(); this.cam.getWorldDirection(f); const k = f.dot(this.U.uSunDir.value); v.project(this.cam); return k <= 0 ? [.5, .5, 0] : [v.x * .5 + .5, v.y * .5 + .5, Math.min(1, k * 1.6)]; }
  finish(src) {
    const { q, w, h, bl, bu } = this, L = this.look; let p = src;
    bl.forEach((t, i) => { this.pass(q.down, { tC: p, uRes: i ? [bl[i - 1].width, bl[i - 1].height] : [w, h], uTh: i ? 0 : .95 }, t); p = t.texture; });
    let up = bl[bl.length - 1]; for (let i = bl.length - 2; i >= 0; i--) { this.pass(q.up, { tC: up.texture, tB: bl[i].texture, uRes: [up.width, up.height] }, bu[i]); up = bu[i]; }
    this.pass(q.final, { tC: src, tB: up.texture, uRes: [w, h], uExp: L.exp, uTime: this.U.uTime.value, uFade: L.fade, uFadeCol: L.fadeCol, uSat: L.sat, uLift: L.lift, uSunS: this.sunScreen(), uRayCol: this.U.uSunCol.value.toArray(), uRays: L.rays || 0 }, null);
  }
  render() { this.r.info.reset(); this.U.uLens.value.set(0, 0, 0, 0); this.shadowPass(); this.one(0); this.finish(this.cmp.texture); }
  // n번 나눠 그려 평균. step(k)는 부분 시각의 장면을 맞춥니다(움직임 번짐).
  renderAccum(n, step) {
    this.r.info.reset(); this.r.setRenderTarget(this.acc); this.r.setClearColor(0, 0); this.r.clear();
    for (let k = 0; k < n; k++) {
      step?.((k + .5) / n); const hx = halton(k + 1, 2) - .5, hy = halton(k + 1, 3) - .5; this.U.uLens.value.set(2 * hx / this.w, 2 * hy / this.h, 0, 0);
      const keep = this.U.uLens.value.clone(); this.U.uLens.value.set(0, 0, 0, 0); this.shadowPass(hx, hy); this.U.uLens.value.copy(keep); this.one((k * .618034) % 1);
      this.pass(this.q.copy, { tC: this.cmp.texture, uK: 1 / (k + 1) }, this.acc);
    }
    this.U.uLens.value.set(0, 0, 0, 0); this.finish(this.acc.texture);
  }
}
function halton(i, b) { let f = 1, r = 0; while (i) { f /= b; r += f * (i % b); i = Math.floor(i / b); } return r; }

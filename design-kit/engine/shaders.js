// 화면의 모든 물체가 쓰는 재질 하나. 색·질감은 꼭짓점 값에서, 빛은 아래 하늘 함수 하나에서 옵니다.
import * as T from 'three';
const COMMON = /* glsl */`
uniform vec3 uSunDir,uSunCol,uZenith,uHorizon,uGround,uShade; uniform float uNight,uTime;
float hash(vec2 p){p=fract(p*vec2(123.34,456.21));p+=dot(p,p+45.32);return fract(p.x*p.y);}
float noise(vec2 p){vec2 i=floor(p),f=fract(p);f=f*f*(3.-2.*f);return mix(mix(hash(i),hash(i+vec2(1,0)),f.x),mix(hash(i+vec2(0,1)),hash(i+vec2(1,1)),f.x),f.y);}
float fbm(vec2 p){float a=.5,s=0.;for(int i=0;i<4;i++){s+=a*noise(p);p=p*2.03+17.;a*=.5;}return s;}
vec3 sky(vec3 d,float rough){float h=d.y,s=max(dot(d,uSunDir),0.);
 vec3 c=mix(uHorizon,uZenith,smoothstep(-.02,.62,h+rough*.1));
 c+=uSunCol*(pow(s,8.)*.055+pow(s,mix(420.,24.,rough))*mix(1.1,.12,rough));
 return mix(c,uGround,smoothstep(.04+rough*.3,-.14-rough*.3,h));}
`;
const VERT = /* glsl */`
attribute vec3 aCol; attribute vec4 aMat,aPiv;
#ifdef USE_INSTANCING
attribute vec4 aInst;
#endif
uniform float uGrow,uTime; uniform vec3 uTint; uniform vec4 uLens;
varying vec3 vW,vN,vL,vC,vP; varying vec4 vM; varying float vR;
float pop(float x){if(x<=0.)return 0.;if(x>=1.)return 1.;return 1.-exp(-5.2*x)*cos(x*10.5)*(1.-x*x);}
void main(){
 vec3 p=position,n=normal; vec4 m=aMat; vec3 col=aCol; float s=1.;
#ifdef USE_INSTANCING
 float dl=aInst.x;
#else
 float dl=aPiv.w;
#endif
 if(uGrow<1.){s=pop(clamp((uGrow*1.4-dl)/.4,0.,1.));
#ifdef USE_INSTANCING
  p*=vec3(1.+(1.-s)*.25,1.,1.+(1.-s)*.25)*s;
#else
  float q=clamp(s,0.,1.6);vec3 o=p-aPiv.xyz;o*=vec3(mix(.55,1.,min(s,1.))*step(.001,s)*(1.+(1.-s)*.12),q,mix(.55,1.,min(s,1.))*step(.001,s)*(1.+(1.-s)*.12));p=aPiv.xyz+o+vec3(0.,(1.-min(s,1.))*1.2*step(.001,s),0.);
#endif
 }
 vL=p;vP=position-aPiv.xyz;vR=fract(sin(dot(aPiv.xz+aPiv.y*.37,vec2(12.9898,78.233)))*43758.5453);
 int k=int(m.z+.5);
#ifdef USE_INSTANCING
 vec4 w=modelMatrix*(instanceMatrix*vec4(p,1.));n=mat3(instanceMatrix)*n;
 vec3 org=instanceMatrix[3].xyz;vR=aInst.y; if(k==5||k==10)col*=mix(vec3(.86,.9,.8),vec3(1.12,1.07,1.05),aInst.y);
#else
 vec4 w=modelMatrix*vec4(p,1.);
#endif
 if(k==5||k==10){float a=m.w*(k==10?p.y*.22:.055);w.x+=sin(uTime*1.7+w.x*.35+w.z*.22)*a+sin(uTime*4.1+w.x*1.9+w.y*1.3)*a*.35;w.z+=cos(uTime*1.3+w.z*.4)*a*.5;}
 if(k==11){float a=m.w*vP.x;w.z+=sin(uTime*5.-vP.x*2.6)*.16*a;w.y+=sin(uTime*4.2-vP.x*2.)*.05*a;n=normalize(n+vec3(cos(uTime*5.-vP.x*2.6)*.4*step(.01,m.w),0.,0.));}
 vW=w.xyz;vN=normalize(mat3(modelMatrix)*n);vC=col*uTint;vM=m;
 gl_Position=projectionMatrix*viewMatrix*w;gl_Position.xy+=uLens.xy*gl_Position.w;}
`;
const FRAG = /* glsl */`
precision highp float; precision highp int;
varying vec3 vW,vN,vL,vC,vP; varying vec4 vM; varying float vR;
uniform highp sampler2D uShadow; uniform mat4 uShadowMat; uniform vec4 uShadowInfo; uniform float uFog,uJit,uGlow,uReveal,uReal,uMist; uniform vec3 uFogCol,uRevealC,uTint; uniform sampler2D uGroundMap,uPlanMap,uSignMap; uniform vec4 uGroundRect; uniform float uIsGround,uPlanDraw;
layout(location=0) out vec4 oCol;
${COMMON}
float ign(vec2 p){return fract(52.9829189*fract(dot(p,vec2(.06711056,.00583715))));}
float shadow(vec3 w,vec3 n,float nl){
 vec4 s=uShadowMat*vec4(w+n*uShadowInfo.y*(1.4-nl),1.);vec3 q=s.xyz*.5+.5;if(any(lessThan(q,vec3(.002)))||any(greaterThan(q,vec3(.998))))return 1.;
 float a=(ign(gl_FragCoord.xy)+uJit)*6.2832,bl=0.,bn=0.,z=q.z-uShadowInfo.z;
 for(int i=0;i<8;i++){float r=sqrt((float(i)+.5)/8.),t=a+float(i)*2.39996;float d=texture(uShadow,q.xy+vec2(cos(t),sin(t))*r*uShadowInfo.w*2.6).r;if(d<z){bl+=d;bn++;}}
 if(bn<.5)return 1.;float pen=clamp((z-bl/bn)*uShadowInfo.x,.35,2.6)*uShadowInfo.w,lit=0.;
 for(int i=0;i<14;i++){float r=sqrt((float(i)+.5)/14.),t=a+float(i)*2.39996;lit+=step(z,texture(uShadow,q.xy+vec2(cos(t),sin(t))*r*pen).r);}
 return lit/14.;}
vec3 bump(vec3 n,float h,float k){vec3 dx=dFdx(vW),dy=dFdy(vW);float hx=dFdx(h),hy=dFdy(h);vec3 r1=cross(dy,n),r2=cross(n,dx);float det=dot(dx,r1);vec3 g=sign(det)*(hx*r1+hy*r2);return normalize(abs(det)*n-g*k);}
float gridLine(vec2 u,vec2 w){vec2 f=abs(fract(u-.5)-.5),d=fwidth(u);vec2 e=smoothstep(w+d,w-d*.2,f)*clamp(1.6-d*2.6,0.,1.);return max(e.x,e.y);}
void main(){
 vec3 n=normalize(vN),V=normalize(cameraPosition-vW),base=vC;if(dot(n,V)<0.&&(vM.z<4.5||vM.z>9.5))n=-n;
 float rough=vM.x,metal=vM.y,emi=0.,sss=0.;int k=int(vM.z+.5);vec3 emc=vec3(0.),an=abs(n);
 vec2 uv=an.y>.6?vL.xz:an.x>an.z?vL.zy:vL.xy;float dist=length(cameraPosition-vW),paper=0.,gr0=0.;
 if(uIsGround>.5){
  vec2 g=(vW.xz-uGroundRect.xy)/uGroundRect.zw;vec4 t=texture(uGroundMap,g);base=t.rgb*uTint;float gr=step(t.r*1.12,t.g)*step(t.b*1.3,t.g);
  gr0=gr;float nz=fbm(vW.xz*.35),fine=noise(vW.xz*9.);base*=mix(1.,.8+.4*nz,.55+gr*.35)*mix(1.,.86+.28*fine,clamp(1.4-dist*.02,0.,1.)*(.35+gr*.65));rough=mix(.86,.95,gr);
  float rd=length(vW.xz-uRevealC.xz)+(fbm(vW.xz*.22)-.5)*9.;paper=smoothstep(uReveal-.6,uReveal+.6,rd);
  if(paper>0.){vec4 pl=texture(uPlanMap,g);vec3 pc=vec3(.93,.885,.80);float d=length(vW.xz-uRevealC.xz);float on=smoothstep(uPlanDraw+6.,uPlanDraw-2.,d);
   pc=mix(pc,vec3(.52,.68,.80),gridLine(vW.xz/2.,vec2(.012))*.34);pc=mix(pc,vec3(.40,.58,.74),gridLine(vW.xz/10.,vec2(.005))*.5);pc=mix(pc,pl.rgb,pl.a*on);
   base=mix(base,pc*(.97+.05*noise(vW.xz*3.)),paper);rough=mix(rough,.9,paper);emc+=vec3(.25,.72,1.)*pl.a*paper*1.3*exp(-abs(d-uPlanDraw)*.5);
   emc+=vec3(1.,.72,.3)*(1.-abs(paper*2.-1.))*step(.02,paper)*step(paper,.98)*1.2;}
 }
 else if(k==1){vec2 b=uv/vec2(.44,.15);b.x+=.5*mod(floor(b.y),2.);float e=gridLine(b,vec2(.035,.09));float r=hash(floor(b)+3.),f=clamp(1.5-fwidth(b.y)*1.8,0.,1.);base*=mix(1.,.78+.42*r,f*.8);base*=.93+.14*fbm(uv*.5);base=mix(base,vec3(.80,.70,.60),e*.75);n=bump(n,-e,.012);}
 else if(k==2){float e=gridLine(uv/.6,vec2(.014));base*=mix(1.,.95+.1*hash(floor(uv/.6)),.8);base=mix(base,base*.72,e);n=bump(n,-e,.006);}
 else if(k==3){vec2 b=uv/vec2(1.6,.16);b.x+=hash(vec2(floor(b.y),2.));float e=gridLine(b,vec2(.004,.03));base*=.86+.26*hash(floor(b))+.1*noise(uv*vec2(3.,40.))-.05;base=mix(base,base*.6,e);}
 else if(k==4){
  float lit=step(.26,vR)*smoothstep(vR*.75,vR*.75+.12,uNight);float cur=smoothstep(.06,.0,abs(vP.x+vP.z)-.05-vR*.25);
  vec3 room=mix(vec3(.035,.075,.10),vec3(.10,.16,.19),smoothstep(0.,1.8,vP.y));room=mix(room,vec3(.62,.60,.53)*.5,step(.62,vR)*smoothstep(1.,1.06,vP.y)*.8);
  base=room*mix(vec3(1.),vC*2.2,.55);emc=vec3(1.,.52,.15)*lit*.8*mix(.35,1.15,uNight)*(1.+.7*smoothstep(0.,1.9,vP.y))*(.75+.5*fract(vR*7.));rough=.05;n=normalize(n+vec3(noise(vW.xy*.7+vR*9.)-.5,noise(vW.zy*.7)-.5,0.)*.035);}
 else if(k==5){sss=.85;}
 else if(k==6){sss=.5;}
 else if(k==7){vec2 b=vL.xz/vec2(.33,.33);float e=gridLine(b,vec2(.03));base=mix(vec3(.02,.05,.14),vec3(.55,.62,.7),e*.7);}
 else if(k==8){vec2 b=uv/vec2(1.2,1.2);float e=gridLine(b,vec2(.008));base=mix(base,base*.66,e);n=bump(n,-e,.01);base*=.97+.05*hash(floor(b));}
 else if(k==9){sss=.8;float q=fbm(vW.xy*.34+vW.z*.27);n=normalize(n+(vec3(q,fbm(vW.yz*.4),fbm(vW.xz*.4))-.47)*1.5);if(abs(dot(normalize(vN),V))<q*.62*step(.3,hash(gl_FragCoord.xy+uJit*37.))+.02)discard;base=vec3(1.05);}
 else if(k==10){sss=.7;base*=mix(.62,1.18,clamp(vL.y*4.,0.,1.));n=normalize(mix(n,vec3(0.,1.,0.),.75));}
 else if(k==11){sss=.35;}
 else if(k==12){emc=vC*vM.w*mix(.35,3.2,uNight);}
 else if(k==14){emc=vC*vM.w;}
 else if(k==16){vec4 t=texture(uSignMap,vC.xy);if(t.a<.35)discard;base=t.rgb;emc=base*uNight*.8;}
 else if(k==15){base*=.86+.26*fbm(uv*3.);}
 else {base*=.965+.07*fbm(uv*1.3);}
 if(uReal>0.&&k!=4&&k!=6&&k!=13&&k!=14&&k!=9){float g=dot(base,vec3(.2126,.7152,.0722));base=mix(base,vec3(g),uReal*(k==5||k==10?.30:.22));float st=an.y<.5?fbm(vec2((vW.x+vW.z)*1.4,vW.y*.16)):fbm(vW.xz*.5),d=fbm(vW.xz*.23+vW.y*.31);base*=mix(1.,.50+.62*st+.26*d,uReal*(k==5||k==10?.25:.8));base=mix(base,base*vec3(.62,.60,.48),uReal*smoothstep(1.6,.1,vW.y)*.45*(1.-an.y));if(uIsGround>.5){float wet=smoothstep(.52,.66,fbm(vW.xz*.16+4.))*(1.-gr0);base*=1.-.45*wet*uReal;rough=mix(rough,.12,wet*uReal);}}
 float ndl=dot(n,uSunDir),w=sss*.55,dif=clamp((ndl+w)/(1.+w),0.,1.);dif=mix(dif,dif*dif*(3.-2.*dif),.35);
 float sh=ndl>-w?shadow(vW,n,clamp(ndl,0.,1.)):0.;if(k==9)sh=1.;
 vec3 up=mix(uGround,mix(uHorizon,uZenith,.55),smoothstep(-.9,.8,n.y));up+=uHorizon*.12*(1.-abs(n.y));
 vec3 amb=up*mix(vec3(1.),uShade,.6)*.82;float nv=clamp(dot(n,V),0.,1.);
 vec3 H=normalize(uSunDir+V);float nh=clamp(dot(n,H),0.,1.),a=rough*rough+.002,dn=nh*nh*(a*a-1.)+1.,D=a*a/(3.1416*dn*dn);
 vec3 f0=mix(vec3(.04),base,metal),F=f0+(max(vec3(1.-rough),f0)-f0)*pow(1.-nv,5.);
 vec3 term=mix(uShade*.9,vec3(1.),smoothstep(0.,.55,sh*dif));
 vec3 c=base*(1.-metal)*(uSunCol*dif*sh*term+amb);
 c+=uSunCol*sh*clamp(ndl,0.,1.)*D*f0*min(1./(4.*max(nv,.2)),1.2)*.8;
 vec3 R=reflect(-V,n);float refl=k==4?1.:mix(1.,.28,rough);vec3 env=sky(R,rough);
 if(k==4){float cl=smoothstep(.45,.75,fbm(R.xz/(abs(R.y)+.35)*1.7+vR*.4));env=mix(env,vec3(1.)*max(uHorizon.r,uHorizon.b),cl*.45*smoothstep(0.,.25,R.y));F=vec3(.10+.9*pow(1.-nv,4.));c=base*amb*1.5+base*uSunCol*dif*sh*.6;}
 c+=env*F*refl;
 c+=base*uSunCol*sss*.35*pow(clamp(dot(-V,uSunDir)*.5+.5,0.,1.),4.)*(.35+.65*sh);
 if(k==6)c+=vec3(.5,.09,.04)*uSunCol*.10*smoothstep(-.3,.2,ndl)*smoothstep(.55,.1,ndl);
 c+=mix(uHorizon,uSunCol,.35)*base*pow(1.-nv,3.2)*(k==4?0.:.5)*smoothstep(-.35,.6,n.y+.25);
 c+=emc*(k==4||k==12?min(uTint.x*uTint.x*1.4,1.):1.)+base*uGlow;
 if(k==14){oCol=vec4(emc,vM.w*(.35+.65*pow(1.-nv,1.5)));return;}
 float fg=1.-exp(-pow(max(dist-30.,0.)*uFog,1.35));if(k==9)fg*=.35;if(uMist>0.){float hh=max(cameraPosition.y,.0),y1=vW.y,avg=abs(hh-y1)<.05?exp(-hh*.22):(exp(-min(hh,y1)*.22)-exp(-max(hh,y1)*.22))/(.22*abs(hh-y1));float drift=.65+.7*fbm(vW.xz*.045+vec2(uTime*.05,0.));fg=1.-(1.-fg)*exp(-avg*dist*uMist*drift);}vec3 fc=mix(uFogCol*1.12,uFogCol*1.12+uSunCol*.10,pow(max(dot(-V,uSunDir),0.),6.));c=mix(c,fc,fg*(1.-paper*.5));
 oCol=vec4(c,1.);}
`;
const SKYF = /* glsl */`
precision highp float; varying vec3 vW; layout(location=0) out vec4 oCol; uniform vec3 uFogCol; uniform float uPaper;
${COMMON}
void main(){vec3 d=normalize(vW);vec3 c=sky(d,0.)*1.28;
 vec2 q=d.xz/(max(d.y,0.)+.18);float cl=smoothstep(.52,.85,fbm(q*.9+vec2(uTime*.004,3.)))*smoothstep(.02,.35,d.y);c=mix(c,mix(uHorizon,vec3(1.)*length(uHorizon)*.62,.5)+uSunCol*.03,cl*.4);
 float st=step(.9975,hash(floor(d.xz/(abs(d.y)+.3)*190.)))*smoothstep(.1,.5,d.y);c+=st*smoothstep(.75,1.,uNight)*.7;
 c=mix(c,uFogCol*1.12,smoothstep(.12,-.01,d.y));c=mix(c,vec3(1.72,1.52,1.22),uPaper);oCol=vec4(c,1.);}
`;
export function makeUniforms() {
  const v = () => ({ value: new T.Vector3() }), f = x => ({ value: x });
  return {
    uSunDir: v(), uSunCol: v(), uZenith: v(), uHorizon: v(), uGround: v(), uShade: v(), uFogCol: v(), uNight: f(0), uTime: f(0), uFog: f(.004), uJit: f(0), uLens: { value: new T.Vector4() },
    uShadow: f(null), uShadowMat: { value: new T.Matrix4() }, uShadowInfo: { value: new T.Vector4() }, uPaper: f(0),
    uGroundMap: f(null), uSignMap: f(null), uPlanMap: f(null), uGroundRect: { value: new T.Vector4(0, 0, 100, 100) }, uReveal: f(1e4), uRevealC: v(), uPlanDraw: f(1e4), uReal: f(0), uMist: f(0),
  };
}
export function makeMaterials(U) {
  const own = () => ({ ...U, uGrow: { value: 1 }, uGlow: { value: 0 }, uIsGround: { value: 0 }, uTint: { value: new T.Vector3(1, 1, 1) } });
  const main = new T.ShaderMaterial({ glslVersion: T.GLSL3, uniforms: own(), vertexShader: VERT, fragmentShader: FRAG, side: T.DoubleSide });
  const depth = new T.ShaderMaterial({ glslVersion: T.GLSL3, uniforms: own(), vertexShader: VERT, fragmentShader: 'precision highp float;layout(location=0) out vec4 o;void main(){o=vec4(1.);}', side: T.DoubleSide });
  const cone = new T.ShaderMaterial({ glslVersion: T.GLSL3, uniforms: own(), vertexShader: VERT, fragmentShader: FRAG, side: T.DoubleSide, transparent: true, depthWrite: false, blending: T.AdditiveBlending });
  const sky = new T.ShaderMaterial({ glslVersion: T.GLSL3, uniforms: U, side: T.BackSide, depthWrite: false, vertexShader: 'varying vec3 vW;void main(){vW=position;vec4 p=projectionMatrix*mat4(mat3(viewMatrix))*vec4(position,1.);gl_Position=p.xyww;}', fragmentShader: SKYF });
  return { main, depth, cone, sky };
}
// 물체마다 다른 값(자라남·빛남)을 그리기 직전에 넣습니다. 재질은 하나를 함께 씁니다.
const ONE = new T.Vector3(1, 1, 1);
export function bind(o) {
  o.userData.grow ??= 1;
  o.onBeforeRender = (r, s, c, g, m) => { const u = m.uniforms; if (!u?.uGrow) return; u.uGrow.value = o.userData.grow; u.uGlow.value = o.userData.glow || 0; u.uIsGround.value = o.userData.ground ? 1 : 0; u.uTint.value.copy(o.userData.tint || ONE); m.uniformsNeedUpdate = true; };
  o.frustumCulled = o.userData.cull ?? true; return o;
}

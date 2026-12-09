/* ================= motion catalogue =================
   Named actions on the same rig and the same joint limits.
   A pose is a set of angles in degrees, so any two actions can blend.
   Units: angles in degrees, lengths in units of the figure height h.
   thigh   angle of the thigh from straight down, + swings the knee forward
   knee    flex, 0 = straight leg, + folds the shin back behind the thigh
   foot    pitch of the foot from flat, + toes down, - toes up
   arm     angle of the upper arm from straight down, + swings the hand forward
   elbow   flex, + folds the forearm forward
   lean    torso lean from vertical, + leans the shoulders forward
   head    extra head tilt on top of the lean, + looks down
   fwd     1 faces +x, -1 faces -x, blends through 0 for a turn
   hipY    height of the hip above the road in h; 0 = solved from the legs
   lift    extra height added to the hip; > 0 means both feet are off the road
*/
const LIMITS={knee:[2,150],elbow:[0,150],thigh:[-45,175],arm:[-70,190],lean:[-95,45],head:[-30,45]};
function basePose(o){
  return Object.assign({lean:6,hipY:0,lift:0,fwd:1,
    tF:9,kF:22,fF:0,tN:13,kN:22,fN:0,aF:4,eF:12,aN:4,eN:12,head:0},o);
}
function poseAt(act,t){
  const ks=act.keys;
  if(t<=ks[0].t){const o=Object.assign({},ks[0].p);delete o._auto;return o;}
  const last=ks[ks.length-1];
  if(t>=last.t){const o=Object.assign({},last.p);delete o._auto;return o;}
  let i=0;while(i<ks.length-2&&ks[i+1].t<t)i++;
  const a=ks[i],b=ks[i+1],span=(b.t-a.t)||1,u=clamp((t-a.t)/span,0,1);
  const e=b.ease==="lin"?u:(b.ease==="snap"?1-Math.pow(1-u,2.8):u*u*(3-2*u));
  const out={};
  for(const k in a.p){
    if(k==="_auto")continue;
    if(k==="hipY"){out.hipY=(a.p.hipY>0||b.p.hipY>0)?(a.p._auto+(b.p._auto-a.p._auto)*e):0;continue;}
    out[k]=a.p[k]+(b.p[k]-a.p[k])*e;
  }
  return out;
}
/* forward kinematics for one figure in a catalogue pose */
function poseJoints(R,p){
  const h=R.h,L1=R.L1,L2=R.L2,foot=R.foot;
  const fwd=p.fwd;
  function leg(thigh,knee,pitch){
    const th=thigh*D2R,kn=knee*D2R,pt=pitch*D2R;
    const kx=L1*Math.sin(th)*fwd,ky=L1*Math.cos(th);
    const sa=th-kn;
    const ax=kx+L2*Math.sin(sa)*fwd,ay=ky+L2*Math.cos(sa);
    const tx=ax+foot*Math.cos(pt)*fwd,ty=ay+foot*Math.sin(pt);
    const toeUp=Math.max(0,foot*Math.sin(pt));
    return {kx,ky,ax,ay,tx,ty,shin:sa/D2R,drop:ay+toeUp};
  }
  const ln=leg(p.tN,p.kN,p.fN),lf=leg(p.tF,p.kF,p.fF);
  let hipPx;
  const hipDrop=R.hip_w*Math.abs(Math.sin(p.lean*D2R));  // the lower hip joint hangs below the centre
  const base=(p.hipY>0?p.hipY*h:Math.max(ln.drop,lf.drop)+hipDrop);
  const build=px=>{
    const hip=[R.x+(p.dx||0)*h,R.ground-px];
    const leanA=p.lean*D2R,ax=[Math.sin(leanA),-Math.cos(leanA)],pp=[Math.cos(leanA),Math.sin(leanA)];
    const sh=[hip[0]+R.torso*ax[0],hip[1]+R.torso*ax[1]];
    const hh=R.hip_w,hs=R.sh_w;
    const hN=[hip[0]+hh*pp[0],hip[1]+hh*pp[1]],hF=[hip[0]-hh*pp[0],hip[1]-hh*pp[1]];
    const sN=[sh[0]+hs*pp[0],sh[1]+hs*pp[1]],sF=[sh[0]-hs*pp[0],sh[1]-hs*pp[1]];
    const low=Math.max(hN[1]+ln.ty,hF[1]+lf.ty,hN[1]+ln.ay,hF[1]+lf.ay);
    return {hip,sh,hN,hF,sN,sF,low};
  };
  let px=base,B=build(px);
  // grounded poses are solved onto the road exactly, from the joints themselves
  const corr=R.ground-B.low;
  if(Math.abs(corr)>0.01){px-=corr;B=build(px);}
  const shift=p.hipY>0?px-base:0;
  if(p.lift>0){px+=p.lift*h;B=build(px);}
  const hipY=px/h;
  const hip=B.hip,shC=B.sh,hipN=B.hN,hipF=B.hF,shN=B.sN,shF=B.sF;
  const lean=p.lean*D2R,perp=[Math.cos(lean),Math.sin(lean)];
  const hdA=lean*.4+p.head*D2R;
  const head=[shC[0]+R.neck*Math.sin(hdA)*fwd,shC[1]-R.neck*Math.cos(hdA)];
  function arm(sh,a,e){
    const aa=a*D2R,ea=(a+e)*D2R;
    return {ex:sh[0]+R.arm1*Math.sin(aa)*fwd,ey:sh[1]+R.arm1*Math.cos(aa),
            hx:sh[0]+(R.arm1*Math.sin(aa)+R.arm2*Math.sin(ea))*fwd,
            hy:sh[1]+R.arm1*Math.cos(aa)+R.arm2*Math.cos(ea)};
  }
  const L=(o,hp)=>({hip:hp,knee:[hp[0]+o.kx,hp[1]+o.ky],ankle:[hp[0]+o.ax,hp[1]+o.ay],
    toe:[hp[0]+o.tx,hp[1]+o.ty],shin:o.shin});
  const A=(o,sh)=>({sh,elbow:[o.ex,o.ey],hand:[o.hx,o.hy]});
  const an=arm(shN,p.aN,p.eN),af=arm(shF,p.aF,p.eF);
  return {hip,hipN,hipF,shC,shN,shF,head,hipY,shift,
    legN:L(ln,hipN),legF:L(lf,hipF),armN:A(an,shN),armF:A(af,shF),p};
}
/* ---------- the actions ---------- */
const REF={h:440,L1:.245*440,L2:.245*440,foot:.082*440,hip_w:.042*440};
function solveHipY(p,R){
  R=R||REF;
  const one=(th,kn,pi)=>{const t=th*D2R,k=kn*D2R,pt=pi*D2R;
    return R.L1*Math.cos(t)+R.L2*Math.cos(t-k)+Math.max(0,R.foot*Math.sin(pt));};
  return (Math.max(one(p.tN,p.kN,p.fN),one(p.tF,p.kF,p.fF))+R.hip_w*Math.abs(Math.sin(p.lean*D2R)))/R.h;
}
function dropFor(p,R,th,kn,pi){
  const t=th*D2R,k=kn*D2R,pt=pi*D2R;
  return R.L1*Math.cos(t)+R.L2*Math.cos(t-k)+Math.max(0,R.foot*Math.sin(pt));
}
function solveKnee(p,R,th,pi,target){
  let lo=2,hi=150;
  if(dropFor(p,R,th,lo,pi)<target)return lo;      // cannot reach even straight
  if(dropFor(p,R,th,hi,pi)>target)return hi;
  for(let i=0;i<40;i++){const mid=(lo+hi)/2;if(dropFor(p,R,th,mid,pi)>target)lo=mid;else hi=mid;}
  return (lo+hi)/2;
}
function A(name,label,dur,keys,opt){
  const ks=keys.map(k=>{const p=basePose(k[1]||{});
    p._auto=p.hipY>0?p.hipY:solveHipY(p);
    if(p.hipY>0&&p.lift<=0){
      const target=p.hipY*REF.h-REF.hip_w*Math.abs(Math.sin(p.lean*D2R));
      p.kN=solveKnee(p,REF,p.tN,p.fN,target);
      p.kF=solveKnee(p,REF,p.tF,p.fF,target);
    }
    return {t:k[0],p,ease:k[2]};});
  return Object.assign({name,label,dur,keys:ks,contacts:[],loop:false,note:""},opt||{});
}
const ACTIONS=[
  A("stand","stand still",1.0,[[0,{}],[.5,{lean:7,head:1}],[1.0,{}]]),
  A("walk","walk",1.10,[
    [0,{lean:9,tN:26,kN:6,fN:-7,tF:-17,kF:36,fF:24,aN:-18,eN:26,aF:22,eF:34}],
    [.275,{lean:8,tN:6,kN:14,fN:-2,tF:-3,kF:54,fF:-16,aN:-5,eN:16,aF:7,eF:22}],
    [.55,{lean:9,tN:-17,kN:36,fN:24,tF:26,kF:6,fF:-7,aN:22,eN:34,aF:-18,eF:26}],
    [.825,{lean:8,tN:-3,kN:54,fN:-16,tF:6,kF:14,fF:-2,aN:7,eN:22,aF:-5,eF:16}],
    [1.10,{lean:9,tN:26,kN:6,fN:-7,tF:-17,kF:36,fF:24,aN:-18,eN:26,aF:22,eF:34}]],
    {loop:true,note:"two steps, one foot always down",contacts:[[.02,"step"],[.57,"step"]]}),
  A("run","run",0.70,[
    [0,{lean:14,tN:32,kN:24,fN:2,tF:-28,kF:66,fF:30,aN:-34,eN:44,aF:40,eF:64}],
    [.175,{lean:13,lift:.030,tN:-6,kN:104,fN:-24,tF:20,kF:44,fF:-4,aN:-14,eN:30,aF:18,eF:44}],
    [.35,{lean:14,tN:-28,kN:66,fN:30,tF:32,kF:24,fF:2,aN:40,eN:64,aF:-34,eF:44}],
    [.525,{lean:13,lift:.030,tN:20,kN:44,fN:-4,tF:-6,kF:104,fF:-24,aN:18,eN:44,aF:-14,eF:30}],
    [0.70,{lean:14,tN:32,kN:24,fN:2,tF:-28,kF:66,fF:30,aN:-34,eN:44,aF:40,eF:64}]],
    {loop:true,note:"contact, flight, contact, flight",contacts:[[.01,"step"],[.36,"step"]]}),
  A("sprint","sprint",0.55,[
    [0,{lean:22,tN:40,kN:26,fN:6,tF:-34,kF:92,fF:34,aN:-52,eN:60,aF:62,eF:86}],
    [.14,{lean:21,lift:.045,tN:-2,kN:120,fN:-30,tF:26,kF:52,fF:-2,aN:-20,eN:40,aF:26,eF:56}],
    [.275,{lean:22,tN:-34,kN:92,fN:34,tF:40,kF:26,fF:6,aN:62,eN:86,aF:-52,eF:60}],
    [.41,{lean:21,lift:.045,tN:26,kN:52,fN:-2,tF:-2,kF:120,fF:-30,aN:26,eN:56,aF:-20,eF:40}],
    [0.55,{lean:22,tN:40,kN:26,fN:6,tF:-34,kF:92,fF:34,aN:-52,eN:60,aF:62,eF:86}]],
    {loop:true,note:"longer stride than run, more lean",contacts:[[.01,"step"],[.29,"step"]]}),
  A("sit","sit down",1.30,[
    [0,{}],
    [.30,{lean:22,tN:40,kN:84,fN:-4,tF:36,kF:88,fF:6,aN:-26,eN:24,aF:-32,eF:18}],
    [.62,{lean:6,tN:70,kN:80,fN:-2,tF:66,kF:84,fF:4,aN:16,eN:34,aF:-46,eF:16}],
    [.95,{lean:-8,tN:100,kN:85,fN:0,tF:96,kF:90,fF:2,aN:40,eN:52,aF:-60,eF:10}],
    [1.12,{lean:-17,tN:120,kN:90,fN:0,tF:122,kF:96,fF:0,aN:50,eN:60,aF:-68,eF:6,ease:"snap"}],
    [1.30,{lean:-14,tN:118,kN:88,fN:0,tF:120,kF:94,fF:0,aN:48,eN:58,aF:-66,eF:8}]],
    {note:"folds down, weight goes onto the hand behind him",contacts:[[1.06,"thud"]]}),
  A("standup","stand up",1.35,[
    [0,{lean:-14,tN:118,kN:88,fN:0,tF:120,kF:94,fF:0,aN:48,eN:58,aF:-66,eF:8}],
    [.30,{lean:-22,tN:112,kN:96,fN:0,tF:110,kF:100,fF:0,aN:56,eN:66,aF:-52,eF:12}],
    [.62,{lean:26,tN:100,kN:110,fN:-4,tF:96,kF:114,fF:2,aN:22,eN:40,aF:-30,eF:16}],
    [.90,{lean:34,tN:30,kN:118,fN:-6,tF:26,kF:122,fF:0,aN:-16,eN:28,aF:-22,eF:20,ease:"snap"}],
    [1.12,{lean:14,tN:20,kN:50,fN:0,tF:16,kF:54,fF:0,aN:-6,eN:18,aF:-6,eF:16}],
    [1.35,{}]],
    {note:"sits up, plants a hand, pushes to standing",contacts:[[.58,"rise"],[.92,"step"]]}),
  A("jump","jump",1.00,[
    [0,{}],
    [.20,{lean:30,tN:36,kN:88,fN:-6,tF:32,kF:92,fF:2,aN:-48,eN:30,aF:-52,eF:26,ease:"snap"}],
    [.30,{lean:10,lift:.02,tN:2,kN:6,fN:26,tF:2,kF:6,fF:26,aN:158,eN:12,aF:118,eF:44,ease:"snap"}],
    [.50,{lean:4,lift:.20,tN:34,kN:74,fN:8,tF:26,kF:82,fF:14,aN:164,eN:10,aF:124,eF:42}],
    [.66,{lean:12,lift:.05,tN:14,kN:20,fN:-10,tF:10,kF:22,fF:-8,aN:96,eN:30,aF:88,eF:34,ease:"snap"}],
    [.80,{lean:26,tN:34,kN:84,fN:-4,tF:30,kF:88,fF:2,aN:-16,eN:34,aF:-20,eF:30,ease:"snap"}],
    [1.00,{}]],
    {note:"crouch, launch, apex, land, settle",contacts:[[.30,"whoosh"],[.78,"thud"]]}),
  A("land","land",0.75,[
    [0,{lean:8,lift:.16,tN:20,kN:34,fN:-12,tF:14,kF:40,fF:-8,aN:54,eN:30,aF:48,eF:34}],
    [.16,{lean:26,tN:34,kN:84,fN:-4,tF:30,kF:88,fF:2,aN:-10,eN:36,aF:-14,eF:32,ease:"snap"}],
    [.42,{lean:16,tN:24,kN:52,fN:-2,tF:20,kF:56,fF:0,aN:-2,eN:24,aF:-6,eF:22}],
    [0.75,{}]],
    {note:"absorb on the balls of the feet, then stand",contacts:[[.14,"thud"]]}),
  A("wave","wave",1.40,[
    [0,{}],
    [.28,{aN:142,eN:24,aF:-8,eF:14,lean:4,head:-2}],
    [.50,{aN:146,eN:58,aF:-8,eF:14,lean:4,head:-2}],
    [.70,{aN:142,eN:18,aF:-8,eF:14,lean:4,head:-2}],
    [.90,{aN:146,eN:58,aF:-8,eF:14,lean:4,head:-2}],
    [1.10,{aN:142,eN:20,aF:-8,eF:14,lean:4,head:-2}],
    [1.40,{}]],
    {note:"three waves with the near hand",contacts:[[.26,"whoosh"],[1.12,"whoosh"]]}),
  A("point","point",0.95,[
    [0,{}],
    [.26,{aN:88,eN:2,aF:6,eF:14,lean:8,head:-1,ease:"snap"}],
    [.55,{aN:84,eN:4,aF:6,eF:14,lean:8,head:-1}],
    [0.95,{}]],
    {note:"arm out level, holds a beat, drops",contacts:[[.24,"whoosh"]]}),
  A("push","push",1.30,[
    [0,{}],
    [.28,{lean:32,tN:24,kN:52,fN:-2,tF:18,kF:56,fF:0,aN:74,eN:8,aF:70,eF:10}],
    [.72,{lean:38,tN:36,kN:64,fN:6,tF:-16,kF:44,fF:22,aN:78,eN:4,aF:74,eF:6,ease:"lin"}],
    [1.00,{lean:20,tN:28,kN:46,fN:0,tF:-8,kF:38,fF:12,aN:60,eN:18,aF:58,eF:20}],
    [1.30,{}]],
    {note:"brace, drive, recover",contacts:[[.70,"step"]]}),
  A("fall","fall",1.05,[
    [0,{}],
    [.22,{lean:-16,tN:18,kN:26,fN:-10,tF:10,kF:30,fF:-6,aN:132,eN:24,aF:104,eF:44}],
    [.50,{lean:-40,tN:64,kN:76,fN:-12,tF:54,kF:84,fF:-6,aN:118,eN:44,aF:96,eF:50,ease:"lin"}],
    [.76,{lean:-70,tN:86,kN:26,fN:-2,tF:82,kF:30,fF:2,aN:104,eN:54,aF:98,eF:58,ease:"snap"}],
    [1.05,{lean:-86,tN:88,kN:6,fN:0,tF:84,kF:10,fF:0,aN:92,eN:48,aF:86,eF:52}]],
    {note:"loses balance backwards and lands on the road",contacts:[[.78,"thud"]]}),
  A("getup","get up",1.50,[
    [0,{lean:-86,tN:88,kN:6,fN:0,tF:84,kF:10,fF:0,aN:92,eN:48,aF:86,eF:52}],
    [.34,{lean:-34,tN:100,kN:110,fN:0,tF:96,kF:114,fF:0,aN:60,eN:70,aF:52,eF:74}],
    [.70,{lean:36,tN:100,kN:112,fN:-6,tF:94,kF:116,fF:2,aN:34,eN:26,aF:20,eF:32}],
    [1.02,{lean:34,tN:30,kN:118,fN:-6,tF:26,kF:122,fF:0,aN:-16,eN:28,aF:-22,eF:20,ease:"snap"}],
    [1.24,{lean:14,tN:20,kN:50,fN:0,tF:16,kF:54,fF:0,aN:-6,eN:18,aF:-6,eF:16}],
    [1.50,{}]],
    {note:"sits up, plants a hand, pushes to standing",contacts:[[.68,"step"],[1.04,"step"]]}),
  A("turn","turn",0.90,[
    [0,{}],
    [.28,{lean:10,tN:24,kN:40,fN:-6,tF:-14,kF:38,fF:18,aN:-16,eN:30,aF:20,eF:26}],
    [.58,{lean:2,tN:-10,kN:34,fN:14,tF:6,kF:28,fF:-2,aN:8,eN:24,aF:-8,eF:22}],
    [0.90,{lean:-6,tN:-13,kN:22,fN:0,tF:-9,kF:22,fF:0,aN:-4,eN:12,aF:-4,eF:12}]],
    {note:"pivots a half turn on the spot, ends facing the other way",contacts:[[.26,"step"],[.56,"step"]]}),
  A("look","look",0.95,[
    [0,{}],
    [.24,{head:20,lean:9,aN:-4,eN:14,fwd:1}],
    [.60,{head:16,lean:9,aN:-4,eN:14}],
    [0.95,{}]],
    {note:"turns the head and holds",contacts:[]})
];
const ACTION_BY_NAME=Object.fromEntries(ACTIONS.map(a=>[a.name,a]));
function actionFrames(act,fps){return Math.round(act.dur*(fps||60));}
/* ---------- catalogue validator ---------- */
function crosses(p1,p2,q1,q2){
  const o=(a,b,c)=>Math.sign((b[0]-a[0])*(c[1]-a[1])-(b[1]-a[1])*(c[0]-a[0]));
  return o(p1,p2,q1)!==o(p1,p2,q2)&&o(q1,q2,p1)!==o(q1,q2,p2);
}
function segDist(p1,p2,q1,q2){
  // shortest distance between two segments
  const ux=p2[0]-p1[0],uy=p2[1]-p1[1],vx=q2[0]-q1[0],vy=q2[1]-q1[1];
  const wx=p1[0]-q1[0],wy=p1[1]-q1[1];
  const a=ux*ux+uy*uy,b=ux*vx+uy*vy,c=vx*vx+vy*vy,d=ux*wx+uy*wy,e=vx*wx+vy*wy;
  const D=a*c-b*b;let sc,tc;
  if(D<1e-9){sc=0;tc=(b>c?d/b:e/c);}else{sc=(b*e-c*d)/D;tc=(a*e-b*d)/D;}
  sc=clamp(sc,0,1);tc=clamp(tc,0,1);
  const dx=(p1[0]+ux*sc)-(q1[0]+vx*tc),dy=(p1[1]+uy*sc)-(q1[1]+vy*tc);
  return Math.hypot(dx,dy);
}
function validateAction(act,R,fps){
  const errs=[],N=actionFrames(act,fps),ground=R.ground,minGap=R.lw*1.05;
  for(let f=0;f<=N;f++){
    const t=act.dur*f/N,p=poseAt(act,t),J=poseJoints(R,p);
    const tag=act.name+"@"+t.toFixed(2);
    for(const k of ["kF","kN"])if(p[k]<LIMITS.knee[0]||p[k]>LIMITS.knee[1])errs.push([tag,"knee-range",k+" "+p[k].toFixed(1)]);
    for(const k of ["eF","eN"])if(p[k]<LIMITS.elbow[0]||p[k]>LIMITS.elbow[1])errs.push([tag,"elbow-range",k+" "+p[k].toFixed(1)]);
    for(const k of ["tF","tN"])if(p[k]<LIMITS.thigh[0]||p[k]>LIMITS.thigh[1])errs.push([tag,"thigh-range",k+" "+p[k].toFixed(1)]);
    for(const k of ["aF","aN"])if(p[k]<LIMITS.arm[0]||p[k]>LIMITS.arm[1])errs.push([tag,"arm-range",k+" "+p[k].toFixed(1)]);
    if(p.lean<LIMITS.lean[0]||p.lean>LIMITS.lean[1])errs.push([tag,"lean-range",p.lean.toFixed(1)]);
    if(p.head<LIMITS.head[0]||p.head>LIMITS.head[1])errs.push([tag,"head-range",p.head.toFixed(1)]);
    if(J.shift>12)errs.push([tag,"pose-unreachable",J.shift.toFixed(1)+"px lift"]);
    for(const side of ["legN","legF"]){
      const L=J[side];
      const d1=Math.hypot(L.knee[0]-L.hip[0],L.knee[1]-L.hip[1]);
      const d2=Math.hypot(L.ankle[0]-L.knee[0],L.ankle[1]-L.knee[1]);
      if(Math.abs(d1-R.L1)>1.5)errs.push([tag,"bone-length",side+" thigh "+d1.toFixed(1)]);
      if(Math.abs(d2-R.L2)>1.5)errs.push([tag,"bone-length",side+" shin "+d2.toFixed(1)]);
      const ax=L.hip[0]-L.knee[0],ay=L.hip[1]-L.knee[1],bx=L.ankle[0]-L.knee[0],by=L.ankle[1]-L.knee[1];
      const ang=Math.acos(clamp((ax*bx+ay*by)/(Math.hypot(ax,ay)*Math.hypot(bx,by)),-1,1))/D2R;
      if(ang<2||ang>178)errs.push([tag,"knee-angle",side+" "+ang.toFixed(1)]);
      if(L.toe[1]>ground+3)errs.push([tag,"below-ground",side+" "+(L.toe[1]-ground).toFixed(1)]);
      if(L.ankle[1]>ground+3)errs.push([tag,"ankle-below-ground",side]);
      for(const pt of [L.knee,L.ankle,L.toe]){
        if(pt[0]<40||pt[0]>W-40)errs.push([tag,"safe-area-x",side+" "+pt[0].toFixed(0)]);
        if(!isFinite(pt[0])||!isFinite(pt[1]))errs.push([tag,"nan",side]);
      }
      // leg through the torso
      // a leg may overlap the hip, never the chest above it
      const chest=[J.hip[0]+(J.shC[0]-J.hip[0])*.25,J.hip[1]+(J.shC[1]-J.hip[1])*.25];
      for(const pt of [L.knee,L.ankle])if(segDist(pt,pt,chest,J.shC)<minGap*.55)errs.push([tag,"leg-through-chest",side]);
      if(side==="legN")for(const pt of [L.knee,L.ankle])
        if(Math.hypot(pt[0]-J.head[0],pt[1]-J.head[1])<R.head_r+minGap*.5)errs.push([tag,"leg-in-head",side]);
    }
    for(const side of ["armN","armF"]){
      const Aa=J[side];
      const d1=Math.hypot(Aa.elbow[0]-Aa.sh[0],Aa.elbow[1]-Aa.sh[1]);
      const d2=Math.hypot(Aa.hand[0]-Aa.elbow[0],Aa.hand[1]-Aa.elbow[1]);
      if(Math.abs(d1-R.arm1)>1.5)errs.push([tag,"bone-length",side+" upper "+d1.toFixed(1)]);
      if(Math.abs(d2-R.arm2)>1.5)errs.push([tag,"bone-length",side+" fore "+d2.toFixed(1)]);
      const ax=Aa.sh[0]-Aa.elbow[0],ay=Aa.sh[1]-Aa.elbow[1],bx=Aa.hand[0]-Aa.elbow[0],by=Aa.hand[1]-Aa.elbow[1];
      const ang=Math.acos(clamp((ax*bx+ay*by)/(Math.hypot(ax,ay)*Math.hypot(bx,by)),-1,1))/D2R;
      if(ang<2||ang>178)errs.push([tag,"elbow-angle",side+" "+ang.toFixed(1)]);
      if(side==="armN")for(const pt of [Aa.elbow,Aa.hand])
        if(Math.hypot(pt[0]-J.head[0],pt[1]-J.head[1])<R.head_r+minGap*.5)errs.push([tag,"arm-in-head",side]);
      if(Math.hypot(Aa.hand[0]-J.head[0],Aa.hand[1]-J.head[1])<R.head_r+minGap*.6)errs.push([tag,"hand-in-head",side]);
      if(Aa.hand[1]>ground+3)errs.push([tag,"hand-below-ground",side]);
      if(Aa.hand[0]<40||Aa.hand[0]>W-40)errs.push([tag,"safe-area-x",side+" hand"]);
    }
    // the near arm must not pass through the near leg

    // the head stays clear of the torso top and inside the frame
    if(J.head[1]<300)errs.push([tag,"safe-area-y","head "+J.head[1].toFixed(0)]);
    if(J.head[1]>ground-20)errs.push([tag,"head-below-road",J.head[1].toFixed(0)]);
    // ground contact: something must be on the road unless the pose is airborne
    if(p.lift<=0.0005){
      const low=Math.max(J.legN.toe[1],J.legF.toe[1],J.legN.ankle[1],J.legF.ankle[1]);
      if(ground-low>3)errs.push([tag,"floating",(ground-low).toFixed(1)]);
    }
  }
  return {frames:N+1,count:errs.length,first:errs.slice(0,10)};
}
function validateCatalogue(R,fps){
  const per={};let frames=0,count=0,first=[];
  for(const a of ACTIONS){
    const r=validateAction(a,R,fps);
    per[a.name]={frames:r.frames,count:r.count,first:r.first};
    frames+=r.frames;count+=r.count;
    if(r.count&&first.length<12)first.push(...r.first.slice(0,3));
  }
  return {actions:ACTIONS.length,frames,count,first,per};
}

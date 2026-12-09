const fs=require('fs');const D2R=Math.PI/180;
eval(fs.readFileSync('catalogue.js','utf8').replace(/^const /gm,'var '));
const h=440,R={h,ground:1290,x:540,fwd:1,L1:.245*h,L2:.245*h,foot:.082*h,hip_w:.042*h,sh_w:.074*h,torso:.315*h,neck:.086*h,head_r:.078*h,arm1:.150*h,arm2:.140*h,lw:13};
const FOOT_FLAT=-36.8;
for(const n of ['walk','run']){
  const c=JSON.parse(fs.readFileSync('mocap_'+n+'.json','utf8'));
  let gaps=[],hips=[],fk=[],toeUp=[];
  for(const f of c.frames){
    const p=basePose({lean:f.lean,head:f.head,lift:0,dx:f.dx||0,tN:f.tN,kN:f.kN,fN:-(f.fN-FOOT_FLAT),tF:f.tF,kF:f.kF,fF:-(f.fF-FOOT_FLAT),aN:f.aN,eN:f.eN,aF:f.aF,eF:f.eF});
    p.hipY=Math.max(0.05,solveHipY(p,R));
    const J=poseJoints(R,p);
    const low=Math.max(J.legN.toe[1],J.legN.ankle[1],J.legF.toe[1],J.legF.ankle[1]);
    gaps.push(+(R.ground-low).toFixed(2));hips.push(+(p.hipY*h).toFixed(1));
    fk.push([+p.fN.toFixed(1),+p.fF.toFixed(1)]);
  }
  const mn=a=>Math.min.apply(null,a),mx=a=>Math.max.apply(null,a);
  console.log('==',n,'gap',mn(gaps),'..',mx(gaps),' hip px',mn(hips),'..',mx(hips),'bob',(mx(hips)-mn(hips)).toFixed(1));
  console.log('   file hipY bob px',( (mx(c.frames.map(f=>f.hipY))-mn(c.frames.map(f=>f.hipY)))*h ).toFixed(1));
  console.log('   converted foot pt range N',mn(fk.map(x=>x[0])).toFixed(1),mx(fk.map(x=>x[0])).toFixed(1),' F',mn(fk.map(x=>x[1])).toFixed(1),mx(fk.map(x=>x[1])).toFixed(1));
}

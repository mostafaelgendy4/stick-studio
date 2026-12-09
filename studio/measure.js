const fs=require('fs');
const cat=fs.readFileSync('catalogue.js','utf8');
const D2R=Math.PI/180;
eval(cat.replace(/^const /gm,'var '));
const h=440,R={h,ground:1290,x:540,fwd:1,L1:.245*h,L2:.245*h,foot:.082*h,hip_w:.042*h,sh_w:.074*h,torso:.315*h,neck:.086*h,head_r:.078*h,arm1:.150*h,arm2:.140*h};
function load(n){return JSON.parse(fs.readFileSync('mocap_'+n+'.json','utf8'));}
for(const n of ['walk','run']){
  const d=load(n),fr=d.frames;
  const rng=k=>{const v=fr.map(f=>f[k]);return [Math.min(...v),Math.max(...v)];};
  let lows=[],flat=[],planted=[];
  for(const f of fr){
    const p=basePose(Object.assign({},f));
    const J=poseJoints(R,p);
    const low=Math.max(J.legN.toe[1],J.legN.ankle[1],J.legF.toe[1],J.legF.ankle[1]);
    lows.push(+(R.ground-low).toFixed(2));
    if(f.ground){planted.push({fN:f.fN,fF:f.fF,tN:f.tN,tF:f.tF});}
    flat.push(+(J.legN.toe[1]-J.legN.ankle[1]).toFixed(1)+'/'+(J.legF.toe[1]-J.legF.ankle[1]).toFixed(1));
  }
  console.log('==',n,'frames',fr.length);
  console.log('  head range',rng('head').map(v=>v.toFixed(2)).join(' .. '));
  console.log('  lean',rng('lean').map(v=>v.toFixed(2)).join(' .. '));
  console.log('  hipY',rng('hipY').map(v=>v.toFixed(4)).join(' .. '));
  console.log('  fN',rng('fN').map(v=>v.toFixed(1)).join(' .. '),' fF',rng('fF').map(v=>v.toFixed(1)).join(' .. '));
  console.log('  lowest-foot gap above 1290 (px):',Math.min(...lows),'..',Math.max(...lows));
  console.log('  ground flags',fr.map(f=>f.ground).join(''));
  console.log('  planted angles',JSON.stringify(planted.map(p=>[+p.fN.toFixed(1),+p.fF.toFixed(1)])));
}

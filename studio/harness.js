const fs=require('fs');
const src=fs.readFileSync('/downloads/vs-studio/studio/catalogue.js','utf8');
const R_SETUP=`
const h=440,lw=13;
const R={x:540,ground:1290,h,lw,L1:.245*h,L2:.245*h,foot:.082*h,torso:.315*h,head_r:.078*h,neck:.086*h,hip_w:.042*h,sh_w:.074*h,arm1:.150*h,arm2:.140*h};
`;
const body=process.argv[2]||`
const res=validateCatalogue(R,60);
console.log('actions',res.actions,'frames',res.frames,'errors',res.count);
for(const [name,r] of Object.entries(res.per)){
  console.log(name.padEnd(8), r.count? (r.count+' errs :: '+r.first.slice(0,4).map(e=>e[0]+' '+e[1]+' '+e[2]).join(' | ')) : ('ok '+r.frames+' frames'));
}
`;
eval(`const D2R=Math.PI/180,W=1080,H=1920;const clamp=(v,a,b)=>v<a?a:(v>b?b:v);`+src+R_SETUP+body);

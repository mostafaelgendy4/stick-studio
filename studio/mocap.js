/* ================= recorded motion (mocap) =================
   The source is a side-view projection of recorded clips: absolute segment angles in
   degrees, screen convention (+x right, +y up, measured from +x), lengths in metres.
   Drawing walks the chain with the clip's own lengths, scaled so the figure is HH tall.
   Nothing here re-times or smooths the motion: frame i is frame i.
*/
function mocapBuild(src,HH,headR,R){
  const rig=src.rig;
  let maxHip=0;
  for(const a of Object.values(src.actions))for(const f of a.frames)maxHip=Math.max(maxHip,f.hipY);
  const k=(HH-headR)/(maxHip+rig.torso+rig.neck);
  const clips={};
  for(const [name,a] of Object.entries(src.actions)){
    const clip={name,dur:a.duration,fps:src.fps||30,rig,k,offset:0,frames:a.frames,headR,
      len:{thigh:rig.thigh*k,shin:rig.shin*k,foot:rig.foot*k,upperArm:rig.upperArm*k,
           foreArm:rig.foreArm*k,torso:rig.torso*k,neck:rig.neck*k},contacts:[]};
    // calibrate the road: solve the clip's vertical offset so its lowest foot sits on the line
    for(let it=0;it<4;it++){
      let minAir=Infinity;
      for(const f of a.frames){
        const J=mocapFrame(clip,R,f,0);
        minAir=Math.min(minAir,R.ground-J.lowN,R.ground-J.lowF);
      }
      clip.offset-=minAir;
      if(Math.abs(minAir)<0.05)break;
    }
    const js=a.frames.map(f=>mocapFrame(clip,R,f,0));
    let lowL=Infinity,lowR=Infinity;
    for(const J of js){lowL=Math.min(lowL,J.lowN);lowR=Math.min(lowR,J.lowF);}
    let wasL=false,wasR=false;
    js.forEach((J,i)=>{
      const onL=J.lowN<lowL+2.5,onR=J.lowF<lowR+2.5;
      if(onL&&!wasL)clip.contacts.push([a.frames[i].t,"step",.75]);
      if(onR&&!wasR)clip.contacts.push([a.frames[i].t,"step",.9]);
      wasL=onL;wasR=onR;
    });
    clips[name]=clip;
  }
  return {k,clips};
}
/* one recorded frame, in canvas space, with each limb hung off its own hip and shoulder */
function mocapFrame(clip,R,f,extra){
  const k=clip.k,L=clip.len;
  const hip=[R.x,R.ground-(f.hipY*k+clip.offset+(extra||0))];
  const dir=(ang,len)=>[Math.cos(ang*D2R)*len,-Math.sin(ang*D2R)*len];
  const add=(p,ang,len)=>{const d=dir(ang,len);return [p[0]+d[0],p[1]+d[1]];};
  const sh=add(hip,f.torso,L.torso);
  const head=add(sh,f.head,L.neck+clip.headR);
  const lean=Math.atan2(sh[0]-hip[0],hip[1]-sh[1]);
  const perp=[Math.cos(lean),Math.sin(lean)];
  const hN=[hip[0]+R.hip_w*perp[0],hip[1]+R.hip_w*perp[1]];
  const hF=[hip[0]-R.hip_w*perp[0],hip[1]-R.hip_w*perp[1]];
  const sN=[sh[0]+R.sh_w*perp[0],sh[1]+R.sh_w*perp[1]];
  const sF=[sh[0]-R.sh_w*perp[0],sh[1]-R.sh_w*perp[1]];
  const leg=(hp,th,sh_,ft)=>{
    const knee=add(hp,th,L.thigh),ankle=add(knee,sh_,L.shin),toe=add(ankle,ft,L.foot);
    return {hip:hp,knee,ankle,toe,low:Math.max(ankle[1],toe[1])};
  };
  const arm=(sp,ua,fa)=>{
    const elbow=add(sp,ua,L.upperArm),hand=add(elbow,fa,L.foreArm);
    return {sh:sp,elbow,hand};
  };
  const legN=leg(hN,f.thighL,f.shinL,f.footL),legF=leg(hF,f.thighR,f.shinR,f.footR);
  return {hip,sh,head,hN,hF,sN,sF,legN,legF,armN:arm(sN,f.upperArmL,f.foreArmL),
    armF:arm(sF,f.upperArmR,f.foreArmR),lowN:legN.low,lowF:legF.low,t:f.t};
}
function drawMocap(R,J,color){
  const far=mix(color,.52);
  ctx.fillStyle="#101012";
  ctx.beginPath();ctx.ellipse(R.x,R.ground,.20*R.h,6,0,0,6.2832);ctx.fill();
  const leg=(L,col,sc,halo)=>{
    R.seg(L.hip,L.knee,col,1.6,1.22,halo,sc);
    R.seg(L.knee,L.ankle,col,1.22,.94,halo,sc);
    R.seg(L.ankle,L.toe,col,.98,1.3,halo,sc);
    R.dot(L.toe,R.lw*.62*sc,col);
  };
  const arm=(Aa,col,sc,halo)=>{
    R.seg(Aa.sh,Aa.elbow,col,1.45,1.08,halo,sc);
    R.seg(Aa.elbow,Aa.hand,col,1.08,.82,halo,sc);
    R.dot(Aa.hand,R.lw*.95*sc,col);
  };
  leg(J.legF,far,.78,false);
  arm(J.armF,far,.78,false);
  for(const [a,b,s1,s2] of [[J.hipF,J.hipN,1.3,1.3],[J.hip,J.sh,1.72,1.62],[J.shF,J.shN,1.3,1.3]])R.seg(a,b,"#000",s1,s2,true);
  R.seg(J.hipF,J.hipN,color,1.3);
  R.seg(J.shF,J.shN,color,1.3);
  R.seg(J.hip,J.sh,color,1.72,1.62);
  R.seg(J.sh,[J.head[0],J.head[1]+R.head_r-2],color,1.05,1.0,true);
  R.head(J.head,color);
  leg(J.legN,color,1,true);
  arm(J.armN,color,1,true);
}
/* the same acceptance bar, applied to recorded motion */
function validateMocap(clip,R){
  const errs=[],g=R.ground,minGap=R.lw*1.05;
  clip.frames.forEach((f,i)=>{
    const J=mocapFrame(clip,R,f,0),tag=clip.name+"@"+f.t.toFixed(3);
    for(const [side,L] of [["near",J.legN],["far",J.legF]]){
      const d1=Math.hypot(L.knee[0]-L.hip[0],L.knee[1]-L.hip[1]);
      const d2=Math.hypot(L.ankle[0]-L.knee[0],L.ankle[1]-L.knee[1]);
      if(Math.abs(d1-clip.len.thigh)>1.5)errs.push([tag,"bone-length",side+" thigh "+d1.toFixed(1)]);
      if(Math.abs(d2-clip.len.shin)>1.5)errs.push([tag,"bone-length",side+" shin "+d2.toFixed(1)]);
      const ax=L.hip[0]-L.knee[0],ay=L.hip[1]-L.knee[1],bx=L.ankle[0]-L.knee[0],by=L.ankle[1]-L.knee[1];
      const ang=Math.acos(clamp((ax*bx+ay*by)/(Math.hypot(ax,ay)*Math.hypot(bx,by)),-1,1))/D2R;
      if(ang<2||ang>178)errs.push([tag,"knee-angle",side+" "+ang.toFixed(1)]);
      if(L.toe[1]>g+3)errs.push([tag,"below-ground",side+" "+(L.toe[1]-g).toFixed(1)]);
      for(const pt of [L.knee,L.ankle,L.toe]){
        if(pt[0]<40||pt[0]>W-40)errs.push([tag,"safe-area-x",side]);
        if(!isFinite(pt[0])||!isFinite(pt[1]))errs.push([tag,"nan",side]);
      }
      if(side==="near"){
        for(const pt of [L.knee,L.ankle])
          if(Math.hypot(pt[0]-J.head[0],pt[1]-J.head[1])<R.head_r+minGap*.5)errs.push([tag,"leg-in-head",side]);
      }
    }
    for(const [side,Aa] of [["near",J.armN],["far",J.armF]]){
      const d1=Math.hypot(Aa.elbow[0]-Aa.sh[0],Aa.elbow[1]-Aa.sh[1]);
      const d2=Math.hypot(Aa.hand[0]-Aa.elbow[0],Aa.hand[1]-Aa.elbow[1]);
      if(Math.abs(d1-clip.len.upperArm)>1.5)errs.push([tag,"bone-length",side+" upper "+d1.toFixed(1)]);
      if(Math.abs(d2-clip.len.foreArm)>1.5)errs.push([tag,"bone-length",side+" fore "+d2.toFixed(1)]);
      const ax=Aa.sh[0]-Aa.elbow[0],ay=Aa.sh[1]-Aa.elbow[1],bx=Aa.hand[0]-Aa.elbow[0],by=Aa.hand[1]-Aa.elbow[1];
      const ang=Math.acos(clamp((ax*bx+ay*by)/(Math.hypot(ax,ay)*Math.hypot(bx,by)),-1,1))/D2R;
      if(ang<2||ang>178)errs.push([tag,"elbow-angle",side+" "+ang.toFixed(1)]);
      if(Aa.hand[1]>g+3)errs.push([tag,"hand-below-ground",side]);
      if(Aa.hand[0]<40||Aa.hand[0]>W-40)errs.push([tag,"safe-area-x",side+" hand"]);
      if(side==="near"){
        for(const pt of [Aa.elbow,Aa.hand])
          if(Math.hypot(pt[0]-J.head[0],pt[1]-J.head[1])<R.head_r+minGap*.5)errs.push([tag,"arm-in-head",side]);
      }
    }
    if(J.head[1]<300)errs.push([tag,"safe-area-y","head "+J.head[1].toFixed(0)]);
    if(J.head[1]>g-20)errs.push([tag,"head-below-road",J.head[1].toFixed(0)]);
    // a frame that has a foot on the road must have it on the road: contact, not hover
    const lowest=Math.max(J.lowN,J.lowF);
    const air=g-lowest;
    if(air<0)errs.push([tag,"below-ground","figure "+(air).toFixed(1)]);
  });
  return {frames:clip.frames.length,count:errs.length,first:errs.slice(0,10)};
}

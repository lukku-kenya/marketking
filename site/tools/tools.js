/* Shared helpers: API calls, account, upgrade (M-Pesa) modal. */
const MK={
 key:()=>{try{return localStorage.getItem("mk-key")||""}catch(e){return""}},
 async api(path,body,method){
  const h={"Content-Type":"application/json"},k=MK.key();if(k)h["X-Key"]=k;
  const r=await fetch(path,{method:method||(body?"POST":"GET"),headers:h,body:body?JSON.stringify(body):undefined});
  let d={};try{d=await r.json()}catch(e){}
  if(r.status===401&&!MK.key())MK.signup();
  if(r.status===403&&d.detail&&d.detail.code==="locked"){MK.unlock(d.detail.agent);throw new Error(d.detail.message)}
  if(r.status===402&&/links/i.test(d.detail||""))MK.upgrade(d.detail);
  if(!r.ok){const m=Array.isArray(d.detail)?"Please check your inputs.":(d.detail||"Something went wrong ("+r.status+")");throw new Error(m)}
  return d},
 el(html){const t=document.createElement("div");t.innerHTML=html.trim();return t.firstChild},
 modal(inner){const m=MK.el('<div class="modal"><div class="box"></div></div>');m.firstChild.appendChild(inner);
  m.addEventListener("click",e=>{if(e.target===m)m.remove()});document.body.appendChild(m);return m},
 async refresh(){
  const b=document.getElementById("acct");if(!b)return;
  try{const me=await MK.api("/api/me");b.textContent=me.signed_in?("💎 "+me.credits+" · "+me.name.split(" ")[0]):"Get 250 free credits";b.onclick=()=>me.signed_in?MK.account(me):MK.signup()}catch(e){b.textContent="Offline"}},
 signup(cb){
  const f=MK.el('<div><h2 style="margin:0 0 6px">Create a free account</h2><p class="muted">Needed to save links and upgrade. Your key is stored on this device.</p><label>Your name</label><input id="su_n" autocomplete="name"><label>Phone (M-Pesa number)</label><input id="su_p" inputmode="tel" placeholder="0712345678"><p id="su_m"></p><button class="btn" id="su_b">Create account</button><p class="muted" style="margin-top:14px">Already have an account? <a href="#" id="su_r">Get back in</a></p></div>');
  const m=MK.modal(f);
  f.querySelector("#su_r").onclick=e=>{e.preventDefault();m.remove();MK.recover(cb)};
  f.querySelector("#su_b").onclick=async()=>{try{const r=await MK.api("/api/auth/signup",{name:f.querySelector("#su_n").value,phone:f.querySelector("#su_p").value});
   localStorage.setItem("mk-key",r.key);m.remove();MK.refresh();if(cb)cb()}catch(e){const p=f.querySelector("#su_m");p.className="msg";p.textContent=e.message}}},
 async unlock(agent){
  if(document.querySelector(".modal"))return;const r=await MK.api("/api/agents"),a=r.agents.find(x=>x.id===agent);if(!a)return;
  const f=MK.el('<div><h2 style="margin:0 0 6px"></h2><p class="muted" id="ul_p"></p><p id="ul_m"></p><button class="btn" id="ul_b">Unlock</button></div>');
  f.querySelector("h2").textContent="🔓 "+a.name;f.querySelector("#ul_p").textContent=a.about+". Costs "+a.cost+" credits, once. You have "+r.credits+".";
  const m=MK.modal(f);f.querySelector("#ul_b").onclick=async()=>{try{await MK.api("/api/agents/"+agent+"/unlock",{});m.remove();MK.refresh()}catch(e){const g=f.querySelector("#ul_m");g.className="msg";g.textContent=e.message}}},
 account(me){
  const f=MK.el('<div><h2 style="margin:0 0 6px"></h2><p class="muted" id="ac_p"></p><button class="btn alt" id="ac_d">Download my data (CSV)</button> <button class="btn alt" id="ac_o">Sign out</button><p id="ac_m"></p></div>');
  f.querySelector("h2").textContent=me.name;f.querySelector("#ac_p").textContent="💎 "+me.credits+" credits. Unlocked agents: "+(me.unlocked.length?me.unlocked.join(", "):"none yet")+". Credits cannot be bought; they come free at signup and with service purchases."
  const m=MK.modal(f);
  f.querySelector("#ac_o").onclick=()=>{try{localStorage.removeItem("mk-key")}catch(e){}m.remove();MK.refresh()};
  f.querySelector("#ac_d").onclick=async()=>{const g=f.querySelector("#ac_m");try{const r=await fetch("/api/me/export.zip",{headers:{"X-Key":MK.key()}});if(!r.ok)throw 0;
   const a=document.createElement("a");a.href=URL.createObjectURL(await r.blob());a.download="my-marketking-data.zip";a.click();g.className="msg ok";g.textContent="Downloaded. It has your profile, links, scans, payments and usage as CSV files."}catch(e){g.className="msg";g.textContent="Could not download. Try again."}}},
 recover(cb){
  const f=MK.el('<div><h2 style="margin:0 0 6px">Get back into your account</h2><p class="muted">Enter the phone number you signed up with. We will send you an SMS.</p><label>Phone</label><input id="rc_p" inputmode="tel" placeholder="0712345678"><div id="rc_c" class="hide"><label>6-digit code from the SMS</label><input id="rc_k" inputmode="numeric" maxlength="6" autocomplete="one-time-code"></div><p id="rc_m"></p><button class="btn" id="rc_b">Text me a code</button> <button class="btn alt" id="rc_e">Text me a link to my data (CSV)</button></div>');
  const m=MK.modal(f),say=(t,ok)=>{const g=f.querySelector("#rc_m");g.className=ok?"msg ok":"msg";g.textContent=t},ph=()=>f.querySelector("#rc_p").value;let step=1;
  f.querySelector("#rc_b").onclick=async()=>{try{
   if(step===1){const r=await MK.api("/api/auth/recover",{phone:ph()});say(r.message,true);f.querySelector("#rc_c").classList.remove("hide");f.querySelector("#rc_b").textContent="Verify code";step=2}
   else{const r=await MK.api("/api/auth/verify",{phone:ph(),code:f.querySelector("#rc_k").value});localStorage.setItem("mk-key",r.key);m.remove();MK.refresh();if(cb)cb()}}
   catch(e){say(e.message)}};
  f.querySelector("#rc_e").onclick=async()=>{try{const r=await MK.api("/api/export/request",{phone:ph()});say(r.message+" The link works once for 30 minutes.",true)}catch(e){say(e.message)}}},
 async upgrade(reason){
  if(document.querySelector(".modal"))return;
  const tiers=await MK.api("/api/tiers");
  const f=MK.el('<div><h2 style="margin:0 0 6px">Plans</h2><p class="muted" id="up_r"></p><div id="up_t"></div><a class="btn" id="up_w" target="_blank" rel="noopener">Need more? WhatsApp us</a></div>');
  f.querySelector("#up_r").textContent=reason||"Every tool is free for your first month. Paid plans are coming soon.";
  tiers.forEach(t=>{const free=t.id==="free",d=MK.el('<div class="tier"><div><b></b><small></small></div><b></b></div>');
   d.querySelector("b").textContent=t.name;d.querySelector("small").textContent=free?"All tools · "+t.ai_runs_day+" AI runs a day · "+t.qr_links+" links":"More runs, more links, priority support";
   d.lastChild.textContent=free?"Free for 1 month":"Coming soon";
   if(free)d.classList.add("sel");else{d.style.cssText="opacity:.5;pointer-events:none;cursor:default";d.querySelector("small").style.filter="blur(3px)"}
   f.querySelector("#up_t").appendChild(d)});
  f.querySelector("#up_w").href="https://wa.me/254794723064?text="+encodeURIComponent("Hello Marketking, I need more runs on the tools.");
  MK.modal(f)}
};
document.addEventListener("DOMContentLoaded",MK.refresh);
if("serviceWorker" in navigator)addEventListener("load",()=>navigator.serviceWorker.register("/sw.js").catch(()=>{}));

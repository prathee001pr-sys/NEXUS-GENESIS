"use strict";
const $=id=>document.getElementById(id);
let selected=null;
let authEpoch=0;
function notice(t){$("notice").textContent=t;}
function clearPrivate(){authEpoch++;selected=null;for(const id of ["projectList","details","engineList","evolveInfo","draftPlanInfo","draftList","draftDetail","storyForm","storyList","storyDetail","queueList"])$(id).replaceChildren();$("script").value="";$("draftIdea").value="";$("draftModel").value="qwen2.5:1.5b";$("draftLanguage").value="English";$("draftShots").value="1";$("draftCharacters").value="1";$("code").value="";}
function locked(){clearPrivate();$("studio").hidden=true;$("login").hidden=false;$("logout").hidden=true;}
function unlocked(){$("studio").hidden=false;$("login").hidden=true;$("logout").hidden=false;}
async function request(path,body){const epoch=authEpoch;const opts={cache:"no-store",credentials:"same-origin"};if(body!==undefined){opts.method="POST";opts.headers={"Content-Type":"application/json"};opts.body=JSON.stringify(body);}const r=await fetch(path,opts);if(r.status===401){locked();throw Error("Owner login required");}const data=await r.json();if(epoch!==authEpoch)throw Error("Session changed");if(!r.ok)throw Error(data.error||"Request failed");return data;}
function item(parent,title,detail){const div=document.createElement("div");div.className="entry";const b=document.createElement("strong");b.textContent=title;div.append(b);const p=document.createElement("p");p.textContent=detail;div.append(p);parent.append(div);return div;}
function view(name){for(const id of ["projects","engines","evolve","import","drafts","stories","queue"])$(id).hidden=id!==name;}
async function overview(){const d=await request("/api/overview");unlocked();$("projectList").replaceChildren();for(const p of d.projects){const div=item($("projectList"),p.title,p.mode+" · "+p.shots+" shots");const b=document.createElement("button");b.textContent="Open project";b.addEventListener("click",()=>safe(()=>detail(p.id)));div.append(b);}if(!d.projects.length)item($("projectList"),"No projects","Import a structured screenplay to begin.");$("engineList").replaceChildren();for(const [k,v] of Object.entries({...d.engines.engines,...d.engines.voice_engines}))item($("engineList"),k,v.integration+(v.binary_detected===undefined&&v.module_detected===undefined?"":" · Runtime detected: "+Boolean(v.binary_detected??v.module_detected)));$("evolveInfo").replaceChildren();item($("evolveInfo"),"Active look",d.evolve.look);item($("evolveInfo"),"Recent feedback records",String(d.memory_count_recent));notice("Connected to local studio.");}
function button(parent,label,fn){const b=document.createElement("button");b.textContent=label;b.addEventListener("click",async()=>{b.disabled=true;try{await safe(fn);}finally{b.disabled=false;}});parent.append(b);return b;}
function field(parent,label,kind,values=[]){const l=document.createElement("label");l.textContent=label;const x=document.createElement(kind==="select"?"select":"input");if(kind==="select"){for(const v of values){const o=document.createElement("option");o.value=v;o.textContent=v;x.append(o);}}else{x.type=kind;}x.setAttribute("aria-label",label);l.append(x);parent.append(l);return x;}
function codeBlock(parent,value){const p=document.createElement("pre");p.textContent=JSON.stringify(value,null,2);parent.append(p);}
async function upload(id,parent,shots){const shot=field(parent,"Shot","select",shots.map(x=>String(x.number)));const role=field(parent,"Media role","select",["visual","narration","music"]);const file=field(parent,"Trusted local media (max 32 MiB)","file");file.accept="image/*,video/*,audio/*";
button(parent,"Upload to empty slot",async()=>{const v=file.files[0];if(!v||v.size>32*1024*1024)throw Error("Select a file up to 32 MiB");const ext=v.name.slice(v.name.lastIndexOf(".")).toLowerCase();if(!confirm("Attach this file to the selected empty shot slot?"))return;notice("Uploading media…");const q=new URLSearchParams({project:id,number:shot.value,role:role.value,ext});const r=await fetch("/api/upload?"+q,{method:"POST",headers:{"Content-Type":"application/octet-stream"},body:v,credentials:"same-origin",cache:"no-store"});if(r.status===401){locked();throw Error("Owner login required");}const d=await r.json();if(!r.ok)throw Error(d.error);await detail(id);notice("Media attached.");});}
async function detail(id){
const d=await request("/api/project?id="+encodeURIComponent(id));selected=id;const parent=$("details");parent.replaceChildren();
item(parent,d.title,d.shots.length+" shots · "+d.characters+" characters");
for(const x of d.media)item(parent,"Shot "+x.number,Object.entries(x.roles).map(([k,v])=>k+": "+v.kind).join(" · ")||"No media");
for(const f of d.quality.findings)item(parent,f.severity,f.issue+(f.shot?" · Shot "+f.shot:""));
if(d.handoff){
for(const [role,v] of Object.entries(d.handoff.body.roles))item(parent,role,v.state);
for(const t of d.handoff.body.tasks)item(parent,t.role+" · "+t.code,(t.shot?"Shot "+t.shot+" · ":"")+(t.blocking?"Blocking":"Optional"));
await upload(id,parent,d.shots);
const policy=field(parent,"Visual policy","select",["motion","mixed"]);const aspect=field(parent,"Aspect","select",["vertical","landscape","square"]);
button(parent,"Register production plan",async()=>{await request("/api/register",{project:id,policy:policy.value,aspect:aspect.value});await detail(id);});
const unifiedReviewer=field(parent,"Unified plan reviewer","text");
button(parent,"Review unified production plan",async()=>{
 const record=await request("/api/unified-plan",{project:id,policy:policy.value,aspect:aspect.value});
 const box=item(parent,"Unified production plan",record.body.ready_for_preview?"Ready for preview review":"Unresolved production blockers");codeBlock(box,record);
 if(record.body.ready_for_preview){button(box,"Queue unified preview",async()=>{
  if(!unifiedReviewer.value.trim())throw Error("Reviewer required");
  if(!confirm("Queue this exact unified plan?"))return;
  await request("/api/unified-queue",{record,sha256:record.sha256,reviewer:unifiedReviewer.value});view("queue");await queueView();
 });}
});
const model=field(parent,"Installed local Ollama model","text");model.value="qwen2.5:1.5b";
const feed=await request("/api/feedback");const memories=[];for(const x of feed.entries){const l=document.createElement("label");const c=document.createElement("input");c.type="checkbox";l.append(c,document.createTextNode("Include feedback: "+x.lesson));parent.append(l);memories.push([c,x.id]);}
button(parent,"Review AI advice plan",async()=>{const record=await request("/api/advice-plan",{project:id,model:model.value,policy:policy.value,aspect:aspect.value,feedback:memories.filter(x=>x[0].checked).map(x=>x[1])});const box=item(parent,"Review AI context","Advisory only; no engine execution.");codeBlock(box,record);button(box,"Approve local advice",async()=>{if(confirm("Run five local model advice calls for this exact plan?")){await request("/api/advice-start",{record,sha256:record.sha256});notice("Advice started. Refresh to check progress.");await detail(id);}});});
}
if(d.structured)button(parent,"Inspect cinematic readiness",async()=>{const report=await request("/api/readiness?id="+encodeURIComponent(id));const box=item(parent,"Cinematic readiness",report.inputs_reviewed?"Local inputs present; final review required":"Unresolved local inputs");for(const x of report.references)item(box,x.character,x.state+" · "+x.reviewed_angles.join(", "));for(const x of report.shots)item(box,"Shot "+x.number,x.visual+" · voice: "+x.voice);});
if(d.structured)button(parent,"Inspect production acceptance",async()=>{const r=await request("/api/acceptance?id="+encodeURIComponent(id));const box=item(parent,"Production acceptance",r.timing_ready?"Timing inputs present; review required":"Timing inputs unresolved");codeBlock(box,r);});
for(const a of d.advice){const div=item(parent,"AI advice",a.state+" · "+a.id);for(const step of a.steps)item(div,step.role,step.decision.task_id+" · "+step.decision.note);}
for(const r of d.runs){const div=item(parent,"Production run",r.state+" · "+r.policy+" · "+r.aspect+" · "+r.id);
if(r.state==="awaiting_approval"){const qr=field(div,"Queue reviewer","text");button(div,"Review queue plan",async()=>{const record=await request("/api/queue-plan",{id:r.id,reviewer:qr.value});reviewAction(div,record,"Add reviewed preview to queue","/api/queue-add",async()=>{view("queue");await queueView();});});}
if(r.state==="awaiting_approval")button(div,"Approve preview rendering",async()=>{if(confirm("Render exact registered plan "+r.id+"?")){await request("/api/render",{id:r.id,sha256:r.id});notice("Rendering started. Refresh to check progress.");await detail(id);}});
if(["rendering","needs_review"].includes(r.state)){const reviewer=field(div,"Recovery reviewer","text");button(div,"Review existing preview recovery",async()=>{const record=await request("/api/recovery-plan",{id:r.id,reviewer:reviewer.value});reviewAction(div,record,"Recover existing preview","/api/recovery-accept",()=>detail(id));});}
if(["preview_review","released"].includes(r.state)){
const url=name=>"/api/export?"+new URLSearchParams({id:r.id,name});const v=document.createElement("video");v.controls=true;v.preload="none";v.playsInline=true;v.src=url("movie.mp4");div.append(v);const playback=document.createElement("p");playback.setAttribute("role","status");playback.textContent="Play and review the complete movie before final approval.";div.append(playback);v.addEventListener("error",()=>{playback.textContent="This browser could not play the MP4. Download it and review in a compatible player before approving.";});
for(const name of ["movie.mp4","subtitles.srt"]){const a=document.createElement("a");a.href=url(name);a.download=name;a.textContent="Download "+name;a.className="download";div.append(a);}
if(r.state==="preview_review"){codeBlock(div,r.quality);const reviewer=field(div,"Reviewer name","text");
if(r.policy==="motion"){
 const rows=[];
 for(const shot of d.shots){
  const b=item(div,"Shot "+shot.number+" cinematic review","Review actual footage and dialogue before checking each item.");
  const visual={},voice={};
  for(const k of ["identity","wardrobe","continuity","acting","camera"])visual[k]=field(b,"Shot "+shot.number+" "+k,"checkbox");
  if(shot.dialogue)for(const k of ["speaker","pronunciation","emotion","timing","rights"])voice[k]=field(b,"Shot "+shot.number+" "+k,"checkbox");
  rows.push({shot,visual,voice,note:field(b,"Shot "+shot.number+" review note","text")});
 }
 button(div,"Review cinematic release",async()=>{
  const readChecks=fields=>Object.fromEntries(Object.entries(fields).map(([k,v])=>[k,v.checked?"pass":"fail"]));
  const reviews=rows.map(x=>({number:x.shot.number,visual:readChecks(x.visual),voice:x.shot.dialogue?readChecks(x.voice):null,note:x.note.value}));
  const record=await request("/api/cinematic-review",{id:r.id,reviewer:reviewer.value,reviews});
  reviewAction(div,record,"Approve reviewed cinematic package","/api/cinematic-release",()=>detail(id));
 });
}else button(div,"Approve final package",async()=>{if(!reviewer.value.trim())throw Error("Reviewer required");if(confirm("Confirm you watched and reviewed this exact preview?")){await request("/api/finalize",{id:r.id,sha256:r.quality.sha256,reviewer:reviewer.value});await detail(id);}});
}
if(r.state==="released"){const reviewer=field(div,"Feedback reviewer","text");const ratings={};for(const k of ["story","visual","audio","continuity"]){ratings[k]=field(div,k+" (0–100)","number");ratings[k].min=0;ratings[k].max=100;}const lesson=field(div,"Lesson","text");button(div,"Review feedback",async()=>{if(Object.values(ratings).some(x=>x.value===""))throw Error("All ratings required");const b={run:r.id,reviewer:reviewer.value,scores:Object.fromEntries(Object.entries(ratings).map(([k,x])=>[k,Number(x.value)])),lesson:lesson.value};const record=await request("/api/feedback-plan",b);const box=item(div,"Feedback review",record.sha256);codeBlock(box,record.body);button(box,"Save reviewed feedback",async()=>{if(confirm("Store this feedback for future optional use?")){await request("/api/feedback-record",{...b,sha256:record.sha256});await detail(id);}});});}
}}
const w=await request("/api/worker");if(w.worker)item(parent,"Current local operation",w.worker.operation+" · "+w.worker.state+" · "+w.worker.id);
}
async function drafts(){
 const d=await request("/api/drafts");const parent=$("draftList");parent.replaceChildren();$("draftDetail").replaceChildren();
 for(const row of d.drafts){const box=item(parent,row.title,row.state);button(box,"Inspect draft",()=>inspectDraft(row.id));}
 const w=await request("/api/worker");if(w.worker)item(parent,"Local worker",w.worker.operation+" · "+w.worker.state);
}
async function inspectDraft(id){
 const r=await request("/api/draft?id="+encodeURIComponent(id));const parent=$("draftDetail");parent.replaceChildren();
 item(parent,"Draft "+r.state,id);codeBlock(parent,r.result||r.plan);
 if(r.state==="imported"){button(parent,"Open imported project",async()=>{view("projects");await overview();await detail(r.project);});}
 if(r.state==="pending"){
 const reviewer=field(parent,"Draft reviewer","text");
 button(parent,"Review project import",async()=>{const record=await request("/api/draft-review",{id,reviewer:reviewer.value});const box=item(parent,"Exact import review",record.sha256);codeBlock(box,record.body);
 button(box,"Approve import",async()=>{if(!confirm("Create a new project from this exact reviewed draft?"))return;const result=await request("/api/draft-import",{record,sha256:record.sha256});$("draftDetail").replaceChildren();view("projects");await overview();await detail(result.project);notice("Reviewed AI screenplay imported.");});});
 }
}
$("draftPlan").addEventListener("click",()=>safe(async()=>{
 const record=await request("/api/draft-plan",{model:$("draftModel").value,idea:$("draftIdea").value,language:$("draftLanguage").value,shot_count:Number($("draftShots").value),character_count:Number($("draftCharacters").value)});
 const parent=$("draftPlanInfo");parent.replaceChildren();codeBlock(parent,record);
 button(parent,"Approve draft generation",async()=>{if(!confirm("Run the exact reviewed local model plan?"))return;await request("/api/draft-start",{record,sha256:record.sha256});parent.replaceChildren();$("draftIdea").value="";await drafts();notice("Local draft generation started. Refresh drafts to inspect results.");});
}));
$("draftRefresh").addEventListener("click",()=>safe(drafts));
function reviewAction(parent,record,label,route,after){
 const box=item(parent,"Review exact plan",record.sha256);codeBlock(box,record.body);
 button(box,label,async()=>{if(!confirm("Approve this exact reviewed record?"))return;const r=await request(route,{record,sha256:record.sha256});await after(r);});
}
async function stories(){
 const d=await request("/api/stories");const form=$("storyForm"),list=$("storyList");form.replaceChildren();list.replaceChildren();$("storyDetail").replaceChildren();
 const title=field(form,"Story title","text"),language=field(form,"Story language","select",["English","Hindi"]),premise=field(form,"Story premise","text"),count=field(form,"Fixed cast size","select",["1","2"]);
 const castBox=document.createElement("div");form.append(castBox);let cast=[];
 function profiles(){castBox.replaceChildren();cast=[];for(let i=1;i<=Number(count.value);i++)cast.push({id:field(castBox,"Character "+i+" ID (lowercase)","text"),name:field(castBox,"Character "+i+" name","text"),appearance:field(castBox,"Character "+i+" appearance","text"),voice:field(castBox,"Character "+i+" voice","text")});}
 count.addEventListener("change",profiles);profiles();
 button(form,"Review story bible",async()=>{const characters=cast.map(c=>Object.fromEntries(Object.entries(c).map(([k,v])=>[k,v.value])));const r=await request("/api/book-plan",{title:title.value,language:language.value,premise:premise.value,characters});reviewAction(form,r,"Create story","/api/book-create",async result=>{await stories();await storyDetail(result.sha256);});});
 button(list,"Refresh stories",stories);
 for(const x of d.stories){const box=item(list,x.title,x.id);button(box,"Open story",()=>storyDetail(x.id));}
}
async function storyDetail(key){
 const d=await request("/api/story?id="+encodeURIComponent(key));const parent=$("storyDetail");parent.replaceChildren();
 item(parent,d.book.body.title,d.accepted.length+" accepted chapters");codeBlock(parent,d.book.body);
 const model=field(parent,"Chapter model","text");model.value="qwen2.5:1.5b";const beat=field(parent,"Next chapter beat","text"),shots=field(parent,"Chapter shots","select",["1","2","3","4","5","6"]);
 button(parent,"Review chapter generation",async()=>{const r=await request("/api/chapter-plan",{book:key,model:model.value,beat:beat.value,shots:Number(shots.value)});reviewAction(parent,r,"Generate chapter","/api/chapter-start",async()=>{await storyDetail(key);notice("Local generation started. Refresh chapter status.");});});
 button(parent,"Refresh chapters",()=>storyDetail(key));
 for(const x of [...d.accepted,...d.other]){const box=item(parent,"Chapter "+x.plan.body.ordinal,x.state);codeBlock(box,x.result||x.plan);
 if(x.state==="accepted")codeBlock(box,x.review.body);
 if(x.state==="pending"){const reviewer=field(box,"Chapter reviewer","text"),continuity=field(box,"Reviewed continuity note","text");
 button(box,"Review chapter acceptance",async()=>{const r=await request("/api/chapter-review",{id:x.id,reviewer:reviewer.value,continuity:continuity.value});reviewAction(box,r,"Accept chapter","/api/chapter-accept",()=>storyDetail(key));});}}
 if(d.accepted.length){const reviewer=field(parent,"Compilation reviewer","text");
 button(parent,"Review complete screenplay",async()=>{const r=await request("/api/story-compile",{book:key,reviewer:reviewer.value});reviewAction(parent,r,"Import compiled project","/api/story-import",async result=>{$("storyDetail").replaceChildren();view("projects");await overview();await detail(result.project);notice("Reviewed story screenplay imported.");});});}
}
async function queueView(){
 const d=await request("/api/queue"),parent=$("queueList");parent.replaceChildren();
 if(!d.items.length)item(parent,"No queued previews","Review a production plan in Projects.");
 for(const x of d.items){const box=item(parent,"Preview queue item",x.state+" · "+x.run_state+" · "+x.id);
  button(box,"Open queued project",async()=>{view("projects");await overview();await detail(x.project);});
  if(x.state==="queued"){
   button(box,"Start queued preview",async()=>{if(!confirm("Render this exact queued preview?"))return;await request("/api/queue-start",{id:x.id,sha256:x.id});await queueView();notice("Queued preview started. Refresh queue to check status.");});
   button(box,"Cancel queued preview",async()=>{if(!confirm("Cancel this never-started queue item?"))return;await request("/api/queue-cancel",{id:x.id,sha256:x.id});await queueView();});
  }
  if(["running","needs_review"].includes(x.state)){const reviewer=field(box,"Queue recovery reviewer","text");button(box,"Review queue recovery",async()=>{const r=await request("/api/queue-recover-plan",{id:x.id,reviewer:reviewer.value});reviewAction(box,r,"Reconcile existing queued output","/api/queue-recover",queueView);});}
 }
}
$("queueRefresh").addEventListener("click",()=>safe(queueView));
async function safe(fn){try{await fn();}catch(e){notice(e.message||"Local studio unavailable");}}
$("loginForm").addEventListener("submit",e=>{e.preventDefault();safe(async()=>{const code=$("code").value;$("code").value="";await request("/api/login",{code});await overview();});});
$("logout").addEventListener("click",()=>safe(async()=>{await request("/api/logout",{});locked();notice("Signed out.");}));
$("refresh").addEventListener("click",()=>safe(async()=>{await overview();if(selected)await detail(selected);}));
for(const b of document.querySelectorAll("[data-view]"))b.addEventListener("click",()=>{view(b.dataset.view);if(b.dataset.view==="drafts")safe(drafts);if(b.dataset.view==="stories")safe(stories);if(b.dataset.view==="queue")safe(queueView);if(b.dataset.view==="engines")safe(async()=>{await overview();const a=await request("/api/engine-audit");const box=item($("engineList"),"Engine acceptance audit",a.scope);codeBlock(box,a.evaluation);});if(b.dataset.view==="evolve")safe(async()=>{await overview();const d=await request("/api/advice-evaluation");item($("evolveInfo"),"Matched advice evaluations",String(d.cases));codeBlock($("evolveInfo"),d);const gate=await request("/api/evolve-gate");item($("evolveInfo"),"Project-balanced evaluation",gate.eligible_for_manual_review?"Eligible for human review":"Insufficient improvement evidence");codeBlock($("evolveInfo"),gate);});});
$("importForm").addEventListener("submit",e=>{e.preventDefault();safe(async()=>{const screenplay=JSON.parse($("script").value);const r=await request("/api/import",{screenplay,mode:$("mode").value});$("script").value="";view("projects");await overview();await detail(r.id);notice("New screenplay imported.");});});
window.addEventListener("offline",()=>{locked();notice("Offline: private workspace data is unavailable.");});
if("serviceWorker" in navigator)navigator.serviceWorker.register("/sw.js").catch(()=>{});
safe(overview);
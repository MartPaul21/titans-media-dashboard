"use strict";
const $=id=>document.getElementById(id);
let report=null, busy=false, currency="", activeMode="demo", liveAvailable=false;
let chartLayout=null;
let fileImportEnabled=false,fileDataset=null,importPreview=null;
let connectionItems=[],activeConnection="",connectionBusy=false,editingConnection="",connectionEnabled=false;
function setTheme(theme){
  document.documentElement.dataset.theme=theme;
  try{localStorage.setItem("titans-theme",theme)}catch{}
  for(const id of ["theme","loginTheme"])$(id).textContent=theme==="dark"?"☀ Light mode":"☾ Dark mode";
  drawTrend();
}
let initialTheme="dark";try{if(localStorage.getItem("titans-theme")==="light")initialTheme="light"}catch{}
setTheme(initialTheme);
for(const id of ["theme","loginTheme"])$(id).addEventListener("click",()=>setTheme(document.documentElement.dataset.theme==="dark"?"light":"dark"));
const format=(value,key)=>{
  if(value===null||value===undefined||!Number.isFinite(value))return "—";
  if(["spend","cpc","cpa"].includes(key)){
    if(!currency)return value.toFixed(2)+" (currency unknown)";
    try{return new Intl.NumberFormat("en",{style:"currency",currency:currency,maximumFractionDigits:2}).format(value)}
    catch{return value.toFixed(2)+" "+currency}
  }
  if(key==="ctr")return value.toFixed(2)+"%";
  return new Intl.NumberFormat("en",{maximumFractionDigits:2}).format(value);
};
function element(tag,cls,value){const e=document.createElement(tag);if(cls)e.className=cls;if(value!==undefined)e.textContent=value;return e}
async function api(url,opts={}){
  const res=await fetch(url,{...opts,headers:{"Content-Type":"application/json",...(opts.headers||{})}});
  let body;try{body=await res.json()}catch{throw Error("Server returned an invalid response.")}
  if(!res.ok){
    if(res.status===401 && url!=="/api/login"){showLogin();throw Error("Session expired. Sign in again.")}
    throw Error(typeof body.detail==="string"?body.detail:"Request failed. Check the selected values.");
  }return body;
}
function showLogin(){fileImportEnabled=false;fileDataset=null;clearImportPreview();report=null;connectionItems=[];activeConnection="";resetConnectionForm();$("connectionsPage").hidden=true;$("overview").hidden=false;$("login").hidden=false;$("workspace").hidden=true;$("loginForm").reset()}
function status(text,error=false){$("status").textContent=text;$("status").className=error?"error":""}
function setBusy(next){
  busy=next;
  for(const id of ["business","account","campaign","start","end","apply","refresh","logout","sourceMode","compare","activeConnection"])$(id).disabled=next;
  $("export").disabled=next||!report||$("content").hidden;
  for(const id of ["importFile","previewFile","removeFile","importSheet","commitFile","fileTemplate"])$(id).disabled=next;
  for(const control of $("importForm").querySelectorAll("input,select"))control.disabled=next;
}
function fillSelect(id,items,allLabel){
  const s=$(id),old=s.value;s.replaceChildren();
  if(allLabel){let opt=element("option",null,allLabel);opt.value="";s.append(opt)}
  items.forEach(item=>{const opt=element("option",null,item.name);opt.value=item.id;s.append(opt)});
  if(Array.from(s.options).some(o=>o.value===old))s.value=old;
}
const localDate=d=>[d.getFullYear(),String(d.getMonth()+1).padStart(2,"0"),String(d.getDate()).padStart(2,"0")].join("-");
async function dashboard(session){
  $("login").hidden=true;$("workspace").hidden=false;
  $("user").textContent=session.username;
  connectionEnabled=session.connection_enabled;liveAvailable=session.live_available;activeMode=session.mode;activeConnection=session.active_connection||"";
  fileImportEnabled=session.file_import_enabled===true;fileDataset=null;clearImportPreview();
  if(fileImportEnabled)fileDataset=(await api("/api/import")).dataset;
  $("sourceMode").querySelector('[value="file"]').disabled=!fileImportEnabled;
  await refreshConnections();
  showPage("overview");
  $("sourceMode").querySelector('[value="live"]').disabled=!liveAvailable;
  $("sourceMode").value=activeMode;
  $("compare").checked=activeMode==="demo";
  sourceLabel();
  const today=new Date(),start=new Date(today);start.setDate(start.getDate()-13);
  $("start").value=localDate(start);$("end").value=localDate(today);$("start").max=$("end").max=localDate(today);
  await run(loadBusinesses);
}
function sourceLabel(){
  $("activeConnectionLabel").hidden=activeMode!=="live";
  $("fileImport").hidden=activeMode!=="file";
  $("mode").textContent=activeMode==="demo"?"DEMO DATA":activeMode==="file"?"IMPORTED FILE":"LIVE META";
  if(activeMode==="file"){
    $("sourceNotice").textContent="Imported file only · no Meta requests or synthetic fallback.";renderImportDataset();return;
  }
  $("sourceNotice").textContent=activeMode==="demo"?"Synthetic demo data only. No live Meta calls."+(!liveAvailable?" Add a Meta account in Connections to enable Live Meta.":"")+(fileImportEnabled?"":" Set a custom login in .env to enable private file import."):"Authorized Meta data · read-only access. Empty data is never replaced with demo values.";
}
function connection(text,kind){
  $("sideConnection").className="connection "+kind;
  $("sideConnection").querySelector("span").textContent=text;
}
async function loadBusinesses(){
  fillSelect("business",[]);fillSelect("account",[]);fillSelect("campaign",[],"All campaigns");
  if(activeMode==="file"&&!fileDataset){status("Choose a file and map its columns to create a report.");return;}
  fillSelect("business",await api("/api/businesses?"+new URLSearchParams({mode:activeMode,connection_id:activeConnection})));
  await loadAccounts();
}
async function run(action){
  if(busy)return;setBusy(true);status("Loading data…");$("content").hidden=true;report=null;connection("Loading…","");$("sideTime").textContent="Awaiting report";
  try{await action();if(!report)connection("No report available","warning")}catch(e){status(e.message,true);connection("Request failed","warning")}
  finally{setBusy(false)}
}
async function loadAccounts(){
  fillSelect("account",[]);fillSelect("campaign",[],"All campaigns");
  if(!$("business").value){status("No businesses are available.");return}
  const qs=new URLSearchParams({business:$("business").value,mode:activeMode,connection_id:activeConnection});
  fillSelect("account",await api("/api/accounts?"+qs));await loadReport(true);
}
async function loadReport(reset=false){
  if(!$("account").value){status("No authorized ad accounts are available.");return}
  if(reset)fillSelect("campaign",[],"All campaigns");
  const qs=new URLSearchParams({business:$("business").value,account:$("account").value,start:$("start").value,end:$("end").value,campaign:$("campaign").value,mode:activeMode,connection_id:activeConnection,compare:String($("compare").checked)});
  report=await api("/api/report?"+qs);
  currency=report.currency;fillSelect("campaign",report.campaigns,"All campaigns");
  render();$("content").hidden=false;
  status(report.comparison_error?"Previous period unavailable: "+report.comparison_error:report.has_data?"":"No observations for this selection. Metrics are unavailable, not zero.",!!report.comparison_error);
  connection(activeMode==="live"?"Meta responding":activeMode==="file"?"Imported file loaded":"Demo data loaded","ok");$("sideTime").textContent=new Date(report.updated_at).toLocaleString();
  drawTrend();
}
const metrics=[["spend","Total spend","Ad account currency"],["impressions","Impressions","Ad displays"],["clicks","Clicks","Total ad clicks"],["ctr","CTR","Clicks / impressions"],["cpc","CPC","Spend / clicks"],["conversions","Conversions","Selected action"],["cpa","CPA","Spend / conversions"]];
// Direction-aware comparison; spending alone has no intrinsic good/bad direction.
function kpiComparison(key, now, prior){
  if(!Number.isFinite(now)||!Number.isFinite(prior)||prior===0){
    return {tone:"neutral",text:"Comparison unavailable",hint:"No comparable previous-period value."};
  }
  const delta=(now-prior)/Math.abs(prior)*100;
  if(!Number.isFinite(delta))return {tone:"neutral",text:"Comparison unavailable",hint:"No comparable previous-period value."};
  const rounded=Number(delta.toFixed(1));
  const direction=rounded>0?1:rounded<0?-1:0;
  const preference={impressions:1,clicks:1,ctr:1,conversions:1,cpc:-1,cpa:-1}[key]||0;
  const tone=direction*preference>0?"positive":direction*preference<0?"negative":"neutral";
  const hint=direction===0?"No change at displayed precision.":preference===0?"Spend change alone is not a measure of performance.":tone==="positive"?"Favorable metric direction; not a complete assessment.":"Unfavorable metric direction; not a complete assessment.";
  return {tone,text:(direction>0?"+":"")+rounded.toFixed(1)+"% vs prior period",hint};
}
function renderValidation(){
  const list=$("validationDetails");list.replaceChildren();
  const labels={spend:"Spend",impressions:"Impressions",clicks:"Clicks",conversions:"Conversions"};
  const reasons={missing:"missing",invalid:"invalid value or format",action_not_reported:"selected conversion action not reported"};
  const groups=[["Selected period",report.validation_warnings||[]],["Previous period",report.previous?.validation_warnings||[]]];
  for(const [period,items] of groups){
    for(const item of items){
      list.append(element("li",null,`${period}: ${labels[item.field]||item.field} – ${reasons[item.reason]||item.reason} (${item.count} observation${item.count===1?"":"s"}).`));
    }
  }
  if(report.mode==="live"&&!report.currency)list.append(element("li",null,"Ad account currency is unavailable; monetary currency is not inferred."));
  $("validationNotice").hidden=!list.children.length;
}
function render(){
  renderValidation();
  $("kpis").replaceChildren();
  metrics.forEach(([key,label,desc])=>{
    const card=element("article","kpi");card.append(element("div","k-label",label),element("div","k-value",format(report.kpis[key],key)),element("div","k-desc",key==="conversions"?report.conversion:desc));if(report.previous){
      const comparison=kpiComparison(key,report.kpis[key],report.previous.kpis[key]);
      const change=element("span","delta "+comparison.tone,comparison.text);
      change.title=comparison.hint;
      change.setAttribute("aria-label",comparison.text+". "+comparison.hint);
      card.append(change);
    }
    $("kpis").append(card);
  });
  $("period").textContent=report.start+" – "+report.end+(report.previous?" · vs "+report.previous.start+" – "+report.previous.end:"");
  fillSelect("dailyDate",report.daily.map(d=>({id:d.date,name:d.date})));
  $("legend").replaceChildren(element("span",null,"Selected period"));
  if(report.previous)$("legend").append(element("span","previous","Previous period (aligned by day)"));
  $("insightCards").replaceChildren();
  for(const item of report.insights){const card=element("article","insight-card "+item.kind);card.append(element("h3",null,item.title),element("p",null,item.body));$("insightCards").append(card)}
  const rows=$("rows");rows.replaceChildren();
  for(const data of report.table){
    const tr=element("tr");tr.append(element("td",null,data.name));const state=element("td");
    state.append(element("span","pill "+(data.status==="ACTIVE"?"active":data.status.includes("PAUSED")?"paused":""),data.status.replaceAll("_"," ")));tr.append(state);
    for(const [key] of metrics)tr.append(element("td",null,format(data[key],key)));rows.append(tr);
  }
  if(!report.table.length){const tr=element("tr");const cell=element("td",null,"No campaigns available for this account.");cell.colSpan=9;tr.append(cell);rows.append(tr)}
  $("count").textContent=report.table.length+" campaigns";
  $("tableNote").textContent="Conversion action: "+report.conversion+(report.mode==="file"?" · Status from imported file (if provided)":" · Current campaign status");
  $("updated").textContent="Retrieved "+new Date(report.updated_at).toLocaleString();
  $("comparison").replaceChildren();
  const top=Math.max(0,...report.table.map(r=>r.spend||0));
  for(const data of [...report.table].sort((a,b)=>(b.spend||0)-(a.spend||0))){
    const row=element("div");const lab=element("div","bar-label");lab.append(element("span",null,data.name),element("strong",null,format(data.spend,"spend")));
    const track=element("div","bar-track"),bar=element("div","bar-fill");bar.style.width=(top?Math.max(0,(data.spend||0)/top*100):0)+"%";track.append(bar);row.append(lab,track);$("comparison").append(row);
  }
  if(!report.table.length)$("comparison").append(element("p","muted","No campaigns available."));
}
function detail(index){
  if(!report)return;
  const d=report.daily[index];if(!d)return;
  const key=$("metric").value;
  let str=d.date+": "+format(d[key],key);
  if(report.previous){const p=report.previous.daily[index];if(p)str+="  |  Prior "+p.date+": "+format(p[key],key)}
  $("chartDetail").textContent=str;
  $("dailyDate").value=d.date;
}
function drawTrend(){
  if(!report||$("content").hidden)return;
  const canvas=$("trend"),ratio=window.devicePixelRatio||1,w=canvas.clientWidth,h=canvas.clientHeight;
  if(w<80)return;
  canvas.width=w*ratio;canvas.height=h*ratio;const ctx=canvas.getContext("2d");ctx.scale(ratio,ratio);
  const metric=$("metric").value,data=report.daily,values=data.map(d=>d[metric]),prior=report.previous?report.previous.daily.map(d=>d[metric]):[];
  const available=[...values,...prior].filter(Number.isFinite);
  const left=55,right=12,top=12,bottom=h-28,pw=w-left-right,ph=bottom-top;
  const css=getComputedStyle(document.documentElement),muted=css.getPropertyValue("--muted").trim(),line=css.getPropertyValue("--line").trim(),blue=css.getPropertyValue("--blue").trim(),accent=css.getPropertyValue("--accent").trim();
  ctx.font="11px Segoe UI, sans-serif";ctx.fillStyle=muted;
  chartLayout=null;
  detail(Math.max(0,data.findIndex(d=>d.date===$("dailyDate").value)));
  if(!available.length){ctx.fillText("No data available for this metric.",12,35);return}
  const max=Math.max(...available,1)*1.12;
  const y=v=>bottom-v/max*ph,x=i=>data.length===1?left+pw/2:left+i*pw/(data.length-1);
  chartLayout={left,pw,count:data.length};
  ctx.strokeStyle=line;ctx.lineWidth=1;
  for(let i=0;i<=4;i++){const v=max*i/4,yy=y(v);ctx.beginPath();ctx.moveTo(left,yy);ctx.lineTo(w-right,yy);ctx.stroke();ctx.fillText(new Intl.NumberFormat("en",{notation:"compact",maximumFractionDigits:2}).format(v)+(metric==="ctr"?"%":""),3,yy+4)}
  const ticks=Math.min(5,data.length);
  for(let i=0;i<ticks;i++){const idx=ticks===1?0:Math.round(i*(data.length-1)/(ticks-1));ctx.textAlign=idx===0?"left":idx===data.length-1?"right":"center";ctx.fillText(data[idx].date.slice(5),x(idx),h-8)}
  function series(vals,color,dashes){
    ctx.strokeStyle=color;ctx.lineWidth=2.3;ctx.setLineDash(dashes);ctx.beginPath();let drawing=false;
    vals.forEach((v,i)=>{if(!Number.isFinite(v)){drawing=false;return}if(!drawing){ctx.moveTo(x(i),y(v));drawing=true}else ctx.lineTo(x(i),y(v))});ctx.stroke();ctx.setLineDash([]);
    ctx.fillStyle=color;vals.forEach((v,i)=>{if(Number.isFinite(v)){ctx.beginPath();ctx.arc(x(i),y(v),3,0,Math.PI*2);ctx.fill()}});
  }
  if(prior.length)series(prior,accent,[5,4]);series(values,blue,[]);
  canvas.setAttribute("aria-label",metric+" by day: "+data.map(d=>d.date+" "+format(d[metric],metric)).join("; "));
}
function exportCsv(){
  if(!report||$("content").hidden)return;
  const cell=v=>{
    if(v===null||v===undefined)return '""';
    let str=String(v);
    if(typeof v==="string"&&/^[\s]*[=+@-]/.test(str))str="'"+str;
    return '"'+str.replaceAll('"','""')+'"';
  };
  const lines=[["source","account","currency","start","end","conversion_action","campaign","status",...metrics.map(m=>m[0])]];
  for(const c of report.table)lines.push([report.mode,report.account,report.currency,report.start,report.end,report.conversion,c.name,c.status,...metrics.map(m=>c[m[0]])]);
  const blob=new Blob(["\uFEFF"+lines.map(row=>row.map(cell).join(",")).join("\r\n")],{type:"text/csv;charset=utf-8"});
  const url=URL.createObjectURL(blob),a=element("a");a.href=url;a.download="titans-"+report.mode+"-"+report.start+"-"+report.end+".csv";document.body.append(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(url),1000);
}
const mappingLabels={campaign:"Campaign name (required)",date:"Daily date (required)",spend:"Spend",impressions:"Impressions",clicks:"Clicks",conversions:"Conversions",status:"Campaign status",account:"Account",currency:"Currency",date_end:"End date (if provided)",campaign_id:"Campaign ID"};
function importStatus(message,error=false){$("importStatus").textContent=message;$("importStatus").className=error?"error":"";}
function clearImportPreview(){importPreview=null;$("importFile").value="";$("importMapping").hidden=true;$("importSheets").hidden=true;$("importDaily").checked=false;$("importPreview").replaceChildren();$("mappingFields").replaceChildren();importStatus("");}
function renderImportDataset(){
  $("importDataset").textContent=fileDataset?`${fileDataset.name} · ${fileDataset.rows} observations · ${fileDataset.currency} · ${fileDataset.start} – ${fileDataset.end}`:"No imported dataset in this session.";
  $("removeFile").hidden=!fileDataset;
}
function showImportPreview(data){
  importPreview=data;fillSelect("importSheet",data.sheets.map(name=>({id:name,name})));$("importSheet").value=data.sheet;$("importSheets").hidden=data.sheets.length<2;$("importMapping").hidden=!!data.error;
  if(data.error){importStatus(data.error+" Choose another sheet.",true);return;}
  const table=$("importPreview"),head=element("thead"),tr=element("tr");for(const h of data.headers)tr.append(element("th",null,h));head.append(tr);const body=element("tbody");
  for(const row of data.preview){const r=element("tr");for(const v of row)r.append(element("td",null,v));body.append(r);}table.replaceChildren(head,body);
  const fields=$("mappingFields");fields.replaceChildren();
  for(const [key,label] of Object.entries(mappingLabels)){const l=element("label",null,label),select=element("select");select.dataset.field=key;const blank=element("option",null,"Not mapped");blank.value="";select.append(blank);data.headers.forEach((h,i)=>{const option=element("option",null,h);option.value=String(i);select.append(option)});if(Number.isInteger(data.mapping[key]))select.value=String(data.mapping[key]);l.append(select);fields.append(l);}
  $("importDaily").checked=false;
  if(Number.isInteger(data.mapping.account)){const v=data.preview[0]?.[data.mapping.account];if(v)$("importName").value=String(v).slice(0,80);}
  if(Number.isInteger(data.mapping.currency)){const v=data.preview[0]?.[data.mapping.currency];if(/^[A-Z]{3}$/.test(v||""))$("importCurrency").value=v;}
  importStatus(`${data.rows} observations detected. Confirm column mapping and daily granularity.`);
}
async function importAction(action){
  if(busy||connectionBusy||!fileImportEnabled)return;setBusy(true);importStatus("Working…");
  try{await action();}catch(e){if(!$("workspace").hidden)importStatus(e.message,true);}finally{setBusy(false);}
}
$("previewFile").addEventListener("click",()=>importAction(async()=>{
  const f=$("importFile").files[0];if(!f)throw Error("Choose an Excel or CSV file.");const kind=f.name.toLowerCase().split(".").pop();if(!["xlsx","csv"].includes(kind)||f.size>5*1024*1024)throw Error("Choose a .xlsx or .csv file up to 5 MB.");
  importPreview=null;$("importMapping").hidden=true;$("importSheets").hidden=true;$("importCurrency").value="";$("importName").value="Imported account";
  showImportPreview(await api("/api/import/upload?kind="+kind,{method:"POST",body:f,headers:{"Content-Type":"application/octet-stream"}}));
}));
$("importSheet").addEventListener("change",()=>importAction(async()=>{ $("importMapping").hidden=true;showImportPreview(await api("/api/import/sheet",{method:"POST",body:JSON.stringify({sheet:$("importSheet").value})})); }));
$("importForm").addEventListener("submit",e=>{e.preventDefault();if(!importPreview||!$("importForm").reportValidity())return;
  const mapping={};for(const select of $("mappingFields").querySelectorAll("select"))if(select.value!=="")mapping[select.dataset.field]=Number(select.value);
  const payload={mapping,name:$("importName").value.trim(),currency:$("importCurrency").value.trim().toUpperCase(),conversion:$("importConversion").value.trim(),decimal:$("importDecimal").value,daily:$("importDaily").checked};
  importAction(async()=>{fileDataset=await api("/api/import/commit",{method:"POST",body:JSON.stringify(payload)});clearImportPreview();renderImportDataset();
    const end=new Date(fileDataset.end+"T12:00:00"),start=new Date(end);start.setDate(start.getDate()-90);$("end").value=fileDataset.end;$("start").value=localDate(start)>fileDataset.start?localDate(start):fileDataset.start;$("compare").checked=false;
    report=null;$("content").hidden=true;try{await loadBusinesses();importStatus("Import successful. Report loaded.");}catch(e){status(e.message,true);connection("Request failed","warning");importStatus("File imported, report could not load.",true);}
  });
});
$("removeFile").addEventListener("click",()=>{if(confirm("Remove imported file data from this session?"))importAction(async()=>{await api("/api/import",{method:"DELETE"});fileDataset=null;clearImportPreview();renderImportDataset();report=null;$("content").hidden=true;await loadBusinesses();connection("No imported data","warning");importStatus("Imported data removed.");});});
$("fileTemplate").addEventListener("click",()=>{const csv="campaign,date,spend,impressions,clicks,conversions,status,account,currency\r\nExample campaign,2026-01-01,100.50,10000,200,10,ACTIVE,Example account,EUR\r\nExample campaign,2026-01-02,80,9000,170,8,ACTIVE,Example account,EUR\r\n";const url=URL.createObjectURL(new Blob([csv],{type:"text/csv;charset=utf-8"}));const a=element("a");a.href=url;a.download="daily_campaign_template.csv";document.body.append(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(url),1000);});
$("sourceMode").addEventListener("change",()=>{activeMode=$("sourceMode").value;$("compare").checked=activeMode==="demo";sourceLabel();run(loadBusinesses)});
$("export").addEventListener("click",exportCsv);
$("compare").addEventListener("change",()=>run(()=>loadReport()));
$("dailyDate").addEventListener("change",()=>detail(report.daily.findIndex(d=>d.date===$("dailyDate").value)));
$("trend").addEventListener("pointermove",e=>{if(!chartLayout||!report)return;const r=e.currentTarget.getBoundingClientRect();const i=Math.round((e.clientX-r.left-chartLayout.left)/chartLayout.pw*(chartLayout.count-1));detail(Math.max(0,Math.min(chartLayout.count-1,i)))});
const displayDate=value=>value?new Date(value*1000).toLocaleString():"Unknown";
function connStatus(message,error=false){
  $("connectionStatus").textContent=message;
  $("connectionStatus").className=error?"error":"";
}
function resetConnectionForm(){
  editingConnection="";
  $("connectionForm").reset();$("connectionToken").value="";
  $("connectionToken").type="password";$("toggleToken").textContent="Show";
  $("formTitle").textContent="Add Meta connection";$("saveConnection").textContent="Save & connect";
  $("connectionResult").hidden=true;$("connectionResult").replaceChildren();
}
function showPage(section){
  const connections=section==="connections";
  $("overview").hidden=connections;$("connectionsPage").hidden=!connections;
  for(const a of document.querySelectorAll("#navigation a")){
    if(a.getAttribute("href")==="#"+section)a.setAttribute("aria-current","page");
    else a.removeAttribute("aria-current");
  }
  if(!connections){resetConnectionForm();requestAnimationFrame(drawTrend)}
}
function describeConnection(record){
  const fields=[["Meta user",record.user||"Not checked"],["API version",record.version],["Business portfolios",record.business_count??"Unknown"],["Direct ad accounts",record.account_count??"Unknown"],["Token expiration",displayDate(record.expires_at)],["Data access expiration",displayDate(record.data_access_expires_at)],["Last verified",displayDate(record.checked_at)],["Last report",displayDate(record.last_sync)]];
  const grid=element("div","connection-meta");
  for(const [label,value] of fields){const item=element("div");item.append(element("small",null,label),element("strong",null,String(value)));grid.append(item)}
  return grid;
}
const stateNames={unchecked:"Not checked",connected:"Connected",expiring:"Expiring soon",expired:"Expired / invalid",error:"Check required"};
function recordButton(label,action){
  const b=element("button","secondary",label);b.type="button";b.disabled=connectionBusy;
  b.addEventListener("click",action);return b;
}
function renderConnections(){
  const list=$("connectionList");list.replaceChildren();
  if(!connectionItems.length){list.append(element("p","muted","No Meta connections yet. Enter an authorized token to get started."));return}
  for(const record of connectionItems){
    const card=element("article","connection-card"+(record.id===activeConnection?" selected":""));
    const top=element("div","connection-top"),label=element("div");
    label.append(element("h3",null,record.name),element("p",null,(record.configured?"Configured on server · ":"Session only · ")+(record.id===activeConnection?"Selected":"Not selected")));
    const badge=element("span","pill "+(record.state==="connected"?"active":record.state==="expiring"?"warning":record.state==="expired"||record.state==="error"?"danger":""),stateNames[record.state]||record.state);
    top.append(label,badge);card.append(top,describeConnection(record));
    if(record.permissions)card.append(element("p",null,"Granted permissions: "+record.permissions.join(", ")));
    if(record.error)card.append(element("p","error",record.error));
    const actions=element("div","actions");
    actions.append(recordButton("Use connection",()=>connectionAction(async()=>{await api("/api/connections/"+record.id+"/activate",{method:"POST"});await refreshConnections();await useActiveConnection();showPage("overview")})),
      recordButton("Check status",()=>connectionAction(async()=>{await api("/api/connections/"+record.id+"/check",{method:"POST"});await refreshConnections();connStatus("Connection checked.")})),
      recordButton("Replace token",()=>{resetConnectionForm();editingConnection=record.id;$("formTitle").textContent="Replace connection token";$("saveConnection").textContent="Verify & replace";$("connectionName").value=record.name;$("connectionVersion").value=record.version;$("connectionConversion").value=record.conversion;$("connectionToken").focus()}),
      recordButton("Remove",()=>{if(confirm("Remove this connection from your current session?"))connectionAction(async()=>{await api("/api/connections/"+record.id,{method:"DELETE"});resetConnectionForm();await refreshConnections();if(activeMode==="live")await useActiveConnection();connStatus("Connection removed from this session.")})}));
    card.append(actions);list.append(card);
  }
}
async function refreshConnections(){
  const state=await api("/api/connections");
  connectionItems=state.items;activeConnection=state.active||"";
  liveAvailable=connectionItems.length>0;
  fillSelect("activeConnection",connectionItems);
  $("activeConnection").value=activeConnection;
  $("sourceMode").querySelector('[value="live"]').disabled=!liveAvailable;
  renderConnections();
}
async function useActiveConnection(){
  activeMode=liveAvailable?"live":"demo";$("sourceMode").value=activeMode;
  $("compare").checked=activeMode==="demo";sourceLabel();await run(loadBusinesses);
}
async function connectionAction(action){
  if(connectionBusy||busy)return;
  connectionBusy=true;
  for(const id of ["newConnection","testConnection","saveConnection","logout","connectionName","connectionToken","connectionVersion","connectionConversion","toggleToken"])$(id).disabled=true;
  renderConnections();connStatus("Working…");
  try{await action()}catch(e){if(!$("workspace").hidden){try{await refreshConnections()}catch{}connStatus(e.message,true)}}
  finally{
    connectionBusy=false;
    for(const id of ["newConnection","testConnection","saveConnection","logout","connectionName","connectionToken","connectionVersion","connectionConversion","toggleToken"])$(id).disabled=false;
    renderConnections();
  }
}
function connPayload(){
  return JSON.stringify({name:$("connectionName").value.trim(),token:$("connectionToken").value.trim(),version:$("connectionVersion").value.trim(),conversion:$("connectionConversion").value.trim()});
}
function showConnectionResult(record){
  const box=$("connectionResult");box.replaceChildren(element("h3",null,"Connection verified"),describeConnection(record),element("p",null,"Granted permissions: "+record.permissions.join(", ")));box.hidden=false;
}
$("newConnection").addEventListener("click",()=>{resetConnectionForm();$("connectionName").focus()});
$("toggleToken").addEventListener("click",()=>{const field=$("connectionToken");field.type=field.type==="password"?"text":"password";$("toggleToken").textContent=field.type==="password"?"Show":"Hide"});
$("testConnection").addEventListener("click",()=>{
  if(!$("connectionForm").reportValidity())return;
  const body=connPayload();$("connectionResult").hidden=true;
  connectionAction(async()=>{showConnectionResult(await api("/api/connections/test",{method:"POST",body}));connStatus("Test passed. Save & connect to keep this connection for your session.")});
});
$("connectionForm").addEventListener("input",()=>{$("connectionResult").hidden=true});
$("connectionForm").addEventListener("submit",e=>{
  e.preventDefault();const body=connPayload(),id=editingConnection;
  connectionAction(async()=>{
    const record=await api(id?"/api/connections/"+id:"/api/connections",{method:id?"PUT":"POST",body});
    await api("/api/connections/"+record.id+"/activate",{method:"POST"});
    resetConnectionForm();await refreshConnections();await useActiveConnection();connStatus("Connection saved. Live dashboard updated.");
    showPage("overview");
  });
});
for(const a of document.querySelectorAll("#navigation a")){
  a.addEventListener("click",e=>{
    e.preventDefault();if(busy||connectionBusy)return;
    const section=a.getAttribute("href").slice(1);
    showPage(section);
    if(section==="connections"){
      connStatus(connectionEnabled?"":"To add a real token, set a unique APP_PASSWORD (12+ characters) in your local .env and restart.");
      refreshConnections().catch(err=>connStatus(err.message,true));
    }else{
      const target=$(section);if(target)target.scrollIntoView({behavior:"smooth",block:"start"});
    }
  });
}
$("activeConnection").addEventListener("change",()=>{
  const id=$("activeConnection").value;
  connectionAction(async()=>{await api("/api/connections/"+id+"/activate",{method:"POST"});await refreshConnections();await useActiveConnection()});
});
setInterval(()=>{if(!$("workspace").hidden&&!$("connectionsPage").hidden&&!connectionBusy&&!busy)refreshConnections().catch(()=>{})},30000);
$("loginForm").addEventListener("submit",async e=>{
  e.preventDefault();$("loginError").textContent="";const form=e.currentTarget,button=form.querySelector("button");button.disabled=true;
  try{const fields=new FormData(form);await api("/api/login",{method:"POST",body:JSON.stringify({username:fields.get("username"),password:fields.get("password")})});form.reset();await dashboard(await api("/api/session"))}
  catch(e){$("loginError").textContent=e.message}finally{button.disabled=false}
});
$("logout").addEventListener("click",async()=>{try{await api("/api/logout",{method:"POST",body:"{}"});report=null;showLogin()}catch(e){status(e.message,true)}});
$("business").addEventListener("change",()=>run(loadAccounts));
$("account").addEventListener("change",()=>run(()=>loadReport(true)));
$("campaign").addEventListener("change",()=>run(()=>loadReport()));
$("apply").addEventListener("click",()=>run(()=>loadReport()));
$("refresh").addEventListener("click",()=>run(()=>$("account").value?loadReport():loadBusinesses()));
$("metric").addEventListener("change",drawTrend);
window.addEventListener("resize",drawTrend);
(async()=>{try{await dashboard(await api("/api/session"))}catch{showLogin()}})();

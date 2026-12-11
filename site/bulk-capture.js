/* Budget Bulk GR: user-started collection of ordinary public product pages.
   Runs on Sklavenitis only, with permission, without account cookies, proxies,
   or private endpoints. Stops on denial, rate limit, or network failure.
   Stores only product facts/evidence locally. No uploads. */
function bulkCapture(){
  "use strict";
  if(location.protocol!=="https:"||!["www.sklavenitis.gr","sklavenitis.gr"].includes(location.hostname)){
    alert("Open the public Sklavenitis website first.");return;
  }
  if(document.getElementById("budget-bulk-panel"))return;
  const ROOTS=new Set(("xiroi-karpoi-snak trofima-pantopoleioy eidi-proinoy-rofimata giaoyrtia-kremes-galaktos-epidorpia-psygeioy galata-rofimata-chymoi-psygeioy turokomika-futika-anapliromata allantika katepsygmena fresko-kreas fresko-psari-thalassina freska-froyta-lachanika eidi-artozacharoplasteioy ayga-voytyra-margarines-nopes-zymes-zomoi-psygeioy ayga-voytyra-margarines-ayga ayga-voytyra-margarines orektika-delicatessen etoima-geymata anapsyktika-nera-chymoi mpiskota-sokolates-zacharodi mpiskota-sokolates-zacharwdi").split(" "));
  const origin=location.origin, wait=ms=>new Promise(r=>setTimeout(r,ms)), clean=s=>String(s||"").replace(/\s+/g," ").trim(), unique=a=>[...new Set(a)];
  const norm=s=>clean(s).normalize("NFD").replace(/[\u0300-\u036f]/g,"").toLowerCase().replace(/ς/g,"σ");
  function urlOf(s){try{let u=new URL(s,origin);return u.origin===origin&&!u.username&&!u.password&&!u.search&&!u.hash?u:null}catch{return null}}
  function product(s){
    const u=urlOf(s);if(!u)return null;
    const p=u.pathname.split("/").filter(Boolean);if(p[0]==="katigories")p.shift();
    return p.length>=3&&ROOTS.has(p[0])&&/-\d{5,9}$/.test(p[p.length-1])?u.href:null;
  }
  function sitemap(s){const u=urlOf(s);return u&&/^\/sitemap\/Products\/[^/]+(?:\/[^/]+)*\.xml(?:\.gz)?$/i.test(u.pathname)?u.href:null}
  function collectLinks(doc){return unique([...doc.querySelectorAll("a[href]")].map(a=>product(a.getAttribute("href"))).filter(Boolean))}
  const openDB=()=>new Promise((resolve,reject)=>{let r=indexedDB.open("budget-bulk-public-snapshot-v2",1);r.onupgradeneeded=()=>{const db=r.result;db.createObjectStore("urls",{keyPath:"url"});db.createObjectStore("meta")};r.onsuccess=()=>resolve(r.result);r.onerror=()=>reject(r.error)});
  const transact=(db,store,mode,action)=>new Promise((resolve,reject)=>{const t=db.transaction(store,mode),s=t.objectStore(store);let req=action(s);t.oncomplete=()=>resolve(req?.result);t.onerror=()=>reject(t.error);t.onabort=()=>reject(t.error)});
  const panel=document.createElement("div");panel.id="budget-bulk-panel";panel.style.cssText="position:fixed;z-index:2147483647;right:12px;top:12px;width:min(425px,90vw);max-height:88vh;overflow:auto;padding:16px;background:white;color:#183427;border:2px solid #176749;border-radius:10px;box-shadow:0 4px 24px #0004;font:14px/1.45 system-ui";
  const h=document.createElement("h2");h.textContent="Budget Bulk — one-time catalogue";h.style.cssText="font:600 19px system-ui;margin:0 0 8px";
  const desc=document.createElement("p");desc.textContent="Collect only public packaged-food pages with the retailer’s permission. One request at a time, at least 3 seconds apart. No account data, no uploads. Stop or export at any time.";
  const stat=document.createElement("p");stat.style.fontWeight="600";stat.setAttribute("role","status");
  const log=document.createElement("pre");log.style.cssText="font:12px/1.4 monospace;white-space:pre-wrap;max-height:170px;overflow:auto;background:#eef4ef;padding:8px";
  const controls=document.createElement("div");controls.style.cssText="display:flex;flex-wrap:wrap;gap:6px";
  function button(label,action){const b=document.createElement("button");b.textContent=label;b.type="button";b.style.cssText="padding:7px 9px;border:1px solid #176749;border-radius:5px;background:white;color:#176749;cursor:pointer";b.onclick=()=>Promise.resolve().then(action).catch(e=>say(e.message));controls.append(b);return b}
  const input=document.createElement("textarea");input.placeholder="Optional: paste product URLs, one per line";input.style.cssText="width:100%;height:55px;box-sizing:border-box;margin-top:8px";
  const notes=[];function say(s){notes.push(String(s));log.textContent=notes.slice(-12).join("\n");}
  panel.append(h,desc,stat,controls,input,log);document.body.append(panel);
  let db,running=false,stop=false,last=0,delay=3000,rules=[],blocked=false;
  const getAll=()=>transact(db,"urls","readonly",s=>s.getAll());
  const meta=k=>transact(db,"meta","readonly",s=>s.get(k));
  const putMeta=(k,v)=>transact(db,"meta","readwrite",s=>s.put(v,k));
  const putRow=r=>transact(db,"urls","readwrite",s=>s.put(r));
  async function refresh(){let a=await getAll(),done=a.filter(x=>x.state==="captured").length,review=a.filter(x=>x.state==="review").length;stat.textContent="Discovered "+a.length+" · captured "+done+" · review "+review+" · pending "+(a.length-done-review)+(blocked?" · PAUSED":"");}
  async function add(urls){const old=new Set((await getAll()).map(x=>x.url));let n=0;for(const u of unique(urls)){if(!old.has(u)){await putRow({url:u,state:"pending"});old.add(u);n++}}await refresh();say("Added "+n+" new product links.");}
  class Pause extends Error{}
  function checkRule(u){let target=u.pathname;let hit=[];for(const [allow,p] of rules){if(!p)continue;const end=p.endsWith("$"),q=end?p.slice(0,-1):p,escaped=q.split("*").map(v=>v.replace(/[.*+?^$\{\}()|[\]\\]/g,"\\$&")).join(".*");if(new RegExp("^"+escaped+(end?"$":"")).test(target))hit.push([q.replace(/\*/g,"").length,allow]);}hit.sort((a,b)=>b[0]-a[0]||Number(b[1])-Number(a[1]));return !hit.length||hit[0][1]}
  async function request(url,kind){if(stop)throw new Pause("Stopped by user");const u=urlOf(url);if(!u||(kind==="product"&&!product(u.href))||(kind==="sitemap"&&!sitemap(u.href))||(kind==="robots"&&u.pathname!=="/robots.txt"))throw new Pause("Unexpected public URL");
    if(kind!=="robots"&&!checkRule(u))throw new Pause("robots.txt does not allow "+u.pathname);
    await wait(Math.max(0,delay-(Date.now()-last)));if(stop)throw new Pause("Stopped by user");last=Date.now();
    const ctrl=new AbortController(),timer=setTimeout(()=>ctrl.abort(),20000);
    try{const r=await fetch(u.href,{credentials:"omit",redirect:"error",cache:"no-store",signal:ctrl.signal});if([401,403,429,503].includes(r.status)){blocked=true;await putMeta("blocked","HTTP "+r.status);throw new Pause("HTTP "+r.status+" — collection stopped. Do not retry until resolved.");}if(!r.ok)throw new Error("HTTP "+r.status);const text=await r.text();if(text.length>12000000)throw new Error("Response too large");return text;}catch(e){if(e instanceof Pause)throw e;if(e.name==="AbortError"||e instanceof TypeError)throw new Pause("Network request failed; stopped without retry.");throw e}finally{clearTimeout(timer)}}
  async function robots(){const t=await request(origin+"/robots.txt","robots");if(/^\s*</.test(t))throw new Pause("Could not read robots.txt");let active=false,saw=false,group=false;rules=[];for(const raw of t.split(/\r?\n/)){const line=raw.replace(/#.*$/,"").trim(),m=line.match(/^([^:]+):\s*(.*)$/);if(!m)continue;const k=m[1].toLowerCase(),v=m[2];if(k==="user-agent"){if(group){active=false;group=false}if(v==="*"||v.toLowerCase().includes("budgetbulk"))active=true;saw=true;}else if(k==="allow"||k==="disallow"){group=true;if(active)rules.push([k==="allow",v]);}else if(k==="crawl-delay"&&active){const d=Number(v);if(Number.isFinite(d)&&d>0)delay=Math.max(delay,d*1000);}}if(!saw)throw new Pause("No valid robots.txt rules");}
  function extract(doc,url){
    const titles=unique([...doc.querySelectorAll("h1")].map(x=>clean(x.textContent)).filter(Boolean));
    const t=clean(doc.textContent||"");
    const codes=unique([...t.matchAll(/Κωδικός\s*:\s*(\d{5,9})\b/gi)].map(m=>m[1]));
    const tables=[...doc.querySelectorAll("table")].map(x=>[...x.rows].map(r=>[...r.cells].map(c=>clean(c.textContent)))).filter(x=>x.some(r=>r.some(v=>/^(?:ανα|per)?\s*100\s*(?:g|gr|γρ|ml)$/i.test(norm(v))))&&x.some(r=>r.some(v=>/πρωτειν|protein/i.test(norm(v)))));
    const prices=unique([...t.matchAll(/(?<![\d.,])\d+(?:[.,]\d{1,2})?\s*€\s*\/\s*(?:τεμ\.?|κιλό|λίτρο|kg|lt|l\b)/gi)].map(m=>m[0]));
    const unavailable=/προσωρινα μη διαθεσιμο|δεν ειναι (?:προσωρινα )?διαθεσιμο|εξαντληθηκε/.test(norm(t));
    const weight_warning=/στραγγισμενου βαρους|στραγγιστο βαροσ|drained weight|ανα 100\s*(?:g|gr|γρ|ml)\s*(?:παρασκευασμεν|ετοιμου)/.test(norm(t));
    const record={url,date:new Date().toLocaleDateString("sv-SE",{timeZone:"Europe/Athens"}),titles,codes,prices,tables,unavailable,weight_warning};
    return {record,complete:titles.length===1&&codes.length===1&&prices.length>0&&tables.length>0&&!unavailable&&!weight_warning};
  }
  async function start(task){if(running)return;if(blocked){say("Collection is paused after an access refusal. No further automated requests.");return;}if(!confirm("Start a bounded batch of ordinary public requests? You must have permission to collect the data."))return;running=true;stop=false;try{await robots();await task()}catch(e){say(e.message)}finally{running=false;await refresh()}}
  button("Add links on this page",async()=>{if(!db)return;await add(collectLinks(document));const u=product(location.href);if(u){const x=extract(document.body,u);await putRow({url:u,state:x.complete?"captured":"review",capture:x.record});await refresh()}});
  button("Add pasted links",async()=>{if(db)await add(input.value.split(/\s+/).map(product).filter(Boolean));});
  button("Discover catalogue",()=>start(async()=>{
    let q=await meta("sitemapQueue")||[origin+"/sitemap/Products/sitemap_index.xml"],done=new Set(await meta("sitemapDone")||[]);
    for(let i=0;i<12&&q.length&&!stop;i++){let u=q[0];if(done.has(u)){q.shift();continue}const xml=await request(u,"sitemap"),doc=new DOMParser().parseFromString(xml,"application/xml");if(doc.querySelector("parsererror")||!["sitemapindex","urlset"].includes(doc.documentElement.localName))throw new Pause("Sitemap not readable. Use the visible category links instead.");const loc=[...doc.getElementsByTagNameNS("*","loc")].map(x=>clean(x.textContent));if(doc.documentElement.localName==="sitemapindex"){q.push(...unique(loc.map(sitemap).filter(v=>v&&!done.has(v)&&!q.includes(v))))}else{await add(loc.map(product).filter(Boolean))}done.add(u);q.shift();await putMeta("sitemapQueue",q);await putMeta("sitemapDone",[...done]);say("Sitemap files left: "+q.length);}
    if(q.length)say("Discovery batch ended; click Discover again to resume.");else say("Product sitemap discovery complete for supported food departments.");
  }));
  button("Collect next 100",()=>start(async()=>{
    let rows=(await getAll()).filter(x=>x.state==="pending").sort((a,b)=>a.url.localeCompare(b.url)).slice(0,100);
    if(!rows.length){say("No pending URLs. Discover catalogue or add links.");return}
    let failures=0;
    for(const r of rows){if(stop)break;try{const html=await request(r.url,"product"),tpl=document.createElement("template");tpl.innerHTML=html;tpl.content.querySelectorAll("script,style,noscript,iframe").forEach(e=>e.remove());const x=extract(tpl.content,r.url);await putRow({url:r.url,state:x.complete?"captured":"review",capture:x.record});say((x.complete?"Captured ":"Review ")+(x.record.titles[0]||r.url));failures=0;await refresh()}catch(e){if(e instanceof Pause)throw e;failures++;say("Skipped: "+e.message);if(failures>=3)throw new Pause("Three successive failures; stopped.");await putRow({...r,state:"review",error:String(e.message).slice(0,150)});}}
  }));
  button("Stop",()=>{stop=true;say("Stopping after current request.");});
  button("Export JSON",async()=>{if(!db)return;const rows=await getAll(),data=rows.filter(x=>x.capture).map(x=>x.capture);const out={format:"budget-bulk-browser-captures-v2",exported_at:new Date().toISOString(),captures:data,coverage:{discovered:rows.length,captured:rows.filter(x=>x.state==="captured").length,review:rows.filter(x=>x.state==="review").length,pending:rows.filter(x=>x.state==="pending").length},queue:rows.filter(x=>!x.capture).map(({url,state,error})=>({url,state,error}))};const href=URL.createObjectURL(new Blob([JSON.stringify(out)],{type:"application/json"})),a=document.createElement("a");a.href=href;a.download="sklavenitis-bulk-capture.json";a.click();setTimeout(()=>URL.revokeObjectURL(href),5000);say("Exported "+data.length+" records. Attach JSON to ChatGPT for validation/import.");});
  button("Close",()=>{if(running){stop=true;say("Stop first, then close.");return}panel.remove()});
  openDB().then(async d=>{db=d;blocked=!!(await meta("blocked"));await refresh();await add(collectLinks(document));say("Ready. The catalogue is stored locally in this browser.")}).catch(e=>say("Browser storage unavailable: "+e.message));
}

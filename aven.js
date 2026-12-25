"use strict";
const $=id=>document.getElementById(id);
const tg=window.Telegram?.WebApp;
const session=new URLSearchParams(location.hash.slice(1)).get("session");
if(session){
  sessionStorage.setItem("aven-session",session);
  history.replaceState(null,"",location.pathname);
}
const token=sessionStorage.getItem("aven-session")||"";
const body=document.body, mobile=matchMedia("(max-width:780px)");
const input=$("input"), pick=$("picker"), options=$("options"), feed=$("feed");
const tools={
  chat:["Chat","Message Aven"],write:["Help me write","What would you like to write?"],
  code:["Code","Describe a feature or paste your code"],ideas:["Brainstorm","What are we brainstorming?"],
  math:["Solve maths","Try 2x + 5 = 17"],quiz:["Practice quiz","Enter a quiz topic"],
  cards:["Flashcards","Enter a topic to revise"],exam:["Exam notes","Enter a topic for your notes"],
  graph:["Graph","Try x² - 4"],diagram:["Flow diagram","Try Water -> Steam -> Rain"]
};
let profile={models:[],styles:{}}, chats=[], more=false, active=null, busy=false, tool="chat",
    model="aven_auto", ready=false, timer, fileText="", fileName="", epoch=0;
const urls=[];
function element(tag,text,cls){
  const item=document.createElement(tag);
  if(text!=null)item.textContent=text;
  if(cls)item.className=cls;
  return item;
}
function icon(name){
  const ns="http://www.w3.org/2000/svg",svg=document.createElementNS(ns,"svg"),use=document.createElementNS(ns,"use");
  use.setAttribute("href","#"+name);svg.append(use);return svg;
}
function button(label,fn,symbol){
  const b=element("button",symbol?null:label);b.onclick=fn;
  if(symbol){b.title=label;b.setAttribute("aria-label",label);b.append(icon(symbol))}
  return b;
}
function notify(text){
  clearTimeout(timer);$("notice").textContent=text;$("notice").hidden=false;
  timer=setTimeout(()=>$("notice").hidden=true,4500);
}
for(let i=0;i<48;i++){
  const points=[];
  for(let j=0;j<=128;j++){
    const t=j*Math.PI/64,p=i*Math.PI/24;
    const r=42+13*Math.cos(p+3*t)+4*Math.sin(2*t);
    const x=r*Math.cos(t)+7*Math.sin(p),y=r*Math.sin(t)+6*Math.cos(p+t);
    points.push((j?"L":"M")+x.toFixed(2)+" "+y.toFixed(2));
  }
  const line=document.createElementNS("http://www.w3.org/2000/svg","path");
  line.setAttribute("d",points.join("")+"Z");line.setAttribute("opacity",.65+.28*Math.cos(i*Math.PI/24));$("orb").append(line);
}
async function api(action,values={}){
  const res=await fetch("/app/api",{method:"POST",headers:{"Content-Type":"application/json",
    "X-Telegram-Data":tg?.initData||"","X-Aven-Session":token},body:JSON.stringify({action,...values})});
  if(!res.ok){
    let reason={401:"Open /app in Telegram or launch Aven on your computer.",429:"Please wait a moment before sending again.",
      502:"Aven couldn't answer. Try another model or check your provider settings.",404:"Chat unavailable."}[res.status];
    if(res.status===400 && ["graph","diagram","pdf"].includes(action))reason=await res.text();
    throw Error(reason||"Request failed. Please try again.");
  }
  return ["graph","diagram","pdf"].includes(action)?res.blob():res.json();
}
function drawer(open){
  body.classList.toggle("drawer",open&&mobile.matches);
  body.classList.toggle("collapsed",!open&&!mobile.matches);
}
$("expand").onclick=()=>drawer(true);
$("collapse").onclick=$("shade").onclick=()=>drawer(false);
mobile.onchange=()=>drawer(!mobile.matches);
function hideMobile(){if(mobile.matches)drawer(false)}
function theme(mode){
  document.documentElement.dataset.theme=mode;
  $("theme").replaceChildren(icon(mode==="dark"?"sun":"moon"));
  try{localStorage.setItem("aven-theme",mode)}catch{}
}
theme(document.documentElement.dataset.theme||"dark");
$("theme").onclick=()=>theme(document.documentElement.dataset.theme==="dark"?"light":"dark");
function dialog(title){
  options.replaceChildren();pick.querySelector("h2").textContent=title;
  if(!pick.open)pick.showModal();
}
$("closePicker").onclick=()=>pick.close();
pick.onclick=e=>{if(e.target===pick)pick.close()};
function option(label,fn,selected=false){
  const b=button(label,()=>{pick.close();fn()});b.classList.toggle("active",selected);options.append(b);
}
function pickModel(id){
  model=id;$("modelName").textContent=profile.models.find(m=>m.id===id)?.name||"Aven Auto";
}
$("model").onclick=()=>{
  dialog("Choose model");
  if(!profile.models.length)options.append(element("p",ready?"No configured models. Local maths and graphs still work.":"Open Aven from Telegram or the desktop launcher."));
  profile.models.forEach(m=>option(m.name,()=>pickModel(m.id),m.id===model));
};
$("profile").onclick=()=>{
  dialog("Reply style");
  options.append(element("p","Choose the default style for your private chats."));
  Object.entries(profile.styles).forEach(([id,label])=>option(label,async()=>{
    try{await api("style",{style:id});profile.style=id;notify(label+" selected")}catch(e){notify(e.message)}
  },id===profile.style));
};
function updateInput(){
  input.style.height="auto";input.style.height=input.scrollHeight+"px";
  $("send").disabled=busy||!(input.value.trim()||fileText);
  $("selection").hidden=tool==="chat"&&!fileName;
  $("clearTool").querySelector("span").textContent=[tool!=="chat"?tools[tool][0]:"",fileName].filter(Boolean).join(" · ");
}
function choose(id){
  tool=id;input.placeholder=tools[id][1];updateInput();hideMobile();input.focus();
}
$("clearTool").onclick=()=>{fileText=fileName="";choose("chat")};
document.querySelectorAll("[data-tool]").forEach(b=>b.onclick=()=>choose(b.dataset.tool));
function showTools(ids,title){
  dialog(title);
  ids.forEach(id=>option(tools[id][0],()=>choose(id),id===tool));
}
$("tools").onclick=()=>showTools(Object.keys(tools),"Tools");
$("studio").onclick=()=>showTools(["math","quiz","cards","exam","graph","diagram"],"Study tools");
$("attach").onclick=()=>$("file").click();
$("file").onchange=async e=>{
  const file=e.target.files[0];e.target.value="";
  if(!file)return;
  if(file.size>32000||!/\.(txt|md|csv|js|py|json)$/i.test(file.name))return notify("Choose a small text, code, CSV or Markdown file.");
  const text=await file.text();
  if(!text.trim()||text.length>7700)return notify("Use a file with 1 to 7,700 characters.");
  fileText=text;fileName=file.name;updateInput();input.focus();
};
const Speech=window.SpeechRecognition||window.webkitSpeechRecognition;
if(Speech){
  $("dictate").hidden=false;
  $("dictate").onclick=()=>{
    const mic=new Speech();mic.lang=navigator.language;
    mic.onstart=()=>$("dictate").classList.add("recording");
    mic.onend=()=>$("dictate").classList.remove("recording");
    mic.onerror=()=>notify("Dictation unavailable. Check microphone access.");
    mic.onresult=e=>{input.value+=e.results[0][0].transcript;updateInput()};
    mic.start();
  };
}
function list(){
  $("history").replaceChildren();
  if(!ready){$("history").append(element("p","Your conversations will appear here."));return}
  for(const c of chats){
    const b=button(c.title||"New chat",()=>openChat(c.id));
    b.classList.toggle("active",active===c.id);$("history").append(b);
  }
  if(more)$("history").append(button("Show more",()=>loadChats(false).catch(e=>notify(e.message))));
}
async function loadChats(reset=true){
  const rows=await api("chats",{offset:reset?0:chats.length-1});
  more=rows.length>6;
  if(reset)chats=[{id:0,title:"General"}];
  chats.push(...rows.slice(0,6));list();
}
$("searchChats").onclick=async()=>{
  dialog("Search chats");
  const search=element("input"),results=element("div");search.placeholder="Search titles";search.type="search";
  options.append(search,results);search.focus();
  function filter(){
    results.replaceChildren();
    for(const c of chats.filter(c=>c.title.toLowerCase().includes(search.value.toLowerCase()))){
      results.append(button(c.title||"New chat",()=>{pick.close();openChat(c.id)}));
    }
    if(!results.childElementCount)results.append(element("p","No matching chats"));
    if(more)results.append(button("Search older chats",async()=>{try{await loadChats(false);filter()}catch(e){notify(e.message)}}));
  }
  search.oninput=filter;filter();
};
function clear(){
  epoch++;input.disabled=false;active=null;fileName=fileText=input.value="";choose("chat");
  urls.splice(0).forEach(url=>URL.revokeObjectURL(url));
  $("messages").replaceChildren();body.classList.remove("thread");list();
}
$("fresh").onclick=$("newChat").onclick=()=>busy?notify("Wait for the current response."):clear();
async function openChat(id){
  if(busy)return notify("Wait for the current response.");
  clear();active=id;input.blur();list();
  const version=epoch;
  input.disabled=true;
  try{
    const rows=await api("history",{chat:id});
    if(version!==epoch)return;
    if(!rows.length){notify("No messages yet.");return}
    rows.forEach(row=>render(row.role,row.content));
    older(rows,version);bottom();
  }catch(e){notify(e.message)}
  finally{if(version===epoch)input.disabled=false}
}
function older(rows,version){
  if(rows.length<40)return;
  const load=button("Load earlier messages",async()=>{
    try{
      load.disabled=true;
      const batch=await api("history",{chat:active,before:rows[0].id});
      if(version!==epoch)return;
      const height=feed.scrollHeight;
      for(const row of batch.reverse())$("messages").prepend(render(row.role,row.content));
      load.remove();older(batch.reverse(),version);feed.scrollTop+=feed.scrollHeight-height;
    }catch(e){load.disabled=false;notify(e.message)}
  });
  $("messages").prepend(load);
}
function markup(node,text){
  for(const part of text.split(/(```[\s\S]*?```)/g)){
    if(part.startsWith("```")){
      node.append(element("pre",part.slice(3,-3).replace(/^[\w+-]*\n/,"")));continue;
    }
    for(const piece of part.split(/(\*\*[^*\n]+\*\*|`[^`\n]+`|^#{1,6} .+$|\[[^\]\n]+\]\(https?:\/\/[^ )]+\))/gm)){
      if(piece.startsWith("**")&&piece.endsWith("**"))node.append(element("strong",piece.slice(2,-2)));
      else if(piece.startsWith("`")&&piece.endsWith("`"))node.append(element("code",piece.slice(1,-1)));
      else if(/^#+ /.test(piece))node.append(element("strong",piece.replace(/^#+ /,"")));
      else if(/^\[.*\]\(https?:\/\/[^ )]+\)$/.test(piece)){
        const link=element("a",piece.slice(1,piece.indexOf("](")));link.href=piece.slice(piece.indexOf("](")+2,-1);
        link.target="_blank";link.rel="noopener noreferrer";node.append(link);
      }else node.append(document.createTextNode(piece));
    }
  }
}
function download(blob,filename){
  const a=element("a");a.href=URL.createObjectURL(blob);a.download=filename;a.click();
  setTimeout(()=>URL.revokeObjectURL(a.href),30000);
}
function render(role,text,label=""){
  body.classList.add("thread");
  const node=element("article",null,role);
  if(role==="assistant"){
    markup(node,text);
    const actions=element("div",null,"actions");
    actions.append(button("Copy",async()=>{
      try{await navigator.clipboard.writeText(text);notify("Copied")}catch{notify("Select the answer to copy it.")}
    },"copy"),button("Download PDF",async()=>{
      try{download(await api("pdf",{text}),"aven-notes.pdf")}catch(e){notify(e.message)}
    },"down"),element("span",label));
    node.append(actions);
  }else node.textContent=text;
  $("messages").append(node);return node;
}
function bottom(){feed.scrollTop=feed.scrollHeight}
async function send(){
  if(busy||input.disabled||(!input.value.trim()&&!fileText))return;
  if(!ready)return notify("Launch Aven.cmd or use /app in Telegram to connect.");
  const draft=input.value;
  const text=[draft.trim(),fileText?"File: "+fileName+"\n"+fileText:""].filter(Boolean).join("\n\n");
  if(text.length>8000)return notify("Shorten your message to 8,000 characters.");
  const mode=tool, selected=model;
  busy=true;input.value="";input.disabled=true;updateInput();
  const question=render("user",text),pending=render("waiting","Thinking…");bottom();
  try{
    if(["graph","diagram"].includes(mode)){
      const blob=await api(mode,{text});
      const url=URL.createObjectURL(blob);urls.push(url);
      const img=element("img");img.src=url;img.alt=text;img.onload=bottom;
      pending.className="";pending.replaceChildren(img,button("Download PNG",()=>download(blob,mode+".png"),"down"));
    }else{
      const answer=await api("send",{text,model:selected,tool:mode,chat:active});
      active=answer.chat;pending.remove();render("assistant",answer.answer,answer.model);
      loadChats().catch(()=>notify("Could not refresh the chat list."));
    }
    fileText=fileName="";choose("chat");bottom();
  }catch(e){
    pending.remove();question.remove();input.value=draft;notify(e.message);
    if(!$("messages").childElementCount)body.classList.remove("thread");
  }finally{busy=false;input.disabled=false;updateInput();if(!mobile.matches)input.focus()}
}
$("send").onclick=send;
input.oninput=updateInput;
input.onkeydown=e=>{if(e.key==="Enter"&&!e.shiftKey&&!e.isComposing&&!mobile.matches){e.preventDefault();send()}};
document.onkeydown=e=>{if(e.key==="Escape"&&!pick.open)hideMobile()};
async function start(){
  tg?.ready();tg?.expand();list();
  try{
    profile=await api("init");ready=true;
    $("name").textContent=profile.name;$("avatar").textContent=Array.from(profile.name)[0].toUpperCase();
    pickModel(profile.models.find(x=>x.id===profile.model)?.id||profile.models.find(x=>x.id==="aven_auto")?.id||profile.models[0]?.id||"aven_auto");
    await loadChats();
  }catch(e){notify(e.message)}
}
start();

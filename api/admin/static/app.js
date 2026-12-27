"use strict";
const $ = (selector, root = document) => root.querySelector(selector);
const esc = value => String(value ?? "").replace(/[&<>"']/g, char => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[char]));
const paths = {
  phone:'<rect x="6" y="2" width="12" height="20" rx="3"/><path d="M10 5h4m-3 14h2"/>',
  users:'<path d="M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2m20 0v-2a4 4 0 0 0-3-3.87M16 3.13a4 4 0 0 1 0 7.75"/><circle cx="9" cy="7" r="4"/>',
  group:'<path d="M16 21v-2a4 4 0 0 0-4-4H8a4 4 0 0 0-4 4v2m17 0v-3a4 4 0 0 0-3-3.87"/><circle cx="10" cy="7" r="4"/><path d="M17 3.5a3.5 3.5 0 0 1 0 7"/>',
  shield:'<path d="m12 3 8 3v6c0 5-8 9-8 9s-8-4-8-9V6l8-3Z"/><path d="m9 12 2 2 4-4"/>',
  sliders:'<path d="M4 6h9m4 0h3M4 12h3m4 0h9M4 18h10m4 0h2"/><circle cx="15" cy="6" r="2"/><circle cx="9" cy="12" r="2"/><circle cx="16" cy="18" r="2"/>',
  layers:'<path d="m12 3 10 5-10 5L2 8l10-5Zm-10 9 10 5 10-5M2 16l10 5 10-5"/>',
  terminal:'<rect x="3" y="4" width="18" height="16" rx="3"/><path d="m7 9 3 3-3 3m6 0h4"/>',
  settings:'<path d="m9 3-.5 3-2 .9-2.5-1-2 3 2 2-.1 2-2 2 2 3 2.5-1 2 .9.6 3h4l.5-3 2-.9 2.5 1 2-3-2-2 .1-2 2-2-2-3-2.5 1-2-.9L13 3H9Z"/><circle cx="11" cy="12" r="3"/>',
  logout:'<path d="M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4m7 14 5-5-5-5m5 5H9"/>',
  refresh:'<path d="M20 7v5h-5M4 17v-5h5"/><path d="M6.1 7a7 7 0 0 1 11.55-2.55L20 7M4 17l2.35 2.55A7 7 0 0 0 17.9 17"/>',
  plus:'<path d="M12 5v14M5 12h14"/>', x:'<path d="m6 6 12 12M6 18 18 6"/>',
  search:'<circle cx="10.5" cy="10.5" r="6.5"/><path d="m16 16 4 4"/>',
  arrow:'<path d="M5 12h14m-5-5 5 5-5 5"/>', check:'<path d="m5 12 4 4L19 6"/>',
  info:'<circle cx="12" cy="12" r="9"/><path d="M12 11v6m0-10h.01"/>',
  lock:'<rect x="4" y="10" width="16" height="11" rx="3"/><path d="M8 10V7a4 4 0 0 1 8 0v3"/>',
  menu:'<path d="M4 6h16M4 12h16M4 18h16"/>', edit:'<path d="m16 3 5 5-12 12H4v-5L16 3Zm-2 2 5 5"/>',
  trash:'<path d="M3 6h18M5 6l1 15h12l1-15M9 6V3h6v3m-5 4v7m4-7v7"/>',
  chevron:'<path d="m9 5 7 7-7 7"/>', copy:'<rect x="8" y="8" width="13" height="13" rx="2"/><path d="M16 8V3H3v13h5"/>',
  chart:'<path d="M4 20h16M7 16v-5m5 5V7m5 9v-8"/>'
};
const icon = name => `<svg viewBox="0 0 24 24" aria-hidden="true">${paths[name] || paths.settings}</svg>`;
document.querySelectorAll("[data-icon]").forEach(node => { node.innerHTML = icon(node.dataset.icon); });
const state = {page:"connection", csrf:null, q:"", offset:0, poll:null, qrUrl:null, qrAt:0, connection:null, mode:"qr", code:null, editor:null, data:{}, tab:"defaults", navigation:0, modelPicker:null, usageDays:30, usageGroup:"", usageUser:"", usageAgent:"", unavailableModels:{agents:[],overrides:[]}};
const titles = {connection:["CONEXÃO","WhatsApp","Vincule seu celular e acompanhe a conexão do Gork."],users:["ACESSOS","Usuários","Defina quem pode conversar com o Gork e acessar seus recursos."],groups:["ACESSOS","Grupos","Gerencie os grupos autorizados e as respostas automáticas."],blacklist:["ACESSOS","Blacklist","Controle bloqueios completos ou restrinja recursos por usuário."],agents:["CONFIGURAÇÃO","Agentes","Ajuste os modelos e as instruções de cada agente."],commands:["CONFIGURAÇÃO","Permissões de comandos","Defina restrições por comando, usuário ou grupo."],usage:["CONSUMO","Consumo de créditos","Acompanhe o consumo diário e a distribuição de créditos por grupo."]};
const loading = '<div class="loading" role="status"><span class="spinner"></span>Carregando…</div>';
titles.mcps = ["CONFIGURAÇÃO", "Servidores MCP", "Cadastre os serviços que o Gork pode consultar por ferramentas."];
titles.bans = ["ACESSOS", "Banimentos", "Acompanhe votações e gerencie os banimentos temporários dos grupos."];
titles.sync = ["CONEXÃO", "Sincronização", "Importe contatos e o histórico disponível na conta conectada."];
titles.testing = ["CONFIGURAÇÃO", "Número de teste", "Configure o número autorizado para testar o Gork em uma conversa privada."];
const badge = (text, color="") => `<span class="badge ${color}">${esc(text)}</span>`;
const initials = value => String(value || "?").trim().split(/\s+/).slice(0,2).map(word=>word[0]).join("").toUpperCase();
const person = (name, subline, kind="user") => `<div class="person"><span class="avatar">${kind==="group"?icon("group"):esc(initials(name))}</span><div><strong>${esc(name || "Sem nome")}</strong>${subline?`<span class="subline mono">${esc(subline)}</span>`:""}</div></div>`;
const note = text => `<div class="note">${icon("info")}<span>${text}</span></div>`;
const button = (action, label, glyph, primary=false, extra="") => `<button class="button ${primary?"primary":""}" data-action="${action}" ${extra}>${glyph?icon(glyph):""}${label}</button>`;
function toast(text) { $("#toast").textContent=text; $("#toast").hidden=false; clearTimeout(state.toast);state.toast=setTimeout(()=>$("#toast").hidden=true,4000); }
function message(error) { return error?.message || "Não foi possível concluir a operação."; }
async function api(path, options={}) {
  const headers = {...(options.body?{"Content-Type":"application/json"}:{}), ...(state.csrf?{"X-CSRF-Token":state.csrf}:{}),...options.headers};
  const response = await fetch(`/admin/api${path}`, {...options,headers,cache:"no-store"});
  if (!response.ok) {
    let data; try{data=await response.json();}catch{data={};}
    if(response.status===401 && path!=="/login") showLogin();
    const detail=Array.isArray(data.detail)?"Confira os campos preenchidos e tente novamente.":data.detail;
    throw new Error(detail || "Não foi possível concluir a operação. Tente novamente.");
  }
  return options.binary?response.blob():response.json();
}
function showLogin() { stopPolling();$("#app").hidden=true;$("#boot").hidden=true;$("#login-screen").hidden=false;state.csrf=null;state.unavailableModels={agents:[],overrides:[]};renderPlatformAlert();if($("#editor").open)$("#editor").close();$("#password").focus(); }
async function boot() { try {const session=await api("/session");state.csrf=session.csrf_token;showApp();} catch{showLogin();} }
function showApp(){ $("#boot").hidden=true;$("#login-screen").hidden=true;$("#app").hidden=false;navigate();checkUnavailableModels(); }
$("#login-form").addEventListener("submit",async event=>{event.preventDefault();const submit=$("button[type=submit]",event.target);submit.disabled=true;$("#login-error").hidden=true;try{const session=await api("/login",{method:"POST",body:JSON.stringify({password:$("#password").value})});state.csrf=session.csrf_token;$("#password").value="";showApp();}catch(error){$("#login-error").textContent=message(error);$("#login-error").hidden=false;}finally{submit.disabled=false;}});
$("#logout").addEventListener("click",async()=>{try{await api("/logout",{method:"POST"});showLogin();}catch(error){toast(message(error));}});
function closeSidebar(){ $("#sidebar").classList.remove("open");$("#sidebar-backdrop").hidden=true;$("#menu-toggle").setAttribute("aria-expanded","false"); }
$("#menu-toggle").addEventListener("click",()=>{const open=$("#sidebar").classList.toggle("open");$("#sidebar-backdrop").hidden=!open;$("#menu-toggle").setAttribute("aria-expanded",String(open));});
$("#sidebar-backdrop").addEventListener("click",closeSidebar);
function stopPolling(){clearInterval(state.poll);state.poll=null;}
function clearQr(){if(state.qrUrl)URL.revokeObjectURL(state.qrUrl);state.qrUrl=null;state.qrAt=0;}
function heading(page){const [section,title,description]=titles[page];let actions="";
 if(page==="connection")actions=button("refresh-connection","Atualizar","refresh")+button("start-connection","Iniciar conexão","plus",true);
 if(page==="users")actions=button("new-user","Adicionar usuário","plus",true);
 if(page==="groups")actions=button("sync-groups","Sincronizar","refresh")+button("new-group","Adicionar grupo","plus",true);
 if(page==="blacklist")actions=button("new-blacklist","Bloquear usuário","plus",true);
 if(page==="agents")actions=button("new-override","Definir por conversa","plus",true);
 if(page==="usage")actions=button("refresh-usage","Atualizar","refresh");
 if(page==="commands")actions=button("new-command","Nova restrição","plus",true);
 if(page==="mcps")actions=button("new-mcp","Adicionar MCP","plus",true);
 if(page==="bans")actions=button("refresh-bans","Atualizar","refresh");
 $("#page-heading").innerHTML=`<div class="heading"><div><span class="eyebrow">${section}</span><h1>${title}</h1><p>${description}</p></div><div class="heading-actions">${actions}</div></div>`;
 $("#breadcrumb-current").textContent=title;document.title=`${title} · Gork`;
}
async function navigate(){
 if(!state.csrf)return;stopPolling();closeSidebar();clearQr();state.code=null;state.mode="qr";state.connection=null;
 const page=location.hash.slice(1);state.page=titles[page]?page:"connection";state.offset=0;state.q="";state.data={};state.navigation++;
 document.querySelectorAll("[data-page]").forEach(node=>{const active=node.dataset.page===state.page;node.classList.toggle("active",active);if(active){node.setAttribute("aria-current","page");node.closest("details").open=true;}else node.removeAttribute("aria-current");});
 renderPlatformAlert();heading(state.page);$("#page-content").innerHTML=loading;await loadPage();
}
function empty(title, description, glyph="layers", action=""){return `<div class="empty"><div class="icon-box">${icon(glyph)}</div><h3>${title}</h3><p>${description}</p>${action}</div>`;}
function errorState(error){return `<div class="card error-state">${empty("Não foi possível carregar",esc(message(error)),"info",button("retry","Tentar novamente","refresh"))}</div>`;}
async function loadPage(){const nav=state.navigation;try{
 if(state.page==="bans"){clearInterval(state.poll);renderBansShell();await loadBans();if(nav===state.navigation)state.poll=setInterval(()=>{if(!document.hidden&&!$("#editor").open)loadBans();},5000);return;}
 if(state.page==="connection"){renderConnection();await refreshConnection();if(nav===state.navigation)state.poll=setInterval(()=>{if(!document.hidden)refreshConnection();},5000);return;}
 if(state.page==="sync"){const data=await api("/sync");if(nav!==state.navigation)return;state.data=data;renderSync();state.poll=setInterval(()=>refreshSync().catch(error=>toast(message(error))),3000);return;}
 if(state.page==="testing"){const data=await api("/settings");if(nav!==state.navigation)return;state.data=data;renderTesting();return;}
 if(state.page==="usage"){renderUsageShell();await loadUsage();return;}
 if(state.page==="users"||state.page==="groups"){renderDirectoryShell();await loadDirectory();return;}
 let data;
 if(state.page==="agents"){const [agents,overrides]=await Promise.all([api("/agents"),api("/overrides")]);data={agents,overrides};syncUnavailableModels(agents,overrides);}
 if(state.page==="mcps")data={servers:await api("/mcps")};
 if(state.page==="blacklist"){const [entries,commands]=await Promise.all([api("/blacklist"),api("/commands")]);data={entries,catalog:commands.catalog};}
 if(state.page==="commands")data=await api("/commands");
 if(nav!==state.navigation)return;state.data=data;renderPage();
 }catch(error){if(nav===state.navigation)$("#page-content").innerHTML=errorState(error);}}
function renderPage(){if(state.page==="agents")renderAgents();else if(state.page==="blacklist")renderBlacklist();else if(state.page==="commands")renderCommands();else if(state.page==="mcps")renderMcps();}

const banStatus = {active:["Ativo","red"],voting:["Em votação","amber"],closing:["Em apuração","amber"],preparing:["Preparando","amber"],expired:["Expirado",""],rejected:["Rejeitado",""],cancelled:["Votação cancelada",""],revoked:["Encerrado no painel",""],invalid:["Votos ilegíveis","red"],failed:["Falha no envio","red"]};
function renderBansShell(){
 const views=[{id:"all",name:"Todos"},{id:"active",name:"Bans ativos"},{id:"voting",name:"Votações abertas"},{id:"history",name:"Histórico"}];
 $("#page-content").innerHTML=`<section class="card"><div class="ban-filters">${field(label("Estado","ban-view"),select("ban-view",views,state.banView||"all"))}${field(label("Buscar membro ou grupo","ban-search"),input("ban-search","Nome ou identificador",state.q,'type="search" maxlength="100"'))}</div><div id="ban-results">${loading}</div></section>${note("Atualização automática a cada 5 segundos. Para abrir uma votação, use !ban @usuário no grupo. Encerrar um ban libera as novas mensagens; o histórico é preservado.")}`;
}
async function loadBans(){
 if(state.page!=="bans"||!state.csrf)return;
 const nav=state.navigation,request=state.banRequest=(state.banRequest||0)+1;
 try{
 const result=await api(`/bans?${new URLSearchParams({view:state.banView||"all",q:state.q,offset:state.offset,limit:30})}`);
 if(nav!==state.navigation||request!==state.banRequest)return;
 const date=value=>value?new Date(value).toLocaleString("pt-BR"):"—";
 const rows=result.items.map(item=>{
 const [name,color]=banStatus[item.status]||[item.status,""];
 let action="";
 if(item.status==="active")action=button("revoke-ban","Encerrar ban",null,false,`data-id="${item.id}"`);
 if(["preparing","voting","closing"].includes(item.status))action=button("cancel-ban-poll","Cancelar votação",null,false,`data-id="${item.id}"`);
 if(item.next_vote_at&&new Date(item.next_vote_at)>new Date())action+=`<span class="subline">Nova votação: ${esc(date(item.next_vote_at))}</span>`;
 return `<tr><td>${person(item.target_name,item.target_id)}<span class="subline">Aberta em ${esc(date(item.opened_at))}</span></td><td>${person(item.group_name||"Grupo",item.chat_id,"group")}</td><td>${badge(name,color)}</td><td><strong>${item.yes_votes} Sim · ${item.no_votes} Não</strong><span class="subline">${item.yes_votes+item.no_votes} de ${item.member_count} membros · quórum ${Math.max(3,Math.ceil(item.member_count/3))} · maioria decide</span></td><td>${item.duration_minutes} min<span class="subline">Votação até ${esc(date(item.closes_at))}</span>${item.ban_until?`<span class="subline">Ban até ${esc(date(item.ban_until))}</span>`:""}</td><td>${action}</td></tr>`;
 }).join("");
 $("#ban-results").innerHTML=rows?`<div class="table-scroll"><table><thead><tr><th>Membro</th><th>Grupo</th><th>Estado</th><th>Votos</th><th>Duração e prazos</th><th>Ações</th></tr></thead><tbody>${rows}</tbody></table></div><div class="table-footer"><span>${result.offset+1}–${result.offset+result.items.length} de ${result.total}</span><div class="pagination">${button("bans-prev","Anterior",null,false,result.offset===0?"disabled":"")}${button("bans-next","Próxima",null,false,result.offset+result.items.length>=result.total?"disabled":"")}</div></div>`:empty("Nenhum banimento encontrado","Votações abertas pelo comando !ban aparecerão aqui. Ajuste os filtros para consultar outros registros.","shield");
 }catch(error){if(nav===state.navigation&&request===state.banRequest)$("#ban-results").innerHTML=errorState(error);}
}

function syncProgress(job){
 if(!job)return note("Nenhuma sincronização iniciada.");
 const names={running:"Em andamento",completed:"Concluída",failed:"Interrompida"};
 const phase={contacts:"Contatos",history:"Histórico"}[job.phase];
 return `<div class="card-head"><div><h3>${esc(names[job.status]||job.status)}${phase?` · ${phase}`:""}</h3><p>${job.contacts} contatos · ${job.messages} mensagens importadas · ${job.skipped} itens ignorados ou já existentes</p>${job.error?`<p role="alert">${esc(job.error)}</p>`:""}</div>${badge(names[job.status]||job.status,job.status==="completed"?"green":"amber")}</div>`;
}
function renderSync(){
 const periods=[{id:"3d",name:"3 dias"},{id:"5d",name:"5 dias"},{id:"1w",name:"1 semana"},{id:"2w",name:"2 semanas"},{id:"1m",name:"1 mês"},{id:"3m",name:"3 meses"},{id:"custom",name:"Janela de tempo específica"},{id:"all",name:"Todo o histórico (all time)"}];
 $("#page-content").innerHTML=`<section class="card"><form id="sync-form" class="dialog-fields">${checkbox("sync-contacts","Sincronizar contatos","Importa nomes, telefones e LIDs sem autorizar novos acessos.",true)}${checkbox("sync-history","Sincronizar histórico","Importa mensagens sem executar comandos nem enviar respostas.")}<div id="history-options" hidden>${field(label("Período do histórico","sync-period"),select("sync-period",periods,"3d"))}<div id="sync-dates" hidden>${field(label("Início","sync-start"),input("sync-start","","",'type="datetime-local"'))}${field(label("Fim","sync-end"),input("sync-end","","",'type="datetime-local"'))}<p class="form-info">As datas usam o fuso horário do seu navegador.</p></div></div><p id="sync-error" class="form-error" role="alert" hidden></p><button id="sync-submit" type="submit" class="button primary" ${state.data.job?.status==="running"?"disabled":""}>${icon("refresh")}Iniciar sincronização</button></form></section><section id="sync-progress" class="card">${syncProgress(state.data.job)}</section>${note("Os períodos se aplicam às mensagens; a agenda de contatos é sincronizada por completo. O histórico depende do que o WhatsApp disponibilizou ao WAHA. Você pode repetir a importação sem duplicar mensagens.")}`;
}
async function refreshSync(){
 if(state.page!=="sync"||document.hidden||state.syncRefreshing)return;
 state.syncRefreshing=true;const nav=state.navigation;
 try{const data=await api("/sync");if(nav!==state.navigation)return;state.data=data;$("#sync-progress").innerHTML=syncProgress(data.job);$("#sync-submit").disabled=data.job?.status==="running";}finally{state.syncRefreshing=false;}
}
function renderTesting(){
 const data=state.data;
 $("#page-content").innerHTML=`<section class="card"><form id="test-settings-form" class="dialog-fields">${field(label("Número de teste","test-number"),input("test-number","5511999999999",data.test_number||"",'type="tel" pattern="\\+?[1-9][0-9]{6,14}"'),"Código do país + DDD + número.")}${checkbox("test-mode","Ativar modo de teste","O Gork responderá somente a esse número em mensagens privadas. Grupos e outros contatos serão ignorados.",data.test_mode)}<p id="test-error" class="form-error" role="alert" hidden></p><button class="button primary" type="submit">Salvar configuração</button></form></section>${note(`Conta principal: <strong>${esc(data.phone_number||"Aguardando conexão do WhatsApp")}</strong>${data.lid?` · LID: ${esc(data.lid)}`:""}. Identificada automaticamente pelo WAHA. As alterações são preservadas após reiniciar.`)}`;
}
document.addEventListener("submit",async event=>{
 if(!["sync-form","test-settings-form"].includes(event.target.id))return;
 event.preventDefault();const form=event.target;const submit=$('button[type="submit"]',form);submit.disabled=true;
 const errorNode=$(form.id==="sync-form"?"#sync-error":"#test-error");errorNode.hidden=true;
 try{
  if(form.id==="sync-form"){
   const payload={contacts:$("#sync-contacts").checked,history:$("#sync-history").checked,period:$("#sync-period").value};
   if(payload.period==="custom"&&payload.history){payload.start=new Date($("#sync-start").value).toISOString();payload.end=new Date($("#sync-end").value).toISOString();}
   if(!payload.history)payload.period="3d";
   state.data=await api("/sync",{method:"POST",body:JSON.stringify(payload)});$("#sync-progress").innerHTML=syncProgress(state.data.job);toast("Sincronização iniciada.");
  }else{
   const payload={test_mode:$("#test-mode").checked,test_number:$("#test-number").value.trim()||null};
   state.data=await api("/settings/test",{method:"PUT",body:JSON.stringify(payload)});toast("Configuração de teste salva.");
  }
 }catch(error){errorNode.textContent=message(error);errorNode.hidden=false;}finally{if(submit.isConnected)submit.disabled=form.id==="sync-form"&&state.data.job?.status==="running";}
});
const statusNames={WORKING:["Conectado","green"],SCAN_QR_CODE:["Aguardando conexão","amber"],STARTING:["Conectando","amber"],STOPPED:["Desconectado",""],FAILED:["Falha na conexão","red"],NOT_CREATED:["Não conectado",""],UNKNOWN:["Estado indisponível",""]};
function renderConnection(){
 const status=state.connection?.status;const [label,color]=statusNames[status]||["Verificando conexão",""];const ready=status==="SCAN_QR_CODE";const working=status==="WORKING";
 let body;
 if(working){body=`<div class="connected-box"><div class="connected-icon">${icon("check")}</div><h2>Seu WhatsApp está conectado.</h2><p>O Gork está pronto para receber e enviar mensagens.</p><span class="mono muted">${esc(state.connection.me?.name || "")} ${esc((state.connection.me?.id||"").split("@")[0])}</span></div>`;}
 else if(state.mode==="code"){
 body=`<div class="code-panel"><h2>Conecte com seu número.</h2><p>Informe o número do celular que será usado pelo Gork, com o código do país e DDD.</p><form id="pairing-form"><label for="phone-number">Número do WhatsApp</label><input type="tel" id="phone-number" name="phone_number" autocomplete="tel" placeholder="55 11 99999-9999" value="${esc(state.phoneNumber||'')}" required ${state.pairingBusy?"disabled":""}><p class="field-hint">${ready?"Um código será exibido para inserir no WhatsApp.":"A conexão será iniciada automaticamente ao gerar o código."}</p><button class="button primary" type="submit" ${state.pairingBusy?"disabled":""}>Gerar código ${icon("arrow")}</button></form><div id="pairing-result">${state.code?codeMarkup():""}</div><p id="pairing-error" class="form-error" role="alert" hidden></p><div class="link-alternative">${button("qr-mode","Usar QR code","phone")}</div></div><div class="connection-instructions"><span class="eyebrow">NO SEU CELULAR</span><h2>Insira o código no WhatsApp.</h2><ol class="steps"><li><span class="step-number">1</span><span>Abra <strong>Aparelhos conectados</strong>.</span></li><li><span class="step-number">2</span><span>Toque em <strong>Conectar um aparelho</strong>.</span></li><li><span class="step-number">3</span><span>Escolha <strong>Conectar com número de telefone</strong> e insira o código.</span></li></ol></div>`;
 }else{
 body=`<div class="qr-column"><div class="qr-frame" id="qr-frame">${state.qrUrl?`<img src="${esc(state.qrUrl)}" alt="QR code para conectar o WhatsApp">`:`<div class="qr-placeholder">${icon("phone")}<p>${ready?"Carregando QR code…":"Inicie a conexão para exibir o QR code."}</p></div>`}</div><div class="qr-caption" id="qr-caption">${qrCaption()}</div></div><div class="connection-instructions"><h2>Conecte seu celular.</h2><p>Leia o QR code ao lado para vincular o WhatsApp ao Gork. Leva só alguns instantes.</p><ol class="steps"><li><span class="step-number">1</span><span>Abra o <strong>WhatsApp</strong> no celular.</span></li><li><span class="step-number">2</span><span>Vá em <strong>Aparelhos conectados</strong>.</span></li><li><span class="step-number">3</span><span>Toque em <strong>Conectar um aparelho</strong> e aponte a câmera.</span></li></ol><div class="link-alternative">${button("code-mode","Conectar com número de telefone","arrow")}</div></div>`;
 }
 $("#page-content").innerHTML=`<div id="connection-error" class="inline-error" role="alert" hidden></div><section class="card"><header class="card-head"><div class="card-title"><span class="icon-box">${icon("phone")}</span><div><h3>Sua conexão</h3><p>WhatsApp · ${esc(state.connection?.session || "Sessão do Gork")}</p></div></div><span id="connection-badge">${badge(label,color)}</span></header><div class="connection-body">${body}</div><div class="connection-foot">${icon("lock")}<span>A conexão fica salva. Você não precisa vincular o celular a cada reinício.</span></div></section><div class="connection-meta"><div class="meta-block">${icon("shield")}<div><strong>Acesso sob controle</strong><p>Autorize usuários e grupos antes de liberar as respostas do Gork.</p></div></div><div class="meta-block">${icon("info")}<div><strong>Seu histórico continua aqui</strong><p>Mensagens, imagens e configurações existentes são preservadas.</p></div></div></div>`;
 const start=$('[data-action="start-connection"]');if(start){start.disabled=working;start.innerHTML=icon(working?"check":"plus")+(working?"Conectado":"Iniciar conexão");}
}
function qrCaption(){return state.qrUrl?`Atualizado às ${new Date(state.qrAt).toLocaleTimeString("pt-BR",{hour:"2-digit",minute:"2-digit"})} · ${button("refresh-qr","Renovar","refresh")}`:"O código aparece aqui quando a sessão estiver pronta.";}
function codeMarkup(){return `<div class="code-value" aria-label="Código de conexão">${esc(state.code)}</div><p class="field-hint">Use o código agora. Ele é válido por tempo limitado.</p>${button("copy-code","Copiar código","copy",false)}`;}
async function refreshConnection(){if(state.refreshing||state.page!=="connection")return;state.refreshing=true;const nav=state.navigation;try{const next=await api("/connection");if(nav!==state.navigation||state.page!=="connection")return;const changed=next.status!==state.connection?.status;state.connection=next;if(changed){if(next.status==="WORKING"){clearQr();state.code=null;}renderConnection();}
 const error=$("#connection-error");if(error)error.hidden=true;
 if(next.status==="SCAN_QR_CODE" && state.mode==="qr" && Date.now()-state.qrAt>25000)await fetchQr();
 }catch(error){if(nav!==state.navigation)return;if(!state.connection){state.connection={status:"UNKNOWN"};renderConnection();}const box=$("#connection-error");if(box){box.textContent=message(error);box.hidden=false;}}finally{state.refreshing=false;}}
async function fetchQr(){const nav=state.navigation;const blob=await api("/connection/qr",{binary:true});if(nav!==state.navigation||state.page!=="connection"||state.mode!=="qr")return;clearQr();state.qrUrl=URL.createObjectURL(blob);state.qrAt=Date.now();if($("#qr-frame"))$("#qr-frame").innerHTML=`<img src="${state.qrUrl}" alt="QR code para conectar o WhatsApp">`;if($("#qr-caption"))$("#qr-caption").innerHTML=qrCaption();}
document.addEventListener("input",event=>{if(event.target.id==="phone-number")state.phoneNumber=event.target.value;});
document.addEventListener("submit",async event=>{if(event.target.id!=="pairing-form")return;event.preventDefault();if(state.pairingBusy)return;state.pairingBusy=true;const form=event.target;const submit=$("button[type=submit]",form);submit.disabled=true;$("#pairing-error").hidden=true;try{const phone=$("#phone-number").value.replace(/[^\d+]/g,"");if(!/^\+?[1-9]\d{6,14}$/.test(phone))throw new Error("Informe um número válido, com código do país e DDD.");const result=await api("/connection/code",{method:"POST",body:JSON.stringify({phone_number:phone})});state.code=result.code;if($("#pairing-result"))$("#pairing-result").innerHTML=codeMarkup();}catch(error){if($("#pairing-error")){$("#pairing-error").textContent=message(error);$("#pairing-error").hidden=false;}}finally{state.pairingBusy=false;const liveForm=$("#pairing-form");if(liveForm)liveForm.querySelectorAll("input,button[type=submit]").forEach(node=>node.disabled=false);}});
function renderDirectoryShell(){const kind=state.page==="users"?"user":"group";$("#page-content").innerHTML=`<section class="card"><div class="table-toolbar"><label class="search-field" for="directory-search">${icon("search")}<input id="directory-search" type="search" placeholder="${kind==="user"?"Buscar por nome, telefone ou LID":"Buscar por nome ou identificador"}" autocomplete="off"></label><span class="count-label" id="directory-count"></span></div><div id="directory-results">${loading}</div></section>${note("Estar na whitelist permite usar o Gork. Restrições de comandos e blacklist continuam sendo aplicadas.")}`;}
async function loadDirectory(){const nav=state.navigation;const kind=state.page==="users"?"user":"group";const result=await api(`/directory/${kind}?q=${encodeURIComponent(state.q)}&offset=${state.offset}&limit=30`);if(nav!==state.navigation)return;state.data.directory=result;$("#directory-count").textContent=`${result.total} ${kind==="user"?"usuários":"grupos"}`;
 const headers=kind==="user"?["Usuário","Telefone","Whitelist","Perfil",""]:["Grupo","Whitelist","Respostas automáticas",""];
 const rows=result.items.map(item=>`<tr><td>${person(item.name,null,kind)}</td>${kind==="user"?`<td class="mono">${esc(item.phone_number || "—")}</td>`:""}<td>${badge(item.allowed?"Autorizado":"Fora da lista",item.allowed?"green":"")}${item.blocked?` ${badge("Bloqueado","red")}`:""}</td><td>${kind==="user"?`<span class="role">${item.is_admin?"Administrador":"Padrão"}</span>`:badge(item.auto_message?"Ativadas":"Desativadas",item.auto_message?"green":"")}</td><td>${button("edit-access","Gerenciar",null,false,`data-id="${item.id}"`)}</td></tr>`).join("");
 $("#directory-results").innerHTML=result.items.length?`<div class="table-scroll"><table><thead><tr>${headers.map(text=>`<th>${text}</th>`).join("")}</tr></thead><tbody>${rows}</tbody></table></div><div class="table-footer"><span>${result.offset+1}–${result.offset+result.items.length} de ${result.total}</span><div class="pagination">${button("prev-page","Anterior",null,false,result.offset===0?"disabled":"")}${button("next-page","Próxima",null,false,result.offset+result.items.length>=result.total?"disabled":"")}</div></div>`:empty(state.q?"Nenhum resultado":"Nenhum cadastro por aqui",state.q?"Tente outro nome ou identificador.":"Adicione um cadastro ou aguarde as primeiras mensagens no WhatsApp.",kind==="user"?"users":"group");
}
const agentNames={"conversation-dm":"Conversas privadas","conversation-group":"Conversas em grupo","filter":"Filtro de conversas","audio-generation":"Geração de áudio","describe-image":"Descrição de imagens","resize-image":"Ajuste de imagens","image-generation":"Geração de imagens"};
function agentName(name){return agentNames[name] || name;}
function syncUnavailableModels(agents,overrides){
 state.unavailableModels={
  agents:(agents||[]).filter(item=>item.model_available===false),
  overrides:(overrides||[]).filter(item=>item.model_available===false),
 };
 renderPlatformAlert();
}
async function checkUnavailableModels(){
 if(!state.csrf)return;
 try{
  const [agents,overrides]=await Promise.all([api("/agents"),api("/overrides")]);
  syncUnavailableModels(agents,overrides);
 }catch{}
}
function unavailableModelSummary(unavailable){
 const missingAgents=unavailable?.agents||[],missingOverrides=unavailable?.overrides||[];
 const total=missingAgents.length+missingOverrides.length;
 if(!total)return null;
 const parts=[];
 if(missingAgents.length)parts.push(`${missingAgents.length} ${missingAgents.length===1?"agente":"agentes"}`);
 if(missingOverrides.length)parts.push(`${missingOverrides.length} ${missingOverrides.length===1?"exceção por conversa":"exceções por conversa"}`);
 const examples=[...missingAgents.map(item=>`${agentName(item.name)} (${item.openrouter_id})`),...missingOverrides.map(item=>`${agentName(item.agent_name)} em ${item.group_name||item.user_name||"conversa"} (${item.openrouter_id})`)];
 const preview=examples.slice(0,3).join(", ")+(examples.length>3?` e mais ${examples.length-3}`:"");
 return {total,parts:parts.join(" e "),preview,missingAgents,missingOverrides};
}
function renderPlatformAlert(){
 const navLink=document.querySelector('[data-page="agents"]');
 const summary=unavailableModelSummary(state.unavailableModels);
 if(navLink){
  const existing=navLink.querySelector(".nav-alert-count");
  if(existing)existing.remove();
  if(summary){navLink.insertAdjacentHTML("beforeend",`<span class="nav-alert-count" title="Modelos indisponíveis no OpenRouter">${summary.total}</span>`);}
 }
 const host=$("#platform-alert");
 if(!host)return;
 if(!summary||state.page==="agents"){host.hidden=true;host.innerHTML="";return;}
 host.hidden=false;
 host.innerHTML=`<div class="model-alert" role="alert"><div class="model-alert-body">${icon("info")}<div><strong>Atenção: ${esc(summary.parts)} usando modelo indisponível no OpenRouter</strong><p>Os seguintes modelos não apareceram na API do OpenRouter e provavelmente foram removidos: ${esc(summary.preview)}. Altere o modelo para evitar falhas.</p></div></div><div class="model-alert-actions">${button("go-agents-alert","Alterar modelos","sliders",true)}</div></div>`;
}
function renderAgents(){const {agents,overrides}=state.data;const scoped=state.tab==="overrides";const summary=unavailableModelSummary({agents:agents.filter(item=>item.model_available===false),overrides:overrides.filter(item=>item.model_available===false)});
 const alertBanner=summary?`<div class="model-alert" role="alert"><div class="model-alert-body">${icon("info")}<div><strong>${esc(summary.parts)} com modelo indisponível no OpenRouter</strong><p>Estes modelos não foram encontrados na API do OpenRouter e provavelmente foram removidos: ${esc(summary.preview)}. Substitua-os por modelos ativos.</p></div></div><div class="model-alert-actions">${summary.missingAgents.length?button("edit-agent","Alterar modelo",null,true,`data-id="${summary.missingAgents[0].id}"`):button("agent-tab","Ver exceções",null,true,'data-tab="overrides"')}</div></div>`:"";
 let rows;
 if(scoped){rows=overrides.map(item=>`<tr><td>${person(item.group_name||item.user_name||"Sem nome",item.group_id?"Grupo":"Usuário",item.group_id?"group":"user")}</td><td>${esc(agentName(item.agent_name))}</td><td><span class="mono">${esc(item.openrouter_id)}</span>${item.model_available===false?` <span class="subline">${badge("Indisponível no OpenRouter","red")}</span>`:""}</td><td><div class="row-actions">${button("edit-override",item.model_available===false?"Alterar modelo":"Editar",null,item.model_available===false,`data-id="${item.id}"`)}<button class="icon-button" data-action="delete-override" data-id="${item.id}" aria-label="Restaurar modelo padrão">${icon("trash")}</button></div></td></tr>`).join("");}
 else{rows=agents.map(item=>`<tr><td>${person(agentName(item.name),item.name)}</td><td><strong>${esc(item.model_name)}</strong><span class="subline mono muted">${esc(item.openrouter_id)}</span>${item.model_available===false?`<span class="subline">${badge("Indisponível no OpenRouter","red")}</span>`:""}</td><td>${badge(item.model_managed||item.prompt_managed||item.disable_system_prompt?"Personalizado":"Padrão",item.model_managed||item.prompt_managed||item.disable_system_prompt?"green":"")}</td><td><div class="row-actions">${button("edit-agent",item.model_available===false?"Alterar modelo":"Configurar",null,item.model_available===false,`data-id="${item.id}"`)}${item.model_managed||item.prompt_managed||item.disable_system_prompt?`<button class="icon-button" data-action="reset-agent" data-id="${item.id}" title="Restaurar configuração original" aria-label="Restaurar configuração original">${icon("refresh")}</button>`:""}</div></td></tr>`).join("");}
 const headers=scoped?["Conversa","Agente","Modelo",""]:["Agente","Modelo em uso","Configuração",""];
 $("#page-content").innerHTML=`${alertBanner}<div class="tabs"><button class="tab ${!scoped?"active":""}" data-action="agent-tab" data-tab="defaults">Padrões <span class="tab-count">${agents.length}</span></button><button class="tab ${scoped?"active":""}" data-action="agent-tab" data-tab="overrides">Por conversa <span class="tab-count">${overrides.length}</span></button></div><section class="card">${rows?`<div class="table-scroll"><table><thead><tr>${headers.map(value=>`<th>${value}</th>`).join("")}</tr></thead><tbody>${rows}</tbody></table></div>`:empty(scoped?"Nenhuma exceção definida":"Nenhum agente encontrado",scoped?"Todas as conversas usam os modelos padrão. Defina uma exceção quando precisar.":"Os agentes são cadastrados na inicialização do Gork.","sliders")}</section>${note(scoped?"Uma configuração por conversa tem prioridade sobre o modelo padrão do agente.":"Alterações feitas aqui são preservadas após reiniciar o Gork. Exceções por conversa continuam tendo prioridade.")}`;
}
function modelOptions(models,current=null){
 const seen=new Set();const options=[];
 const list=Array.isArray(models)?models:[];
 if(current?.openrouter_id&&!list.some(item=>item.openrouter_id===current.openrouter_id)){
  seen.add(current.openrouter_id);
  const baseLabel=current.name&&current.name!==current.openrouter_id?`${current.name} · ${current.openrouter_id}`:current.openrouter_id;
  const labelText=current.unavailable?`${baseLabel} (indisponível no OpenRouter)`:baseLabel;
  options.push({id:current.openrouter_id,name:labelText});
 }
 for(const model of list){
  if(!model?.openrouter_id||seen.has(model.openrouter_id))continue;
  seen.add(model.openrouter_id);
  const labelText=model.name&&model.name!==model.openrouter_id?`${model.name} · ${model.openrouter_id}`:model.openrouter_id;
  options.push({id:model.openrouter_id,name:labelText});
 }
 return [{id:"",name:options.length?"Selecione um modelo…":"Nenhum modelo compatível encontrado"},...options];
}
function modelPickerMarkup(title,current=null){
 return `<div class="field">${label(title,"openrouter_id")}<div class="model-search-row"><input id="model_search" type="search" class="picker-search" placeholder="Pesquisar modelo no OpenRouter…" autocomplete="off" aria-label="Pesquisar modelo no OpenRouter">${button("refresh-models","Atualizar","refresh",false,'type="button"')}</div>${select("openrouter_id",modelOptions([],current),current?.openrouter_id||"",'required')}<p id="model-picker-status" class="field-hint">Consultando modelos no OpenRouter…</p></div>`;
}
async function loadModelOptions(agentId,current=null,{q="",refresh=false}={}){
 const request=(state.modelRequest||0)+1;state.modelRequest=request;
 const agent=state.data.agents?.find(row=>row.id===Number(agentId));
 const output=agent?.output_modality||"";
 const statusNode=$("#model-picker-status");
 if(statusNode)statusNode.textContent=refresh?"Atualizando catálogo do OpenRouter…":"Consultando modelos no OpenRouter…";
 const params=new URLSearchParams({limit:"100"});
 if(output)params.set("output_modality",output);
 if(q.trim())params.set("q",q.trim());
 if(refresh)params.set("refresh","true");
 try{
  const result=await api(`/models?${params}`);
  if(request!==state.modelRequest)return;
  const selectNode=$("#openrouter_id");if(!selectNode)return;
  const selected=selectNode.value||current?.openrouter_id||"";
  const keep=selected?{openrouter_id:selected,name:selected===current?.openrouter_id?current.name:selected,unavailable:selected===current?.openrouter_id&&Boolean(current?.unavailable)}:null;
  const options=modelOptions(result.items||[],keep);
  selectNode.innerHTML=options.map(item=>`<option value="${esc(item.id)}" ${String(item.id)===String(selected)?"selected":""}>${esc(item.name)}</option>`).join("");
  if(statusNode){
   const shown=(result.items||[]).length,total=result.total??shown;
   statusNode.textContent=total===0?"Nenhum modelo compatível encontrado no OpenRouter.":shown<total?`Mostrando ${shown} de ${total} modelos compatíveis no OpenRouter. Refine a busca para ver mais.`:`${total} modelos compatíveis encontrados no OpenRouter.`;
  }
 }catch(error){
  if(request!==state.modelRequest)return;
  if(statusNode)statusNode.textContent=`Erro ao consultar OpenRouter: ${message(error)}`;
 }
}
function formatUsd(value){
 const amount=Number(value||0);
 if(amount===0)return "US$ 0,00";
 const digits=amount<0.01?6:amount<1?4:2;
 return `US$ ${amount.toLocaleString("pt-BR",{minimumFractionDigits:digits,maximumFractionDigits:digits})}`;
}
function formatCompactNumber(value){
 const num=Number(value||0);
 return new Intl.NumberFormat("pt-BR",{notation:num>=1000?"compact":"standard",maximumFractionDigits:1}).format(num);
}
function formatDayShort(iso){const parts=String(iso||"").split("-");return parts.length===3?`${parts[2]}/${parts[1]}`:iso;}
function formatDayFull(iso){const parts=String(iso||"").split("-");return parts.length===3?`${parts[2]}/${parts[1]}/${parts[0]}`:iso;}
function renderDailyChartSvg(daily){
 if(!daily.length||daily.every(item=>Number(item.cost||0)===0)){
  return empty("Sem consumo no período","Nenhuma interação com custo registrado na janela selecionada.","chart");
 }
 const width=760,height=250,padL=76,padR=16,padT=18,padB=38;
 const plotW=width-padL-padR,plotH=height-padT-padB;
 const maxVal=Math.max(...daily.map(d=>Number(d.cost||0)),0.000001);
 const ticks=4;
 const grid=[];
 for(let i=0;i<=ticks;i++){
  const ratio=i/ticks,y=padT+plotH-(ratio*plotH),val=maxVal*ratio;
  grid.push(`<line class="chart-grid" x1="${padL}" y1="${y.toFixed(1)}" x2="${width-padR}" y2="${y.toFixed(1)}"/><text class="chart-axis-text" x="${padL-8}" y="${(y+4).toFixed(1)}" text-anchor="end">${esc(formatUsd(val))}</text>`);
 }
 const step=plotW/daily.length;
 const barW=Math.max(3,Math.min(34,step*0.72));
 const labelEvery=Math.max(1,Math.ceil(daily.length/8));
 const bars=[],labels=[];
 daily.forEach((item,idx)=>{
  const cost=Number(item.cost||0);
  const barH=cost>0?Math.max(2,(cost/maxVal)*plotH):0;
  const x=padL+idx*step+(step-barW)/2;
  const y=padT+plotH-barH;
  const info=`${formatDayFull(item.date)} · ${formatUsd(cost)} · ${item.interactions} interações · ${formatCompactNumber(item.tokens)} tokens`;
  bars.push(`<rect class="chart-bar" tabindex="0" x="${x.toFixed(1)}" y="${y.toFixed(1)}" width="${barW.toFixed(1)}" height="${barH.toFixed(1)}" rx="1" data-chart-info="${esc(info)}"><title>${esc(info)}</title></rect>`);
  if(idx%labelEvery===0||idx===daily.length-1){
   const lx=padL+idx*step+step/2;
   labels.push(`<text class="chart-axis-text" x="${lx.toFixed(1)}" y="${height-12}" text-anchor="middle">${esc(formatDayShort(item.date))}</text>`);
  }
 });
 return `<div class="chart-wrap"><svg class="usage-svg" viewBox="0 0 ${width} ${height}" role="img" aria-label="Gráfico de consumo de créditos por dia">${grid.join("")}<line class="chart-axis" x1="${padL}" y1="${padT+plotH}" x2="${width-padR}" y2="${padT+plotH}"/>${bars.join("")}${labels.join("")}</svg></div><div class="chart-readout" id="daily-chart-readout"><span>Passe o mouse ou selecione uma barra para ver os detalhes do dia.</span><span>Total de dias: ${daily.length}</span></div>`;
}
function renderModelChartSvg(byModel){
 if(!byModel.length){
  return empty("Sem consumo por modelo","Quando houver interações registradas para os filtros selecionados, o consumo por modelo aparecerá aqui.","layers");
 }
 const top=byModel.slice(0,12);
 const maxVal=Math.max(...top.map(m=>Number(m.cost||0)),0.000001);
 const width=760,rowH=34,padL=230,padR=145,padT=10,padB=10;
 const height=padT+padB+top.length*rowH;
 const plotW=width-padL-padR;
 const rows=top.map((item,idx)=>{
  const cost=Number(item.cost||0);
  const barW=cost>0?Math.max(3,(cost/maxVal)*plotW):0;
  const y=padT+idx*rowH;
  const rawName=String(item.openrouter_id||item.model_name||"Modelo");
  const shortName=rawName.length>30?rawName.slice(0,29)+"…":rawName;
  const info=`${item.model_name||rawName} (${rawName}) · ${formatUsd(cost)} (${item.share}%) · ${item.interactions} interações`;
  return `<text class="chart-axis-text" x="${padL-10}" y="${y+20}" text-anchor="end">${esc(shortName)}</text><rect class="chart-bar" tabindex="0" x="${padL}" y="${y+7}" width="${barW.toFixed(1)}" height="18" rx="1" data-chart-info="${esc(info)}"><title>${esc(info)}</title></rect><text class="chart-value-text" x="${(padL+barW+8).toFixed(1)}" y="${y+20}">${esc(formatUsd(cost))} (${Number(item.share||0).toFixed(1)}%)</text>`;
 }).join("");
 return `<div class="chart-wrap"><svg class="usage-svg" viewBox="0 0 ${width} ${height}" role="img" aria-label="Gráfico de consumo de créditos por modelo">${rows}</svg></div>`;
}
function renderGroupChartSvg(byGroup){
 if(!byGroup.length){
  return empty("Sem consumo por grupo","Quando houver interações registradas em grupos ou conversas privadas, a distribuição aparecerá aqui.","group");
 }
 const top=byGroup.slice(0,12);
 const maxVal=Math.max(...top.map(g=>Number(g.cost||0)),0.000001);
 const width=760,rowH=34,padL=200,padR=145,padT=10,padB=10;
 const height=padT+padB+top.length*rowH;
 const plotW=width-padL-padR;
 const rows=top.map((item,idx)=>{
  const cost=Number(item.cost||0);
  const barW=cost>0?Math.max(3,(cost/maxVal)*plotW):0;
  const y=padT+idx*rowH;
  const rawName=String(item.group_name||"Sem nome");
  const shortName=rawName.length>26?rawName.slice(0,25)+"…":rawName;
  const info=`${rawName} · ${formatUsd(cost)} (${item.share}%) · ${item.interactions} interações`;
  const cls=item.is_dm?"chart-bar chart-bar-dm":"chart-bar";
  return `<text class="chart-axis-text" x="${padL-10}" y="${y+20}" text-anchor="end">${esc(shortName)}</text><rect class="${cls}" tabindex="0" x="${padL}" y="${y+7}" width="${barW.toFixed(1)}" height="18" rx="1" data-chart-info="${esc(info)}"><title>${esc(info)}</title></rect><text class="chart-value-text" x="${(padL+barW+8).toFixed(1)}" y="${y+20}">${esc(formatUsd(cost))} (${Number(item.share||0).toFixed(1)}%)</text>`;
 }).join("");
 return `<div class="chart-wrap"><svg class="usage-svg" viewBox="0 0 ${width} ${height}" role="img" aria-label="Gráfico de consumo de créditos por grupo">${rows}</svg></div>`;
}
function renderUsageShell(){
 const periods=[{id:"7",name:"Últimos 7 dias"},{id:"14",name:"Últimos 14 dias"},{id:"30",name:"Últimos 30 dias"},{id:"90",name:"Últimos 90 dias"},{id:"365",name:"Último ano (365 dias)"}];
 $("#page-content").innerHTML=`<section class="card"><div class="usage-filters">${field(label("Período","usage-days"),select("usage-days",periods,String(state.usageDays||30)))}${field(label("Grupo","usage-group"),select("usage-group",[{id:"",name:"Todos os grupos"}],state.usageGroup||""))}${field(label("Usuário","usage-user"),select("usage-user",[{id:"",name:"Todos os usuários"}],state.usageUser||""))}${field(label("Agente","usage-agent"),select("usage-agent",[{id:"",name:"Todos os agentes"}],state.usageAgent||""))}</div></section><div id="usage-content">${loading}</div>${note("O total da conta vem diretamente da API do OpenRouter (/credits). Os gráficos por tempo, modelo e grupo detalham o consumo registrado pelo Gork no período e filtros escolhidos (fuso de São Paulo).")}`;
}
async function loadUsage(){
 if(state.page!=="usage"||!state.csrf)return;
 const nav=state.navigation,request=(state.usageRequest||0)+1;state.usageRequest=request;
 const params=new URLSearchParams({days:String(state.usageDays||30)});
 if(state.usageGroup)params.set("group_id",state.usageGroup);
 if(state.usageUser)params.set("user_id",state.usageUser);
 if(state.usageAgent)params.set("agent_id",state.usageAgent);
 try{
  const result=await api(`/usage?${params}`);
  if(nav!==state.navigation||request!==state.usageRequest)return;
  state.data.usage=result;
  const populate=(selector,allLabel,items,selected)=>{
   const node=$(selector);if(!node)return;
   const opts=[{id:"",name:allLabel},...(items||[]).map(item=>({id:String(item.id),name:item.name}))];
   node.innerHTML=opts.map(item=>`<option value="${esc(item.id)}" ${String(item.id)===String(selected||"")?"selected":""}>${esc(item.name)}</option>`).join("");
  };
  populate("#usage-group","Todos os grupos",result.filters?.groups||[],state.usageGroup);
  populate("#usage-user","Todos os usuários",result.filters?.users||[],state.usageUser);
  populate("#usage-agent","Todos os agentes",(result.filters?.agents||[]).map(item=>({id:item.id,name:agentName(item.name)})),state.usageAgent);
  const s=result.summary,or=result.openrouter;
  const openrouterCard=or
   ? `<div class="kpi-card"><span class="kpi-label">Total usado no OpenRouter</span><strong class="kpi-value">${esc(formatUsd(or.total_usage))}</strong><span class="kpi-sub">Saldo: ${esc(formatUsd(or.remaining))} · Créditos: ${esc(formatUsd(or.total_credits))}</span></div>`
   : `<div class="kpi-card"><span class="kpi-label">Total usado no OpenRouter</span><strong class="kpi-value">Indisponível</strong><span class="kpi-sub">Não foi possível consultar /credits</span></div>`;
  const activeFilterLabels=[];
  if(state.usageGroup)activeFilterLabels.push("grupo");
  if(state.usageUser)activeFilterLabels.push("usuário");
  if(state.usageAgent)activeFilterLabels.push("agente");
  const filterSubtitle=activeFilterLabels.length?`Filtrado por ${activeFilterLabels.join(", ")}.`:"Soma de todos os grupos, usuários e agentes.";
  const modelRows=(result.by_model||[]).map(item=>`<tr><td><strong>${esc(item.model_name)}</strong><span class="subline mono muted">${esc(item.openrouter_id)}</span></td><td>${item.interactions.toLocaleString("pt-BR")}</td><td>${formatCompactNumber(item.tokens)}</td><td class="mono">${esc(formatUsd(item.cost))}</td><td>${Number(item.share||0).toFixed(1)}%</td></tr>`).join("");
  const groupRows=(result.by_group||[]).map(item=>`<tr><td>${person(item.group_name,item.is_dm?"Conversa privada":`Grupo #${item.group_id}`,item.is_dm?"user":"group")}</td><td>${item.interactions.toLocaleString("pt-BR")}</td><td>${formatCompactNumber(item.tokens)}</td><td class="mono">${esc(formatUsd(item.cost))}</td><td>${Number(item.share||0).toFixed(1)}%</td></tr>`).join("");
  $("#usage-content").innerHTML=`<div class="usage-kpis">${openrouterCard}<div class="kpi-card"><span class="kpi-label">Consumo no período</span><strong class="kpi-value">${esc(formatUsd(s.total_cost))}</strong><span class="kpi-sub">${esc(formatDayFull(result.start_date))} – ${esc(formatDayFull(result.end_date))}</span></div><div class="kpi-card"><span class="kpi-label">Média diária</span><strong class="kpi-value">${esc(formatUsd(s.average_daily_cost))}</strong><span class="kpi-sub">nos últimos ${result.days} dias</span></div><div class="kpi-card"><span class="kpi-label">Interações e tokens</span><strong class="kpi-value">${s.total_interactions.toLocaleString("pt-BR")}</strong><span class="kpi-sub">${esc(formatCompactNumber(s.total_tokens))} tokens · ${s.active_models??(result.by_model||[]).length} modelos</span></div></div><div class="usage-charts"><section class="card"><div class="card-head"><div><h3>Consumo de créditos no tempo</h3><p>${esc(filterSubtitle)}</p></div><span class="count-label">${result.days} dias</span></div>${renderDailyChartSvg(result.daily)}</section><section class="card"><div class="card-head"><div><h3>Consumo de créditos por modelo</h3><p>${esc(filterSubtitle)}</p></div><span class="count-label">${(result.by_model||[]).length} modelos</span></div>${renderModelChartSvg(result.by_model||[])}${modelRows?`<div class="table-scroll"><table><thead><tr><th>Modelo</th><th>Interações</th><th>Tokens</th><th>Consumo</th><th>Participação</th></tr></thead><tbody>${modelRows}</tbody></table></div>`:""}</section><section class="card"><div class="card-head"><div><h3>Consumo de créditos por grupo</h3><p>Distribuição por grupo e conversas privadas no período.</p></div><span class="count-label">${(result.by_group||[]).length} origens</span></div>${renderGroupChartSvg(result.by_group||[])}${groupRows?`<div class="table-scroll"><table><thead><tr><th>Grupo / Origem</th><th>Interações</th><th>Tokens</th><th>Consumo</th><th>Participação</th></tr></thead><tbody>${groupRows}</tbody></table></div>`:""}</section></div>`;
 }catch(error){if(nav===state.navigation&&request===state.usageRequest)$("#usage-content").innerHTML=errorState(error);}
}
function renderBlacklist(){const entries=state.data.entries;$("#page-content").innerHTML=`<section class="card"><div class="card-head"><div><h3>Usuários com restrições</h3><p>Bloqueios são aplicados em conversas privadas e grupos.</p></div><span class="count-label">${entries.length} registros</span></div>${entries.length?`<div class="table-scroll"><table><thead><tr><th>Usuário</th><th>Recursos bloqueados</th><th></th></tr></thead><tbody>${entries.map(item=>`<tr><td>${person(item.name,item.phone_number||item.src_id)}</td><td>${item.features.length?`<div class="tags">${item.features.map(value=>`<span class="tag">${esc(value)}</span>`).join("")}</div>`:badge("Todos os recursos","red")}</td><td><div class="row-actions">${button("edit-blacklist","Editar",null,false,`data-id="${item.user_id}"`)}${button("delete-blacklist","Desbloquear",null,false,`data-id="${item.user_id}"`)}</div></td></tr>`).join("")}</tbody></table></div>`:empty("Nenhum usuário bloqueado","Os usuários autorizados podem usar os recursos liberados nas permissões.","shield")}</section>`;}
function scopeName(item){if(item.user_id&&item.group_id)return `${item.user_name||"Usuário #"+item.user_id} em ${item.group_name||"Grupo #"+item.group_id}`;return item.group_id?item.group_name||"Grupo #"+item.group_id:item.user_id?item.user_name||"Usuário #"+item.user_id:"Todos os usuários e grupos";}
function formatDate(value){return value?new Intl.DateTimeFormat("pt-BR",{dateStyle:"short",timeStyle:"short"}).format(new Date(value)):"Sem prazo";}
function renderCommands(){const {rules}=state.data;$("#page-content").innerHTML=`<section class="card"><div class="card-head"><div><h3>Restrições de uso</h3><p>Por padrão, os comandos estão liberados para quem está na whitelist.</p></div><span class="count-label">${rules.length} regras</span></div>${rules.length?`<div class="table-scroll"><table><thead><tr><th>Comando</th><th>Aplicar a</th><th>Vigência</th><th></th></tr></thead><tbody>${rules.map(item=>{const expired=item.disabled_until&&new Date(item.disabled_until)<=new Date();return `<tr><td><span class="tag">${esc(item.command==="interaction"?"Conversas":item.command==="mcp"?"Consultas MCP":"!"+item.command)}</span></td><td>${esc(scopeName(item))}</td><td>${badge(expired?"Expirada":"Ativa",expired?"":"amber")} <span class="subline muted">${esc(formatDate(item.disabled_until))}</span></td><td><div class="row-actions">${button("edit-command","Editar",null,false,`data-id="${item.id}"`)}<button class="icon-button" data-action="delete-command" data-id="${item.id}" aria-label="Remover restrição">${icon("trash")}</button></div></td></tr>`;}).join("")}</tbody></table></div>`:empty("Nenhuma restrição de comando","Crie uma regra para suspender um recurso globalmente ou apenas em uma conversa.","terminal")}</section>${note("Restrições com prazo deixam de bloquear automaticamente na data escolhida. Remover uma regra não remove outras restrições ou bloqueios de blacklist.")}`;}
const field = (label,html,hint="")=>`<div class="field">${label}${html}${hint?`<p class="field-hint">${hint}</p>`:""}</div>`;
function renderMcps(){
 const servers=state.data.servers;
 $("#page-content").innerHTML=`<section class="card">${servers.length?`<div class="table-scroll"><table><thead><tr><th>Servidor</th><th>Disponível para</th><th>Ferramentas</th><th>Estado</th><th></th></tr></thead><tbody>${servers.map(item=>{
 const count=item.tool_names.length?item.tools.filter(tool=>item.tool_names.includes(tool.name)).length:item.tools.length;
 const status=!item.enabled?badge("Desativado"):item.last_error?badge("Erro","red"):item.checked_at?badge(count?"Pronto":"Sem ferramentas",count?"green":"amber"):badge("Não testado","amber");
 return `<tr><td><strong>${esc(item.name)}</strong><span class="subline mcp-description">${esc(item.description)}</span></td><td>${esc(item.group_id?"Grupo #"+item.group_id:item.user_id?"Usuário #"+item.user_id:"Todos os autorizados")}</td><td>${count}</td><td>${status}</td><td><div class="row-actions">${button("edit-mcp","Editar",null,false,`data-id="${item.id}"`)}${button("sync-mcp","Testar",null,false,`data-id="${item.id}"`)}<button class="icon-button" data-action="delete-mcp" data-id="${item.id}" aria-label="Remover MCP">${icon("trash")}</button></div></td></tr>`;
 }).join("")}</tbody></table></div>`:empty("Nenhum MCP cadastrado","Adicione um endpoint, salve a configuração e teste para descobrir suas ferramentas.","terminal")}</section>${note("Headers e parâmetros são fixos no servidor. O modelo escolhe as ferramentas por tool call, mas não pode alterar esses valores. Após cadastrar ou mudar a conexão, use Testar.")}`;
}
function jsonField(id,title,value,hint){return field(label(title,id),`<textarea id="${id}" name="${id}" class="json-editor" spellcheck="false">${esc(JSON.stringify(value||{},null,2))}</textarea>`,hint);}
function parseObject(data,key){let value;try{value=JSON.parse(data.get(key)||"{}");}catch{throw new Error(`O campo ${key} precisa conter JSON válido.`);}if(value===null||Array.isArray(value)||typeof value!=="object")throw new Error(`Use um objeto JSON no campo ${key}.`);return value;}
async function mcpEditor(identifier=null){
 const item=identifier?await api(`/mcps/${identifier}`):{name:"",description:"",url:"",transport:"streamable_http",enabled:true,headers:{},params:{},fixed_arguments:{},tool_names:[],tools:[],timeout_seconds:20};
 const scope=item.user_id?"user":item.group_id?"group":"global";
 const picker=scope==="global"?"":await directoryPicker(scope,"target_id",{id:item.user_id||item.group_id,name:scope==="user"?"Usuário #"+item.user_id:"Grupo #"+item.group_id});
 const catalog=item.tools.length?`<details class="mcp-tools"><summary>Ferramentas descobertas (${item.tools.length})</summary>${item.tools.map(tool=>`<p class="mono">${esc(tool.name)}</p><p class="field-hint">${esc(tool.description)}</p><pre>${esc(JSON.stringify(tool.inputSchema,null,2))}</pre>`).join("")}</details>`:"";
 editor(identifier?"Editar MCP":"Adicionar MCP",
 field(label("Nome","name"),input("name","Ex.: Base de documentos",item.name,'required maxlength="100"'))+
 field(label("Descrição para o Gork","description"),`<textarea id="description" name="description" rows="3" required maxlength="3000">${esc(item.description)}</textarea>`,"Explique o que consultar neste serviço e quando usá-lo.")+
 field(label("URL do endpoint MCP","url"),input("url","http://servico:8000/mcp",item.url,'type="url" required maxlength="2000"'))+
 `<div class="field-row">${field(label("Transporte","transport"),select("transport",[{id:"streamable_http",name:"Streamable HTTP"},{id:"sse",name:"SSE (legado)"}],item.transport))}${field(label("Timeout (segundos)","timeout_seconds"),input("timeout_seconds","20",item.timeout_seconds,'type="number" min="3" max="60" required'))}</div>`+
 field(label("Disponível para","scope"),select("scope",[{id:"global",name:"Todos os usuários e grupos autorizados"},{id:"user",name:"Um usuário, somente no privado"},{id:"group",name:"Um grupo"}],scope))+
 `<div id="mcp-targets">${picker}</div>`+
 jsonField("headers","Headers fixos (JSON)",item.headers,'Ex.: {"Authorization": "Bearer sua-chave"}. Não são enviados ao modelo.')+
 jsonField("params","Parâmetros fixos da conexão (JSON)",item.params,'São enviados na query da URL em todas as requisições. Ex.: {"workspace_id": "123"}.')+
 jsonField("fixed_arguments","Argumentos fixos por ferramenta (JSON)",item.fixed_arguments,'Use o nome original da ferramenta. Ex.: {"search_documents": {"tenant_id": "123", "limit": 10}}. Esses valores prevalecem sobre os argumentos do modelo.')+
 field(label("Ferramentas permitidas","tool_names"),`<textarea id="tool_names" name="tool_names" rows="3" placeholder="Uma ferramenta por linha">${esc(item.tool_names.join("\n"))}</textarea>`,"Deixe vazio para disponibilizar todas as ferramentas descobertas. O nome deve ser exatamente o informado pelo MCP.")+
 checkbox("enabled","Habilitar MCP","Disponibiliza as ferramentas ao Gork, após testar a conexão.",item.enabled)+catalog,
 async data=>{
 const scope=data.get("scope");const payload={name:data.get("name"),description:data.get("description"),url:data.get("url"),transport:data.get("transport"),enabled:data.has("enabled"),timeout_seconds:Number(data.get("timeout_seconds")),headers:parseObject(data,"headers"),params:parseObject(data,"params"),fixed_arguments:parseObject(data,"fixed_arguments"),tool_names:String(data.get("tool_names")).split("\n").map(name=>name.trim()).filter(Boolean),user_id:scope==="user"?Number(data.get("target_id")):null,group_id:scope==="group"?Number(data.get("target_id")):null};
 const result=await api(identifier?`/mcps/${identifier}`:"/mcps",{method:identifier?"PUT":"POST",body:JSON.stringify(payload)});
 return result.needs_sync?"MCP salvo. Use Testar para carregar as ferramentas.":"MCP atualizado.";
 });
}
const label = (text,id)=>`<label for="${id}">${text}</label>`;
function input(id,placeholder="",value="",extra=""){return `<input id="${id}" name="${id}" placeholder="${placeholder}" value="${esc(value)}" ${extra}>`;}
function select(id,options,value="",extra=""){return `<select id="${id}" name="${id}" ${extra}>${options.map(item=>`<option value="${esc(item.id)}" ${String(item.id)===String(value)?"selected":""}>${esc(item.name)}</option>`).join("")}</select>`;}
const checkbox = (id,title,description,checked=false)=>`<div class="check-row"><input id="${id}" name="${id}" type="checkbox" ${checked?"checked":""}><label for="${id}">${title}${description?`<span>${description}</span>`:""}</label></div>`;
function editor(title,html,save,saveLabel="Salvar alterações"){state.editor=save;$("#dialog-title").textContent=title;$("#editor-fields").innerHTML=html;$("#editor-error").hidden=true;$("#save-editor").textContent=saveLabel;$("#save-editor").disabled=false;$("#editor").showModal();}
function closeEditor(){ $("#editor").close();state.editor=null;state.modelPicker=null; }
$("#close-editor").addEventListener("click",closeEditor);$("#cancel-editor").addEventListener("click",closeEditor);
$("#editor").addEventListener("close",()=>{state.editor=null;state.modelPicker=null;});
$("#editor-form").addEventListener("submit",async event=>{event.preventDefault();const save=state.editor;if(!save)return;$("#save-editor").disabled=true;$("#editor-error").hidden=true;try{const result=await save(new FormData(event.target));closeEditor();toast(typeof result==="string"?result:"Configuração salva.");if(state.page==="users"||state.page==="groups")await loadDirectory();else await loadPage();}catch(error){$("#editor-error").textContent=message(error);$("#editor-error").hidden=false;}finally{$("#save-editor").disabled=false;}});
function confirmAction(title,text,action,saveLabel="Confirmar"){editor(title,`<p class="confirm-text">${esc(text)}</p>`,action,saveLabel);}
async function directoryPicker(kind,id,chosen=null){const result=await api(`/directory/${kind}?limit=30`);return pickerMarkup(kind,id,result.items,chosen);}
function pickerMarkup(kind,id,items,chosen){if(chosen&&!items.some(item=>item.id===chosen.id))items=[chosen,...items];return field(label(kind==="user"?"Usuário":"Grupo",id),`<input type="search" class="picker-search" data-picker="${id}" data-kind="${kind}" placeholder="Buscar por nome ou identificador" aria-label="Buscar ${kind==="user"?"usuário":"grupo"}">${select(id,[{id:"",name:"Selecione…"},...items.map(item=>({id:item.id,name:item.name||`Sem nome · ${item.phone_number||item.src_id||"#"+item.id}`}))],chosen?.id||"",'required')}`);}
async function accessEditor(id){const kind=state.page==="users"?"user":"group";const item=state.data.directory.items.find(row=>row.id===id);editor(`Acesso de ${item.name||"cadastro"}`,`<p class="form-info">${esc(item.phone_number||item.src_id)}</p>${checkbox("allowed","Autorizar na whitelist","Permite que este cadastro use o Gork.",item.allowed)}${checkbox("is_admin","Perfil de administrador","Marca este cadastro como administrador na whitelist.",item.is_admin)}${kind==="group"?checkbox("auto_message","Respostas automáticas","Permite que o Gork participe da conversa sem uma menção direta.",item.auto_message):""}${checkbox("reply_to_media_quote","Responder citações de mídia","Permite que o Gork responda a mensagens comuns que citam mídias enviadas por ele. Desmarcado, só processa comandos envolvendo a mídia.",item.reply_to_media_quote)}`,async data=>{await api(`/whitelist/${kind}/${id}`,{method:"PUT",body:JSON.stringify({allowed:data.has("allowed"),is_admin:data.has("is_admin")})});if(kind==="group")await api(`/groups/${id}`,{method:"PATCH",body:JSON.stringify({auto_message:data.has("auto_message"),reply_to_media_quote:data.has("reply_to_media_quote")})});else await api(`/users/${id}`,{method:"PATCH",body:JSON.stringify({reply_to_media_quote:data.has("reply_to_media_quote")})});});}
function userEditor(){editor("Adicionar usuário",field(label("Nome","name"),input("name","Nome do usuário","",'required maxlength="255"'))+field(label("Telefone","phone_number"),input("phone_number","5511999999999","",'type="tel"'),"Código do país + DDD + número, somente dígitos.")+field(label("LID (opcional)","lid"),input("lid","Identificador do WhatsApp"),"Informe o telefone ou LID. A autorização pode ser feita após o cadastro."),async data=>{const phone=String(data.get("phone_number")).replace(/[^\d+]/g,"");await api("/users",{method:"POST",body:JSON.stringify({name:data.get("name"),phone_number:phone||null,lid:data.get("lid")||null})});},"Adicionar usuário");}
function groupEditor(){editor("Adicionar grupo",field(label("Nome do grupo","name"),input("name","Nome do grupo","",'required maxlength="255"'))+field(label("Identificador do grupo","group_jid"),input("group_jid","120363000000000000@g.us","",'required'),"Você também pode sincronizar os grupos da conta conectada."),async data=>{await api("/groups",{method:"POST",body:JSON.stringify(Object.fromEntries(data))});},"Adicionar grupo");}
async function agentEditor(id){const item=state.data.agents.find(row=>row.id===id);const current={openrouter_id:item.openrouter_id,name:item.model_name,unavailable:item.model_available===false};state.modelPicker={agentId:item.id,current};const unavailableWarning=current.unavailable?`<div class="model-alert" role="alert"><div class="model-alert-body">${icon("info")}<div><strong>Modelo atual indisponível no OpenRouter</strong><p>O modelo <span class="mono">${esc(item.openrouter_id)}</span> não aparece mais na API do OpenRouter e provavelmente foi removido. Escolha um novo modelo abaixo.</p></div></div></div>`:"";editor(agentName(item.name),`${unavailableWarning}<p class="form-info">Esta configuração é usada quando a conversa não tem uma exceção própria.</p>`+modelPickerMarkup("Modelo padrão",current)+checkbox("disable_system_prompt","Desativar envio do prompt","Envia apenas a mensagem do usuário e os anexos, sem as instruções do agente.",item.disable_system_prompt)+`<details class="prompt-toggle"><summary>Instruções do agente</summary>${field(label("Instruções","prompt"),`<textarea class="prompt-editor" name="prompt" id="prompt" spellcheck="false" maxlength="100000">${esc(item.prompt)}</textarea>`,"As alterações serão preservadas após reiniciar.")}</details>`,async data=>{const payload={};if(data.has("disable_system_prompt")!==Boolean(item.disable_system_prompt))payload.disable_system_prompt=data.has("disable_system_prompt");if(data.get("openrouter_id")&&data.get("openrouter_id")!==item.openrouter_id)payload.openrouter_id=data.get("openrouter_id");if(data.get("prompt")!==item.prompt)payload.prompt=data.get("prompt");if(Object.keys(payload).length)await api(`/agents/${id}`,{method:"PATCH",body:JSON.stringify(payload)});});await loadModelOptions(item.id,current);}
async function overrideEditor(item=null){if(!state.data.agents){state.data.agents=await api("/agents");}
 const kind=item?.group_id?"group":"user";const chosen=item?{id:item.group_id||item.user_id,name:item.group_name||item.user_name}:null;
 const picker=await directoryPicker(kind,"target_id",chosen);
 const initialAgentId=item?.agent_id||state.data.agents[0]?.id;
 const current=item?{openrouter_id:item.openrouter_id,name:item.model_name||item.openrouter_id,unavailable:item.model_available===false}:null;
 state.modelPicker={agentId:initialAgentId,current};
 const unavailableWarning=current?.unavailable?`<div class="model-alert" role="alert"><div class="model-alert-body">${icon("info")}<div><strong>Modelo atual indisponível no OpenRouter</strong><p>O modelo <span class="mono">${esc(item.openrouter_id)}</span> não aparece mais na API do OpenRouter e provavelmente foi removido. Escolha um novo modelo abaixo.</p></div></div></div>`:"";
 editor("Modelo por conversa",unavailableWarning+field(label("Agente","agent_id"),select("agent_id",state.data.agents.map(row=>({id:row.id,name:agentName(row.name)})),initialAgentId))+field(label("Aplicar a","scope"),select("scope",[{id:"user",name:"Usuário"},{id:"group",name:"Grupo"}],kind))+`<div id="target-picker">${picker}</div>`+modelPickerMarkup("Modelo",current),async data=>{await api("/overrides",{method:"POST",body:JSON.stringify({agent_id:Number(data.get("agent_id")),openrouter_id:data.get("openrouter_id"),user_id:data.get("scope")==="user"?Number(data.get("target_id")):null,group_id:data.get("scope")==="group"?Number(data.get("target_id")):null})});});
 // Editing changes the same agent/scope; prevent accidentally leaving the old rule active.
 if(item){$("#scope").disabled=true;$("#agent_id").disabled=true;$("#target_id").disabled=true;$(".picker-search",$("#target-picker")).disabled=true;const originalSave=state.editor;state.editor=data=>{data.set("scope",kind);data.set("agent_id",item.agent_id);data.set("target_id",chosen.id);return originalSave(data);};}
 await loadModelOptions(initialAgentId,current);
}
async function blacklistEditor(item=null){const chosen=item?{id:item.user_id,name:item.name,src_id:item.src_id}:null;const picker=await directoryPicker("user","user_id",chosen);const catalog=state.data.catalog||[];
 editor(item?"Editar bloqueio":"Bloquear usuário",picker+checkbox("all_features","Bloquear todos os recursos","Desmarque para escolher apenas alguns recursos.",!item?.features?.length)+`<div id="feature-options" class="feature-grid" ${!item?.features?.length?"hidden":""}>${catalog.map(command=>`<div class="feature-option"><input type="checkbox" name="features" id="feature-${esc(command.id)}" value="${esc(command.id)}" ${item?.features?.includes(command.id)?"checked":""}><label for="feature-${esc(command.id)}">${esc(command.id==="interaction"?"Conversas":command.id==="mcp"?"Consultas MCP":"!"+command.id)}</label></div>`).join("")}</div>`,async data=>{const features=data.has("all_features")?[]:data.getAll("features");if(!data.has("all_features")&&!features.length)throw new Error("Selecione ao menos um recurso ou marque o bloqueio completo.");await api("/blacklist",{method:"PUT",body:JSON.stringify({user_id:Number(data.get("user_id")),features})});});
 if(item){$("#user_id").disabled=true;$(".picker-search").disabled=true;const save=state.editor;state.editor=data=>{data.set("user_id",item.user_id);return save(data);};}
}
async function commandEditor(item=null){const scope=item?.user_id&&item?.group_id?"both":item?.user_id?"user":item?.group_id?"group":"global";
 const options=state.data.catalog.map(row=>({id:row.id,name:row.id==="interaction"?"Conversas":row.id==="mcp"?"Consultas MCP":"!"+row.id}));
 editor(item?"Editar restrição":"Nova restrição",field(label("Comando","command"),select("command",options,item?.command))+field(label("Aplicar a","scope"),select("scope",[{id:"global",name:"Todos os usuários e grupos"},{id:"user",name:"Um usuário"},{id:"group",name:"Um grupo"},{id:"both",name:"Um usuário em um grupo"}],scope))+`<div id="command-targets">${loading}</div>`+field(label("Bloquear até (opcional)","disabled_until"),input("disabled_until","",item?.disabled_until?localDate(item.disabled_until):"",'type="datetime-local"'),"Sem data, a restrição permanece até ser removida.")+field(label("Mensagem exibida ao usuário","message"),`<textarea id="message" name="message" rows="3" required maxlength="1000">${esc(item?.message||"Este comando está temporariamente desativado.")}</textarea>`),async data=>{const scope=data.get("scope");const until=data.get("disabled_until");await api(item?`/commands/${item.id}`:"/commands",{method:item?"PUT":"POST",body:JSON.stringify({command:data.get("command"),user_id:["user","both"].includes(scope)?Number(data.get("user_id")):null,group_id:["group","both"].includes(scope)?Number(data.get("group_id")):null,message:data.get("message"),disabled_until:until?new Date(until).toISOString():null})});});
 await commandTargets(scope,item);
}
function localDate(value){const date=new Date(value);return new Date(date.getTime()-date.getTimezoneOffset()*60000).toISOString().slice(0,16);}
async function commandTargets(scope,item=null){let html="";if(["user","both"].includes(scope))html+=await directoryPicker("user","user_id",item?.user_id?{id:item.user_id,name:item.user_name}:null);if(["group","both"].includes(scope))html+=await directoryPicker("group","group_id",item?.group_id?{id:item.group_id,name:item.group_name}:null);if($("#command-targets"))$("#command-targets").innerHTML=html;}
let searchTimer, pickerTimer, modelSearchTimer;
document.addEventListener("input",event=>{
 if(event.target.id==="ban-search"){clearTimeout(searchTimer);state.q=event.target.value;state.offset=0;searchTimer=setTimeout(loadBans,250);}
 if(event.target.id==="directory-search"){clearTimeout(searchTimer);state.q=event.target.value;state.offset=0;searchTimer=setTimeout(()=>loadDirectory().catch(error=>toast(message(error))),250);}
 if(event.target.id==="model_search"&&state.modelPicker){const query=event.target.value;clearTimeout(modelSearchTimer);modelSearchTimer=setTimeout(()=>loadModelOptions(state.modelPicker.agentId,state.modelPicker.current,{q:query}),250);}
 if(event.target.dataset.picker){const {picker,kind}=event.target.dataset;const query=event.target.value;clearTimeout(pickerTimer);pickerTimer=setTimeout(async()=>{try{const result=await api(`/directory/${kind}?q=${encodeURIComponent(query)}&limit=30`);const target=$("#"+picker);if(!target)return;target.innerHTML=`<option value="">Selecione…</option>`+result.items.map(item=>`<option value="${item.id}">${esc(item.name||"Sem nome")} · ${esc(item.phone_number||item.src_id||"#"+item.id)}</option>`).join("");}catch(error){toast(message(error));}},250);}
});
document.addEventListener("change",async event=>{try{
 if(event.target.id==="agent_id"&&$("#openrouter_id")&&state.modelPicker){state.modelPicker.agentId=Number(event.target.value);if($("#model_search"))$("#model_search").value="";await loadModelOptions(state.modelPicker.agentId,state.modelPicker.current);}
 if(event.target.id==="usage-days"){state.usageDays=Number(event.target.value)||30;await loadUsage();}
 if(event.target.id==="usage-group"){state.usageGroup=event.target.value;await loadUsage();}
 if(event.target.id==="usage-user"){state.usageUser=event.target.value;await loadUsage();}
 if(event.target.id==="usage-agent"){state.usageAgent=event.target.value;await loadUsage();}
 if(event.target.id==="ban-view"){state.banView=event.target.value;state.offset=0;await loadBans();}
 if(event.target.id==="sync-history"){$("#history-options").hidden=!event.target.checked;}
 if(event.target.id==="sync-period"){$("#sync-dates").hidden=event.target.value!=="custom";}
 if(event.target.id==="all_features")$("#feature-options").hidden=event.target.checked;
 if(event.target.id==="scope"){if($("#command-targets"))await commandTargets(event.target.value);else if($("#mcp-targets"))$("#mcp-targets").innerHTML=event.target.value==="global"?"":await directoryPicker(event.target.value,"target_id");else if($("#target-picker"))$("#target-picker").innerHTML=await directoryPicker(event.target.value,"target_id");}
 }catch(error){toast(message(error));}});
document.addEventListener("click",async event=>{const node=event.target.closest("[data-action]");if(!node||node.disabled)return;const action=node.dataset.action,id=Number(node.dataset.id);node.disabled=true;try{
 switch(action){
 case "refresh-bans":await loadBans();break;
 case "bans-prev":state.offset=Math.max(0,state.offset-30);await loadBans();break;
 case "bans-next":state.offset+=30;await loadBans();break;
 case "cancel-ban-poll":confirmAction("Cancelar votação?","Os votos desta enquete não serão apurados e ela não aplicará um banimento. A enquete continuará visível no WhatsApp.",async()=>{await api(`/bans/${id}/cancel`,{method:"POST"});state.offset=0;},"Cancelar votação");break;
 case "revoke-ban":confirmAction("Encerrar banimento?","Este período de banimento será encerrado. Se houver outros bans ativos para o mesmo membro neste grupo, encerre-os também para liberar as mensagens. As mensagens já excluídas não são recuperadas.",async()=>{await api(`/bans/${id}/revoke`,{method:"POST"});state.offset=0;},"Encerrar ban");break;
 case "retry":await loadPage();break;
 case "refresh-connection":await refreshConnection();break;
 case "start-connection":await api("/connection/start",{method:"POST"});await refreshConnection();break;
 case "refresh-qr":await fetchQr();break;
 case "code-mode":state.mode="code";renderConnection();break;
 case "qr-mode":state.mode="qr";renderConnection();await refreshConnection();break;
 case "copy-code":await navigator.clipboard.writeText(state.code);toast("Código copiado.");break;
 case "new-user":userEditor();break;
 case "new-group":groupEditor();break;
 case "sync-groups":{const result=await api("/groups/sync",{method:"POST"});await loadDirectory();toast(`${result.imported} grupos sincronizados.`);break;}
 case "edit-access":await accessEditor(id);break;
 case "prev-page":state.offset=Math.max(0,state.offset-30);await loadDirectory();break;
 case "next-page":state.offset+=30;await loadDirectory();break;
 case "refresh-models":if(state.modelPicker)await loadModelOptions(state.modelPicker.agentId,state.modelPicker.current,{q:$("#model_search")?.value||"",refresh:true});break;
 case "refresh-usage":await loadUsage();break;
 case "go-agents-alert":{const hasAgents=state.unavailableModels.agents.length>0;state.tab=hasAgents?"defaults":"overrides";location.hash="#agents";break;}
 case "new-mcp":await mcpEditor();break;
 case "edit-mcp":await mcpEditor(id);break;
 case "sync-mcp":try{const result=await api(`/mcps/${id}/sync`,{method:"POST"});toast(`MCP conectado: ${result.tools.length} ferramentas encontradas.`);}finally{await loadPage();}break;
 case "delete-mcp":confirmAction("Remover MCP?","O Gork deixará de usar este servidor. O histórico de chamadas será mantido.",()=>api(`/mcps/${id}`,{method:"DELETE"}),"Remover MCP");break;
 case "edit-agent":await agentEditor(id);break;
 case "reset-agent":confirmAction("Restaurar configuração original?","O modelo e as instruções deste agente voltarão ao padrão definido no projeto. As exceções por conversa serão mantidas.",()=>api(`/agents/${id}/reset`,{method:"POST"}),"Restaurar padrão");break;
 case "agent-tab":state.tab=node.dataset.tab;renderAgents();break;
 case "new-override":await overrideEditor();break;
 case "edit-override":await overrideEditor(state.data.overrides.find(item=>item.id===id));break;
 case "delete-override":confirmAction("Usar o modelo padrão?","Esta conversa voltará a usar o modelo padrão do agente.",()=>api(`/overrides/${id}`,{method:"DELETE"}),"Usar padrão");break;
 case "new-blacklist":await blacklistEditor();break;
 case "edit-blacklist":await blacklistEditor(state.data.entries.find(item=>item.user_id===id));break;
 case "delete-blacklist":confirmAction("Desbloquear usuário?","O bloqueio de blacklist será removido. As regras de whitelist e de comandos continuam valendo.",()=>api(`/blacklist/${id}`,{method:"DELETE"}),"Desbloquear");break;
 case "new-command":await commandEditor();break;
 case "edit-command":await commandEditor(state.data.rules.find(item=>item.id===id));break;
 case "delete-command":confirmAction("Remover restrição?","Esta regra deixará de bloquear o comando. Outras restrições existentes serão mantidas.",()=>api(`/commands/${id}`,{method:"DELETE"}),"Remover restrição");break;
 }
 }catch(error){toast(message(error));}finally{if(node.isConnected&&!(action==="start-connection"&&state.connection?.status==="WORKING"))node.disabled=false;}});
window.addEventListener("hashchange",navigate);
document.addEventListener("mouseover",event=>{const bar=event.target.closest?.("[data-chart-info]");if(!bar)return;const readout=$("#daily-chart-readout");if(readout&&bar.closest(".card")?.contains(readout))readout.innerHTML=`<strong>${esc(bar.dataset.chartInfo)}</strong>`;});
document.addEventListener("focusin",event=>{const bar=event.target.closest?.("[data-chart-info]");if(!bar)return;const readout=$("#daily-chart-readout");if(readout&&bar.closest(".card")?.contains(readout))readout.innerHTML=`<strong>${esc(bar.dataset.chartInfo)}</strong>`;});
window.addEventListener("pagehide",()=>{stopPolling();clearQr();});
boot();

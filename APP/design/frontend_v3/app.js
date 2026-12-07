const $ = (s, r=document) => r.querySelector(s);
const $$ = (s, r=document) => [...r.querySelectorAll(s)];
let tasks = [
  {id:1,title:"Finalizar relatório financeiro",due:"Hoje",done:false},
  {id:2,title:"Revisar apresentação",due:"Hoje",done:false},
  {id:3,title:"Comprar mantimentos",due:"Amanhã",done:false},
  {id:4,title:"Organizar arquivos do projeto",due:"06/12",done:true}
];
let activeFilter="all", dialogMode="task";
const pages={home:"homePage",chat:"chatPage",tasks:"tasksPage",kanban:"kanbanPage",calendar:"calendarPage",memory:"memoryPage"};
function toast(msg){const t=$("#toast");t.textContent=msg;t.classList.add("show");setTimeout(()=>t.classList.remove("show"),2400)}
function navigate(page){if(!pages[page])return;Object.entries(pages).forEach(([k,id])=>$("#"+id).hidden=k!==page);$$(".rail-btn[data-page]").forEach(b=>b.classList.toggle("active",b.dataset.page===page));window.scrollTo({top:0,behavior:"smooth"})}
function renderTasks(){const side=$("#sideTaskList"),full=$("#fullTaskList");const visible=tasks.filter(t=>activeFilter==="all"||(activeFilter==="open"&&!t.done)||(activeFilter==="done"&&t.done));const row=t=>`<div class="task-row ${t.done?"completed":""}"><button class="check-btn ${t.done?"checked":""}" data-check="${t.id}" aria-label="Alternar tarefa">${t.done?"✓":""}</button><span class="task-name">${escapeHtml(t.title)}</span><span class="due ${t.due==="Hoje"?"today":""}">${escapeHtml(t.due)}</span></div>`;side.innerHTML=tasks.slice(0,4).map(row).join("");full.innerHTML=visible.map(row).join("")||'<p class="muted">Nenhuma tarefa nesta visualização.</p>';$("#topPending").textContent=tasks.filter(t=>!t.done).length;$("#taskCount").textContent=`${visible.length} tarefa(s)`}
function escapeHtml(s){return s.replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]))}
function openTaskDialog(mode="task"){dialogMode=mode;$("#dialogTitle").textContent=mode==="task"?"Nova tarefa":"Novo compromisso";$("#dialogInput").placeholder=mode==="task"?"O que precisa ser feito?":"Nome do compromisso";$("#dialogInput").value="";$("#quickDialog").showModal();setTimeout(()=>$("#dialogInput").focus(),50)}
function saveDialog(e){if(e.submitter?.value==="cancel")return;e.preventDefault();const val=$("#dialogInput").value.trim();if(!val)return;if(dialogMode==="task"){tasks.unshift({id:Date.now(),title:val,due:"Hoje",done:false});renderTasks();toast("Tarefa adicionada à lista.")}else toast("Evento criado na prévia local.");$("#quickDialog").close()}
$$("[data-page]").forEach(b=>b.addEventListener("click",()=>navigate(b.dataset.page)));
$("#sideTaskList").addEventListener("click",toggleTask);$("#fullTaskList").addEventListener("click",toggleTask);
function toggleTask(e){const b=e.target.closest("[data-check]");if(!b)return;const t=tasks.find(x=>x.id===Number(b.dataset.check));if(t){t.done=!t.done;renderTasks()}}
$("#addTask").onclick=$("#quickAddTask").onclick=()=>openTaskDialog("task");$("#addEvent").onclick=$("#quickAddEvent").onclick=()=>openTaskDialog("event");$("#quickDialogForm").addEventListener("submit",saveDialog);
$$(".filter").forEach(b=>b.addEventListener("click",()=>{activeFilter=b.dataset.filter;$$(".filter").forEach(x=>x.classList.toggle("active",x===b));renderTasks()}));
$("#chatForm").addEventListener("submit",e=>{e.preventDefault();const val=$("#chatInput").value.trim();if(!val)return;$("#conversationPreview").hidden=false;$("#userMessage").textContent=val;$("#replyText").textContent="Recebi sua solicitação. Esta é uma prévia visual: a conexão com o motor Python/Secretário ainda precisa ser implementada.";$("#chatInput").value="";toast("Mensagem exibida na prévia local.")});
$$("[data-prompt]").forEach(b=>b.addEventListener("click",()=>{$("#chatInput").value=b.dataset.prompt;$("#chatInput").focus()}));
$("#moreSuggestions").onclick=()=>toast("Mais sugestões poderão ser configuradas pelo usuário.");
$("#moodOpen").onclick=$("#moodQuick").onclick=()=>$("#moodDialog").showModal();
$$("[data-mood]").forEach(b=>b.addEventListener("click",()=>{const mood=b.dataset.mood;$("#moodFace").textContent=b.dataset.face;$("#moodLabel").textContent=mood;$("#moodDescription").textContent="Check-in registrado nesta sessão.";$("#moodTop").textContent=mood;$("#moodDialog").close();toast("Check-in atualizado.")}));
function toggleTheme(){document.body.classList.toggle("light");toast(document.body.classList.contains("light")?"Tema claro ativado.":"Tema escuro ativado.")}
$("#themeToggle").onclick=$("#topTheme").onclick=toggleTheme;
$("#contextNext").onclick=()=>{const chips=$$(".context-chip");const c=chips.shift();$(".context-strip").insertBefore(c,$("#contextNext"));toast("Indicadores reorganizados.")};
$("#notifications").onclick=()=>toast("Você não tem novas notificações nesta prévia.");
$("#agentsDetails").onclick=()=>toast("O monitoramento real dos agentes será conectado ao backend.");
$("#attachBtn").onclick=()=>toast("Anexos serão habilitados na integração com o motor.");
$("#voiceBtn").onclick=()=>toast("Entrada por voz ainda não conectada.");
$("#addKanban").onclick=()=>toast("A criação de cartões será conectada ao gerenciador de projetos.");
$("#newChat").onclick=()=>{navigate("home");$("#conversationPreview").hidden=true;$("#chatInput").focus()};
$("#globalSearch").addEventListener("keydown",e=>{if(e.key==="Enter"){const q=e.target.value.toLowerCase();const hit=tasks.find(t=>t.title.toLowerCase().includes(q));if(hit){navigate("tasks");toast("Tarefa encontrada.")}else toast("Nenhum resultado nesta prévia.")}});
$("#datePill").onclick=()=>navigate("calendar");
renderTasks();

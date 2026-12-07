// Painel do Maestro (etapa 4): só leitura. Todo texto entra com textContent (nunca como HTML): o painel mostra
// resumos de e-mails e de mensagens encaminhadas, que são texto de terceiros.
"use strict";

const CHAVE = "painel_senha";
const INTERVALO_MS = 5000;
let senha = null;
let vistos = null; // ids que já estavam esperando você (para avisar só o que é novo)

function pegarSenha() {
  const m = /^#t=([A-Za-z0-9_-]{20,})$/.exec(location.hash || "");
  if (m) {
    try { sessionStorage.setItem(CHAVE, m[1]); } catch (e) { /* sem armazenamento: fica só na memória */ }
    history.replaceState(null, "", "/"); // tira a senha da barra de endereço
    return m[1];
  }
  try { return sessionStorage.getItem(CHAVE); } catch (e) { return null; }
}

function el(tag, classe, texto) {
  const n = document.createElement(tag);
  if (classe) n.className = classe;
  if (texto !== undefined && texto !== null) n.textContent = String(texto);
  return n;
}

function hora(iso) {
  if (!iso) return "";
  const d = new Date(iso);
  if (isNaN(d)) return iso;
  return d.toLocaleString("pt-BR", { day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit" });
}

function cartao(c, tipoCartao) {
  const classe = tipoCartao || (c.status === "failed" ? "falha" : c.status === "completed" ? "feito" : "andando");
  const box = el("article", "cartao " + classe);
  const l1 = el("div", "linha1");
  l1.append(el("span", "titulo", c.tipo + " · " + c.situacao), el("span", "meta", c.id + " · " + hora(c.atualizado || c.criado)));
  box.append(l1);
  if (c.resumo) box.append(el("p", "resumo", c.resumo));
  if (c.motivo) box.append(el("p", "motivo", "Por que pede o seu OK: " + c.motivo));
  if (c.mensagem) {
    const det = el("details");
    det.append(el("summary", null, "ver o resultado"), el("div", "mensagem", c.mensagem));
    box.append(det);
  }
  return box;
}

function preencher(id, itens, fazer, vazio) {
  const alvo = document.getElementById(id);
  const novos = itens.length ? itens.map(fazer) : [el("p", "vazio", vazio)];
  alvo.replaceChildren(...novos);
}

function mostrarErro(texto) {
  const e = document.getElementById("erro");
  if (texto) { e.textContent = texto; e.hidden = false; } else { e.hidden = true; }
}

function avisarNovos(esperando) {
  const ids = new Set(esperando.map((c) => c.id));
  if (vistos !== null) {
    const novos = esperando.filter((c) => !vistos.has(c.id));
    if (novos.length && "Notification" in window && Notification.permission === "granted") {
      for (const c of novos) {
        new Notification("Maestro: preciso do seu OK", { body: c.tipo + " — " + (c.motivo || c.resumo || c.id), tag: c.id });
      }
    }
  }
  vistos = ids;
}

function desenhar(d) {
  const luz = document.getElementById("luz");
  const vivo = d.motor && d.motor.vivo;
  luz.className = "luz " + (vivo ? "ok" : "mal");
  const batida = d.motor && d.motor.batida_ha_s !== null ? "último sinal há " + d.motor.batida_ha_s + " s" : "sem sinal de vida";
  document.getElementById("saude").textContent = (vivo ? "Motor funcionando" : "Motor PARADO ou sem sinal") + " · " + batida;
  document.getElementById("hora").textContent = "atualizado " + hora(d.gerado_em);

  const cont = d.contagem || {};
  document.getElementById("n-esperando").textContent = d.esperando.length;
  document.getElementById("n-andamento").textContent = d.andamento.length;
  document.getElementById("n-feitos").textContent = cont.completed || 0;
  document.getElementById("n-falhas").textContent = cont.failed || 0;
  document.title = (d.esperando.length ? "(" + d.esperando.length + ") " : "") + "Painel do Maestro";

  preencher("esperando", d.esperando, (c) => cartao(c, "esperando"), "Nada esperando você.");
  const agora = d.agora || { pedidos: d.andamento || [], passos: [] };
  preencher("agora", agora.pedidos, (c) => cartao(c, "andando"), "Nada rodando agora.");
  preencher("passos", agora.passos || [], (p) => {
    const linha = el("div", "passo");
    linha.append(el("span", "meta", hora(p.em)), el("span", null, (p.titulo ? p.titulo + " — " : "") + p.texto));
    return linha;
  }, "");
  preencher("conversa", d.conversa || [], (m) => {
    const fala = el("div", "fala " + (m.de === "voce" ? "voce" : "maestro"));
    fala.append(el("span", "meta", (m.de === "voce" ? "Você" : "Maestro") + " · " + m.via + " · " + hora(m.quando)),
      el("span", null, m.texto));
    return fala;
  }, "Nenhuma conversa ainda.");
  preencher("feito", d.feito || d.recentes || [], (c) => {
    const box = cartao(c);
    const prova = c.conferido ? "✔ conferido: " + c.prova : (c.erro ? "✖ " + c.erro : "sem prova");
    box.append(el("p", "prova", prova));
    return box;
  }, "Nenhum pedido ainda.");
  const ap = d.aprendido || { triagem: [], fatos: [] };
  const itensAp = ap.fatos.map((f) => ({ t: f.fato, m: f.data + " · " + f.pedido }))
    .concat(ap.triagem.map((t) => ({ t: "«" + t.comeco + "…» vai direto para o " + t.vai_para, m: "triagem" })));
  preencher("aprendido", itensAp, (a) => {
    const box = el("article", "cartao");
    const l1 = el("div", "linha1");
    l1.append(el("span", null, a.t), el("span", "meta", a.m));
    box.append(l1);
    return box;
  }, "Nada aprendido ainda.");
  const s = d.saude || { itens: [], modulos: [] };
  preencher("saude-itens", s.itens, (i) => {
    const box = el("div", "item" + (i.ok ? "" : " mal"));
    box.append(el("strong", null, (i.ok ? "✔ " : "✖ ") + i.nome), el("small", null, i.texto));
    return box;
  }, "");
  document.getElementById("modulos").textContent = "Módulos ligados: " + (s.modulos.join(", ") || "nenhum") +
    (s.acesso_ao_pc === false ? " · acesso ao PC desligado nesta instalação" : "");
  preencher("porteiro", d.porteiro || [], (p) => {
    const box = el("article", "cartao falha");
    const l1 = el("div", "linha1");
    l1.append(el("span", "titulo", "Barrado: " + p.motivo), el("span", "meta", p.pedido + " · " + hora(p.quando)));
    box.append(l1, el("p", "resumo", p.alvo));
    return box;
  }, "Nada barrado recentemente.");
  const an = d.anomalias || [];
  document.getElementById("sec-anomalias").hidden = an.length === 0;
  preencher("anomalias", an, (a) => el("article", "cartao falha", a), "");
  avisarNovos(d.esperando);
}

async function atualizar() {
  if (!senha) {
    mostrarErro("Abra o painel pelo atalho do Maestro (scripts/painel.ps1). Sem a senha de sessão, ele não mostra nada.");
    return;
  }
  try {
    const r = await fetch("/api/estado", { headers: { Authorization: "Bearer " + senha }, cache: "no-store" });
    if (r.status === 401) {
      mostrarErro("A senha do painel mudou (o painel foi religado). Feche esta janela e abra de novo pelo atalho.");
      return;
    }
    if (!r.ok) throw new Error("HTTP " + r.status);
    desenhar(await r.json());
    mostrarErro("");
  } catch (e) {
    mostrarErro("Não consegui falar com o painel (" + e.message + "). Ele pode ter sido desligado.");
    document.getElementById("luz").className = "luz mal";
  }
}

function prepararAvisos() {
  const b = document.getElementById("avisos");
  if (!("Notification" in window) || Notification.permission !== "default") return;
  b.hidden = false;
  b.addEventListener("click", async () => {
    try { await Notification.requestPermission(); } finally { b.hidden = true; }
  });
}

senha = pegarSenha();
prepararAvisos();
atualizar();
setInterval(atualizar, INTERVALO_MS);

// OrquestrIA na web: a mesma conversa do app, no navegador. Fala com este servidor (/v1) e com o login do Supabase.
// Sem segredo aqui: a chave do Supabase que vem de /web/config é a PÚBLICA (anon). A senha vai só para o Supabase.
'use strict';
const FINAIS = ['completed', 'failed', 'interrupted'];
const NOMES = {received: 'recebido', classified: 'entendido', planned: 'planejado', awaiting_approval: 'esperando o seu OK',
  queued: 'na fila', running: 'trabalhando', verifying: 'conferindo', completed: 'pronto', failed: 'falhou', interrupted: 'interrompido'};
const MAX_HISTORICO = 200;
let cfg = null, sessao = null, eu = null, hist = [], acomp = [], abaAtual = 'entrar';
const $ = s => document.querySelector(s);
const esc = t => String(t ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
const linkSeguro = u => /^https:\/\//i.test(String(u || '')) ? String(u) : '';

// ---------------------------------------------------------------- sessão (login do Supabase)
function guarda() { return localStorage.getItem('orq_sessao') ? localStorage : sessionStorage; }
function lerSessao() {
  try { return JSON.parse(localStorage.getItem('orq_sessao') || sessionStorage.getItem('orq_sessao') || 'null'); } catch (e) { return null; }
}
function gravarSessao(s, manter) {
  localStorage.removeItem('orq_sessao'); sessionStorage.removeItem('orq_sessao');
  (manter ? localStorage : sessionStorage).setItem('orq_sessao', JSON.stringify(s));
}
async function pedirToken(tipo, corpo) {
  const r = await fetch(cfg.supabase + '/auth/v1/token?grant_type=' + tipo, {
    method: 'POST', headers: {'apikey': cfg.chave_publica, 'Content-Type': 'application/json'}, body: JSON.stringify(corpo)});
  const d = await r.json().catch(() => ({}));
  if (!r.ok || !d.access_token) {
    const msg = d.error_description || d.msg || d.error || ('o login respondeu ' + r.status);
    throw new Error(/invalid login/i.test(msg) ? 'E-mail ou senha não conferem.' : msg);
  }
  return {access: d.access_token, refresh: d.refresh_token, email: (d.user && d.user.email) || corpo.email || ''};
}
async function renovar() {
  if (!sessao || !sessao.refresh) return false;
  const manter = guarda() === localStorage;
  try { const n = await pedirToken('refresh_token', {refresh_token: sessao.refresh}); n.email = n.email || sessao.email;
    sessao = n; gravarSessao(sessao, manter); return true; } catch (e) { return false; }
}

// ---------------------------------------------------------------- chamadas ao servidor
async function api(metodo, caminho, corpo, chaveIdem, repetiu) {
  if (!sessao) { mostrarEntrar(''); return {status: 0, erro: 'Entre de novo.'}; }
  const cab = {'Authorization': 'Bearer ' + sessao.access};
  if (corpo !== undefined) cab['Content-Type'] = 'application/json';
  if (chaveIdem) cab['Idempotency-Key'] = chaveIdem;
  let r;
  try { r = await fetch(caminho, {method: metodo, headers: cab, body: corpo !== undefined ? JSON.stringify(corpo) : undefined}); }
  catch (e) { return {status: 0, erro: 'Sem conexão com o servidor.'}; }
  const dados = await r.json().catch(() => null);
  if (r.status === 401 && !repetiu) {
    if (await renovar()) return api(metodo, caminho, corpo, chaveIdem, true);
    sair(false); mostrarEntrar('Sua sessão venceu. Entre de novo.'); return {status: 401, erro: 'Entre de novo.'};
  }
  return {status: r.status, dados, erro: dados && dados.erro};
}
function erroDe(r) { return r.erro || ('o servidor respondeu ' + r.status); }

// ---------------------------------------------------------------- telas
function mostrar(aba) {
  abaAtual = aba;
  for (const s of ['entrar', 'conversa', 'aprovacoes', 'saude']) $('#' + s).classList.toggle('oculto', s !== aba);
  document.querySelectorAll('.aba').forEach(b => b.classList.toggle('on', b.dataset.aba === aba));
  if (aba === 'aprovacoes') carregarAprov();
  if (aba === 'saude') carregarSaude();
  if (aba === 'conversa') $('#texto').focus();
}
function mostrarEntrar(e) {
  document.querySelectorAll('.aba').forEach(b => b.classList.add('oculto'));
  $('#sair').classList.add('oculto'); $('#quem').textContent = '';
  mostrar('entrar'); $('#eEntrar').textContent = e || '';
}
document.querySelectorAll('.aba').forEach(b => b.onclick = () => mostrar(b.dataset.aba));

// ---------------------------------------------------------------- histórico da conversa (fica só neste navegador)
function chaveHist() { return 'orq_hist_' + (eu ? eu.usuario_id : 'x'); }
function lerHist() { try { return JSON.parse(guarda().getItem(chaveHist()) || '[]'); } catch (e) { return []; } }
function salvar() { hist = hist.slice(-MAX_HISTORICO); guarda().setItem(chaveHist(), JSON.stringify(hist)); }
function salvarAcomp() { sessionStorage.setItem('orq_acomp', JSON.stringify(acomp)); }

// ---------------------------------------------------------------- conversa
function entregasHtml(lista) {
  return lista.filter(e => linkSeguro(e.link)).map(e =>
    `📎 <a href="${esc(linkSeguro(e.link))}" target="_blank" rel="noopener noreferrer">${esc(e.nome)}</a>`).join('<br>');
}
function bolha(i) {
  const d = document.createElement('div'); d.className = 'm ' + (i.de === 'eu' ? 'eu' : 'ele');
  let h = esc(i.texto);
  if (i.ok) h += `<div class="linha" style="margin-top:8px"><button class="ok" data-rid="${esc(i.rid)}" data-sim="1">Aprovar</button>` +
    `<button class="no" data-rid="${esc(i.rid)}" data-sim="0">Recusar</button></div>`;
  if (i.entregas && i.entregas.length) h += '<div style="margin-top:6px">' + entregasHtml(i.entregas) + '</div>';
  h += `<small>${esc(i.hora || '')}</small>`; d.innerHTML = h; return d;
}
function desenhar() { const m = $('#msgs'); m.innerHTML = ''; hist.forEach(i => m.appendChild(bolha(i))); window.scrollTo(0, document.body.scrollHeight); }
function hora() { return new Date().toLocaleString('pt-BR', {day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit'}); }
$('#msgs').onclick = async ev => {
  const b = ev.target.closest('button[data-rid]'); if (!b) return;
  const sim = b.dataset.sim === '1';
  if (!sim && !confirm('Recusar este pedido?')) return;
  b.parentNode.querySelectorAll('button').forEach(x => x.disabled = true);
  const r = await decidir(b.dataset.rid, sim);
  const i = hist.find(x => x.rid === b.dataset.rid && x.ok);
  if (i && r.status === 200) { i.ok = false; i.texto += '\n(' + (sim ? 'aprovado' : 'recusado') + ')'; }
  desenhar(); salvar(); if (r.status === 200) acompanharConversa(b.dataset.rid);
};
async function enviar() {
  const t = $('#texto').value.trim(); if (!t) return;
  $('#texto').value = ''; $('#enviar').disabled = true;
  hist.push({de: 'eu', texto: t, hora: hora()});
  const resp = {de: 'ele', texto: '…', hora: hora()}; hist.push(resp); desenhar();
  const r = await api('POST', '/v1/mensagens', {texto: t}, crypto.randomUUID());
  $('#enviar').disabled = false;
  if (r.status !== 202) { resp.texto = 'Não deu certo: ' + erroDe(r); desenhar(); salvar(); return; }
  resp.rid = r.dados.request_id; salvar(); acompanharConversa(resp.rid);
}
async function acompanharConversa(rid) {
  for (let n = 0; n < 150; n++) {
    const r = await api('GET', '/v1/pedidos/' + encodeURIComponent(rid)); const p = r.dados || {};
    const i = [...hist].reverse().find(x => x.rid === rid && x.de === 'ele'); if (!i) return;
    if (r.status === 200 && (FINAIS.includes(p.status) || p.precisa_ok)) {
      i.texto = p.resultado || p.erro || (p.precisa_ok ? 'Preciso do seu OK: ' + (p.motivo_ok || 'confirmar') : 'Feito.');
      i.ok = !!p.precisa_ok; i.hora = hora();
      if (p.status === 'completed') { const e = await api('GET', '/v1/pedidos/' + encodeURIComponent(rid) + '/entregas'); if (e.status === 200) i.entregas = e.dados; }
      desenhar(); salvar(); contarAprov(); return;
    }
    if (r.status !== 200) { if (r.status !== 401) { i.texto = 'Não consegui acompanhar: ' + erroDe(r); desenhar(); salvar(); } return; }
    i.texto = '… (' + (NOMES[p.status] || p.status || 'esperando') + ')'; desenhar();
    await new Promise(ok => setTimeout(ok, n < 20 ? 1500 : 4000));
  }
}
$('#enviar').onclick = enviar;
$('#texto').onkeydown = e => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); enviar(); } };

// ---------------------------------------------------------------- aprovações
async function decidir(rid, sim) {
  const r = await api('POST', '/v1/pedidos/' + encodeURIComponent(rid) + '/' + (sim ? 'aprovar' : 'recusar'), {});
  if (r.status !== 200) alert('Não deu certo: ' + erroDe(r));
  else if (sim && !acomp.includes(rid)) { acomp.unshift(rid); acomp = acomp.slice(0, 15); salvarAcomp(); }
  contarAprov(); return r;
}
async function contarAprov() {
  const r = await api('GET', '/v1/pedidos?status=awaiting_approval&limite=50'); if (r.status !== 200) return [];
  const n = r.dados.length; $('#nAprov').innerHTML = n ? `<span class="n">${n}</span>` : '';
  document.title = (n ? `(${n}) ` : '') + 'OrquestrIA'; return r.dados;
}
function plano(p) {
  let h = '';
  if (p.plano) { h += `<p><b>${esc(p.plano.resumo)}</b></p>`;
    if (p.plano.passos && p.plano.passos.length) h += '<ol>' + p.plano.passos.map(x => `<li>${esc(typeof x === 'string' ? x : (x.texto || x.descricao || JSON.stringify(x)))}</li>`).join('') + '</ol>'; }
  if (p.cota) h += `<div class="cota">Deve usar ~${esc(p.cota.custo_pct)}% da cota${p.cota.cabe ? '' : ' (não cabe)'}</div>`;
  return h;
}
async function carregarAprov() {
  const lista = await contarAprov(); const el = $('#lAprov');
  if (!lista.length) el.innerHTML = '<p class="mut">Nada esperando o seu OK.</p>';
  else {
    el.innerHTML = '';
    for (const x of lista) {
      const d = await api('GET', '/v1/pedidos/' + encodeURIComponent(x.request_id)); const p = d.dados || x;
      const c = document.createElement('div'); c.className = 'card';
      c.innerHTML = `<div class="linha"><span class="tag">${esc(p.tipo)}</span><span class="mut">${esc(new Date(p.criado_em).toLocaleString('pt-BR'))}</span></div>` +
        `<p>${esc(p.motivo_ok || 'Pede o seu OK.')}</p>${plano(p)}<div class="linha"><button class="ok">Aprovar</button><button class="no">Recusar</button></div>`;
      c.querySelector('.ok').onclick = async () => { c.querySelectorAll('button').forEach(b => b.disabled = true); await decidir(p.request_id, true); carregarAprov(); };
      c.querySelector('.no').onclick = async () => { if (!confirm('Recusar este pedido?')) return; c.querySelectorAll('button').forEach(b => b.disabled = true); await decidir(p.request_id, false); carregarAprov(); };
      el.appendChild(c);
    }
  }
  carregarAcomp();
}
async function carregarAcomp() {
  const el = $('#lAcomp'); if (!acomp.length) { el.innerHTML = '<p class="mut">Nada por enquanto.</p>'; return; }
  el.innerHTML = '';
  for (const rid of acomp) {
    const r = await api('GET', '/v1/pedidos/' + encodeURIComponent(rid)); if (r.status !== 200) continue;
    const p = r.dados; const c = document.createElement('div'); c.className = 'card';
    let h = `<div class="linha"><span class="tag">${esc(p.tipo)}</span><b>${esc(NOMES[p.status] || p.status)}</b></div>${plano(p)}`;
    if (p.resultado) h += `<p style="white-space:pre-wrap">${esc(p.resultado)}</p>`;
    if (p.erro) h += `<p class="erro">${esc(p.erro)}</p>`;
    if (p.status === 'completed') { const e = await api('GET', '/v1/pedidos/' + encodeURIComponent(rid) + '/entregas');
      if (e.status === 200 && e.dados.length) h += '<p>' + entregasHtml(e.dados) + '</p><p class="mut">Os links valem 10 minutos; aperte Atualizar para gerar de novo.</p>'; }
    c.innerHTML = h; el.appendChild(c);
  }
}
$('#atualizar').onclick = carregarAprov;

// ---------------------------------------------------------------- saúde (só aparece para o administrador)
const SN = v => v ? '✅ ligado' : '⬜ desligado';
async function carregarSaude() {
  const el = $('#cSaude'); const r = await api('GET', '/v1/admin/saude');
  if (r.status === 403) { el.innerHTML = '<p>Só o administrador vê esta parte.</p>'; return; }
  if (r.status !== 200) { el.innerHTML = `<p class="erro">${esc(erroDe(r))}</p>`; return; }
  const s = r.dados;
  el.innerHTML = `<p><b>${esc(s.frase)}</b></p><p>IA (Gateway): ${SN(s.gateway)}<br>Pela assinatura: ${SN(s.assinatura)}<br>Pela API paga: ${SN(s.api_paga)}<br>` +
    `Maestro: ${SN(s.maestro)}<br>Memória: ${SN(s.memoria)}<br>Aviso no celular: ${SN(s.aviso_no_celular)}</p>` +
    (s.modelos && Object.keys(s.modelos).length ? '<p class="mut">Modelos: ' + Object.entries(s.modelos).map(([k, v]) => esc(k) + ' = ' + esc(v)).join(' · ') + '</p>' : '');
}
$('#testar').onclick = async () => {
  $('#testar').disabled = true; $('#rTeste').textContent = 'Testando… (pode levar até 1 minuto)';
  const r = await api('POST', '/v1/admin/testar_ia'); $('#testar').disabled = false;
  if (r.status !== 200) { $('#rTeste').textContent = 'Não deu certo: ' + erroDe(r); return; }
  const t = r.dados; $('#rTeste').textContent = t.ok ? `✅ O Haiku respondeu "${t.resposta}" em ${t.segundos} s (modelo ${t.modelo}).` : '❌ ' + t.frase;
};

// ---------------------------------------------------------------- entrar e sair
function sair(limparHist) {
  if (limparHist && eu) { localStorage.removeItem(chaveHist()); sessionStorage.removeItem(chaveHist()); }
  localStorage.removeItem('orq_sessao'); sessionStorage.removeItem('orq_sessao'); sessionStorage.removeItem('orq_acomp');
  sessao = null; eu = null; hist = []; acomp = [];
}
$('#sair').onclick = () => { if (!confirm('Sair? A conversa guardada neste navegador será apagada.')) return; sair(true); mostrarEntrar(''); };
$('#fEntrar').onsubmit = async e => {
  e.preventDefault(); const f = e.target; $('#eEntrar').textContent = 'Entrando…'; $('#bEntrar').disabled = true;
  try { sessao = await pedirToken('password', {email: f.email.value.trim(), password: f.senha.value});
    gravarSessao(sessao, f.manter.checked); f.senha.value = ''; await iniciar(); }
  catch (erro) { $('#eEntrar').textContent = erro.message || 'Não deu para entrar.'; }
  finally { $('#bEntrar').disabled = false; }
};
async function iniciar() {
  if (!cfg) {
    try { const r = await fetch('/web/config'); cfg = await r.json(); }
    catch (e) { mostrarEntrar('O servidor não respondeu. Tente de novo em instantes.'); return; }
  }
  sessao = lerSessao(); if (!sessao) { mostrarEntrar(''); return; }
  const r = await api('GET', '/v1/eu'); if (r.status !== 200) { if (r.status !== 401) mostrarEntrar('Não deu para entrar: ' + erroDe(r)); return; }
  eu = r.dados; $('#quem').textContent = sessao.email || '';
  document.querySelectorAll('.aba').forEach(b => b.classList.toggle('oculto', b.id === 'abaSaude' && !eu.admin));
  $('#sair').classList.remove('oculto');
  hist = lerHist(); try { acomp = JSON.parse(sessionStorage.getItem('orq_acomp') || '[]'); } catch (e) { acomp = []; }
  desenhar(); mostrar('conversa'); contarAprov();
  hist.filter(i => i.rid && i.de === 'ele' && String(i.texto).startsWith('…')).forEach(i => acompanharConversa(i.rid));
}
setInterval(() => { if (abaAtual !== 'entrar' && sessao) contarAprov(); }, 20000);
iniciar();

// Aprendizado da noite (05/12/2026): a tela "O que aprendi". O app só mostra e manda a decisão da pessoa; quem
// aprende, confere e aplica é o servidor.
// - Sugestões novas (atalho ou iniciativa): Aprovar / Agora não.
// - Iniciativas ligadas: o Secretário faz sozinho no horário; "Parar" desliga.
// - Atalhos: frases que já saem sem IA; "Desfazer" tira.
// - O jeito que entendi você (perfil): "Esquecer" apaga na hora.
// - Só o administrador: lições do Maestro, que valem para todos, esperando o OK.
import 'dart:async';

import 'package:material_ui/material_ui.dart';

import 'cliente_v1.dart';
import 'modelos_v1.dart';

const fraseDesligado = 'O aprendizado ainda não está ligado no servidor.';

String _frase(Object e) {
  if (e is ErroApiV1) return e.codigo == 'aprendizado_indisponivel' ? fraseDesligado : e.frase;
  return 'Algo deu errado. Tente de novo.';
}

/// Abre a tela "O que aprendi" por cima da atual.
void abrirAprendizado(BuildContext context, ClienteApiV1 api) {
  unawaited(Navigator.of(context).push(MaterialPageRoute<void>(
      builder: (_) => Scaffold(appBar: AppBar(title: const Text('O que aprendi')), body: AprendizadoV1(api: api)))));
}

class AprendizadoV1 extends StatefulWidget {
  const AprendizadoV1({super.key, required this.api});

  final ClienteApiV1 api;

  @override
  State<AprendizadoV1> createState() => _AprendizadoV1State();
}

class _AprendizadoV1State extends State<AprendizadoV1> {
  List<Sugestao> _novas = const [];
  List<Sugestao> _ligadas = const [];
  List<Atalho> _atalhos = const [];
  List<Licao> _licoes = const [];
  String? _perfil;
  bool _admin = false;
  bool _carregando = true;
  String _erro = '';
  String _aviso = '';

  @override
  void initState() {
    super.initState();
    unawaited(_carregar());
  }

  Future<void> _carregar() async {
    try {
      final novas = await widget.api.sugestoes();
      final aprovadas = await widget.api.sugestoes(situacao: 'aprovada');
      final atalhos = await widget.api.atalhos();
      final perfil = await widget.api.perfilAprendido();
      var admin = false;
      var licoes = const <Licao>[];
      try {
        admin = (await widget.api.eu()).admin;
        if (admin) licoes = await widget.api.licoes();
      } catch (_) {
        // sem as lições: a parte da pessoa continua aparecendo
      }
      if (!mounted) return;
      setState(() {
        _novas = novas;
        _ligadas = [for (final s in aprovadas) if (s.ehIniciativa) s];
        _atalhos = atalhos;
        _perfil = perfil;
        _admin = admin;
        _licoes = licoes;
        _erro = '';
        _carregando = false;
      });
    } catch (e) {
      if (mounted) {
        setState(() {
          _erro = _frase(e);
          _carregando = false;
        });
      }
    }
  }

  Future<void> _fazer(Future<void> Function() acao, String feito) async {
    try {
      await acao();
      _aviso = feito;
    } catch (e) {
      _aviso = _frase(e); // já decidida: a tela recarrega e mostra o que valeu
    }
    await _carregar();
  }

  Widget _titulo(BuildContext context, String texto) => Padding(
        padding: const EdgeInsets.only(top: 16, bottom: 4),
        child: Text(texto, style: Theme.of(context).textTheme.titleMedium),
      );

  @override
  Widget build(BuildContext context) {
    if (_carregando) return const Center(child: CircularProgressIndicator());
    if (_erro.isNotEmpty) {
      return Center(child: Padding(padding: const EdgeInsets.all(24), child: Text(_erro, key: const ValueKey('v1-aprendi-erro'))));
    }
    final api = widget.api;
    return RefreshIndicator(
      onRefresh: _carregar,
      child: ListView(padding: const EdgeInsets.all(12), children: [
        const Text('Toda noite eu leio as nossas conversas e aprendo o seu jeito. Nada muda sem o seu OK.'),
        if (_aviso.isNotEmpty)
          Padding(padding: const EdgeInsets.only(top: 8), child: Text(_aviso, key: const ValueKey('v1-aprendi-aviso'))),
        _titulo(context, 'Sugestões'),
        if (_novas.isEmpty) const Text('Nenhuma sugestão nova.'),
        for (final s in _novas)
          Card(
            key: ValueKey('v1-sugestao-${s.id}'),
            child: Padding(
              padding: const EdgeInsets.all(12),
              child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                Text(s.ehIniciativa ? 'Posso fazer sozinho' : 'Atalho', style: Theme.of(context).textTheme.labelMedium),
                const SizedBox(height: 4),
                Text(s.resumo),
                const SizedBox(height: 8),
                Row(children: [
                  FilledButton(
                      key: ValueKey('v1-sugestao-aprovar-${s.id}'),
                      onPressed: () => _fazer(() => api.decidirSugestao(s.id, aprovar: true),
                          s.ehIniciativa ? 'Combinado. Vou fazer isso.' : 'Pronto. Esse atalho já vale.'),
                      child: const Text('Aprovar')),
                  const SizedBox(width: 8),
                  OutlinedButton(
                      key: ValueKey('v1-sugestao-recusar-${s.id}'),
                      onPressed: () => _fazer(() => api.decidirSugestao(s.id, aprovar: false),
                          'Tudo bem. Não sugiro de novo.'),
                      child: const Text('Agora não')),
                ]),
              ]),
            ),
          ),
        _titulo(context, 'O que faço sozinho'),
        if (_ligadas.isEmpty) const Text('Nada ainda.'),
        for (final s in _ligadas)
          ListTile(
            key: ValueKey('v1-ligada-${s.id}'),
            contentPadding: EdgeInsets.zero,
            title: Text(s.resumo),
            trailing: TextButton(
                key: ValueKey('v1-ligada-parar-${s.id}'),
                onPressed: () => _fazer(() => api.pararIniciativa(s.id), 'Parei. Não faço mais isso.'),
                child: const Text('Parar')),
          ),
        _titulo(context, 'Atalhos'),
        if (_atalhos.isEmpty) const Text('Nenhum atalho ainda.'),
        for (final a in _atalhos)
          ListTile(
            key: ValueKey('v1-atalho-${a.id}'),
            contentPadding: EdgeInsets.zero,
            title: Text('"${a.frase}"'),
            trailing: TextButton(
                key: ValueKey('v1-atalho-tirar-${a.id}'),
                onPressed: () => _fazer(() => api.tirarAtalho(a.id), 'Atalho desfeito.'),
                child: const Text('Desfazer')),
          ),
        _titulo(context, 'O jeito que entendi você'),
        Text(_perfil ?? 'Ainda não aprendi nada sobre o seu jeito.', key: const ValueKey('v1-perfil')),
        if (_perfil != null)
          Align(
            alignment: Alignment.centerLeft,
            child: TextButton(
                key: const ValueKey('v1-perfil-esquecer'),
                onPressed: () => _fazer(api.esquecerPerfil, 'Esqueci. Começo de novo a partir de hoje.'),
                child: const Text('Esquecer')),
          ),
        if (_admin) ...[
          _titulo(context, 'Lições do Maestro (valem para todos)'),
          if (_licoes.isEmpty) const Text('Nenhuma lição esperando.'),
          for (final l in _licoes)
            Card(
              key: ValueKey('v1-licao-${l.id}'),
              child: Padding(
                padding: const EdgeInsets.all(12),
                child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                  Text(l.titulo, style: Theme.of(context).textTheme.titleSmall),
                  const SizedBox(height: 4),
                  Text(l.texto),
                  const SizedBox(height: 8),
                  Row(children: [
                    FilledButton(
                        key: ValueKey('v1-licao-aprovar-${l.id}'),
                        onPressed: () => _fazer(() => api.decidirLicao(l.id, aprovar: true), 'Lição aprovada.'),
                        child: const Text('Aprovar')),
                    const SizedBox(width: 8),
                    OutlinedButton(
                        key: ValueKey('v1-licao-recusar-${l.id}'),
                        onPressed: () => _fazer(() => api.decidirLicao(l.id, aprovar: false), 'Lição recusada.'),
                        child: const Text('Recusar')),
                  ]),
                ]),
              ),
            ),
        ],
      ]),
    );
  }
}

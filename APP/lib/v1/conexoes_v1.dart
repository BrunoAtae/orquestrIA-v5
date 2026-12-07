// F7 no app: a aba Conexões. Cada pessoa liga a PRÓPRIA conta Google (Agenda e Gmail) e Spotify.
// O app só pede o link ao servidor e abre no navegador; quem autoriza é a pessoa, na página do Google/Spotify.
// Nenhum token passa pelo app: o servidor guarda tudo cifrado e aqui só aparece o nome da conta.
import 'dart:async';

import 'package:material_ui/material_ui.dart';
import 'package:url_launcher/url_launcher.dart';

import 'cliente_v1.dart';
import 'modelos_v1.dart';

typedef AbrirLink = Future<bool> Function(Uri link);

Future<bool> abrirNoNavegador(Uri link) => launchUrl(link, mode: LaunchMode.externalApplication);

class _Servico {
  const _Servico(this.id, this.nome, this.icone, this.serve, this.aviso);

  final String id;
  final String nome;
  final IconData icone;
  final String serve;
  final String aviso;
}

const _servicos = [
  _Servico('spotify', 'Spotify', Icons.music_note,
      'Tocar suas playlists ou um estilo ("bota meu rock aí"), pausar e ver suas playlists.',
      'Precisa de Spotify Premium e do Spotify aberto em algum aparelho.'),
  _Servico('google', 'Google (Agenda e Gmail)', Icons.event,
      'Ler seus compromissos e seus e-mails ("o que tenho amanhã?", "tem e-mail novo?").',
      'Só lê. O OrquestrIA nunca envia e-mail por você.'),
];

class ConexoesV1 extends StatefulWidget {
  const ConexoesV1({super.key, required this.api, this.abrirLink = abrirNoNavegador});

  final ClienteApiV1 api;
  final AbrirLink abrirLink;

  @override
  State<ConexoesV1> createState() => _ConexoesV1State();
}

class _ConexoesV1State extends State<ConexoesV1> {
  Map<String, Conexao> _contas = {};
  bool _carregando = true;
  String _erro = '';
  String _aviso = '';
  Uri? _linkManual; // quando o navegador não abriu sozinho
  String? _ocupado; // provedor com botão em andamento
  AppLifecycleListener? _vida;

  @override
  void initState() {
    super.initState();
    // Voltou do navegador depois de autorizar: atualiza sozinho.
    _vida = AppLifecycleListener(onResume: () => unawaited(_carregar()));
    unawaited(_carregar());
  }

  @override
  void dispose() {
    _vida?.dispose();
    super.dispose();
  }

  String _frase(Object e) => e is ErroApiV1 ? e.frase : 'Algo deu errado. Tente de novo.';

  Future<void> _carregar() async {
    try {
      final lista = await widget.api.conexoes();
      if (!mounted) return;
      setState(() {
        _contas = {for (final c in lista) c.provedor: c};
        _carregando = false;
        _erro = '';
        if (_aviso.isNotEmpty && _linkManual == null) _aviso = '';
      });
    } catch (e) {
      if (!mounted) return;
      setState(() {
        _carregando = false;
        _erro = _frase(e);
      });
    }
  }

  Future<void> _conectar(_Servico s) async {
    setState(() {
      _ocupado = s.id;
      _erro = '';
      _linkManual = null;
    });
    try {
      final link = await widget.api.linkParaConectar(s.id);
      final abriu = await widget.abrirLink(link).catchError((_) => false);
      if (!mounted) return;
      setState(() {
        if (abriu) {
          _aviso = 'Autorize o ${s.nome} na página que abriu e volte para cá. A tela atualiza sozinha.';
        } else {
          _aviso = 'Não consegui abrir o navegador. Copie o link abaixo e abra no navegador:';
          _linkManual = link;
        }
      });
    } catch (e) {
      if (mounted) setState(() => _erro = _frase(e));
    } finally {
      if (mounted) setState(() => _ocupado = null);
    }
  }

  Future<void> _desconectar(_Servico s) async {
    final sim = await showDialog<bool>(
      context: context,
      builder: (c) => AlertDialog(
        title: Text('Desconectar ${s.nome}?'),
        content: Text(s.id == 'spotify'
            ? 'O OrquestrIA esquece a sua conta. Para tirar de vez, entre em spotify.com > Conta > Apps e '
                'remova o OrquestrIA.'
            : 'O OrquestrIA esquece a sua conta e avisa o Google para cancelar o acesso.'),
        actions: [
          TextButton(onPressed: () => Navigator.pop(c, false), child: const Text('Cancelar')),
          FilledButton(
              key: ValueKey('v1-conexao-confirmar-${s.id}'),
              onPressed: () => Navigator.pop(c, true),
              child: const Text('Desconectar')),
        ],
      ),
    );
    if (sim != true || !mounted) return;
    setState(() => _ocupado = s.id);
    try {
      await widget.api.desconectar(s.id);
      await _carregar();
    } catch (e) {
      if (mounted) setState(() => _erro = _frase(e));
    } finally {
      if (mounted) setState(() => _ocupado = null);
    }
  }

  Widget _cartao(_Servico s) {
    final conta = _contas[s.id];
    final cores = Theme.of(context).colorScheme;
    final ocupado = _ocupado == s.id;
    final (situacao, cor) = conta == null
        ? ('Não conectado', cores.onSurfaceVariant)
        : conta.precisaReconectar
            ? ('A conexão venceu. Conecte de novo.', cores.error)
            : ('Conectado${conta.conta.isEmpty ? '' : ': ${conta.conta}'}', cores.primary);
    return Card(
      key: ValueKey('v1-conexao-${s.id}'),
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Row(children: [
            Icon(s.icone, size: 28),
            const SizedBox(width: 12),
            Expanded(child: Text(s.nome, style: Theme.of(context).textTheme.titleMedium)),
          ]),
          const SizedBox(height: 8),
          Text(situacao, key: ValueKey('v1-conexao-situacao-${s.id}'), style: TextStyle(color: cor)),
          const SizedBox(height: 8),
          Text(s.serve),
          Text(s.aviso, style: Theme.of(context).textTheme.bodySmall),
          const SizedBox(height: 12),
          Wrap(spacing: 8, runSpacing: 8, children: [
            if (conta == null || conta.precisaReconectar)
              FilledButton.icon(
                key: ValueKey('v1-conectar-${s.id}'),
                onPressed: ocupado ? null : () => _conectar(s),
                icon: const Icon(Icons.link),
                label: Text(conta == null ? 'Conectar' : 'Conectar de novo'),
              ),
            if (conta != null)
              OutlinedButton.icon(
                key: ValueKey('v1-desconectar-${s.id}'),
                onPressed: ocupado ? null : () => _desconectar(s),
                icon: const Icon(Icons.link_off),
                label: const Text('Desconectar'),
              ),
          ]),
        ]),
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    if (_carregando) return const Center(child: CircularProgressIndicator());
    final link = _linkManual;
    final cores = Theme.of(context).colorScheme;
    // O topo fica parado (aviso e erro sempre à vista); só os cartões rolam.
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      Padding(
        padding: const EdgeInsets.fromLTRB(16, 16, 16, 0),
        child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Row(children: [
            const Expanded(
              child: Text('Ligue as suas contas para o Secretário usar por você. Cada pessoa liga as próprias; '
                  'ninguém da família vê as suas.'),
            ),
            IconButton(
              key: const ValueKey('v1-conexoes-atualizar'),
              tooltip: 'Atualizar',
              onPressed: _carregar,
              icon: const Icon(Icons.refresh),
            ),
          ]),
          if (_erro.isNotEmpty)
            Padding(
              padding: const EdgeInsets.only(top: 8),
              child: Text(_erro, key: const ValueKey('v1-conexoes-erro'), style: TextStyle(color: cores.error)),
            ),
          if (_aviso.isNotEmpty)
            Card(
              color: cores.secondaryContainer,
              child: Padding(
                padding: const EdgeInsets.all(12),
                child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                  Text(_aviso, key: const ValueKey('v1-conexoes-aviso')),
                  if (link != null) ...[const SizedBox(height: 8), SelectableText('$link')],
                ]),
              ),
            ),
        ]),
      ),
      Expanded(
        child: RefreshIndicator(
          onRefresh: _carregar,
          child: ListView(padding: const EdgeInsets.all(16), children: [for (final s in _servicos) _cartao(s)]),
        ),
      ),
    ]);
  }
}

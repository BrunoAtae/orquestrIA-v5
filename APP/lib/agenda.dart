// Tela Agenda (06/12/2026), só no visual do PC: o Google Agenda deste PC junto com as tarefas que têm hora e os
// prazos das metas, numa semana (lista por dia) ou num mês (grade). Quem junta e ordena é a porta do motor
// (GET /agenda); o app só mostra. "Novo compromisso" vira PEDIDO para o motor (POST /agenda, o pedido de lembrete:
// evento no Google com alarme + item com hora na lista). Sem Google conectado, o resto aparece igual, com um aviso.
import 'package:material_ui/material_ui.dart';

import 'metas.dart' show lerDataBr;
import 'modelos.dart';
import 'porta.dart';

/// Um item da agenda, já pronto para mostrar.
class ItemAgenda {
  const ItemAgenda({
    required this.origem,
    required this.id,
    required this.titulo,
    required this.dia,
    this.hora = '',
    this.ate = '',
    this.diaTodo = false,
  });

  factory ItemAgenda.deJson(Map<String, dynamic> j) => ItemAgenda(
        origem: (j['origem'] ?? '') as String,
        id: (j['id'] ?? '') as String,
        titulo: (j['titulo'] ?? '') as String,
        dia: (j['dia'] ?? '') as String,
        hora: (j['hora'] ?? '') as String,
        ate: (j['ate'] ?? '') as String,
        diaTodo: j['dia_todo'] == true,
      );

  final String origem; // google, tarefa, meta
  final String id;
  final String titulo;
  final String dia; // AAAA-MM-DD
  final String hora; // HH:MM; vazio = dia inteiro
  final String ate; // HH:MM do fim (só quando termina no mesmo dia)
  final bool diaTodo;

  String get quando {
    if (diaTodo || hora.isEmpty) return 'Dia inteiro';
    return ate.isEmpty ? hora : '$hora – $ate';
  }
}

/// O que a porta devolveu para uma janela de dias.
class Agenda {
  const Agenda({
    required this.hoje,
    required this.de,
    required this.ate,
    required this.itens,
    this.google = 'ok',
    this.avisoGoogle = '',
  });

  factory Agenda.deJson(Map<String, dynamic> j) {
    final g = j['google'] is Map ? j['google'] as Map : const {};
    return Agenda(
      hoje: (j['hoje'] ?? '') as String,
      de: (j['de'] ?? '') as String,
      ate: (j['ate'] ?? '') as String,
      itens: [for (final x in (j['itens'] as List? ?? const [])) ItemAgenda.deJson(x as Map<String, dynamic>)],
      google: (g['situacao'] ?? 'ok') as String,
      avisoGoogle: (g['frase'] ?? '') as String,
    );
  }

  final String hoje;
  final String de;
  final String ate;
  final List<ItemAgenda> itens;
  final String google; // ok, desconectado, desligada, erro
  final String avisoGoogle;

  List<ItemAgenda> doDia(String dia) => [for (final i in itens) if (i.dia == dia) i];
}

/// A agenda do PC (06/12/2026). Só a porta do motor do PC tem: a fonte da nuvem e os falsos dos testes não
/// implementam, e aí a aba Agenda não aparece (o "Ver agenda" continua abrindo o quadro).
abstract class FonteAgenda {
  /// `dias` dias a partir de `de` (AAAA-MM-DD).
  Future<Agenda> buscarAgenda(String de, int dias);

  /// Pede ao motor para marcar o compromisso. `hora` vazia = dia inteiro.
  Future<ResultadoMover> criarCompromisso(String titulo, String dia, {String hora = ''});
}

// ---------------------------------------------------------------- datas (sem pacote extra)
const _mesesLongos = [
  'janeiro', 'fevereiro', 'março', 'abril', 'maio', 'junho',
  'julho', 'agosto', 'setembro', 'outubro', 'novembro', 'dezembro'
];
const _semanaCurta = ['seg', 'ter', 'qua', 'qui', 'sex', 'sáb', 'dom'];
const _semanaLonga = ['Segunda', 'Terça', 'Quarta', 'Quinta', 'Sexta', 'Sábado', 'Domingo'];

String isoDia(DateTime d) =>
    '${d.year.toString().padLeft(4, '0')}-${d.month.toString().padLeft(2, '0')}-${d.day.toString().padLeft(2, '0')}';

DateTime _dia(String iso, DateTime seFalhar) {
  final d = DateTime.tryParse(iso);
  return d == null ? seFalhar : DateTime(d.year, d.month, d.day);
}

/// Somar dias pelo calendário (não por 24 h: o horário de verão não pula nem repete dia).
DateTime somarDias(DateTime d, int n) => DateTime(d.year, d.month, d.day + n);

DateTime segundaDa(DateTime d) => somarDias(d, -(d.weekday - 1));

String _dataBr(DateTime d) => '${d.day.toString().padLeft(2, '0')}/${d.month.toString().padLeft(2, '0')}/${d.year}';

// ---------------------------------------------------------------- tela
class TelaAgenda extends StatefulWidget {
  const TelaAgenda({super.key, required this.fonte, this.hoje});

  final FonteAgenda fonte;

  /// Só nos testes: o dia de hoje antes da primeira leitura (depois vale o "hoje" do motor).
  final DateTime? hoje;

  @override
  State<TelaAgenda> createState() => _TelaAgendaState();
}

class _TelaAgendaState extends State<TelaAgenda> {
  late DateTime _hoje;
  late DateTime _foco; // o dia escolhido (a semana ou o mês é o dele)
  bool _mes = false;
  Agenda? _agenda;
  String? _erro;
  bool _lendo = false;
  bool _enviando = false;

  @override
  void initState() {
    super.initState();
    final h = widget.hoje ?? DateTime.now();
    _hoje = DateTime(h.year, h.month, h.day);
    _foco = _hoje;
    _atualizar();
  }

  /// A janela pedida à porta: a semana (seg a dom) ou as 6 semanas da grade do mês.
  (DateTime, int) get _janela {
    if (!_mes) return (segundaDa(_foco), 7);
    return (segundaDa(DateTime(_foco.year, _foco.month, 1)), 42);
  }

  Future<void> _atualizar() async {
    final (de, dias) = _janela;
    setState(() => _lendo = true);
    try {
      final a = await widget.fonte.buscarAgenda(isoDia(de), dias);
      if (!mounted) return;
      setState(() {
        _agenda = a;
        _erro = null;
        final hojeDoMotor = _dia(a.hoje, _hoje);
        if (_foco == _hoje) _foco = hojeDoMotor; // o relógio do PC e o do motor podem discordar perto da meia-noite
        _hoje = hojeDoMotor;
      });
    } catch (e) {
      if (!mounted) return;
      setState(() => _erro = e is PortaErro ? e.mensagem : 'Não consegui buscar a agenda ($e).');
    } finally {
      if (mounted) setState(() => _lendo = false);
    }
  }

  void _irPara(DateTime foco, {bool? mes}) {
    setState(() {
      _foco = foco;
      if (mes != null) _mes = mes;
      _agenda = null; // não mostra a semana velha com o título novo
    });
    _atualizar();
  }

  void _andar(int sentido) {
    if (_mes) {
      _irPara(DateTime(_foco.year, _foco.month + sentido, 1));
    } else {
      _irPara(somarDias(_foco, 7 * sentido));
    }
  }

  String get _titulo {
    if (_mes) return '${_mesesLongos[_foco.month - 1]} de ${_foco.year}';
    final (de, _) = _janela;
    final ate = somarDias(de, 6);
    if (de.month == ate.month) return '${de.day} a ${ate.day} de ${_mesesLongos[ate.month - 1]}';
    return '${de.day} de ${_mesesLongos[de.month - 1]} a ${ate.day} de ${_mesesLongos[ate.month - 1]}';
  }

  void _avisar(String texto, {bool erro = false}) {
    if (!mounted || texto.isEmpty) return;
    final cores = Theme.of(context).colorScheme;
    ScaffoldMessenger.of(context)
      ..hideCurrentSnackBar()
      ..showSnackBar(SnackBar(
        content: Text(texto, style: erro ? TextStyle(color: cores.onErrorContainer) : null),
        backgroundColor: erro ? cores.errorContainer : null,
        behavior: SnackBarBehavior.floating,
      ));
  }

  Future<void> _novo() async {
    final dia = _foco.isBefore(_hoje) ? _hoje : _foco;
    final novo = await showDialog<NovoCompromissoDados>(
        context: context, builder: (_) => DialogoNovoCompromisso(hoje: _hoje, dia: dia));
    if (novo == null) return;
    setState(() => _enviando = true);
    try {
      final r = await widget.fonte.criarCompromisso(novo.titulo, novo.dia, hora: novo.hora);
      _avisar(r.mensagem, erro: r.terminado && !r.ok);
      if (!r.terminado) atualizarDepois(this, _atualizar);
    } catch (e) {
      _avisar(e is PortaErro ? e.mensagem : 'Não consegui falar com o motor ($e).', erro: true);
    } finally {
      if (mounted) setState(() => _enviando = false);
      await _atualizar();
    }
  }

  @override
  Widget build(BuildContext context) {
    final cores = Theme.of(context).colorScheme;
    final textos = Theme.of(context).textTheme;
    final a = _agenda;
    return Scaffold(
      appBar: AppBar(
        title: const Text('Agenda'),
        backgroundColor: cores.surfaceContainer,
        actions: [
          IconButton(tooltip: 'Atualizar agenda', onPressed: _lendo ? null : _atualizar, icon: const Icon(Icons.refresh)),
          const SizedBox(width: 4),
          FilledButton.icon(
            key: const ValueKey('novo-compromisso'),
            onPressed: _enviando ? null : _novo,
            icon: const Icon(Icons.add),
            label: const Text('Novo compromisso'),
          ),
          const SizedBox(width: 12),
        ],
      ),
      body: ListView(padding: const EdgeInsets.all(16), children: [
        Center(
          child: ConstrainedBox(
            constraints: const BoxConstraints(maxWidth: 820),
            child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
              Wrap(
                crossAxisAlignment: WrapCrossAlignment.center,
                spacing: 8,
                runSpacing: 8,
                children: [
                  IconButton(
                      key: const ValueKey('agenda-voltar'),
                      tooltip: _mes ? 'Mês anterior' : 'Semana anterior',
                      onPressed: () => _andar(-1),
                      icon: const Icon(Icons.chevron_left)),
                  IconButton(
                      key: const ValueKey('agenda-avancar'),
                      tooltip: _mes ? 'Próximo mês' : 'Próxima semana',
                      onPressed: () => _andar(1),
                      icon: const Icon(Icons.chevron_right)),
                  OutlinedButton(
                      key: const ValueKey('agenda-hoje'), onPressed: () => _irPara(_hoje), child: const Text('Hoje')),
                  const SizedBox(width: 4),
                  Text(_titulo, key: const ValueKey('agenda-titulo'), style: textos.titleLarge),
                  const SizedBox(width: 8),
                  SegmentedButton<bool>(
                    key: const ValueKey('agenda-modo'),
                    segments: const [
                      ButtonSegment(value: false, label: Text('Semana'), icon: Icon(Icons.view_week_outlined)),
                      ButtonSegment(value: true, label: Text('Mês'), icon: Icon(Icons.calendar_month_outlined)),
                    ],
                    selected: {_mes},
                    onSelectionChanged: (s) => _irPara(_foco, mes: s.first),
                  ),
                ],
              ),
              const SizedBox(height: 12),
              if (_lendo || _enviando) const LinearProgressIndicator(),
              if (_erro != null)
                Card(
                  color: cores.errorContainer,
                  child: ListTile(
                    leading: Icon(Icons.cloud_off, color: cores.onErrorContainer),
                    title: Text(_erro!, style: TextStyle(color: cores.onErrorContainer)),
                    trailing: TextButton(onPressed: _atualizar, child: const Text('Tentar de novo')),
                  ),
                ),
              if (a != null && a.google != 'ok' && a.avisoGoogle.isNotEmpty)
                Card(
                  key: const ValueKey('aviso-google'),
                  color: cores.secondaryContainer,
                  child: ListTile(
                    leading: Icon(Icons.info_outline, color: cores.onSecondaryContainer),
                    title: Text(a.avisoGoogle, style: TextStyle(color: cores.onSecondaryContainer)),
                  ),
                ),
              if (a != null && !_mes) ..._semana(a),
              if (a != null && _mes) ..._mesInteiro(a),
              if (a != null) ...[
                const SizedBox(height: 16),
                const _Legenda(),
              ],
            ]),
          ),
        ),
      ]),
    );
  }

  List<Widget> _semana(Agenda a) {
    final (de, _) = _janela;
    return [
      for (var i = 0; i < 7; i++) _BlocoDoDia(dia: somarDias(de, i), hoje: _hoje, itens: a.doDia(isoDia(somarDias(de, i)))),
    ];
  }

  List<Widget> _mesInteiro(Agenda a) {
    final (de, _) = _janela;
    return [
      _GradeDoMes(
        de: de,
        mes: _foco.month,
        hoje: _hoje,
        escolhido: _foco,
        agenda: a,
        aoEscolher: (d) => setState(() => _foco = d),
      ),
      const SizedBox(height: 12),
      _BlocoDoDia(dia: _foco, hoje: _hoje, itens: a.doDia(isoDia(_foco)), sempreAberto: true),
    ];
  }
}

// ---------------------------------------------------------------- pedaços
(IconData, Color, String) _estilo(String origem, ColorScheme cores) => switch (origem) {
      'google' => (Icons.event, Colors.blue, 'Google Agenda'),
      'tarefa' => (Icons.check_circle_outline, Colors.green, 'Tarefa'),
      'meta' => (Icons.flag_outlined, Colors.deepPurple, 'Meta'),
      _ => (Icons.circle_outlined, cores.outline, ''),
    };

class _Legenda extends StatelessWidget {
  const _Legenda();

  @override
  Widget build(BuildContext context) {
    final cores = Theme.of(context).colorScheme;
    return Wrap(spacing: 16, runSpacing: 6, children: [
      for (final o in const ['google', 'tarefa', 'meta'])
        Row(mainAxisSize: MainAxisSize.min, children: [
          Icon(_estilo(o, cores).$1, size: 16, color: _estilo(o, cores).$2),
          const SizedBox(width: 6),
          Text(_estilo(o, cores).$3, style: Theme.of(context).textTheme.bodySmall),
        ]),
    ]);
  }
}

class _BlocoDoDia extends StatelessWidget {
  const _BlocoDoDia({required this.dia, required this.hoje, required this.itens, this.sempreAberto = false});

  final DateTime dia;
  final DateTime hoje;
  final List<ItemAgenda> itens;
  final bool sempreAberto;

  @override
  Widget build(BuildContext context) {
    final cores = Theme.of(context).colorScheme;
    final textos = Theme.of(context).textTheme;
    final eHoje = dia == hoje;
    final passou = dia.isBefore(hoje);
    final nome = eHoje ? 'Hoje' : _semanaLonga[dia.weekday - 1];
    return Card(
      key: ValueKey('dia-${isoDia(dia)}'),
      elevation: 0,
      color: eHoje ? cores.primaryContainer.withValues(alpha: 0.45) : cores.surfaceContainerLow,
      margin: const EdgeInsets.only(bottom: 8),
      child: Padding(
        padding: const EdgeInsets.fromLTRB(16, 12, 16, 8),
        child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          Text('$nome, ${dia.day} de ${_mesesLongos[dia.month - 1]}',
              style: textos.titleSmall?.copyWith(
                  fontWeight: eHoje ? FontWeight.w700 : FontWeight.w600,
                  color: passou ? cores.onSurfaceVariant : cores.onSurface)),
          if (itens.isEmpty)
            Padding(
              padding: const EdgeInsets.symmetric(vertical: 6),
              child: Text(sempreAberto ? 'Nada marcado neste dia.' : 'Livre',
                  style: textos.bodyMedium?.copyWith(color: cores.onSurfaceVariant)),
            ),
          for (final i in itens) _LinhaItem(item: i, apagado: passou),
        ]),
      ),
    );
  }
}

class _LinhaItem extends StatelessWidget {
  const _LinhaItem({required this.item, this.apagado = false});

  final ItemAgenda item;
  final bool apagado;

  @override
  Widget build(BuildContext context) {
    final cores = Theme.of(context).colorScheme;
    final textos = Theme.of(context).textTheme;
    final (icone, cor, nome) = _estilo(item.origem, cores);
    return Padding(
      key: ValueKey('item-${item.origem}-${item.id}-${item.dia}'),
      padding: const EdgeInsets.symmetric(vertical: 5),
      child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
        SizedBox(
          width: 96,
          child: Text(item.quando,
              style: textos.bodyMedium?.copyWith(fontWeight: FontWeight.w600, color: cores.onSurfaceVariant)),
        ),
        Container(width: 4, height: 34, decoration: BoxDecoration(color: cor, borderRadius: BorderRadius.circular(2))),
        const SizedBox(width: 10),
        Expanded(
          child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
            Text(item.titulo,
                style: textos.bodyLarge?.copyWith(color: apagado ? cores.onSurfaceVariant : cores.onSurface)),
            Row(children: [
              Icon(icone, size: 14, color: cor),
              const SizedBox(width: 4),
              Text(nome, style: textos.bodySmall?.copyWith(color: cores.onSurfaceVariant)),
            ]),
          ]),
        ),
      ]),
    );
  }
}

class _GradeDoMes extends StatelessWidget {
  const _GradeDoMes({
    required this.de,
    required this.mes,
    required this.hoje,
    required this.escolhido,
    required this.agenda,
    required this.aoEscolher,
  });

  final DateTime de; // a segunda-feira do começo da grade
  final int mes;
  final DateTime hoje;
  final DateTime escolhido;
  final Agenda agenda;
  final ValueChanged<DateTime> aoEscolher;

  @override
  Widget build(BuildContext context) {
    final cores = Theme.of(context).colorScheme;
    final textos = Theme.of(context).textTheme;
    Widget celula(DateTime d) {
      final itens = agenda.doDia(isoDia(d));
      final doMes = d.month == mes;
      final eHoje = d == hoje;
      final marcado = d == escolhido;
      return Expanded(
        child: InkWell(
          key: ValueKey('celula-${isoDia(d)}'),
          borderRadius: BorderRadius.circular(10),
          onTap: () => aoEscolher(d),
          child: Container(
            height: 64,
            margin: const EdgeInsets.all(2),
            padding: const EdgeInsets.all(6),
            decoration: BoxDecoration(
              borderRadius: BorderRadius.circular(10),
              color: marcado ? cores.primaryContainer : cores.surfaceContainerLow,
              border: eHoje ? Border.all(color: cores.primary, width: 1.6) : null,
            ),
            child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
              Text('${d.day}',
                  style: textos.labelLarge?.copyWith(
                      fontWeight: eHoje ? FontWeight.w800 : FontWeight.w500,
                      color: doMes ? cores.onSurface : cores.onSurfaceVariant.withValues(alpha: 0.55))),
              const Spacer(),
              if (itens.isNotEmpty)
                Row(children: [
                  for (final i in itens.take(3))
                    Container(
                      width: 7,
                      height: 7,
                      margin: const EdgeInsets.only(right: 3),
                      decoration: BoxDecoration(color: _estilo(i.origem, cores).$2, shape: BoxShape.circle),
                    ),
                  if (itens.length > 3) Text('+${itens.length - 3}', style: textos.labelSmall),
                ]),
            ]),
          ),
        ),
      );
    }

    return Column(children: [
      Row(children: [
        for (final s in _semanaCurta)
          Expanded(
              child: Center(
                  child: Text(s, style: textos.labelMedium?.copyWith(color: cores.onSurfaceVariant)))),
      ]),
      const SizedBox(height: 4),
      for (var semana = 0; semana < 6; semana++)
        Row(children: [for (var d = 0; d < 7; d++) celula(somarDias(de, semana * 7 + d))]),
    ]);
  }
}

// ---------------------------------------------------------------- diálogo
class NovoCompromissoDados {
  const NovoCompromissoDados({required this.titulo, required this.dia, this.hora = ''});

  final String titulo;
  final String dia; // AAAA-MM-DD
  final String hora; // HH:MM; vazio = dia inteiro
}

/// "9", "9h", "9:30", "09h30" → "09:30". Vazio continua vazio (dia inteiro). Inválido = null.
String? lerHora(String texto) {
  final t = texto.trim().toLowerCase();
  if (t.isEmpty) return '';
  final m = RegExp(r'^(\d{1,2})(?:[:h](\d{2})?)?$').firstMatch(t);
  if (m == null) return null;
  final h = int.parse(m.group(1)!), min = int.parse(m.group(2) ?? '0');
  if (h > 23 || min > 59) return null;
  return '${h.toString().padLeft(2, '0')}:${min.toString().padLeft(2, '0')}';
}

class DialogoNovoCompromisso extends StatefulWidget {
  const DialogoNovoCompromisso({super.key, required this.hoje, required this.dia});

  final DateTime hoje;
  final DateTime dia; // já vem preenchido com o dia escolhido na tela

  @override
  State<DialogoNovoCompromisso> createState() => _DialogoNovoCompromissoState();
}

class _DialogoNovoCompromissoState extends State<DialogoNovoCompromisso> {
  final _titulo = TextEditingController();
  late final _dia = TextEditingController(text: _dataBr(widget.dia));
  final _hora = TextEditingController();
  String? _erro;

  @override
  void dispose() {
    _titulo.dispose();
    _dia.dispose();
    _hora.dispose();
    super.dispose();
  }

  void _marcar() {
    final titulo = _titulo.text.trim();
    if (titulo.isEmpty) return setState(() => _erro = 'Diga o que é o compromisso.');
    final dia = lerDataBr(_dia.text, widget.hoje);
    if (dia == null || dia.isEmpty) {
      return setState(() => _erro = 'Dia inválido ou que já passou. Use dia/mês/ano (ex.: 15/12/2026).');
    }
    final hora = lerHora(_hora.text);
    if (hora == null) return setState(() => _erro = 'Hora inválida. Use, por exemplo, 9:30 ou 14h.');
    Navigator.of(context).pop(NovoCompromissoDados(titulo: titulo, dia: dia, hora: hora));
  }

  @override
  Widget build(BuildContext context) {
    return AlertDialog(
      title: const Text('Novo compromisso'),
      content: SizedBox(
        width: 420,
        child: SingleChildScrollView(
          child: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            TextField(
              key: const ValueKey('titulo-compromisso'),
              controller: _titulo,
              autofocus: true,
              maxLength: 200,
              decoration: const InputDecoration(labelText: 'O que é', hintText: 'ex.: Dentista'),
            ),
            Row(children: [
              Expanded(
                child: TextField(
                  key: const ValueKey('dia-compromisso'),
                  controller: _dia,
                  decoration: const InputDecoration(labelText: 'Dia', hintText: 'dia/mês/ano'),
                ),
              ),
              const SizedBox(width: 12),
              Expanded(
                child: TextField(
                  key: const ValueKey('hora-compromisso'),
                  controller: _hora,
                  decoration: const InputDecoration(labelText: 'Hora (opcional)', hintText: 'vazio = dia inteiro'),
                  onSubmitted: (_) => _marcar(),
                ),
              ),
            ]),
            const SizedBox(height: 8),
            Text('Vai para as suas tarefas e, com o Google conectado, para o Google Agenda (com alarme no celular).',
                style: Theme.of(context).textTheme.bodySmall),
            if (_erro != null) ...[
              const SizedBox(height: 8),
              Text(_erro!, style: TextStyle(color: Theme.of(context).colorScheme.error)),
            ],
          ]),
        ),
      ),
      actions: [
        TextButton(onPressed: () => Navigator.of(context).pop(), child: const Text('Cancelar')),
        FilledButton(key: const ValueKey('marcar-compromisso'), onPressed: _marcar, child: const Text('Marcar')),
      ],
    );
  }
}

// Visual novo do app (04/12/2026): o robô do Maestro e as ondas de luz do fundo, desenhados em código
// (sem imagem nem pacote novo), seguindo a imagem de referência (imagem de direção visual de 04/12/2026, fora do repositório público).
import 'dart:math' as math;

import 'package:material_ui/material_ui.dart';

import 'paleta.dart';

/// O robô do Maestro: capacete branco, visor escuro com olhos e sorriso azuis acesos, fones nas laterais,
/// a onda de som no peito, a mão estendida e o anel violeta em volta.
class RoboMaestro extends StatelessWidget {
  const RoboMaestro({super.key, this.tamanho = 380});

  final double tamanho;

  @override
  Widget build(BuildContext context) => SizedBox(
        width: tamanho,
        height: tamanho * 1.05,
        child: const RepaintBoundary(child: CustomPaint(painter: _PintorRobo())),
      );
}

class _PintorRobo extends CustomPainter {
  const _PintorRobo();

  static const _branco = Color(0xFFF4F7FF);
  static const _lavanda = Color(0xFFC9D3F5);
  static const _sombra = Color(0xFF6E7FC4);
  static const _ciano = Color(0xFF39D2FF);

  Paint _brilho(Color cor, double sigma) => Paint()
    ..color = cor
    ..maskFilter = MaskFilter.blur(BlurStyle.normal, sigma);

  Paint _degrade(Rect r, List<Color> cores, {Alignment de = Alignment.topLeft, Alignment ate = Alignment.bottomRight}) =>
      Paint()..shader = LinearGradient(begin: de, end: ate, colors: cores).createShader(r);

  @override
  void paint(Canvas canvas, Size size) {
    final s = size.width; // tudo é proporcional à largura
    final cx = s * 0.47;

    // brilho azul atrás do robô
    canvas.drawCircle(Offset(cx, s * 0.55), s * 0.36, _brilho(Paleta.azul.withValues(alpha: 0.30), s * 0.12));

    // anel violeta (parte de trás)
    final anel = Rect.fromCenter(center: Offset(cx, s * 0.72), width: s * 0.98, height: s * 0.34);
    canvas.save();
    canvas.translate(anel.center.dx, anel.center.dy);
    canvas.rotate(-0.12);
    canvas.translate(-anel.center.dx, -anel.center.dy);
    canvas.drawOval(anel, _brilho(Paleta.violeta.withValues(alpha: 0.55), s * 0.018)..style = PaintingStyle.stroke
      ..strokeWidth = s * 0.03);
    canvas.drawOval(
        anel,
        Paint()
          ..style = PaintingStyle.stroke
          ..strokeWidth = s * 0.008
          ..color = Paleta.violetaClaro.withValues(alpha: 0.9));
    canvas.restore();

    // corpo
    final corpo = RRect.fromRectAndCorners(
      Rect.fromCenter(center: Offset(cx, s * 0.86), width: s * 0.46, height: s * 0.34),
      topLeft: Radius.circular(s * 0.20),
      topRight: Radius.circular(s * 0.20),
      bottomLeft: Radius.circular(s * 0.10),
      bottomRight: Radius.circular(s * 0.10),
    );
    canvas.drawRRect(corpo, _degrade(corpo.outerRect, const [_branco, _lavanda, _sombra]));

    // braço estendido (para a direita) com a mão aberta, palma para cima
    final ombro = Offset(cx + s * 0.17, s * 0.80);
    final mao = Offset(cx + s * 0.40, s * 0.74);
    canvas.drawLine(
        ombro,
        mao,
        _degrade(Rect.fromPoints(ombro, mao), const [_lavanda, _branco], de: Alignment.bottomLeft, ate: Alignment.topRight)
          ..strokeWidth = s * 0.085
          ..strokeCap = StrokeCap.round);
    final palma = Rect.fromCenter(center: mao + Offset(s * 0.03, -s * 0.005), width: s * 0.15, height: s * 0.075);
    canvas.drawOval(palma, _degrade(palma, const [_branco, _lavanda, _sombra], de: Alignment.topCenter, ate: Alignment.bottomCenter));
    final dedo = Paint()
      ..color = _lavanda
      ..strokeWidth = s * 0.026
      ..strokeCap = StrokeCap.round;
    for (var i = 0; i < 4; i++) {
      final x = palma.left + palma.width * (0.30 + i * 0.20);
      canvas.drawLine(Offset(x, palma.top + s * 0.012), Offset(x + s * 0.012, palma.top - s * 0.030), dedo);
    }
    final polegar = Offset(palma.left + s * 0.01, palma.center.dy);
    canvas.drawLine(polegar, polegar + Offset(-s * 0.02, -s * 0.04), dedo);

    // selo no peito: círculo escuro com aro azul e a onda de som
    final peito = Offset(cx + s * 0.04, s * 0.86);
    canvas.drawCircle(peito, s * 0.075, _brilho(_ciano.withValues(alpha: 0.55), s * 0.025));
    canvas.drawCircle(peito, s * 0.068, Paint()..color = const Color(0xFF0B1840));
    canvas.drawCircle(
        peito,
        s * 0.068,
        Paint()
          ..style = PaintingStyle.stroke
          ..strokeWidth = s * 0.008
          ..color = _ciano);
    _ondaDeSom(canvas, peito, s * 0.085, s * 0.006, _ciano);

    // fones (atrás da cabeça, dos dois lados)
    final cabeca = Offset(cx, s * 0.40);
    for (final lado in const [-1.0, 1.0]) {
      final c = cabeca + Offset(lado * s * 0.25, s * 0.02);
      canvas.drawCircle(c, s * 0.085, _brilho(Paleta.azul.withValues(alpha: 0.55), s * 0.03));
      final r = Rect.fromCircle(center: c, radius: s * 0.08);
      canvas.drawOval(r, _degrade(r, const [_branco, _sombra, Color(0xFF3B4C9A)]));
      canvas.drawCircle(
          c,
          s * 0.05,
          Paint()
            ..style = PaintingStyle.stroke
            ..strokeWidth = s * 0.012
            ..color = _ciano.withValues(alpha: 0.85));
    }

    // cabeça (capacete branco brilhante)
    final capacete = RRect.fromRectAndRadius(
        Rect.fromCenter(center: cabeca, width: s * 0.50, height: s * 0.42), Radius.circular(s * 0.19));
    canvas.drawRRect(capacete.shift(Offset(0, s * 0.012)), _brilho(Colors.black.withValues(alpha: 0.35), s * 0.02));
    canvas.drawRRect(capacete, _degrade(capacete.outerRect, const [_branco, _lavanda, _sombra]));
    // reflexo no alto do capacete
    final reflexo = Rect.fromCenter(center: cabeca + Offset(-s * 0.08, -s * 0.15), width: s * 0.18, height: s * 0.05);
    canvas.drawOval(reflexo, _brilho(Colors.white.withValues(alpha: 0.8), s * 0.01));

    // visor
    final visor = RRect.fromRectAndRadius(
        Rect.fromCenter(center: cabeca + Offset(0, s * 0.025), width: s * 0.40, height: s * 0.28), Radius.circular(s * 0.13));
    canvas.drawRRect(
        visor,
        Paint()
          ..shader = const RadialGradient(colors: [Color(0xFF14204F), Color(0xFF040817)], radius: 0.9)
              .createShader(visor.outerRect));
    canvas.drawRRect(
        visor,
        Paint()
          ..style = PaintingStyle.stroke
          ..strokeWidth = s * 0.006
          ..color = Paleta.azul.withValues(alpha: 0.7));

    // olhos (arcos para cima, de quem sorri) e o sorriso, acesos
    final luz = Paint()
      ..style = PaintingStyle.stroke
      ..strokeCap = StrokeCap.round
      ..strokeWidth = s * 0.022
      ..color = _ciano;
    final luzBrilho = Paint()
      ..style = PaintingStyle.stroke
      ..strokeCap = StrokeCap.round
      ..strokeWidth = s * 0.05
      ..color = _ciano.withValues(alpha: 0.55)
      ..maskFilter = MaskFilter.blur(BlurStyle.normal, s * 0.02);
    for (final lado in const [-1.0, 1.0]) {
      final olho = Rect.fromCenter(center: visor.center + Offset(lado * s * 0.085, -s * 0.005), width: s * 0.10, height: s * 0.09);
      canvas.drawArc(olho, math.pi * 1.1, math.pi * 0.8, false, luzBrilho);
      canvas.drawArc(olho, math.pi * 1.1, math.pi * 0.8, false, luz);
    }
    final boca = Rect.fromCenter(center: visor.center + Offset(0, s * 0.045), width: s * 0.10, height: s * 0.06);
    canvas.drawArc(boca, math.pi * 0.15, math.pi * 0.7, false, luzBrilho);
    canvas.drawArc(boca, math.pi * 0.15, math.pi * 0.7, false, luz..strokeWidth = s * 0.016);

    // anel violeta (parte da frente, só a metade de baixo passa na frente do corpo)
    canvas.save();
    canvas.translate(anel.center.dx, anel.center.dy);
    canvas.rotate(-0.12);
    canvas.translate(-anel.center.dx, -anel.center.dy);
    canvas.drawArc(anel, math.pi * 0.12, math.pi * 0.76, false,
        _brilho(Paleta.violeta.withValues(alpha: 0.6), s * 0.02)..style = PaintingStyle.stroke
          ..strokeWidth = s * 0.035);
    canvas.drawArc(
        anel,
        math.pi * 0.12,
        math.pi * 0.76,
        false,
        Paint()
          ..style = PaintingStyle.stroke
          ..strokeWidth = s * 0.01
          ..color = Paleta.violetaClaro);
    canvas.restore();
  }

  @override
  bool shouldRepaint(covariant CustomPainter oldDelegate) => false;
}

/// As barrinhas da onda de som (o símbolo do OrquestrIA), centradas em [centro].
void _ondaDeSom(Canvas canvas, Offset centro, double largura, double traco, Color cor) {
  const alturas = [0.25, 0.5, 0.8, 1.0, 0.65, 0.9, 0.55, 0.3];
  final passo = largura / (alturas.length - 1);
  final p = Paint()
    ..color = cor
    ..strokeWidth = traco
    ..strokeCap = StrokeCap.round;
  for (var i = 0; i < alturas.length; i++) {
    final x = centro.dx - largura / 2 + i * passo;
    final h = largura * 0.45 * alturas[i];
    canvas.drawLine(Offset(x, centro.dy - h / 2), Offset(x, centro.dy + h / 2), p);
  }
}

/// O símbolo do OrquestrIA (onda de som) num círculo com degradê. Usado no logo e no alto da barra.
class LogoOnda extends StatelessWidget {
  const LogoOnda({super.key, this.tamanho = 44, this.redondo = true});

  final double tamanho;
  final bool redondo;

  @override
  Widget build(BuildContext context) => Container(
        width: tamanho,
        height: tamanho,
        decoration: BoxDecoration(
          shape: redondo ? BoxShape.circle : BoxShape.rectangle,
          gradient: redondo ? Paleta.degradeLogo : null,
          boxShadow: redondo
              ? [BoxShadow(color: Paleta.violeta.withValues(alpha: 0.55), blurRadius: tamanho * 0.5)]
              : null,
        ),
        child: CustomPaint(painter: _PintorOnda(redondo ? Colors.white : Paleta.azulClaro)),
      );
}

class _PintorOnda extends CustomPainter {
  const _PintorOnda(this.cor);

  final Color cor;

  @override
  void paint(Canvas canvas, Size size) =>
      _ondaDeSom(canvas, size.center(Offset.zero), size.width * 0.62, size.width * 0.07, cor);

  @override
  bool shouldRepaint(covariant _PintorOnda antigo) => antigo.cor != cor;
}

/// As faixas de luz violeta e azul que correm pelo fundo do painel do Maestro.
class OndasDeLuz extends StatelessWidget {
  const OndasDeLuz({super.key});

  @override
  Widget build(BuildContext context) =>
      const RepaintBoundary(child: CustomPaint(painter: _PintorOndas(), size: Size.infinite));
}

class _PintorOndas extends CustomPainter {
  const _PintorOndas();

  @override
  void paint(Canvas canvas, Size size) {
    final w = size.width, h = size.height;
    // manchas de luz
    canvas.drawCircle(Offset(w * 0.78, h * 0.18), h * 0.45,
        Paint()..shader = RadialGradient(colors: [Paleta.violeta.withValues(alpha: 0.35), Colors.transparent])
            .createShader(Rect.fromCircle(center: Offset(w * 0.78, h * 0.18), radius: h * 0.45)));
    canvas.drawCircle(Offset(w * 0.30, h * 0.70), h * 0.5,
        Paint()..shader = RadialGradient(colors: [Paleta.azul.withValues(alpha: 0.22), Colors.transparent])
            .createShader(Rect.fromCircle(center: Offset(w * 0.30, h * 0.70), radius: h * 0.5)));

    // faixas onduladas (várias linhas finas lado a lado, como seda)
    final area = Offset.zero & size;
    for (var i = 0; i < 14; i++) {
      final d = i * h * 0.012;
      final caminho = Path()
        ..moveTo(w * 0.30, h * 0.62 + d)
        ..cubicTo(w * 0.50, h * 0.20 + d, w * 0.68, h * 0.75 + d, w * 1.02, h * 0.08 + d);
      final alfa = 0.10 + 0.25 * (1 - (i - 7).abs() / 7);
      canvas.drawPath(
          caminho,
          Paint()
            ..style = PaintingStyle.stroke
            ..strokeWidth = 1.4
            ..shader = LinearGradient(colors: [
              Colors.transparent,
              Paleta.violeta.withValues(alpha: alfa),
              Paleta.azul.withValues(alpha: alfa),
              Colors.transparent,
            ]).createShader(area));
    }
    // a faixa mais forte, com brilho
    final principal = Path()
      ..moveTo(w * 0.25, h * 0.72)
      ..cubicTo(w * 0.48, h * 0.28, w * 0.70, h * 0.82, w * 1.02, h * 0.16);
    canvas.drawPath(
        principal,
        Paint()
          ..style = PaintingStyle.stroke
          ..strokeWidth = h * 0.05
          ..maskFilter = MaskFilter.blur(BlurStyle.normal, h * 0.03)
          ..shader = LinearGradient(colors: [
            Colors.transparent,
            Paleta.violeta.withValues(alpha: 0.55),
            Paleta.azul.withValues(alpha: 0.55),
            Colors.transparent,
          ]).createShader(area));
  }

  @override
  bool shouldRepaint(covariant CustomPainter oldDelegate) => false;
}

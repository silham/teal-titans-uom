import 'package:flutter/material.dart';

import '../tokens.dart';

/// The PharmaLens magnifier on its teal tile (web: `.brand-mark`).
class BrandMark extends StatelessWidget {
  const BrandMark({super.key, this.size = 40, this.background, this.foreground = Colors.white});
  final double size;

  /// The tile colour; the brand teal by default.
  final Color? background;
  final Color foreground;

  @override
  Widget build(BuildContext context) => ExcludeSemantics(
        child: Container(
          width: size, height: size,
          decoration: BoxDecoration(
            color: background ?? PharmaColors.light.brand,
            borderRadius: BorderRadius.circular(size / 3),
          ),
          alignment: Alignment.center,
          child: CustomPaint(size: Size.square(size * 0.58), painter: MagnifierPainter(foreground)),
        ),
      );
}

/// The web's 16×16 magnifier SVG: a circle and a handle.
class MagnifierPainter extends CustomPainter {
  const MagnifierPainter(this.colour);
  final Color colour;

  @override
  void paint(Canvas canvas, Size size) {
    final s = size.width / 16;
    final stroke = Paint()
      ..color = colour
      ..style = PaintingStyle.stroke
      ..strokeWidth = 1.8 * s
      ..strokeCap = StrokeCap.round;
    canvas.drawCircle(Offset(7 * s, 7 * s), 4.2 * s, stroke);
    canvas.drawLine(Offset(10.2 * s, 10.2 * s), Offset(14 * s, 14 * s), stroke);
  }

  @override
  bool shouldRepaint(MagnifierPainter old) => old.colour != colour;
}

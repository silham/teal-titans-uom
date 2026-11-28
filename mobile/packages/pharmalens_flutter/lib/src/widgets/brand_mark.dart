import 'package:flutter/material.dart';

/// The PharmaLens logo (assets/logo.png, made by scripts/make_brand_assets.py).
class BrandMark extends StatelessWidget {
  const BrandMark({super.key, this.size = 40, this.tile = false});
  final double size;

  /// Sit the logo on a white tile, so its colours stay clear on a coloured background.
  final bool tile;

  @override
  Widget build(BuildContext context) {
    final inner = tile ? size * 0.8 : size;
    final logo = Image.asset('assets/logo.png',
        package: 'pharmalens_flutter', width: inner, height: inner, filterQuality: FilterQuality.medium,
        excludeFromSemantics: true);
    if (!tile) return logo;
    return Container(
      width: size, height: size,
      alignment: Alignment.center,
      decoration: BoxDecoration(color: Colors.white, borderRadius: BorderRadius.circular(size * 0.28)),
      child: logo,
    );
  }
}

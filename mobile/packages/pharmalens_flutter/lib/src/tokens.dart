import 'package:flutter/material.dart';

/// Spacing scale. Use these instead of ad-hoc numbers.
abstract final class Space {
  static const xs = 4.0;
  static const sm = 8.0;
  static const md = 12.0;
  static const lg = 16.0;
  static const xl = 24.0;
  static const xxl = 32.0;
}

/// Corner radii (web: `--radius` and `--radius-sm`).
abstract final class Radii {
  static const card = 18.0;
  static const small = 12.0;
  static const pill = 999.0;
}

/// The two ends of the brand gradient behind header icons (web: `.page-head .ph-icon`).
const brandGradient = [Color(0xFF0B5A54), Color(0xFF15B3A8)];

/// A darker gradient for panels that carry white text.
const brandPanelGradient = [Color(0xFF0B5A54), Color(0xFF0F766E)];

/// The web app's colours (web/app/globals.css), light and dark. Read them with `context.colors`.
///
/// The severity colours (contra, major, warn, review, ok) carry safety meaning: the light values are
/// exactly the web's. [muted] is a shade darker than the web's so small text passes 4.5:1 on [bg].
@immutable
class PharmaColors extends ThemeExtension<PharmaColors> {
  const PharmaColors({
    required this.bg, required this.surface, required this.surface2, required this.line, required this.lineStrong,
    required this.text, required this.muted, required this.brand, required this.onBrand, required this.brandSoft,
    required this.onBrandSoft, required this.contra, required this.contraSoft, required this.major,
    required this.majorSoft, required this.warn, required this.warnSoft, required this.review,
    required this.reviewSoft, required this.ok, required this.okSoft,
  });

  final Color bg, surface, surface2, line, lineStrong, text, muted;
  final Color brand, onBrand, brandSoft, onBrandSoft;
  final Color contra, contraSoft, major, majorSoft, warn, warnSoft, review, reviewSoft, ok, okSoft;

  static const light = PharmaColors(
    bg: Color(0xFFEEF1F3), surface: Color(0xFFFFFFFF), surface2: Color(0xFFF6F8F9),
    line: Color(0xFFE4E9EC), lineStrong: Color(0xFFCFD7DC), text: Color(0xFF16232B), muted: Color(0xFF586973),
    brand: Color(0xFF0F766E), onBrand: Color(0xFFFFFFFF), brandSoft: Color(0xFFE3F3F1), onBrandSoft: Color(0xFF0B5A54),
    contra: Color(0xFF8F1220), contraSoft: Color(0xFFFBE9EB), major: Color(0xFFB3400D), majorSoft: Color(0xFFFDEEE4),
    warn: Color(0xFF7A5A00), warnSoft: Color(0xFFFBF3D3), review: Color(0xFF3D4F66), reviewSoft: Color(0xFFE9EDF3),
    ok: Color(0xFF1D6B3C), okSoft: Color(0xFFE4F4EA),
  );

  static const dark = PharmaColors(
    bg: Color(0xFF0E1417), surface: Color(0xFF161E23), surface2: Color(0xFF1D272D),
    line: Color(0xFF2A373E), lineStrong: Color(0xFF42525B), text: Color(0xFFE6EDF0), muted: Color(0xFF9FB0B9),
    brand: Color(0xFF4CC4B8), onBrand: Color(0xFF00201D), brandSoft: Color(0xFF123D3A), onBrandSoft: Color(0xFF96E6DD),
    contra: Color(0xFFFFB3BA), contraSoft: Color(0xFF45151C), major: Color(0xFFFFB68A), majorSoft: Color(0xFF42210D),
    warn: Color(0xFFF0CE6A), warnSoft: Color(0xFF382C0A), review: Color(0xFFBDCBE0), reviewSoft: Color(0xFF242E3E),
    ok: Color(0xFF8FDAA9), okSoft: Color(0xFF133422),
  );

  @override
  PharmaColors copyWith() => this;

  @override
  PharmaColors lerp(PharmaColors? other, double t) {
    if (other == null) return this;
    Color mix(Color a, Color b) => Color.lerp(a, b, t)!;
    return PharmaColors(
      bg: mix(bg, other.bg), surface: mix(surface, other.surface), surface2: mix(surface2, other.surface2),
      line: mix(line, other.line), lineStrong: mix(lineStrong, other.lineStrong), text: mix(text, other.text),
      muted: mix(muted, other.muted), brand: mix(brand, other.brand), onBrand: mix(onBrand, other.onBrand),
      brandSoft: mix(brandSoft, other.brandSoft), onBrandSoft: mix(onBrandSoft, other.onBrandSoft),
      contra: mix(contra, other.contra), contraSoft: mix(contraSoft, other.contraSoft), major: mix(major, other.major),
      majorSoft: mix(majorSoft, other.majorSoft), warn: mix(warn, other.warn), warnSoft: mix(warnSoft, other.warnSoft),
      review: mix(review, other.review), reviewSoft: mix(reviewSoft, other.reviewSoft), ok: mix(ok, other.ok),
      okSoft: mix(okSoft, other.okSoft),
    );
  }
}

extension PharmaColorsContext on BuildContext {
  PharmaColors get colors => Theme.of(this).extension<PharmaColors>() ?? PharmaColors.light;
}

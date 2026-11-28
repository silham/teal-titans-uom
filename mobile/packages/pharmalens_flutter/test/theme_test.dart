import 'dart:async';
import 'dart:io';
import 'dart:math';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:pharmalens_api/pharmalens_api.dart';
import 'package:pharmalens_flutter/pharmalens_flutter.dart';

double contrast(Color a, Color b) {
  final x = a.computeLuminance(), y = b.computeLuminance();
  return (max(x, y) + 0.05) / (min(x, y) + 0.05);
}

void main() {
  for (final (name, c) in [('light', PharmaColors.light), ('dark', PharmaColors.dark)]) {
    test('$name colours pass 4.5:1 wherever they carry text', () {
      final pairs = {
        'text on bg': (c.text, c.bg), 'text on surface': (c.text, c.surface),
        'muted on bg': (c.muted, c.bg), 'muted on surface': (c.muted, c.surface),
        'muted on surface2': (c.muted, c.surface2), 'button': (c.onBrand, c.brand),
        'brand soft': (c.onBrandSoft, c.brandSoft), 'contra': (c.contra, c.contraSoft),
        'major': (c.major, c.majorSoft), 'warn': (c.warn, c.warnSoft), 'review': (c.review, c.reviewSoft),
        'ok': (c.ok, c.okSoft),
      };
      for (final MapEntry(:key, value: (fg, bg)) in pairs.entries) {
        expect(contrast(fg, bg), greaterThanOrEqualTo(4.5), reason: '$name: $key');
      }
    });
  }

  test('the light severity colours are the web app\'s', () {
    final css = File('../../../web/app/globals.css').readAsStringSync();
    const c = PharmaColors.light;
    final expected = {
      'contra': c.contra, 'contra-soft': c.contraSoft, 'major': c.major, 'major-soft': c.majorSoft,
      'moderate': c.warn, 'moderate-soft': c.warnSoft, 'review': c.review, 'review-soft': c.reviewSoft,
      'ok': c.ok, 'ok-soft': c.okSoft, 'brand': c.brand, 'bg': c.bg, 'line': c.line,
    };
    for (final MapEntry(:key, :value) in expected.entries) {
      final hex = (value.toARGB32() & 0xFFFFFF).toRadixString(16).padLeft(6, '0');
      expect(css, contains('--$key: #$hex;'), reason: key);
    }
  });

  test('both themes carry their colours', () {
    expect(pharmaLensTheme().extension<PharmaColors>(), PharmaColors.light);
    expect(pharmaLensTheme(brightness: Brightness.dark).extension<PharmaColors>(), PharmaColors.dark);
  });

  test('errors are described for people, never as exception text', () {
    expect(friendlyError(ApiException(409, 'Already answered.')), 'Already answered.');
    for (final e in [const SocketException('refused'), TimeoutException('slow')]) {
      expect(friendlyError(e, offline: 'offline'), 'offline');
    }
    expect(friendlyError(const FormatException('<html>'), generic: 'generic'), 'generic');
  });
}

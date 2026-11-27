import 'dart:typed_data';

import 'package:image/image.dart' as img;

/// What the phone checks about a prescription photo before sending it. Measured on a copy scaled to
/// 640 pixels wide, so the numbers do not depend on the camera.
class PhotoQuality {
  PhotoQuality({required this.sharpness, required this.glare, required this.brightness, required this.warnings});

  /// Variance of the Laplacian: low means blurred.
  final double sharpness;

  /// Share of pixels with blown highlights, counted only when the page itself is not white.
  final double glare;

  /// Mean brightness, 0 (black) to 255 (white).
  final double brightness;
  final List<String> warnings;

  bool get ok => warnings.isEmpty;

  Map<String, Object?> toJson() => {
        'sharpness': double.parse(sharpness.toStringAsFixed(1)),
        'glare': double.parse(glare.toStringAsFixed(3)),
        'brightness': double.parse(brightness.toStringAsFixed(1)),
        'warnings': warnings,
      };
}

const blurThreshold = 120.0;
const glareThreshold = 0.03;
const darkThreshold = 70.0;

/// Checks a photo. Throws [FormatException] if it cannot be read as an image.
PhotoQuality checkPhoto(Uint8List bytes) {
  final decoded = img.decodeImage(bytes);
  if (decoded == null) throw const FormatException('This is not a photo the app can read.');
  final small = decoded.width > 640 ? img.copyResize(decoded, width: 640) : decoded;
  final w = small.width, h = small.height;
  final lum = Float64List(w * h);
  var sum = 0.0, blown = 0;
  for (var y = 0; y < h; y++) {
    for (var x = 0; x < w; x++) {
      final p = small.getPixel(x, y);
      final l = 0.299 * p.r + 0.587 * p.g + 0.114 * p.b;
      lum[y * w + x] = l.toDouble();
      sum += l;
      if (l >= 250) blown++;
    }
  }
  final brightness = sum / (w * h);
  var lapSum = 0.0, lapSq = 0.0, n = 0;
  for (var y = 1; y < h - 1; y++) {
    for (var x = 1; x < w - 1; x++) {
      final i = y * w + x;
      final v = 4 * lum[i] - lum[i - 1] - lum[i + 1] - lum[i - w] - lum[i + w];
      lapSum += v;
      lapSq += v * v;
      n++;
    }
  }
  final mean = n == 0 ? 0.0 : lapSum / n;
  final sharpness = n == 0 ? 0.0 : lapSq / n - mean * mean;
  final blownShare = blown / (w * h);
  // A white page (a scan or a screenshot) is mostly "blown" and that is fine; glare is bright patches on
  // a page that is otherwise darker.
  final glare = blownShare > 0.7 ? 0.0 : blownShare;
  final warnings = <String>[
    if (sharpness < blurThreshold) 'it looks blurred',
    if (glare > glareThreshold) 'there is glare on the page',
    if (brightness < darkThreshold) 'it is too dark',
  ];
  return PhotoQuality(sharpness: sharpness, glare: glare, brightness: brightness, warnings: warnings);
}

import 'dart:io';
import 'dart:typed_data';

import 'package:flutter_test/flutter_test.dart';
import 'package:image/image.dart' as img;
import 'package:scanner/quality.dart';

img.Image fixture() => img.decodeImage(File('../../../data/fixtures/prescriptions/rx_f001.png').readAsBytesSync())!;

void main() {
  test('a sharp page passes', () {
    final q = checkPhoto(img.encodePng(fixture()));
    expect(q.warnings, isEmpty);
    expect(q.sharpness, greaterThan(blurThreshold * 5));
  });

  test('a blurred page is flagged', () {
    final q = checkPhoto(img.encodePng(img.gaussianBlur(fixture(), radius: 4)));
    expect(q.warnings, contains('it looks blurred'));
  });

  test('bright patches on a grey page are glare; a white page is not', () {
    final page = img.adjustColor(fixture(), brightness: 0.78); // paper ~200, like a photo of paper
    img.fillCircle(page, x: 300, y: 300, radius: 120, color: img.ColorRgb8(255, 255, 255));
    expect(checkPhoto(img.encodePng(page)).warnings, contains('there is glare on the page'));
    expect(checkPhoto(img.encodePng(fixture())).glare, 0);
  });

  test('a dark page is flagged', () {
    final q = checkPhoto(img.encodePng(img.adjustColor(fixture(), brightness: 0.2)));
    expect(q.warnings, contains('it is too dark'));
  });

  test('something that is not an image is refused', () {
    expect(() => checkPhoto(Uint8List.fromList([1, 2, 3, 4])), throwsFormatException);
  });
}

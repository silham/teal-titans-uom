// The real scanner app on a simulator against the local development API (SEED_DEMO, mock reader).
//
// A simulator has no camera and a test cannot drive the photo picker, so this test feeds the app a
// bundled sample photo and a patient's code fetched from the API (TestSources). Everything after that
// is real: pairing, the photo checks, the review screen, delivery to a page waiting at the desk, and
// unpairing. Run with:
//   flutter drive --driver=test_driver/integration_test.dart --target=integration_test/app_test.dart
import 'dart:async';
import 'dart:convert';
import 'dart:typed_data';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:integration_test/integration_test.dart';
import 'package:pharmalens_api/pharmalens_api.dart' show MemoryTokenStore;
import 'package:pharmalens_flutter/pharmalens_flutter.dart' show apiBaseUrl;
import 'package:scanner/main.dart' as app;
import 'package:scanner/sources.dart';

class TestSources implements ScanSources {
  Uint8List? photo;
  String? code;
  @override
  Future<Uint8List?> takePhoto({required bool fromLibrary}) async => photo;
  @override
  Future<String?> scanCode(BuildContext context, {required String title}) async => code;
  @override
  Future<String?> codeFromLibrary() async => code;
}

/// The web page at the desk, played over HTTP as the demo counter staff.
class Desk {
  final api = apiBaseUrl();
  late String cookie;
  Future<void> signIn() async {
    final r = await http.post(api.resolve('/api/auth/login'), headers: {'content-type': 'application/json'},
        body: jsonEncode({'identifier': 'staff', 'password': 'staff'}));
    cookie = r.headers['set-cookie']!.split(';').first;
  }

  Future<Map<String, dynamic>> post(String path, [Object? body]) async {
    final r = await http.post(api.resolve(path), headers: {'content-type': 'application/json', 'cookie': cookie},
        body: jsonEncode(body ?? {}));
    return jsonDecode(r.body) as Map<String, dynamic>;
  }

  Future<Map<String, dynamic>> get(String path) async =>
      jsonDecode((await http.get(api.resolve(path), headers: {'cookie': cookie})).body) as Map<String, dynamic>;

  Future<Uint8List> sample() async =>
      (await http.get(api.resolve('/api/samples/rx_f001.png'), headers: {'cookie': cookie})).bodyBytes;
}

Future<String> patientCode() async {
  final api = apiBaseUrl();
  final tokens = jsonDecode((await http.post(api.resolve('/api/auth/token'), headers: {'content-type': 'application/json'},
      body: jsonEncode({'identifier': 'patient', 'password': 'patient'}))).body) as Map<String, dynamic>;
  final code = await http.post(api.resolve('/api/me/consent/share-code'),
      headers: {'authorization': 'Bearer ${tokens['access_token']}', 'content-type': 'application/json'}, body: '{}');
  return (jsonDecode(code.body) as Map<String, dynamic>)['qr'] as String;
}

Future<void> waitFor(WidgetTester tester, Finder finder, {int seconds = 20}) async {
  for (var i = 0; i < seconds * 4; i++) {
    await tester.pump(const Duration(milliseconds: 250));
    if (finder.evaluate().isNotEmpty) return;
  }
  throw TestFailure('Timed out waiting for $finder');
}

void main() {
  final binding = IntegrationTestWidgetsFlutterBinding.ensureInitialized();
  Future<void> shot(WidgetTester tester, String name) async {
    await tester.pumpAndSettle();
    await binding.takeScreenshot(name);
  }

  testWidgets('pair, send a photo to the desk, scan a patient code, unpair', (tester) async {
    final desk = Desk();
    await desk.signIn();
    final sources = TestSources()..photo = await desk.sample();
    app.runScanner(sources, store: MemoryTokenStore()); // a fresh, unpaired install
    await waitFor(tester, find.text('Pair this phone'));
    await shot(tester, '01-pair');

    final pairing = await desk.post('/api/scanning/pairings');
    await tester.enterText(find.byKey(const Key('pairing-code')), pairing['code'] as String);
    await tester.tap(find.text('Pair'));
    await waitFor(tester, find.text('Paired to Counter staff (demo) at Demo Pharmacy (synthetic)'));
    expect((await desk.get('/api/scanning/pairings/${pairing['pairing_id']}'))['status'], 'paired');

    // The desk opens "Take the photo with your phone" and keeps checking in, as the page does.
    final session = await desk.post('/api/scanning/sessions', {'purpose': 'prescription_image'});
    final keepAlive = Timer.periodic(const Duration(seconds: 2), (_) => desk.get('/api/scanning/sessions/${session['session_id']}'));
    await waitFor(tester, find.text('Your screen is waiting for a prescription photo'));
    await shot(tester, '02-desk-waiting');

    await tester.tap(find.text('Photograph a prescription'));
    await waitFor(tester, find.text('Check the photo'));
    expect(find.textContaining('looks sharp and evenly lit'), findsOneWidget);
    await shot(tester, '03-review');
    await tester.tap(find.text('Send'));
    await waitFor(tester, find.text('Sent to your screen at the desk.'));
    final filled = await desk.get('/api/scanning/sessions/${session['session_id']}');
    keepAlive.cancel();
    expect(filled['status'], 'filled');
    expect(((filled['scan'] as Map)['quality'] as Map)['warnings'], isEmpty);
    await shot(tester, '04-sent');

    // The demo patient shows their code; this pharmacy already holds standing demo consent.
    sources.code = await patientCode();
    await tester.tap(find.text('Scan a code from the patient\'s app'));
    await waitFor(tester, find.textContaining('Consent is already in force'));
    await shot(tester, '05-patient-code');
    // An e-prescription code now goes to the API, which refuses one that is not real (the API tests cover redeeming).
    sources.code = 'pharmalens:erx:ABCDEFGHJK';
    await tester.tap(find.text('Scan a code from the patient\'s app'));
    await waitFor(tester, find.textContaining('expired or was already used'));

    await tester.tap(find.byTooltip('Unpair this phone'));
    await tester.pumpAndSettle();
    await tester.tap(find.widgetWithText(FilledButton, 'Unpair'));
    await waitFor(tester, find.text('Pair this phone'));
  });
}

import 'dart:convert';
import 'dart:io';
import 'dart:typed_data';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:pharmalens_api/pharmalens_api.dart';
import 'package:scanner/main.dart';
import 'package:scanner/quality.dart';
import 'package:scanner/sources.dart';
import 'package:scanner/state.dart';

class FakeSources implements ScanSources {
  Uint8List? photo;
  String? code;
  @override
  Future<Uint8List?> takePhoto({required bool fromLibrary}) async => photo;
  @override
  Future<String?> scanCode(BuildContext context, {required String title}) async => code;
  @override
  Future<String?> codeFromLibrary() async => code;
}

class FakeApi {
  final requests = <http.BaseRequest>[];
  final bodies = <String>[];
  List<Map<String, dynamic>> waiting = [];
  bool unpaired = false;

  http.Response _json(Object body, [int status = 200]) =>
      http.Response(jsonEncode(body), status, headers: {'content-type': 'application/json'});

  late final client = MockClient((request) async {
    requests.add(request);
    bodies.add(latin1.decode(request.bodyBytes)); // uploads are binary
    final path = request.url.path;
    if (unpaired && path.startsWith('/api/scanner/')) return _json({'detail': 'This phone is no longer paired.'}, 401);
    switch (path) {
      case '/api/auth/pair':
        final code = (jsonDecode(bodies.last) as Map)['code'];
        if (code != 'good-pairing-code-123') return _json({'detail': 'This pairing code is not valid.'}, 400);
        return _json({'access_token': 'a', 'token_type': 'bearer', 'expires_in': 900, 'refresh_token': 'r',
            'device_id': 'dev_1', 'member_name': 'Counter staff', 'organisation_name': 'Demo Pharmacy'});
      case '/api/auth/refresh':
        return _json({'detail': 'Sign in again.'}, 401);
      case '/api/scanner/me':
        return _json({'device_id': 'dev_1', 'member_name': 'Counter staff', 'organisation_name': 'Demo Pharmacy', 'roles': ['staff']});
      case '/api/scanner/sessions':
        return _json(waiting);
      case '/api/scanner/scans/image':
        return _json({'scan_id': 'scan_1', 'delivered': 'desk', 'message': 'Sent to your screen at the desk.'}, 201);
      case '/api/scanner/scans/e-prescription':
        return _json({'scan_id': 'scan_3', 'delivered': 'tray',
            'message': 'E-prescription received. It is in the incoming scans on the web.'}, 201);
      case '/api/scanner/scans/patient-code':
        return _json({'scan_id': 'scan_2', 'delivered': 'tray', 'message': 'Sent. The patient is asked to allow access in their app.'}, 201);
    }
    return _json({'detail': 'not in the fake API'}, 404);
  });
}

Future<(ScannerState, FakeSources)> pumpScanner(WidgetTester tester, FakeApi api) async {
  final sources = FakeSources();
  late final ScannerState state;
  final store = MemoryTokenStore();
  final client = PharmaLensClient(baseUrl: Uri.parse('http://api.test/'), store: store, httpClient: api.client,
      onSignedOut: () => state.lost());
  state = ScannerState(client: client, store: store, sources: sources, platform: 'ios',
      checkPhoto: (photo) async => checkPhoto(photo));
  await tester.pumpWidget(ScannerApp(state: state));
  await state.start();
  await tester.pumpAndSettle();
  return (state, sources);
}

Future<void> pairByTyping(WidgetTester tester, String code) async {
  await tester.enterText(find.byKey(const Key('pairing-code')), code);
  await tester.tap(find.text('Pair'));
  await tester.pumpAndSettle();
}

void main() {
  final rx = File('../../../data/fixtures/prescriptions/rx_f001.png').readAsBytesSync();

  testWidgets('pairing with a typed code; a wrong code is explained', (tester) async {
    final api = FakeApi();
    final (state, _) = await pumpScanner(tester, api);
    await pairByTyping(tester, 'wrong-pairing-code-1');
    expect(find.text('This pairing code is not valid.'), findsOneWidget);
    await pairByTyping(tester, 'good-pairing-code-123');
    expect(find.text('Paired to Counter staff at Demo Pharmacy'), findsOneWidget);
    expect(find.text('Nothing waiting at the desk'), findsOneWidget);
    state.dispose();
  });

  testWidgets('a photo goes to the page waiting at the desk, with its checks', (tester) async {
    final api = FakeApi()
      ..waiting = [{'session_id': 'cap_1', 'purpose': 'prescription_image',
          'created_at': '2026-11-27T01:00:00Z', 'expires_at': '2026-11-27T01:10:00Z'}];
    final (state, sources) = await pumpScanner(tester, api);
    await pairByTyping(tester, 'good-pairing-code-123');
    await tester.runAsync(() => state.refreshWaiting());
    await tester.pumpAndSettle();
    expect(find.text('Your screen is waiting for a prescription photo'), findsOneWidget);

    sources.photo = rx;
    await tester.runAsync(() async {
      await tester.tap(find.text('Photograph a prescription'));
      for (var i = 0; i < 50 && find.text('Check the photo').evaluate().isEmpty; i++) {
        await Future<void>.delayed(const Duration(milliseconds: 100));
        await tester.pump();
      }
    });
    expect(find.textContaining('looks sharp and evenly lit'), findsOneWidget);
    await tester.tap(find.text('Send'));
    await tester.runAsync(() async {
      for (var i = 0; i < 50 && find.text('Sent to your screen at the desk.').evaluate().isEmpty; i++) {
        await Future<void>.delayed(const Duration(milliseconds: 100));
        await tester.pump();
      }
    });
    await tester.pumpAndSettle();
    expect(find.text('Sent to your screen at the desk.'), findsOneWidget);
    final at = api.requests.indexWhere((r) => r.url.path == '/api/scanner/scans/image');
    expect(api.requests[at].headers['content-type'], startsWith('multipart/form-data'));
    final upload = api.bodies[at];
    expect(upload, contains('name="session_id"\r\n\r\ncap_1'));
    expect(upload, contains('"warnings":[]'));
    expect(upload, contains('filename="prescription.png"'));
    state.dispose();
  });

  testWidgets('codes: patient and e-prescription codes are sent; others are explained', (tester) async {
    final api = FakeApi();
    final (state, sources) = await pumpScanner(tester, api);
    await pairByTyping(tester, 'good-pairing-code-123');

    sources.code = 'pharmalens:consent:abcdefghijklmnop';
    await tester.tap(find.text('Scan a code from the patient\'s app'));
    await tester.pumpAndSettle();
    expect(find.text('Sent. The patient is asked to allow access in their app.'), findsOneWidget);
    final sentAt = api.requests.indexWhere((r) => r.url.path == '/api/scanner/scans/patient-code');
    expect(api.bodies[sentAt], contains('pharmalens:consent:abcdefghijklmnop'));

    sources.code = 'pharmalens:erx:ABCDEFGHJK';
    await tester.tap(find.text('Scan a code from the patient\'s app'));
    await tester.pumpAndSettle();
    expect(find.text('E-prescription received. It is in the incoming scans on the web.'), findsOneWidget);
    final erxAt = api.requests.indexWhere((r) => r.url.path == '/api/scanner/scans/e-prescription');
    expect(api.bodies[erxAt], contains('pharmalens:erx:ABCDEFGHJK'));

    sources.code = 'https://example.com';
    await tester.tap(find.text('Scan a code from the patient\'s app'));
    await tester.pumpAndSettle();
    expect(find.textContaining('not a PharmaLens code'), findsOneWidget);
    state.dispose();
  });

  testWidgets('unpaired on the web: back to the pairing screen', (tester) async {
    final api = FakeApi();
    final (state, _) = await pumpScanner(tester, api);
    await pairByTyping(tester, 'good-pairing-code-123');
    api.unpaired = true;
    await tester.runAsync(() => state.refreshWaiting());
    await tester.pumpAndSettle();
    expect(find.text('Pair this phone'), findsOneWidget);
    state.dispose();
  });
}

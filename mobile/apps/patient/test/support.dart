// A fake PharmaLens API and the helpers the widget tests share.
import 'dart:convert';
import 'dart:io';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:patient/app_state.dart';
import 'package:patient/main.dart';
import 'package:patient/screen_boost.dart';
import 'package:pharmalens_api/pharmalens_api.dart';
import 'package:pharmalens_flutter/pharmalens_flutter.dart';

/// A fake PharmaLens API: enough of it to drive the app's screens.
class FakeApi {
  final calls = <String>[];
  final approvals = <Map<String, dynamic>>[];
  final added = <Map<String, dynamic>>[];

  /// Bodies of other calls that change something, by path.
  final sent = <String, Map<String, dynamic>>{};
  bool unverified = false;

  /// While true every call fails as if the phone had no connection.
  bool offline = false;
  Object? allergies; // null: not known
  List<Map<String, dynamic>> pending = [];
  List<Map<String, dynamic>> entries = [];
  List<Map<String, dynamic>> prescriptions = [];
  List<Map<String, dynamic>> grants = [];
  List<Map<String, dynamic>> log = [];
  List<Map<String, dynamic>> dispensed = [];

  int count(String call) => calls.where((c) => c == call).length;

  http.Response _json(Object body, [int status = 200, Map<String, String> headers = const {}]) => http.Response.bytes(
      utf8.encode(jsonEncode(body)), status, headers: {'content-type': 'application/json; charset=utf-8', ...headers});

  late final client = MockClient((request) async {
    final path = request.url.path;
    calls.add('${request.method} $path');
    if (offline) throw http.ClientException('SocketException: Connection refused', request.url);
    if (request.method == 'POST' && request.body.isNotEmpty) {
      sent[path] = jsonDecode(request.body) as Map<String, dynamic>;
    }
    switch (path) {
      case '/api/auth/register':
        return _json({'status': 'check_email'}, 202);
      case '/api/auth/verify-email':
        unverified = false;
        return _json({'status': 'verified'});
      case '/api/auth/token':
        if (unverified) {
          return _json({'detail': 'Verify your email address first.'}, 403, {'x-error-code': 'email_unverified'});
        }
        return _json({
          'access_token': 'a', 'token_type': 'bearer', 'expires_in': 900, 'refresh_token': 'r',
          'account': {'account_id': 'acc', 'display_name': 'Ruwan', 'email': 'r@example.test', 'kind': 'patient', 'patient_id': 'pt'},
        });
      case '/api/auth/revoke':
      case '/api/auth/resend-verification':
        return _json({'status': 'check_email'}, 202);
      case '/api/me/consent/requests':
        return _json(pending);
      case '/api/me/profile':
        return _json({
          'record': {'patient_id': 'pt', 'name': 'Ruwan', 'age': 45, 'sex': 'M', 'allergies': allergies, 'active_medications': <Object>[]},
          'entries': entries, 'dispensed': dispensed, 'nic_masked': '••••••••7650',
          'account': {'account_id': 'acc', 'display_name': 'Ruwan', 'email': 'r@example.test', 'kind': 'patient'},
        });
      case '/api/me/entries':
        added.add(jsonDecode(request.body) as Map<String, dynamic>);
        return _json({'entry_id': 'e_new'}, 201);
      case '/api/me/consent/share-code':
        return _json({'code': 'abc', 'qr': 'pharmalens:consent:abc',
            'expires_at': DateTime.now().toUtc().add(const Duration(minutes: 5)).toIso8601String()});
      case '/api/me/prescriptions':
        return _json(prescriptions);
      case '/api/me/consent/grants':
        return _json(grants);
      case '/api/me/access-log':
        return _json(log);
    }
    if (path.startsWith('/api/me/prescriptions/') && path.endsWith('/code')) {
      return _json({'code': 'ABCDEFGHJK', 'display': 'ABCDE-FGHJK', 'qr': 'pharmalens:erx:ABCDEFGHJK',
          'expires_at': DateTime.now().toUtc().add(const Duration(minutes: 5)).toIso8601String()});
    }
    if (path.endsWith('/deny')) {
      pending = [];
      return _json({'status': 'denied'});
    }
    if (path.endsWith('/dispute') || path.endsWith('/end')) return _json({'status': 'ok'});
    if (path.endsWith('/approve')) {
      approvals.add(jsonDecode(request.body) as Map<String, dynamic>);
      pending = [];
      return _json({'grant_id': 'g', 'scope': approvals.last['scope'], 'duration_hours': 24});
    }
    if (path.endsWith('/revoke') && path.startsWith('/api/me/consent/grants/')) {
      grants = [for (final g in grants) {...g, 'live': false, 'revoked_at': '2026-11-27T02:00:00Z'}];
      return _json({'status': 'ok'});
    }
    return _json({'detail': 'not in the fake API: $path'}, 404);
  });
}

Map<String, dynamic> request(String id, String organisation,
        {String purpose = 'consult', List<String> scope = const ['allergies']}) =>
    {
      'request_id': id, 'purpose': purpose, 'scope': scope, 'duration_hours': 72,
      'created_at': '2026-11-27T01:00:00Z', 'expires_at': '2026-11-27T01:15:00Z',
      'organisation_name': organisation, 'organisation_kind': 'clinic', 'requester_name': 'Dr. Demo',
    };

Map<String, dynamic> grant(String id, String organisation) => {
      'grant_id': id, 'purpose': 'consult', 'scope': ['allergies', 'active_medications'], 'method': 'app',
      'created_at': '2026-11-27T01:00:00Z', 'expires_at': '2026-12-27T01:00:00Z', 'revoked_at': null,
      'organisation_name': organisation, 'organisation_kind': 'clinic', 'live': true,
    };

Map<String, dynamic> entry(String id, String kind, Map<String, Object> body,
        {String source = 'patient', bool current = true, String status = 'active'}) =>
    {
      'entry_id': id, 'kind': kind, 'body': body, 'source': source, 'origin': 'stated', 'status': status,
      'current': current, 'own': source == 'patient', 'created_at': '2026-11-20T01:00:00Z', 'valid_until': null,
      'organisation_name': source == 'patient' ? null : 'Demo Pharmacy', 'author_name': null,
      'ended_at': null, 'ended_by_role': null, 'end_reason': null, 'disputed_at': null, 'dispute_note': null,
    };

class RecordingBoost implements ScreenBoost {
  final events = <String>[];
  @override
  Future<void> on() async => events.add('on');
  @override
  Future<void> off() async => events.add('off');
}

/// The bundled fonts, so layouts are measured as on a phone and not with the test font's square glyphs.
Future<void> loadFonts() async {
  const dir = '../../packages/pharmalens_flutter/fonts';
  for (final family in ['Inter', 'Poppins', 'NotoSansSinhala', 'NotoSansTamil']) {
    final loader = FontLoader('packages/pharmalens_flutter/$family');
    final files = Directory(dir).listSync().whereType<File>()
        .where((f) => f.uri.pathSegments.last.startsWith('$family-'));
    for (final file in files) {
      loader.addFont(Future.value(ByteData.sublistView(file.readAsBytesSync())));
    }
    await loader.load();
  }
}

/// Settings on a phone that has already been through the introduction.
MemoryPrefsStore seenIntroduction() => MemoryPrefsStore({'onboarded': '1'});

/// The app on a phone-sized screen, started and signed out.
Future<AppState> pumpApp(WidgetTester tester, FakeApi api,
    {Size size = const Size(390, 844), RecordingBoost? boost, MemoryPrefsStore? prefs}) async {
  tester.view.physicalSize = size;
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  late final AppState state;
  final store = MemoryTokenStore();
  final client = PharmaLensClient(baseUrl: Uri.parse('http://api.test/'), store: store, httpClient: api.client,
      onSignedOut: () => state.signedOutByServer());
  state = AppState(client: client, store: store, platform: 'ios', screen: boost ?? RecordingBoost(),
      prefs: prefs ?? seenIntroduction());
  await tester.pumpWidget(PatientApp(state: state));
  await state.start();
  await tester.pumpAndSettle();
  return state;
}

/// Scroll to [finder] if need be, then tap it.
Future<void> tapOn(WidgetTester tester, Finder finder) async {
  await tester.ensureVisible(finder);
  await tester.pumpAndSettle();
  await tester.tap(finder);
  await tester.pumpAndSettle();
}

Future<void> signIn(WidgetTester tester) async {
  await tester.enterText(find.byKey(const Key('email')), 'r@example.test');
  await tester.enterText(find.byKey(const Key('password')), 'a-long-password');
  await tapOn(tester, find.byType(FilledButton)); // the only one there, whatever the language
}

/// Switch tabs with the navigation bar.
Future<void> openTab(WidgetTester tester, String label) =>
    tapOn(tester, find.descendant(of: find.byType(NavigationBar), matching: find.text(label)));

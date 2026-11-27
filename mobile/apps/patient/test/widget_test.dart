import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:patient/app_state.dart';
import 'package:patient/main.dart';
import 'package:pharmalens_api/pharmalens_api.dart';

/// A fake PharmaLens API: enough of it to drive the app's screens.
class FakeApi {
  final calls = <String>[];
  final approvals = <Map<String, dynamic>>[];
  bool unverified = false;
  Object? allergies; // null: not known
  List<Map<String, dynamic>> pending = [];
  List<Map<String, dynamic>> entries = [];

  http.Response _json(Object body, [int status = 200, Map<String, String> headers = const {}]) =>
      http.Response(jsonEncode(body), status, headers: {'content-type': 'application/json', ...headers});

  late final client = MockClient((request) async {
    final path = request.url.path;
    calls.add('${request.method} $path');
    switch (path) {
      case '/api/auth/token':
        if (unverified) {
          return _json({'detail': 'Verify your email address first.'}, 403, {'x-error-code': 'email_unverified'});
        }
        return _json({
          'access_token': 'a', 'token_type': 'bearer', 'expires_in': 900, 'refresh_token': 'r',
          'account': {'account_id': 'acc', 'display_name': 'Ruwan', 'email': 'r@example.test', 'kind': 'patient', 'patient_id': 'pt'},
        });
      case '/api/auth/resend-verification':
        return _json({'status': 'check_email'}, 202);
      case '/api/me/consent/requests':
        return _json(pending);
      case '/api/me/profile':
        return _json({
          'record': {'patient_id': 'pt', 'name': 'Ruwan', 'age': 45, 'sex': 'M', 'allergies': allergies, 'active_medications': <Object>[]},
          'entries': entries, 'dispensed': <Object>[], 'nic_masked': '••••••••7650',
          'account': {'account_id': 'acc', 'display_name': 'Ruwan', 'email': 'r@example.test', 'kind': 'patient'},
        });
      case '/api/me/consent/share-code':
        return _json({'code': 'abc', 'qr': 'pharmalens:consent:abc',
            'expires_at': DateTime.now().toUtc().add(const Duration(minutes: 5)).toIso8601String()});
      case '/api/me/consent/grants':
      case '/api/me/access-log':
        return _json(<Object>[]);
    }
    if (path.endsWith('/approve')) {
      approvals.add(jsonDecode(request.body) as Map<String, dynamic>);
      pending = [];
      return _json({'grant_id': 'g', 'scope': approvals.last['scope'], 'duration_hours': 24});
    }
    return _json({'detail': 'not in the fake API: $path'}, 404);
  });
}

Future<AppState> pumpApp(WidgetTester tester, FakeApi api) async {
  late final AppState state;
  final store = MemoryTokenStore();
  final client = PharmaLensClient(baseUrl: Uri.parse('http://api.test/'), store: store, httpClient: api.client,
      onSignedOut: () => state.signedOutByServer());
  state = AppState(client: client, store: store, platform: 'ios');
  await tester.pumpWidget(PatientApp(state: state));
  await state.start();
  await tester.pumpAndSettle();
  return state;
}

Future<void> signIn(WidgetTester tester) async {
  await tester.enterText(find.byKey(const Key('email')), 'r@example.test');
  await tester.enterText(find.byKey(const Key('password')), 'a-long-password');
  await tester.tap(find.text('Sign in'));
  await tester.pumpAndSettle();
}

void main() {
  testWidgets('"not known" and "none" read differently on the record', (tester) async {
    final api = FakeApi();
    final state = await pumpApp(tester, api);
    await signIn(tester);
    await tester.tap(find.text('My record'));
    await tester.pumpAndSettle();
    expect(find.textContaining('Not recorded yet. A pharmacy will ask you'), findsOneWidget); // allergies: null
    expect(find.text('None recorded'), findsOneWidget); // current medicines: []
    state.dispose();
  });

  testWidgets('allowing a request shares only what is ticked', (tester) async {
    final api = FakeApi()
      ..pending = [{
        'request_id': 'cr_1', 'purpose': 'consult', 'scope': ['allergies', 'active_medications', 'history'],
        'duration_hours': 72, 'created_at': '2026-11-27T01:00:00Z', 'expires_at': '2026-11-27T01:15:00Z',
        'organisation_name': 'Demo Clinic', 'organisation_kind': 'clinic', 'requester_name': 'Dr. Demo',
      }];
    final state = await pumpApp(tester, api);
    await signIn(tester);
    expect(find.text('Demo Clinic is asking to see your record'), findsOneWidget);
    await tester.tap(find.text('Medical history'));
    await tester.pump();
    await tester.tap(find.text('Allow'));
    await tester.pumpAndSettle();
    expect(api.approvals.single['scope'], ['allergies', 'active_medications']);
    expect(find.text('Demo Clinic is asking to see your record'), findsNothing);
    state.dispose();
  });

  testWidgets('an unverified account is sent to the code screen', (tester) async {
    final api = FakeApi()..unverified = true;
    final state = await pumpApp(tester, api);
    await signIn(tester);
    expect(find.text('Check your email'), findsOneWidget);
    expect(api.calls, contains('POST /api/auth/resend-verification'));
    state.dispose();
  });

  testWidgets('showing my code: a QR that closes once the pharmacy has asked', (tester) async {
    final api = FakeApi();
    final state = await pumpApp(tester, api);
    await signIn(tester);
    await tester.tap(find.text('Show my code at the pharmacy'));
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('share-qr')), findsOneWidget);
    expect(find.textContaining('Expires in 4:'), findsOneWidget);
    api.pending = [{
      'request_id': 'cr_9', 'purpose': 'dispense', 'scope': ['allergies'], 'duration_hours': 24,
      'created_at': '2026-11-27T01:00:00Z', 'expires_at': '2026-11-27T01:15:00Z',
      'organisation_name': 'Demo Pharmacy', 'organisation_kind': 'pharmacy', 'requester_name': 'Counter staff',
    }];
    await state.refreshPending();
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('share-qr')), findsNothing);
    expect(find.text('Demo Pharmacy is asking to see your record'), findsOneWidget);
    state.dispose();
  });
}

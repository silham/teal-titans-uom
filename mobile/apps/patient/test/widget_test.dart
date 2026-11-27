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
  List<Map<String, dynamic>> prescriptions = [];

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
      case '/api/me/prescriptions':
        return _json(prescriptions);
      case '/api/me/consent/grants':
      case '/api/me/access-log':
        return _json(<Object>[]);
    }
    if (path.startsWith('/api/me/prescriptions/') && path.endsWith('/code')) {
      return _json({'code': 'ABCDEFGHJK', 'display': 'ABCDE-FGHJK', 'qr': 'pharmalens:erx:ABCDEFGHJK',
          'expires_at': DateTime.now().toUtc().add(const Duration(minutes: 5)).toIso8601String()});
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

  testWidgets('a prescription ready to fill shows a one-time code; others say why they cannot be', (tester) async {
    final api = FakeApi()
      ..prescriptions = [
        {
          'e_prescription_id': 'erx_1', 'doctor_name': 'Dr. Demo', 'clinic_name': 'Demo Clinic',
          'issued_at': '2026-11-27T08:00:00Z', 'expires_at': '2026-12-27T08:00:00Z', 'state': 'issued',
          'note': 'Review in a week.', 'filled_at': null, 'filled_by_name': null, 'cancel_reason': null,
          'items': [
            {'line_no': 1, 'drug_name': 'Amoxil', 'strength': '500 mg', 'form': 'capsule', 'dose': '1',
             'frequency': 'TDS', 'duration': '5 days', 'as_needed': false},
          ],
        },
        {
          'e_prescription_id': 'erx_0', 'doctor_name': 'Dr. Demo', 'clinic_name': 'Demo Clinic',
          'issued_at': '2026-10-01T08:00:00Z', 'expires_at': '2026-10-31T08:00:00Z', 'state': 'filled',
          'note': null, 'filled_at': '2026-10-02T08:00:00Z', 'filled_by_name': 'Demo Pharmacy', 'cancel_reason': null,
          'items': [{'line_no': 1, 'drug_name': 'Panadol', 'strength': '500 mg', 'dose': '2', 'frequency': 'TDS'}],
        },
      ];
    final state = await pumpApp(tester, api);
    await signIn(tester);
    await tester.tap(find.byIcon(Icons.receipt_long_outlined));
    await tester.pumpAndSettle();
    expect(find.textContaining('Amoxil 500 mg capsule — 1, TDS, for 5 days', findRichText: true), findsOneWidget);
    expect(find.textContaining('Filled at Demo Pharmacy'), findsOneWidget);
    expect(find.byKey(const Key('show-erx_0')), findsNothing); // a filled one has no code to show
    await tester.tap(find.byKey(const Key('show-erx_1')));
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('erx-qr')), findsOneWidget);
    expect(find.text('ABCDE-FGHJK'), findsOneWidget);
    expect(api.calls, contains('POST /api/me/prescriptions/erx_1/code'));
    // The pharmacy redeemed it and asks to see the record: the code closes so the request can be answered.
    api.pending = [{
      'request_id': 'cr_9', 'purpose': 'dispense', 'scope': ['allergies'], 'duration_hours': 24,
      'created_at': '2026-11-27T01:00:00Z', 'expires_at': '2026-11-27T01:15:00Z',
      'organisation_name': 'Demo Pharmacy', 'organisation_kind': 'pharmacy', 'requester_name': 'Counter staff',
    }];
    await state.refreshPending();
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('erx-qr')), findsNothing);
    state.dispose();
  });
}

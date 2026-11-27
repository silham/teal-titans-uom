// The real app on a simulator against the local development API.
//
// Needs a verified patient account and the demo clinic (SEED_DEMO). Run with:
//   flutter drive --driver=test_driver/integration_test.dart --target=integration_test/app_test.dart \
//     --dart-define=E2E_EMAIL=... --dart-define=E2E_PASSWORD=... --dart-define=E2E_NIC=...
// It writes record entries, which cannot be deleted: use a development database you can restore.
import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:integration_test/integration_test.dart';
import 'package:patient/main.dart' as app;
import 'package:pharmalens_flutter/pharmalens_flutter.dart' show apiBaseUrl;

const email = String.fromEnvironment('E2E_EMAIL');
const password = String.fromEnvironment('E2E_PASSWORD');
const nic = String.fromEnvironment('E2E_NIC');

/// The demo clinic asks for access, as a doctor would from the web.
Future<void> clinicAsksForAccess() async {
  final api = apiBaseUrl();
  final login = await http.post(api.resolve('/api/auth/login'), headers: {'content-type': 'application/json'},
      body: jsonEncode({'identifier': 'doctor', 'password': 'doctor'}));
  expect(login.statusCode, 200, reason: login.body);
  final cookie = login.headers['set-cookie']!.split(';').first;
  final asked = await http.post(api.resolve('/api/consent'), headers: {'content-type': 'application/json', 'cookie': cookie},
      body: jsonEncode({'nic': nic, 'purpose': 'consult', 'scope': ['allergies', 'active_medications', 'history'], 'duration_hours': 72}));
  expect(asked.statusCode, 201, reason: asked.body);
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

  testWidgets('a patient keeps their record and decides who sees it', (tester) async {
    expect(email.isNotEmpty && nic.isNotEmpty, isTrue, reason: 'pass E2E_EMAIL, E2E_PASSWORD and E2E_NIC');
    app.main();
    // Signed in from an earlier run (the session is kept in the keychain), or at the sign-in screen.
    for (var i = 0; i < 80 && find.byType(NavigationBar).evaluate().isEmpty && find.text('Sign in').evaluate().isEmpty; i++) {
      await tester.pump(const Duration(milliseconds: 250));
    }

    // A session from an earlier run is for another account: sign out on this phone first.
    if (find.byType(NavigationBar).evaluate().isNotEmpty) {
      await tester.tap(find.text('Account'));
      await waitFor(tester, find.text('Sign out on this phone'));
      await tester.tap(find.text('Sign out on this phone'));
      await waitFor(tester, find.text('Sign in'));
    }
    if (find.text('Sign in').evaluate().isNotEmpty) {
      await tester.enterText(find.byKey(const Key('email')), email);
      await tester.enterText(find.byKey(const Key('password')), password);
      await shot(tester, '01-sign-in');
      await tester.tap(find.text('Sign in'));
      await waitFor(tester, find.byType(NavigationBar));
    }
    await shot(tester, '02-requests-empty');

    // A new record is "not known" until someone says otherwise.
    await tester.tap(find.text('My record'));
    await waitFor(tester, find.textContaining('Not recorded yet'));
    await shot(tester, '03-record-new');

    Future<void> add(String kind, Map<String, String> fields) async {
      await tester.tap(find.byType(FloatingActionButton));
      await tester.pumpAndSettle();
      if (kind != 'Allergy') {
        await tester.tap(find.text('Allergy').last); // open the "What" list
        await tester.pumpAndSettle();
        await tester.tap(find.text(kind).last);
        await tester.pumpAndSettle();
      }
      for (final entry in fields.entries) {
        await tester.enterText(find.widgetWithText(TextField, entry.key), entry.value);
      }
      FocusManager.instance.primaryFocus?.unfocus(); // the keyboard covers the button
      await tester.pumpAndSettle();
      await tester.ensureVisible(find.widgetWithText(FilledButton, 'Add'));
      await tester.pumpAndSettle();
      await tester.tap(find.widgetWithText(FilledButton, 'Add'));
      await tester.pumpAndSettle();
    }

    await add('Allergy', {'Substance': 'Latex', 'Reaction': 'rash'});
    await waitFor(tester, find.text('Latex (rash)'));
    await add('Medicine I take', {'Medicine': 'Metformin', 'Strength': '500 mg', 'How often': 'twice a day'});
    await waitFor(tester, find.text('Metformin 500 mg twice a day'));
    expect(find.textContaining('Added by you'), findsWidgets);
    await shot(tester, '04-record-added');

    // The clinic asks from the web; the request appears within a few seconds and the app switches to it.
    await clinicAsksForAccess();
    await waitFor(tester, find.text('Demo Clinic (synthetic) is asking to see your record'));
    await shot(tester, '05-request');
    await tester.tap(find.text('Medical history'));
    await tester.pump();
    await tester.tap(find.text('Allow'));
    await waitFor(tester, find.textContaining('No requests'));

    await tester.tap(find.text('Access'));
    await waitFor(tester, find.text('Demo Clinic (synthetic)'));
    expect(find.textContaining('Consultation: Allergies, Current medicines'), findsOneWidget);
    await shot(tester, '06-access');
    await tester.tap(find.widgetWithText(OutlinedButton, 'Stop'));
    await tester.pumpAndSettle();
    await tester.tap(find.widgetWithText(FilledButton, 'Stop access'));
    await waitFor(tester, find.text('Ended access (1)'));
    // The history lists what others did: the clinic's request is there (the patient's own answers are not).
    await tester.scrollUntilVisible(find.text('Asked for access'), 200, scrollable: find.byType(Scrollable).last);
    expect(find.text('Asked for access'), findsOneWidget);
    await shot(tester, '07-access-stopped');

    // A medicine the patient no longer takes moves to earlier entries.
    await tester.tap(find.text('My record'));
    await waitFor(tester, find.text('Metformin 500 mg twice a day'));
    await tester.tap(find.text('Metformin 500 mg twice a day'));
    await tester.pumpAndSettle();
    await tester.tap(find.widgetWithText(FilledButton, 'No longer taking'));
    await waitFor(tester, find.text('Earlier entries (1)'));
    await shot(tester, '08-record-after');

    await tester.tap(find.text('Account'));
    await waitFor(tester, find.text(email));
    await shot(tester, '09-account');
  });
}

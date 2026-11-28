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
import 'package:screen_brightness/screen_brightness.dart';
import 'package:wakelock_plus/wakelock_plus.dart';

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

/// A tab in the navigation bar.
Finder tab(String label) => find.descendant(of: find.byType(NavigationBar), matching: find.text(label));

/// Scroll the open screen to [finder] if need be, then tap it.
Future<void> tapOn(WidgetTester tester, Finder finder) async {
  await tester.ensureVisible(finder);
  await tester.pumpAndSettle();
  await tester.tap(finder);
  await tester.pumpAndSettle();
}

Future<void> scrollTo(WidgetTester tester, Finder finder) async {
  await tester.scrollUntilVisible(finder, 200, scrollable: find.byType(Scrollable).hitTestable().first);
  await tester.pumpAndSettle();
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
    for (var i = 0;
        i < 80 && find.byType(NavigationBar).evaluate().isEmpty && find.text('Sign in').evaluate().isEmpty &&
            find.text('Skip').evaluate().isEmpty;
        i++) {
      await tester.pump(const Duration(milliseconds: 250));
    }

    // A fresh install opens on the introduction.
    if (find.text('Skip').evaluate().isNotEmpty) {
      await shot(tester, '00-introduction');
      await tapOn(tester, find.text('Skip'));
    }

    // A session from an earlier run is for another account: sign out on this phone first.
    if (find.byType(NavigationBar).evaluate().isNotEmpty) {
      await tester.tap(tab('Account'));
      await tester.pumpAndSettle();
      await scrollTo(tester, find.text('Sign out on this phone'));
      await tapOn(tester, find.text('Sign out on this phone'));
      await tapOn(tester, find.widgetWithText(FilledButton, 'Sign out'));
      await waitFor(tester, find.text('Sign in'));
    }
    if (find.text('Sign in').evaluate().isNotEmpty) {
      await tester.enterText(find.byKey(const Key('email')), email);
      await tester.enterText(find.byKey(const Key('password')), password);
      FocusManager.instance.primaryFocus?.unfocus();
      await shot(tester, '01-sign-in');
      await tapOn(tester, find.text('Sign in'));
      await waitFor(tester, find.byType(NavigationBar));
    }
    await waitFor(tester, find.text('No requests waiting'));
    await shot(tester, '02-home');

    // A new record is "not known" until someone says otherwise.
    await tester.tap(tab('Record'));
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
      await tapOn(tester, find.widgetWithText(FilledButton, 'Add'));
    }

    await add('Allergy', {'Substance': 'Latex', 'Reaction': 'rash'});
    await waitFor(tester, find.text('Latex (rash)'));
    await add('Medicine I take', {'Medicine': 'Metformin', 'Strength': '500 mg', 'How often': 'twice a day'});
    await scrollTo(tester, find.text('Metformin 500 mg twice a day'));
    expect(find.textContaining('Added by you'), findsWidgets);
    await shot(tester, '04-record-added');

    // The clinic asks from the web; within a few seconds a banner says so, without leaving the record.
    await clinicAsksForAccess();
    await waitFor(tester, find.byType(MaterialBanner));
    await shot(tester, '05-banner');
    await tapOn(tester, find.widgetWithText(TextButton, 'View'));
    await waitFor(tester, find.text('Demo Clinic (synthetic) is asking to see your record'));
    await shot(tester, '06-request');
    await tapOn(tester, find.text('Medical history'));
    await tapOn(tester, find.text('Allow'));
    await waitFor(tester, find.text('No requests waiting'));

    await tester.tap(tab('Access'));
    await waitFor(tester, find.widgetWithText(OutlinedButton, 'Stop access'));
    expect(find.text('Demo Clinic (synthetic)'), findsWidgets);
    expect(find.text('Consultation'), findsOneWidget);
    await shot(tester, '07-access');
    await tapOn(tester, find.widgetWithText(OutlinedButton, 'Stop access'));
    await tester.tap(find.widgetWithText(FilledButton, 'Stop access'));
    await waitFor(tester, find.text('Ended access (1)'));
    // The history lists what others did: the clinic's request is there (the patient's own answers are not).
    await scrollTo(tester, find.text('Asked for access'));
    expect(find.text('Asked for access'), findsOneWidget);
    await shot(tester, '08-access-stopped');

    // A medicine the patient no longer takes moves to earlier entries.
    await tester.tap(tab('Record'));
    await tester.pumpAndSettle();
    await scrollTo(tester, find.text('Metformin 500 mg twice a day'));
    await tapOn(tester, find.text('Metformin 500 mg twice a day'));
    await tapOn(tester, find.widgetWithText(FilledButton, 'No longer taking'));
    await scrollTo(tester, find.text('Earlier entries (1)'));
    await shot(tester, '09-record-after');

    // A code to show at the pharmacy: the real plugins keep the screen bright and awake, then let it go.
    await tester.tap(tab('Home'));
    await tester.pumpAndSettle();
    await tester.drag(find.byType(Scrollable).hitTestable().first, const Offset(0, 600)); // back to the top
    await tester.pumpAndSettle();
    await tapOn(tester, find.text('Show my code at the pharmacy'));
    await waitFor(tester, find.byKey(const Key('share-qr')));
    expect(await WakelockPlus.enabled, isTrue);
    // A simulator has no backlight, so check that the override was taken, not how bright it looks.
    expect(await ScreenBrightness.instance.hasApplicationScreenBrightnessChanged, isTrue);
    await shot(tester, '10-code');
    await tester.tap(find.byType(BackButton));
    await tester.pumpAndSettle();
    await tester.pump(const Duration(seconds: 1));
    expect(await WakelockPlus.enabled, isFalse);
    expect(await ScreenBrightness.instance.hasApplicationScreenBrightnessChanged, isFalse);

    await tester.tap(tab('Account'));
    await waitFor(tester, find.text(email));
    await shot(tester, '11-account');
    for (final (language, title, name) in [('සිංහල', 'ගිණුම', '12-sinhala'), ('தமிழ்', 'கணக்கு', '13-tamil')]) {
      await tapOn(tester, find.widgetWithText(ChoiceChip, language));
      expect(find.text(title), findsWidgets);
      await shot(tester, name);
    }
    await tapOn(tester, find.widgetWithText(ChoiceChip, 'English'));
  });
}

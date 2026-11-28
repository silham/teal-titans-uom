// Every screen, with long content, in dark mode and with large text on a small phone: nothing may
// overflow. A RenderFlex overflow is reported as an exception, which fails the test.
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:pharmalens_flutter/pharmalens_flutter.dart';

import 'support.dart';

FakeApi fullApi() => FakeApi()
  ..pending = [request('cr_1', 'Sri Jayawardenepura Family Practice and Pharmacy', scope: [
    'allergies', 'active_medications', 'vitals', 'history', 'past_prescriptions',
  ])]
  ..grants = [grant('g1', 'Sri Jayawardenepura Family Practice and Pharmacy')]
  ..allergies = <Object>[]
  ..entries = [
    entry('e1', 'allergy', {'substance': 'Amoxicillin and clavulanic acid', 'reaction': 'widespread itchy rash'},
        source: 'pharmacist'),
    entry('e2', 'vital', {'measure': 'weight_kg', 'value': 71.5}),
  ]
  ..dispensed = [{
    'dispense_id': 'd1', 'organisation_name': 'Demo Pharmacy', 'created_at': '2026-11-20T01:00:00Z',
    'items': [{'line_no': 1, 'name': 'Metformin', 'strength': '500 mg', 'dose': '1 tablet', 'frequency': 'twice a day',
        'duration': '30 days'}],
  }]
  ..log = [{
    'at': '2026-11-27T01:00:00Z', 'action': 'patient.read_refused', 'note': null,
    'organisation_name': 'Sri Jayawardenepura Family Practice and Pharmacy', 'actor_name': 'Dr. Demo', 'actor_role': 'doctor',
  }]
  ..prescriptions = [{
    'e_prescription_id': 'erx_1', 'doctor_name': 'Dr. Wickramasinghe Arachchige', 'clinic_name': 'Demo Clinic',
    'issued_at': '2026-11-27T08:00:00Z', 'expires_at': '2026-12-27T08:00:00Z', 'state': 'issued', 'note': null,
    'filled_at': null, 'filled_by_name': null, 'cancel_reason': null,
    'items': [{'line_no': 1, 'drug_name': 'Amoxicillin and clavulanic acid', 'strength': '875 mg/125 mg',
        'form': 'film-coated tablet', 'dose': '1', 'frequency': 'BD', 'duration': '7 days'}],
  }];

/// Scroll the front screen to its end, so everything on it is laid out.
Future<void> scrollThrough(WidgetTester tester) async {
  final scrollables = find.byType(Scrollable).hitTestable();
  if (scrollables.evaluate().isEmpty) return;
  for (var i = 0; i < 12; i++) {
    await tester.drag(scrollables.first, const Offset(0, -400), warnIfMissed: false);
    await tester.pumpAndSettle();
  }
}

Future<void> visitEveryScreen(WidgetTester tester) async {
  final api = fullApi();
  final state = await pumpApp(tester, api, size: const Size(360, 740), prefs: MemoryPrefsStore());
  for (var page = 0; page < 2; page++) {
    await scrollThrough(tester); // the introduction
    await tapOn(tester, find.byType(FilledButton));
  }
  await scrollThrough(tester);
  await tapOn(tester, find.byType(OutlinedButton).last); // "I have an account"
  await scrollThrough(tester); // sign in
  await tapOn(tester, find.byType(OutlinedButton).last); // register
  await scrollThrough(tester);
  await tester.tap(find.byType(BackButton)); // pageBack() looks for the English tooltip
  await tester.pumpAndSettle();
  await signIn(tester);
  await scrollThrough(tester); // home
  for (final icon in [Icons.receipt_long_outlined, Icons.favorite_border, Icons.shield_outlined, Icons.person_outline]) {
    await tapOn(tester, find.descendant(of: find.byType(NavigationBar), matching: find.byIcon(icon)));
    await scrollThrough(tester);
  }
  await tapOn(tester, find.descendant(of: find.byType(NavigationBar), matching: find.byIcon(Icons.favorite_border)));
  await tapOn(tester, find.byType(FloatingActionButton));
  await scrollThrough(tester);
  Navigator.of(tester.element(find.byType(BottomSheet))).pop();
  await tester.pumpAndSettle();
  await tapOn(tester, find.descendant(of: find.byType(NavigationBar), matching: find.byIcon(Icons.receipt_long_outlined)));
  await tester.scrollUntilVisible(find.byKey(const Key('show-erx_1')), -200, scrollable: find.byType(Scrollable).last);
  await tapOn(tester, find.byKey(const Key('show-erx_1')));
  await scrollThrough(tester);
  state.dispose();
}

void main() {
  setUpAll(loadFonts);

  for (final language in ['en', 'si', 'ta']) {
    for (final scale in [1.0, 1.5, 2.0]) {
      for (final brightness in Brightness.values) {
        testWidgets('every screen fits: $language, text scale $scale, ${brightness.name}', (tester) async {
          tester.platformDispatcher.localesTestValue = [Locale(language)];
          tester.platformDispatcher.textScaleFactorTestValue = scale;
          tester.platformDispatcher.platformBrightnessTestValue = brightness;
          addTearDown(tester.platformDispatcher.clearAllTestValues);
          await visitEveryScreen(tester);
        });
      }
    }
  }
}

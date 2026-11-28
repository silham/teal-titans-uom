import 'dart:convert';
import 'dart:io';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:pharmalens_flutter/pharmalens_flutter.dart';
import 'package:patient/screens/verify_email.dart';
import 'package:patient/validators.dart';
import 'package:patient/version.dart';

import 'support.dart';

void main() {
  setUpAll(loadFonts);

  group('the record', () {
    testWidgets('"not known" and "none" read differently', (tester) async {
      final api = FakeApi();
      final state = await pumpApp(tester, api);
      await signIn(tester);
      await openTab(tester, 'Record');
      expect(find.textContaining('Not recorded yet. A pharmacy will ask you'), findsOneWidget); // allergies: null
      expect(find.text('None recorded'), findsOneWidget); // current medicines: []
      expect(find.text('Male'), findsOneWidget); // never the raw code
      expect(find.text('45 years'), findsOneWidget);
      state.dispose();
    });

    testWidgets('an entry is checked before it is sent', (tester) async {
      final api = FakeApi();
      final state = await pumpApp(tester, api);
      await signIn(tester);
      await openTab(tester, 'Record');
      await tapOn(tester, find.byType(FloatingActionButton));
      await tapOn(tester, find.widgetWithText(FilledButton, 'Add'));
      expect(find.text('Enter the substance.'), findsOneWidget);
      expect(api.added, isEmpty);
      await tester.enterText(find.widgetWithText(TextField, 'Substance'), 'Latex');
      await tapOn(tester, find.widgetWithText(FilledButton, 'Add'));
      expect(api.added.single, {'kind': 'allergy', 'body': {'substance': 'Latex'}});
      expect(find.byType(BottomSheet), findsNothing);
      state.dispose();
    });

    testWidgets('adding without a connection says so and can be tried again', (tester) async {
      final api = FakeApi();
      final state = await pumpApp(tester, api);
      await signIn(tester);
      await openTab(tester, 'Record');
      await tapOn(tester, find.byType(FloatingActionButton));
      await tester.enterText(find.widgetWithText(TextField, 'Substance'), 'Latex');
      api.offline = true;
      await tapOn(tester, find.widgetWithText(FilledButton, 'Add'));
      expect(find.textContaining('Check your connection'), findsOneWidget);
      expect(find.textContaining('SocketException'), findsNothing);
      expect(tester.widget<FilledButton>(find.widgetWithText(FilledButton, 'Add')).onPressed, isNotNull);
      api.offline = false;
      await tapOn(tester, find.widgetWithText(FilledButton, 'Add'));
      expect(api.added, hasLength(1));
      state.dispose();
    });

    testWidgets('ending an entry without a connection leaves the buttons usable', (tester) async {
      final api = FakeApi()..entries = [entry('e1', 'medication', {'name': 'Metformin'})];
      final state = await pumpApp(tester, api);
      await signIn(tester);
      await openTab(tester, 'Record');
      await tapOn(tester, find.text('Metformin'));
      api.offline = true;
      await tapOn(tester, find.widgetWithText(FilledButton, 'No longer taking'));
      expect(find.textContaining('Check your connection'), findsOneWidget);
      expect(tester.widget<FilledButton>(find.widgetWithText(FilledButton, 'No longer taking')).onPressed, isNotNull);
      state.dispose();
    });

    testWidgets('what someone else added is disputed, with a reason, not removed', (tester) async {
      final api = FakeApi()..entries = [entry('e1', 'allergy', {'substance': 'Latex'}, source: 'pharmacist')];
      final state = await pumpApp(tester, api);
      await signIn(tester);
      await openTab(tester, 'Record');
      await tapOn(tester, find.text('Latex'));
      expect(find.widgetWithText(FilledButton, 'Remove'), findsNothing);
      await tapOn(tester, find.widgetWithText(FilledButton, 'Dispute'));
      expect(find.text('Say what is wrong with this entry.'), findsOneWidget);
      expect(api.calls, isNot(contains('POST /api/me/entries/e1/dispute')));
      await tester.enterText(find.byType(TextField), 'I have never reacted to it');
      await tapOn(tester, find.widgetWithText(FilledButton, 'Dispute'));
      expect(api.sent['/api/me/entries/e1/dispute'], {'note': 'I have never reacted to it'});
      expect(find.byType(BottomSheet), findsNothing);
      state.dispose();
    });

    testWidgets('a sheet closed while saving does not take the app with it', (tester) async {
      final api = FakeApi();
      final state = await pumpApp(tester, api);
      await signIn(tester);
      await openTab(tester, 'Record');
      await tapOn(tester, find.byType(FloatingActionButton));
      await tester.enterText(find.widgetWithText(TextField, 'Substance'), 'Latex');
      await tester.ensureVisible(find.widgetWithText(FilledButton, 'Add'));
      await tester.tap(find.widgetWithText(FilledButton, 'Add'));
      Navigator.of(tester.element(find.byType(BottomSheet))).pop(); // closed before the reply
      await tester.pumpAndSettle();
      expect(api.added, hasLength(1));
      expect(find.byType(NavigationBar), findsOneWidget);
      state.dispose();
    });

    testWidgets('a past entry says it is past, not only by looking struck through', (tester) async {
      final api = FakeApi()
        ..entries = [entry('e0', 'medication', {'name': 'Aspirin'}, current: false, status: 'ended')];
      final state = await pumpApp(tester, api);
      await signIn(tester);
      await openTab(tester, 'Record');
      await tester.scrollUntilVisible(find.text('Earlier entries (1)'), 200, scrollable: find.byType(Scrollable).last);
      await tapOn(tester, find.text('Earlier entries (1)'));
      expect(find.text('Past'), findsOneWidget);
      expect(find.text('Ended'), findsOneWidget);
      state.dispose();
    });
  });

  group('requests', () {
    testWidgets('allowing shares only what is ticked', (tester) async {
      final api = FakeApi()
        ..pending = [request('cr_1', 'Demo Clinic', scope: ['allergies', 'active_medications', 'history'])];
      final state = await pumpApp(tester, api);
      await signIn(tester);
      expect(find.text('Demo Clinic is asking to see your record'), findsOneWidget);
      await tapOn(tester, find.text('Medical history'));
      await tapOn(tester, find.text('Allow'));
      expect(api.approvals.single['scope'], ['allergies', 'active_medications']);
      expect(find.text('Demo Clinic is asking to see your record'), findsNothing);
      expect(find.text('No requests waiting'), findsOneWidget);
      state.dispose();
    });

    testWidgets('declining shares nothing', (tester) async {
      final api = FakeApi()..pending = [request('cr_1', 'Demo Clinic')];
      final state = await pumpApp(tester, api);
      await signIn(tester);
      await tapOn(tester, find.text('Decline'));
      expect(api.calls, contains('POST /api/me/consent/requests/cr_1/deny'));
      expect(api.approvals, isEmpty);
      expect(find.text('Declined. Demo Clinic cannot see your record.'), findsOneWidget);
      state.dispose();
    });

    testWidgets('no connection is never shown as "no requests"', (tester) async {
      final api = FakeApi();
      final state = await pumpApp(tester, api);
      await signIn(tester);
      expect(find.text('No requests waiting'), findsOneWidget);
      api.offline = true;
      await state.refreshPending();
      await tester.pumpAndSettle();
      expect(find.text('Cannot reach PharmaLens. Retrying…'), findsOneWidget);
      expect(find.text('No requests waiting'), findsNothing);
      api.offline = false;
      await state.refreshPending();
      await tester.pumpAndSettle();
      expect(find.text('Cannot reach PharmaLens. Retrying…'), findsNothing);
      expect(find.text('No requests waiting'), findsOneWidget);
      state.dispose();
    });

    testWidgets('a new request is announced without leaving the open tab or sheet', (tester) async {
      final api = FakeApi();
      final state = await pumpApp(tester, api);
      await signIn(tester);
      await openTab(tester, 'Record');
      await tapOn(tester, find.byType(FloatingActionButton));
      api.pending = [request('cr_2', 'Demo Pharmacy')];
      await state.refreshPending();
      await tester.pumpAndSettle();
      expect(find.text('Add to my record'), findsOneWidget); // the sheet is untouched
      Navigator.of(tester.element(find.text('Add to my record'))).pop();
      await tester.pumpAndSettle();
      expect(find.byType(MaterialBanner), findsOneWidget);
      expect(find.text('My record'), findsOneWidget);
      await tapOn(tester, find.widgetWithText(TextButton, 'View'));
      expect(find.byType(MaterialBanner), findsNothing);
      expect(find.widgetWithText(FilledButton, 'Allow'), findsOneWidget);
      state.dispose();
    });
  });

  group('home', () {
    testWidgets('sums up who can see the record and what is ready to fill', (tester) async {
      final api = FakeApi()
        ..grants = [grant('g1', 'Demo Clinic'), grant('g2', 'Demo Clinic')]
        ..log = [{
          'at': '2026-11-27T01:00:00Z', 'action': 'something.new', 'note': null,
          'organisation_name': 'Demo Clinic', 'actor_name': null, 'actor_role': 'doctor',
        }];
      final state = await pumpApp(tester, api);
      await signIn(tester);
      expect(find.text('Hello, Ruwan'), findsOneWidget);
      expect(find.bySemanticsLabel('Can see your record: 1'), findsOneWidget); // organisations, not grants
      expect(find.bySemanticsLabel('Active prescriptions: 0'), findsOneWidget);
      await tester.scrollUntilVisible(find.text('Other activity'), 200, scrollable: find.byType(Scrollable).first);
      expect(find.text('something.new'), findsNothing); // never the raw key
      state.dispose();
    });

    testWidgets('looks again only at the tab that was opened', (tester) async {
      final api = FakeApi();
      final state = await pumpApp(tester, api);
      await signIn(tester);
      final profiles = api.count('GET /api/me/profile');
      final prescriptions = api.count('GET /api/me/prescriptions');
      await openTab(tester, 'Prescriptions');
      expect(api.count('GET /api/me/prescriptions'), prescriptions + 1);
      expect(api.count('GET /api/me/profile'), profiles);
      state.dispose();
    });
  });

  group('access', () {
    testWidgets('stopping access asks first, then says it is done', (tester) async {
      final api = FakeApi()..grants = [grant('g1', 'Demo Clinic')];
      final state = await pumpApp(tester, api);
      await signIn(tester);
      await openTab(tester, 'Access');
      await tapOn(tester, find.widgetWithText(OutlinedButton, 'Stop access'));
      expect(find.text('Stop Demo Clinic seeing your record?'), findsOneWidget);
      await tapOn(tester, find.widgetWithText(FilledButton, 'Stop access'));
      expect(find.text('Demo Clinic can no longer see your record.'), findsOneWidget);
      expect(find.text('Ended access (1)'), findsOneWidget);
      state.dispose();
    });

    testWidgets('a screen that cannot refresh says what is shown may be old', (tester) async {
      final api = FakeApi();
      final state = await pumpApp(tester, api);
      await signIn(tester);
      api.offline = true;
      await openTab(tester, 'Access'); // already loaded once: it keeps what it had, and says so
      expect(find.textContaining('may be out of date'), findsOneWidget);
      expect(find.textContaining('SocketException'), findsNothing);
      api.offline = false;
      state.changed();
      await tester.pumpAndSettle();
      expect(find.textContaining('may be out of date'), findsNothing);
      state.dispose();
    });
  });

  group('codes', () {
    testWidgets('my code: a bright screen and a QR that closes once the pharmacy has asked', (tester) async {
      final api = FakeApi();
      final boost = RecordingBoost();
      final state = await pumpApp(tester, api, boost: boost);
      await signIn(tester);
      await tapOn(tester, find.text('Show my code at the pharmacy'));
      expect(find.byKey(const Key('share-qr')), findsOneWidget);
      expect(find.textContaining('Expires in 4:'), findsOneWidget);
      expect(boost.events, ['on']);
      api.pending = [request('cr_9', 'Demo Pharmacy', purpose: 'dispense')];
      await state.refreshPending();
      await tester.pumpAndSettle();
      expect(find.byKey(const Key('share-qr')), findsNothing);
      expect(find.text('Demo Pharmacy is asking to see your record'), findsOneWidget);
      expect(boost.events, ['on', 'off']);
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
      await openTab(tester, 'Prescriptions');
      expect(find.text('Amoxil 500 mg capsule'), findsOneWidget);
      expect(find.text('1, TDS, for 5 days'), findsOneWidget);
      await tester.scrollUntilVisible(find.textContaining('Filled at Demo Pharmacy'), 200,
          scrollable: find.byType(Scrollable).last);
      expect(find.byKey(const Key('show-erx_0')), findsNothing); // a filled one has no code to show
      await tester.scrollUntilVisible(find.byKey(const Key('show-erx_1')), -200,
          scrollable: find.byType(Scrollable).last);
      await tapOn(tester, find.byKey(const Key('show-erx_1')));
      expect(find.byKey(const Key('erx-qr')), findsOneWidget);
      expect(find.text('ABCDE-FGHJK'), findsOneWidget);
      expect(api.calls, contains('POST /api/me/prescriptions/erx_1/code'));
      // The pharmacy redeemed it and asks to see the record: the code closes so the request can be answered.
      api.pending = [request('cr_9', 'Demo Pharmacy', purpose: 'dispense')];
      await state.refreshPending();
      await tester.pumpAndSettle();
      expect(find.byKey(const Key('erx-qr')), findsNothing);
      state.dispose();
    });
  });

  group('the introduction', () {
    testWidgets('is shown once, on a first run', (tester) async {
      final prefs = MemoryPrefsStore();
      var state = await pumpApp(tester, FakeApi(), prefs: prefs);
      expect(find.text('You decide who sees your record'), findsOneWidget);
      await tapOn(tester, find.widgetWithText(FilledButton, 'Next'));
      expect(find.text('Stop access at any time'), findsOneWidget);
      await tapOn(tester, find.widgetWithText(TextButton, 'Skip'));
      expect(find.widgetWithText(FilledButton, 'Sign in'), findsOneWidget);
      state.dispose();

      await tester.pumpWidget(const SizedBox()); // the app is closed
      state = await pumpApp(tester, FakeApi(), prefs: prefs);
      expect(find.widgetWithText(FilledButton, 'Sign in'), findsOneWidget);
      expect(find.text('You decide who sees your record'), findsNothing);
      state.dispose();
    });

    testWidgets('ends by creating an account or signing in', (tester) async {
      final state = await pumpApp(tester, FakeApi(), prefs: MemoryPrefsStore());
      await tapOn(tester, find.widgetWithText(FilledButton, 'Next'));
      await tapOn(tester, find.widgetWithText(FilledButton, 'Next'));
      expect(find.text('Prescriptions as one-time codes'), findsOneWidget);
      expect(find.text('I have an account'), findsOneWidget);
      await tapOn(tester, find.widgetWithText(FilledButton, 'Create an account'));
      expect(find.byKey(const Key('nic')), findsOneWidget);
      await tester.pageBack();
      await tester.pumpAndSettle();
      expect(find.widgetWithText(FilledButton, 'Sign in'), findsOneWidget);
      state.dispose();
    });
  });

  group('languages', () {
    testWidgets('follow the phone, and fall back to English', (tester) async {
      addTearDown(tester.platformDispatcher.clearAllTestValues);
      for (final (phone, expected) in [('ta', 'உள்நுழை'), ('si', 'පුරනය වන්න'), ('fr', 'Sign in')]) {
        tester.platformDispatcher.localesTestValue = [Locale(phone)];
        final state = await pumpApp(tester, FakeApi());
        expect(find.widgetWithText(FilledButton, expected), findsOneWidget, reason: phone);
        state.dispose();
        await tester.pumpWidget(const SizedBox());
      }
    });

    testWidgets('can be chosen, are remembered, and a draft says it is one', (tester) async {
      final prefs = MemoryPrefsStore();
      var state = await pumpApp(tester, FakeApi(), prefs: prefs);
      expect(find.textContaining('not been reviewed'), findsNothing);
      await tapOn(tester, find.widgetWithText(ChoiceChip, 'සිංහල'));
      expect(find.text('ඔබේ වාර්තාව දකින්නේ කවුදැයි ඔබ තීරණය කරයි'), findsOneWidget);
      expect(find.textContaining('තවම සමාලෝචනය කර නැත'), findsOneWidget);
      await tapOn(tester, find.byType(TextButton)); // skip
      state.dispose();

      await tester.pumpWidget(const SizedBox());
      state = await pumpApp(tester, FakeApi(), prefs: prefs);
      expect(find.widgetWithText(FilledButton, 'පුරනය වන්න'), findsOneWidget);
      await signIn(tester);
      await tapOn(tester, find.descendant(of: find.byType(NavigationBar), matching: find.byIcon(Icons.person_outline)));
      await tapOn(tester, find.widgetWithText(ChoiceChip, 'English'));
      expect(find.text('Account'), findsWidgets);
      expect(prefs.values['language'], 'en');
      state.dispose();
    });

    testWidgets('dates and plurals are written in the chosen language', (tester) async {
      final api = FakeApi()..pending = [request('cr_1', 'Demo Clinic')];
      final state = await pumpApp(tester, api, prefs: MemoryPrefsStore({'onboarded': '1', 'language': 'ta'}));
      await signIn(tester);
      expect(find.textContaining('3 நாட்கள்'), findsOneWidget);
      expect(find.textContaining('Nov'), findsNothing);
      state.dispose();
    });

    testWidgets('summary cards sit side by side only when no word has to break', (tester) async {
      addTearDown(tester.platformDispatcher.clearAllTestValues);
      for (final (language, sideBySide) in [('en', true), ('ta', false)]) {
        tester.platformDispatcher.localesTestValue = [Locale(language)];
        final state = await pumpApp(tester, FakeApi());
        await signIn(tester);
        final cards = find.byType(StatCard);
        expect(cards, findsNWidgets(3));
        expect(tester.getTopLeft(cards.at(0)).dy == tester.getTopLeft(cards.at(1)).dy, sideBySide, reason: language);
        state.dispose();
        await tester.pumpWidget(const SizedBox());
      }
    });

    test('every language has every string, with the same placeholders', () {
      Map<String, dynamic> arb(String code) =>
          jsonDecode(File('lib/l10n/app_$code.arb').readAsStringSync()) as Map<String, dynamic>;
      final en = arb('en');
      final keys = en.keys.where((k) => !k.startsWith('@')).toSet();
      Set<String> placeholders(String s) =>
          RegExp(r'\{(\w+)(?=\}|, (?:plural|select))').allMatches(s).map((m) => m[1]!).toSet();
      for (final code in ['si', 'ta']) {
        final other = arb(code);
        expect(other['@@x-status'], contains('review'), reason: 'drop this check once $code has been reviewed');
        expect(other.keys.where((k) => !k.startsWith('@')).toSet(), keys, reason: code);
        for (final key in keys) {
          final used = placeholders(other[key] as String);
          final declared = ((en['@$key'] as Map?)?['placeholders'] as Map?)?.keys.cast<String>().toSet() ?? <String>{};
          expect(used, containsAll(declared), reason: '$code: $key');
        }
      }
    });
  });

  group('signing in and out', () {
    testWidgets('an unverified account is sent to the code screen, and cannot ask for codes in a hurry',
        (tester) async {
      final api = FakeApi()..unverified = true;
      final state = await pumpApp(tester, api);
      await signIn(tester);
      expect(find.text('Check your email'), findsOneWidget);
      expect(api.calls, contains('POST /api/auth/resend-verification'));
      final waiting = find.ancestor(
          of: find.textContaining('Send a new code ('), matching: find.byWidgetPredicate((w) => w is TextButton));
      expect(tester.widget<TextButton>(waiting).onPressed, isNull);
      await tester.pump(const Duration(seconds: resendCooldown));
      await tester.pumpAndSettle();
      await tapOn(tester, find.widgetWithText(TextButton, 'Send a new code'));
      expect(api.count('POST /api/auth/resend-verification'), 2);
      state.dispose();
    });

    testWidgets('registration checks each field before sending anything', (tester) async {
      final api = FakeApi();
      final state = await pumpApp(tester, api);
      await tapOn(tester, find.text('Create an account'));
      await tester.enterText(find.byKey(const Key('nic')), '12345');
      await tester.enterText(find.byKey(const Key('new-password')), 'a-long-password');
      await tester.enterText(find.byKey(const Key('confirm-password')), 'another-password');
      await tapOn(tester, find.widgetWithText(FilledButton, 'Create account'));
      expect(find.textContaining('Enter a valid NIC number'), findsOneWidget);
      expect(find.text('The passwords do not match.'), findsOneWidget);
      expect(find.text('Choose your date of birth.'), findsOneWidget);
      expect(api.calls, isNot(contains('POST /api/auth/register')));
      state.dispose();
    });

    testWidgets('a new account: register, enter the emailed code, and be signed in', (tester) async {
      final api = FakeApi()..unverified = true;
      final state = await pumpApp(tester, api);
      await tapOn(tester, find.text('Create an account'));
      for (final (key, value) in [
        ('name', 'Ruwan Perera'), ('register-email', 'r@example.test'), ('new-password', 'a-long-password'),
        ('confirm-password', 'a-long-password'), ('nic', '853400937v'),
      ]) {
        await tester.enterText(find.byKey(Key(key)), value);
      }
      await tapOn(tester, find.byKey(const Key('dob')));
      await tapOn(tester, find.text('OK'));
      await tapOn(tester, find.widgetWithText(ChoiceChip, 'Male'));
      await tapOn(tester, find.widgetWithText(FilledButton, 'Create account'));
      final body = api.sent['/api/auth/register']!;
      expect([body['display_name'], body['nic'], body['sex']], ['Ruwan Perera', '853400937v', 'M']);
      expect(body['date_of_birth'], matches(r'^\d{4}-\d{2}-\d{2}$'));
      expect(find.text('Check your email'), findsOneWidget);
      await tapOn(tester, find.widgetWithText(FilledButton, 'Confirm'));
      expect(find.text('Enter the 6-digit code.'), findsOneWidget);
      await tester.enterText(find.byKey(const Key('code')), '12 34-56');
      await tapOn(tester, find.widgetWithText(FilledButton, 'Confirm'));
      expect(api.sent['/api/auth/verify-email'], {'email': 'r@example.test', 'code': '123456'});
      expect(find.byType(NavigationBar), findsOneWidget);
      state.dispose();
    });

    testWidgets('signing out asks first and closes whatever is open', (tester) async {
      final api = FakeApi();
      final state = await pumpApp(tester, api);
      await signIn(tester);
      await openTab(tester, 'Account');
      await tester.scrollUntilVisible(find.text('Sign out on this phone'), 200,
          scrollable: find.byType(Scrollable).last);
      await tapOn(tester, find.text('Sign out on this phone'));
      await tapOn(tester, find.widgetWithText(TextButton, 'Cancel'));
      expect(find.byType(NavigationBar), findsOneWidget);
      await tapOn(tester, find.text('Sign out on this phone'));
      await tapOn(tester, find.widgetWithText(FilledButton, 'Sign out'));
      expect(find.widgetWithText(FilledButton, 'Sign in'), findsOneWidget);
      state.dispose();
    });

    testWidgets('a session ended by the server closes an open code', (tester) async {
      final api = FakeApi();
      final state = await pumpApp(tester, api);
      await signIn(tester);
      await tapOn(tester, find.text('Show my code at the pharmacy'));
      state.signedOutByServer();
      await tester.pumpAndSettle();
      expect(find.byKey(const Key('share-qr')), findsNothing);
      expect(find.widgetWithText(FilledButton, 'Sign in'), findsOneWidget);
      state.dispose();
    });
  });

  test('NIC, email and measurement checks match the API', () {
    for (final ok in ['198534000937', '853400937V', '853400937x', ' 85340 0937-V ']) {
      expect(isNic(ok), isTrue, reason: ok);
    }
    for (final bad in ['', '12345', '85340093V', '8534009377', '19901234567A', 'abcdefghijkl']) {
      expect(isNic(bad), isFalse, reason: bad);
    }
    expect(isEmail('r@example.test'), isTrue);
    expect(isEmail('r@example'), isFalse);
    expect([weightKg('70,5'), weightKg('0'), weightKg('500'), weightKg('x')], [70.5, null, null, null]);
    expect([heightCm('170'), heightCm('20'), heightCm('260')], [170, null, null]);
  });

  test('the version shown is the version built', () {
    expect(File('pubspec.yaml').readAsStringSync(), contains('\nversion: $appVersion+'));
  });
}

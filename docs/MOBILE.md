# PharmaLens mobile apps

**Status:** phase 3 of the commercial plan. The patient app runs on iOS (tested on the simulator); Android is set up but has not been built. Synthetic data only.

```
mobile/
  packages/pharmalens_api/   Dart client for the PharmaLens API, shared by both apps
  apps/patient/              Flutter patient app (app id lk.pharmalens.patient, a placeholder)
  apps/pharmacy_scanner/     Phase 3b: the pharmacy's scanning app, using the same client
```

## What the patient app does

- **Sign-up:** create an account with email, NIC and date of birth, then enter the code emailed to you. The reply never says whether the email or NIC was already registered. Signing in to an unverified account goes to the code screen.
- **Requests:** a pharmacy or clinic asking to see your record. You can allow it, sharing only what you tick, or decline it. A new request appears within 5 seconds while the app is open.
- **My record:** each allergy, current medicine, condition and measurement, with who added it.
  - You can add entries.
  - You can stop any medicine and remove your own entries.
  - You can dispute anything else.
  - You can see earlier entries and the medicines dispensed to you.
  - "Not recorded yet" (not known) and "None recorded" are shown differently.
- **Access:** who can see your record now, with **Stop**. A history lists every view, change and request.
- **Account:** your details and **Sign out on this phone**.

**Not in this phase:** medication reminders, dependants' records, and prescription QR codes (phase 4).

## Running it

You need Flutter 3.44 or later, Xcode for iOS, and Android Studio for Android. Start the API first (`make up`).

```sh
cd mobile/apps/patient
flutter run                                   # iOS simulator: the app uses http://localhost:8100/
flutter run -d emulator-5554                  # Android emulator: http://10.0.2.2:8100/
flutter run --dart-define=API_BASE_URL=https://api.example.lk/   # any other API
```

Plain HTTP is allowed only to local addresses: `NSAllowsLocalNetworking` on iOS, and debug builds only on Android. Production must use HTTPS.

## Sessions

- **Tokens:** the app signs in with `POST /api/auth/token`. The access token lasts 15 minutes and is kept in memory only. The refresh token is kept in the phone's keychain or keystore.
- **Refresh tokens are single-use:** each refresh returns a new one, and reusing an old one signs out every session made from the same sign-in. `PharmaLensClient` therefore lets only one refresh run at a time, shared by every request that needs it.
- **Order of steps:** the new refresh token is saved before the new access token is used, and the original request is retried once.
- **Ending a session:** a refused refresh returns to the sign-in screen. A network error does not.
- **Phone registration:** on sign-in the app registers the phone with `POST /api/me/devices`, using a random id made once per install. On sign-out it removes the phone and ends the refresh token.

## The API contract

`docs/openapi.json` is the API description the apps are built against. It is generated from the server (`make openapi`), and `project/tests/test_openapi.py` fails when it no longer matches the code. That test runs in `make test`; this repository has no CI yet, so nothing runs it automatically on a pull request.

The plan was to generate the Dart client from this document. Running the OpenAPI generator was blocked in this session, so `mobile/packages/pharmalens_api` is written by hand. Its `contract` table lists every field the client reads and whether each may be null, and its `endpoints` list names every call it makes.

`test/contract_test.dart` checks both against `docs/openapi.json`. It fails when a field the client needs is removed or becomes optional, or when an endpoint disappears. After any change to the patient endpoints:

```sh
make openapi                                    # rewrite docs/openapi.json
cd mobile/packages/pharmalens_api && dart test  # does the client still match?
```

To switch to a generated client later, run the generator `dart` target on `docs/openapi.json` and keep the session handling in `client.dart`.

## Push notifications (not switched on yet)

The server side is ready:
- the `devices` table and the `/api/me/devices` endpoints;
- a push sender beside the email one, set by `PUSH_PROVIDER` (`console` logs pushes; `none` turns them off).

A consent request for a registered patient sends a push to each of their phones. It says who is asking ("Demo Clinic is asking to see your record"), never health details. The push is sent in the background, so a lookup by NIC takes the same time whether or not it matched.

To deliver real notifications, someone with access to PharmaLens's accounts needs to:

1. Create a Firebase project and add the iOS and Android apps with their final app ids. The current `lk.pharmalens.patient` is a placeholder; changing it later means redoing this step and the store listings.
2. Upload an Apple Push Notifications key (`.p8`) to Firebase.
3. Add `GoogleService-Info.plist` and `google-services.json` to the app, then add `firebase_core` and `firebase_messaging`. Implement `PushService` in `lib/push.dart` with them.
4. Give the API a Firebase service account and add an FCM sender beside `ConsolePushSender` in `project/pharmalens/notify/__init__.py`.

Until then the app checks for requests every 5 seconds while it is open, and the patient also gets the email with a code.

## Tests

| What | Command |
|---|---|
| API (includes the OpenAPI check and phone registration) | `make test` |
| Dart client: contract, "not known" versus "none", token refresh | `cd mobile/packages/pharmalens_api && dart test` |
| App screens against a fake API | `cd mobile/apps/patient && flutter test` |
| The real app on a simulator against the local API | `flutter drive --driver=test_driver/integration_test.dart --target=integration_test/app_test.dart --dart-define=E2E_EMAIL=… --dart-define=E2E_PASSWORD=… --dart-define=E2E_NIC=…` with a verified test patient |

The simulator test writes record entries, which cannot be deleted. Run it only against a development database you can restore.

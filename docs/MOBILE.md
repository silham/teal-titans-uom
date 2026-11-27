# PharmaLens mobile apps

**Status:** phases 3 and 3b of the commercial plan. Both apps run on iOS (tested on the simulator); Android is set up but has not been built. Synthetic data only.

```
mobile/
  packages/pharmalens_api/      Dart client for the PharmaLens API, shared by both apps
  packages/pharmalens_flutter/  Secure token storage, API address and theme, shared by both apps
  apps/patient/                 Patient app (app id lk.pharmalens.patient, a placeholder)
  apps/pharmacy_scanner/        Pharmacy scanner app (app id lk.pharmalens.scanner, a placeholder)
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

- **Show my code:** a one-time QR code to show at the pharmacy instead of saying the NIC. It lasts 5 minutes, works once, and a new code ends the old one. Scanning it only *asks*: the request appears in the app to allow or decline, and the code screen closes so it can be answered.

- **Prescriptions:** e-prescriptions doctors wrote for you, with their state (ready to fill, filled and where, cancelled with the doctor's reason, or expired). **Show at the pharmacy** makes a one-time code for one prescription, shown as a QR code and as 10 characters to read out. It lasts 5 minutes and works once. The pharmacy that uses it can fill the prescription, and separately asks to see your allergies and medicines. That request appears in the app and the code screen closes so it can be answered.

**Not in this phase:** medication reminders and dependants' records.

## The pharmacy scanner app

Counter staff photograph prescriptions and scan patients' codes with a phone. The scans appear on their screen in the web app.

**Pairing.**
- On the web, under **Phones**, a member chooses "Show a pairing code". The QR code also shows the code as text, so it can be typed.
- The code works once, for 10 minutes. The app exchanges it at `POST /api/auth/pair`.
- The phone is paired to that member, in that pharmacy. What it sends is recorded under their name.
- The API address comes from the app's build, never from a scanned code.

**A paired phone can only scan.**
- Its tokens are their own type (`scanner`). Only `/api/scanner/*` accepts them, and those endpoints accept nothing else. A test checks that a scanner token gets exactly what an anonymous request gets everywhere else.
- Refreshing keeps it a scanner token.
- Every request rebuilds the member and checks that the phone is still paired. Unpairing on the web or in the app, removing the member, or suspending the account or pharmacy stops the phone at its next request.

**From phone to screen.**
- The web page opens a *capture session* ("Take the photo with your phone", or "scan the code in the patient's app") and checks in every 1.5 seconds while it waits.
- The phone lists the pages waiting for its member and sends to the newest one.
- A page that stops checking in for 15 seconds no longer counts as waiting. With no page waiting, a scan goes to **Incoming scans** on the queue. Unused scans, and their photos, are deleted after a day.

**Photos.**
- Before sending, the phone checks sharpness (variance of the Laplacian), glare (blown highlights on a page that is otherwise not white) and light. The pharmacist sees any warning.
- The thresholds are set from the bundled synthetic prescriptions only, and need checking with real photos.
- The server checks and resizes the photo as it does an upload.
- A review started from a scan goes to the same prescription reader, under the same daily limit, as a web upload. With `EXTRACTOR_PROVIDER=openai`, the photo goes to OpenAI.

**Patient codes.**
- Scanning a patient's code starts an ordinary consent request, with the same limits, licence rules, audit, email and push as typing their NIC.
- The patient still allows or declines it in the app. The phone is never told who the patient is.
**E-prescription codes.**
- Scanning an e-prescription's code from the patient's app (`pharmalens:erx:<code>`) redeems it for the pharmacy (`POST /api/scanner/scans/e-prescription`). It goes to the page waiting for an e-prescription, or to Incoming scans.
- The phone gets a message only, never the prescription or the patient's name. Redeeming also asks the patient for dispensing consent, as a patient code does. See [CONSENT.md](CONSENT.md#e-prescriptions).

**Not done.** The live camera paths (taking a photo, scanning a QR code with the camera) have not run, because the simulator has no camera. Neither has decoding a code from the photo library. Automatic page-edge detection and cropping is not built: the photo is sent as taken.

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
| App screens against a fake API | `cd mobile/apps/patient && flutter test`, and the same in `mobile/apps/pharmacy_scanner` (also the photo checks) |
| The real app on a simulator against the local API | `flutter drive --driver=test_driver/integration_test.dart --target=integration_test/app_test.dart --dart-define=E2E_EMAIL=… --dart-define=E2E_PASSWORD=… --dart-define=E2E_NIC=…` with a verified test patient |

The scanner app has its own simulator test (`mobile/apps/pharmacy_scanner/integration_test/app_test.dart`). It needs the demo accounts and should run with `EXTRACTOR_PROVIDER=mock`.

The simulator tests write record entries and consent, which cannot be deleted. Run them only against a development database you can restore.

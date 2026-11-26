import 'dart:io' show Platform;

import 'package:flutter/material.dart';
import 'package:pharmalens_api/pharmalens_api.dart';

import 'app_state.dart';
import 'screens/home.dart';
import 'screens/sign_in.dart';
import 'storage.dart';
import 'theme.dart';

/// The API address, set at build time: `flutter run --dart-define=API_BASE_URL=https://api.example.lk/`.
/// Without it, a debug build talks to the local development API (the Android emulator reaches the
/// computer at 10.0.2.2).
const _configuredApi = String.fromEnvironment('API_BASE_URL');

Uri apiBaseUrl() {
  if (_configuredApi.isNotEmpty) return Uri.parse(_configuredApi);
  return Uri.parse(Platform.isAndroid ? 'http://10.0.2.2:8100/' : 'http://localhost:8100/');
}

void main() {
  WidgetsFlutterBinding.ensureInitialized();
  final store = SecureTokenStore();
  late final AppState state;
  final client = PharmaLensClient(baseUrl: apiBaseUrl(), store: store, onSignedOut: () => state.signedOutByServer());
  state = AppState(client: client, store: store, deviceId: store.deviceId);
  runApp(PatientApp(state: state));
  state.start();
}

class PatientApp extends StatelessWidget {
  const PatientApp({super.key, required this.state});
  final AppState state;

  @override
  Widget build(BuildContext context) {
    return AppScope(
      state: state,
      child: MaterialApp(
        title: 'PharmaLens',
        theme: pharmaLensTheme(),
        debugShowCheckedModeBanner: false,
        home: const _Root(),
      ),
    );
  }
}

class _Root extends StatelessWidget {
  const _Root();

  @override
  Widget build(BuildContext context) {
    switch (AppScope.of(context).status) {
      case SessionStatus.starting:
        return const Scaffold(body: Center(child: CircularProgressIndicator()));
      case SessionStatus.signedOut:
        return const SignInScreen();
      case SessionStatus.signedIn:
        return const HomeScreen();
    }
  }
}

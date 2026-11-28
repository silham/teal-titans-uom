import 'package:flutter/material.dart';
import 'package:pharmalens_api/pharmalens_api.dart';

import 'app_state.dart';
import 'screens/home.dart';
import 'screens/sign_in.dart';
import 'package:pharmalens_flutter/pharmalens_flutter.dart';

void main() {
  WidgetsFlutterBinding.ensureInitialized();
  registerFontLicences();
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

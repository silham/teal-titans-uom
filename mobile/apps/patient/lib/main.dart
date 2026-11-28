import 'package:flutter/material.dart';
import 'package:pharmalens_api/pharmalens_api.dart';
import 'package:pharmalens_flutter/pharmalens_flutter.dart';

import 'app_state.dart';
import 'l10n.dart';
import 'screens/home.dart';
import 'screens/onboarding.dart';
import 'screens/sign_in.dart';

void main() {
  WidgetsFlutterBinding.ensureInitialized();
  registerFontLicences();
  final store = SecureTokenStore();
  late final AppState state;
  final client = PharmaLensClient(baseUrl: apiBaseUrl(), store: store, onSignedOut: () => state.signedOutByServer());
  state = AppState(client: client, store: store, deviceId: store.deviceId, prefs: SecurePrefsStore());
  runApp(PatientApp(state: state));
  state.start();
}

class PatientApp extends StatefulWidget {
  const PatientApp({super.key, required this.state});
  final AppState state;
  @override
  State<PatientApp> createState() => _PatientAppState();
}

class _PatientAppState extends State<PatientApp> {
  final _navigator = GlobalKey<NavigatorState>();
  late SessionStatus _status = widget.state.status;

  @override
  void initState() {
    super.initState();
    widget.state.addListener(_onChange);
  }

  @override
  void dispose() {
    widget.state.removeListener(_onChange);
    super.dispose();
  }

  void _onChange() {
    final status = widget.state.status;
    // Signed out: close anything still open, such as a sheet or a code, over the sign-in screen.
    if (_status == SessionStatus.signedIn && status == SessionStatus.signedOut) {
      _navigator.currentState?.popUntil((route) => route.isFirst);
    }
    _status = status;
  }

  @override
  Widget build(BuildContext context) {
    return AppScope(
      state: widget.state,
      child: Builder(
        builder: (context) => MaterialApp(
          navigatorKey: _navigator,
          onGenerateTitle: (context) => context.l10n.appTitle,
          theme: pharmaLensTheme(),
          darkTheme: pharmaLensTheme(brightness: Brightness.dark),
          locale: AppScope.of(context).locale,
          localizationsDelegates: AppLocalizations.localizationsDelegates,
          supportedLocales: AppLocalizations.supportedLocales,
          debugShowCheckedModeBanner: false,
          home: const _Root(),
        ),
      ),
    );
  }
}

class _Root extends StatelessWidget {
  const _Root();

  @override
  Widget build(BuildContext context) {
    final state = AppScope.of(context);
    switch (state.status) {
      case SessionStatus.starting:
        return const _Starting();
      case SessionStatus.signedOut:
        return state.onboarded ? const SignInScreen() : const OnboardingScreen();
      case SessionStatus.signedIn:
        return const HomeScreen();
    }
  }
}

class _Starting extends StatelessWidget {
  const _Starting();

  @override
  Widget build(BuildContext context) => Scaffold(
        body: Center(
          child: Column(mainAxisSize: MainAxisSize.min, children: [
            const BrandMark(size: 72),
            const SizedBox(height: Space.xl),
            CircularProgressIndicator(semanticsLabel: context.l10n.loading),
          ]),
        ),
      );
}

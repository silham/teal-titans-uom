import 'package:flutter/material.dart';
import 'package:pharmalens_api/pharmalens_api.dart';
import 'package:pharmalens_flutter/pharmalens_flutter.dart';

import 'screens/home.dart';
import 'screens/pair.dart';
import 'sources.dart';
import 'state.dart';

void main() => runScanner(DeviceSources());

/// Starts the app; the on-device test passes its own [ScanSources].
void runScanner(ScanSources sources, {TokenStore? store}) {
  WidgetsFlutterBinding.ensureInitialized();
  registerFontLicences();
  final tokens = store ?? SecureTokenStore();
  late final ScannerState state;
  final client = PharmaLensClient(baseUrl: apiBaseUrl(), store: tokens, onSignedOut: () => state.lost());
  state = ScannerState(client: client, store: tokens, sources: sources);
  runApp(ScannerApp(state: state));
  state.start();
}

class ScannerApp extends StatelessWidget {
  const ScannerApp({super.key, required this.state});
  final ScannerState state;

  @override
  Widget build(BuildContext context) {
    return ScannerScope(
      state: state,
      child: MaterialApp(
        title: 'PharmaLens Scanner',
        theme: pharmaLensTheme(),
        darkTheme: pharmaLensTheme(brightness: Brightness.dark),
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
    switch (ScannerScope.of(context).status) {
      case PhoneStatus.starting:
        return const Scaffold(body: Center(child: CircularProgressIndicator()));
      case PhoneStatus.unpaired:
        return const PairScreen();
      case PhoneStatus.paired:
        return const HomeScreen();
    }
  }
}

import 'dart:io' show Platform;

/// The API address, set at build time: `flutter run --dart-define=API_BASE_URL=https://api.example.lk/`.
/// Without it, a debug build talks to the local development API (the Android emulator reaches the
/// computer at 10.0.2.2). It is never taken from a scanned code.
const _configuredApi = String.fromEnvironment('API_BASE_URL');

Uri apiBaseUrl() {
  if (_configuredApi.isNotEmpty) return Uri.parse(_configuredApi);
  return Uri.parse(Platform.isAndroid ? 'http://10.0.2.2:8100/' : 'http://localhost:8100/');
}

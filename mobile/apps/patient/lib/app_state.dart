import 'dart:async';
import 'dart:io' show Platform;

import 'package:flutter/widgets.dart';
import 'package:pharmalens_api/pharmalens_api.dart';
import 'package:pharmalens_flutter/pharmalens_flutter.dart' show MemoryPrefsStore, PrefsStore;

import 'push.dart';
import 'screen_boost.dart';

enum SessionStatus { starting, signedOut, signedIn }

/// The tabs, in the order of the navigation bar.
enum AppTab { home, prescriptions, record, access, account }

/// A pharmacy or clinic account tried to sign in to the patient app.
class NotPatientException implements Exception {}

/// The signed-in patient, and the consent requests waiting for them.
class AppState extends ChangeNotifier with WidgetsBindingObserver {
  AppState({required this.client, required this.store, this.deviceId, this.push = const NoPush(), this.platform,
      this.screen = const DeviceScreenBoost(), PrefsStore? prefs})
      : prefs = prefs ?? MemoryPrefsStore();

  final PharmaLensClient client;
  final TokenStore store;
  final Future<String> Function()? deviceId; // this install's id, for push registration
  final PushService push;
  final String? platform; // "ios" or "android"; null in tests (no device registration)
  final ScreenBoost screen;
  final PrefsStore prefs;

  /// The language the patient chose; null follows the phone's.
  Locale? locale;

  /// False only on a first run, until the patient has been through (or skipped) the introduction.
  bool onboarded = true;

  SessionStatus status = SessionStatus.starting;
  List<PendingRequest> pending = const [];

  /// Why the last check for requests failed; null once one succeeds. While set, an empty [pending]
  /// does not mean nobody is asking.
  Object? pendingError;

  /// True once requests have been checked successfully in this session.
  bool pendingChecked = false;

  AppTab tab = AppTab.home;
  final _opened = <AppTab, int>{};
  Timer? _poll;
  String? _deviceId;

  /// Bumped whenever something changes the record or consent, so open screens reload.
  int revision = 0;

  /// How many times a tab has been switched to, so it can look for changes made elsewhere.
  int opened(AppTab which) => _opened[which] ?? 0;

  void openTab(AppTab which) {
    if (which == tab) return;
    tab = which;
    _opened[which] = opened(which) + 1;
    notifyListeners();
  }

  Future<void> start() async {
    WidgetsBinding.instance.addObserver(this);
    onboarded = await _readPref(_onboardedKey) != null;
    final language = await _readPref(_languageKey);
    if (language != null) locale = Locale(language);
    try {
      status = await client.restore() ? SessionStatus.signedIn : SessionStatus.signedOut;
    } catch (_) {
      // No network at launch: keep the saved session; screens retry and show the error.
      status = await store.readRefreshToken() != null ? SessionStatus.signedIn : SessionStatus.signedOut;
    }
    // Someone with a session on this phone has no need of the introduction.
    if (status == SessionStatus.signedIn) await finishOnboarding();
    notifyListeners();
    if (status == SessionStatus.signedIn) await _afterSignIn();
  }

  static const _onboardedKey = 'onboarded';
  static const _languageKey = 'language';

  Future<void> chooseLanguage(String code) async {
    locale = Locale(code);
    notifyListeners();
    await _writePref(_languageKey, code);
  }

  // Settings are a convenience: a phone that cannot read or write them still works.
  Future<String?> _readPref(String key) async {
    try {
      return await prefs.read(key);
    } catch (_) {
      return null;
    }
  }

  Future<void> _writePref(String key, String value) async {
    try {
      await prefs.write(key, value);
    } catch (_) {}
  }

  Future<void> finishOnboarding() async {
    final first = !onboarded;
    onboarded = true;
    if (first) notifyListeners();
    await _writePref(_onboardedKey, '1');
  }

  /// The API ended the session (a refused refresh): back to the sign-in screen.
  void signedOutByServer() => _toSignedOut();

  void _toSignedOut() {
    _stopPolling();
    status = SessionStatus.signedOut;
    pending = const [];
    pendingError = null;
    pendingChecked = false;
    tab = AppTab.home;
    notifyListeners();
  }

  Future<void> signIn(String email, String password) async {
    final account = await client.signIn(email, password);
    if (account.kind != 'patient') {
      await client.signOut();
      throw NotPatientException();
    }
    status = SessionStatus.signedIn;
    notifyListeners();
    await finishOnboarding();
    await _afterSignIn();
  }

  Future<void> signOut() async {
    _stopPolling();
    if (_deviceId != null) {
      try {
        await client.removeDevice(_deviceId!);
      } catch (_) {}
    }
    await client.signOut();
    _toSignedOut();
  }

  Future<void> _afterSignIn() async {
    final platform = this.platform ?? (Platform.isIOS ? 'ios' : Platform.isAndroid ? 'android' : null);
    if (platform != null && deviceId != null) {
      try {
        _deviceId = await deviceId!();
        await client.registerDevice(deviceId: _deviceId!, platform: platform, pushToken: await push.token(),
            label: platform == 'ios' ? 'iPhone' : 'Android phone');
      } catch (_) {
        // Registration only adds push; the app works without it.
      }
    }
    await refreshPending();
    _startPolling();
  }

  Future<void> refreshPending() async {
    if (status != SessionStatus.signedIn) return;
    try {
      final latest = await client.pendingRequests();
      if (status != SessionStatus.signedIn) return;
      final changed = !pendingChecked || pendingError != null ||
          latest.map((r) => r.requestId).join() != pending.map((r) => r.requestId).join();
      pending = latest;
      pendingError = null;
      pendingChecked = true;
      if (changed) notifyListeners();
    } on SignedOutException {
      signedOutByServer();
    } catch (e) {
      // Say so on screen, and try again on the next tick.
      if (status != SessionStatus.signedIn) return;
      final changed = pendingError == null;
      pendingError = e;
      if (changed) notifyListeners();
    }
  }

  void changed() {
    revision++;
    notifyListeners();
  }

  // Requests are checked while the app is open; push will wake it once Firebase is set up.
  void _startPolling() {
    _poll?.cancel();
    _poll = Timer.periodic(const Duration(seconds: 5), (_) => refreshPending());
  }

  void _stopPolling() {
    _poll?.cancel();
    _poll = null;
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    if (status != SessionStatus.signedIn) return;
    if (state == AppLifecycleState.resumed) {
      refreshPending();
      _startPolling();
    } else if (state == AppLifecycleState.paused) {
      _stopPolling();
    }
  }

  @override
  void dispose() {
    _stopPolling();
    WidgetsBinding.instance.removeObserver(this);
    super.dispose();
  }
}

/// Makes [AppState] available to every screen.
class AppScope extends InheritedNotifier<AppState> {
  const AppScope({super.key, required AppState state, required super.child}) : super(notifier: state);

  static AppState of(BuildContext context) => context.dependOnInheritedWidgetOfExactType<AppScope>()!.notifier!;
  static AppState read(BuildContext context) => context.getInheritedWidgetOfExactType<AppScope>()!.notifier!;
}

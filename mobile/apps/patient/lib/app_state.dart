import 'dart:async';
import 'dart:io' show Platform;

import 'package:flutter/widgets.dart';
import 'package:pharmalens_api/pharmalens_api.dart';

import 'push.dart';

enum SessionStatus { starting, signedOut, signedIn }

/// The signed-in patient, and the consent requests waiting for them.
class AppState extends ChangeNotifier with WidgetsBindingObserver {
  AppState({required this.client, required this.store, this.deviceId, this.push = const NoPush(), this.platform});

  final PharmaLensClient client;
  final TokenStore store;
  final Future<String> Function()? deviceId; // this install's id, for push registration
  final PushService push;
  final String? platform; // "ios" or "android"; null in tests (no device registration)

  SessionStatus status = SessionStatus.starting;
  List<PendingRequest> pending = const [];
  Timer? _poll;
  String? _deviceId;

  /// Bumped whenever something changes the record or consent, so open screens reload.
  int revision = 0;

  Future<void> start() async {
    WidgetsBinding.instance.addObserver(this);
    try {
      status = await client.restore() ? SessionStatus.signedIn : SessionStatus.signedOut;
    } catch (_) {
      // No network at launch: keep the saved session; screens retry and show the error.
      status = await store.readRefreshToken() != null ? SessionStatus.signedIn : SessionStatus.signedOut;
    }
    notifyListeners();
    if (status == SessionStatus.signedIn) await _afterSignIn();
  }

  /// The API ended the session (a refused refresh): back to the sign-in screen.
  void signedOutByServer() {
    _stopPolling();
    status = SessionStatus.signedOut;
    pending = const [];
    notifyListeners();
  }

  Future<void> signIn(String email, String password) async {
    final account = await client.signIn(email, password);
    if (account.kind != 'patient') {
      await client.signOut();
      throw ApiException(403, 'This app is for patients. Pharmacies and clinics use PharmaLens on the web.');
    }
    status = SessionStatus.signedIn;
    notifyListeners();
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
    status = SessionStatus.signedOut;
    pending = const [];
    notifyListeners();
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
      final changed = latest.map((r) => r.requestId).join() != pending.map((r) => r.requestId).join();
      pending = latest;
      if (changed) notifyListeners();
    } on SignedOutException {
      signedOutByServer();
    } catch (_) {
      // Offline for a moment: try again on the next tick.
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

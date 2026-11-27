import 'dart:async';
import 'dart:io' show Platform;

import 'package:flutter/foundation.dart';
import 'package:flutter/widgets.dart';
import 'package:pharmalens_api/pharmalens_api.dart';

import 'quality.dart';
import 'sources.dart';

enum PhoneStatus { starting, unpaired, paired }

/// This phone's pairing, and the pages at the desk waiting for it.
class ScannerState extends ChangeNotifier with WidgetsBindingObserver {
  ScannerState({required this.client, required this.store, required this.sources, this.platform,
      Future<PhotoQuality> Function(Uint8List photo)? checkPhoto})
      : checkPhoto = checkPhoto ?? ((photo) => compute(_check, photo));

  final PharmaLensClient client;
  /// The photo checks, off the UI thread.
  final Future<PhotoQuality> Function(Uint8List photo) checkPhoto;
  final TokenStore store;
  final ScanSources sources;
  final String? platform; // "ios" or "android"; set in tests

  PhoneStatus status = PhoneStatus.starting;
  ScannerMe? me;
  List<CaptureSessionRef> waiting = const [];
  Timer? _poll;

  String get _platform => platform ?? (Platform.isAndroid ? 'android' : 'ios');

  Future<void> start() async {
    WidgetsBinding.instance.addObserver(this);
    try {
      if (await client.restore()) {
        me = await client.scannerMe();
        status = PhoneStatus.paired;
        _startPolling();
      } else {
        status = PhoneStatus.unpaired;
      }
    } on ApiException {
      status = PhoneStatus.unpaired;
    } catch (_) {
      // Offline at launch: keep the pairing if there is one; the home screen retries.
      status = await store.readRefreshToken() != null ? PhoneStatus.paired : PhoneStatus.unpaired;
      if (status == PhoneStatus.paired) _startPolling();
    }
    notifyListeners();
  }

  Future<void> pair(String code) async {
    await client.pair(code.trim(), platform: _platform, label: _platform == 'ios' ? 'iPhone' : 'Android phone');
    me = await client.scannerMe();
    status = PhoneStatus.paired;
    notifyListeners();
    _startPolling();
  }

  Future<void> unpair() async {
    _stopPolling();
    try {
      await client.unpair();
    } catch (_) {}
    lost();
  }

  /// Unpaired on the web, the member removed, or the session refused: back to pairing.
  void lost() {
    _stopPolling();
    status = PhoneStatus.unpaired;
    me = null;
    waiting = const [];
    notifyListeners();
  }

  /// The newest page at the desk waiting for this kind of scan.
  CaptureSessionRef? waitingFor(String purpose) => waiting.where((s) => s.purpose == purpose).firstOrNull;

  Future<void> refreshWaiting() async {
    if (status != PhoneStatus.paired) return;
    try {
      me ??= await client.scannerMe();
      final latest = await client.waitingSessions();
      final changed = latest.map((s) => s.sessionId).join() != waiting.map((s) => s.sessionId).join();
      waiting = latest;
      if (changed) notifyListeners();
    } on SignedOutException {
      lost();
    } on ApiException catch (e) {
      if (e.status == 401 || e.status == 403) lost();
    } catch (_) {}
  }

  void _startPolling() {
    _poll?.cancel();
    refreshWaiting();
    _poll = Timer.periodic(const Duration(seconds: 2), (_) => refreshWaiting());
  }

  void _stopPolling() {
    _poll?.cancel();
    _poll = null;
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    if (status != PhoneStatus.paired) return;
    if (state == AppLifecycleState.resumed) {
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

class ScannerScope extends InheritedNotifier<ScannerState> {
  const ScannerScope({super.key, required ScannerState state, required super.child}) : super(notifier: state);
  static ScannerState of(BuildContext context) => context.dependOnInheritedWidgetOfExactType<ScannerScope>()!.notifier!;
  static ScannerState read(BuildContext context) => context.getInheritedWidgetOfExactType<ScannerScope>()!.notifier!;
}

PhotoQuality _check(Uint8List photo) => checkPhoto(photo);

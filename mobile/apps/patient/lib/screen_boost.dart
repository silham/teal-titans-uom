import 'package:screen_brightness/screen_brightness.dart';
import 'package:wakelock_plus/wakelock_plus.dart';

/// Full brightness and no screen lock while a code is held up to a scanner.
abstract class ScreenBoost {
  Future<void> on();
  Future<void> off();
}

class DeviceScreenBoost implements ScreenBoost {
  const DeviceScreenBoost();

  @override
  Future<void> on() async {
    await _attempt(() => ScreenBrightness.instance.setApplicationScreenBrightness(1));
    await _attempt(WakelockPlus.enable);
  }

  @override
  Future<void> off() async {
    await _attempt(ScreenBrightness.instance.resetApplicationScreenBrightness);
    await _attempt(WakelockPlus.disable);
  }

  // A convenience only: the code is still shown if a phone refuses.
  Future<void> _attempt(Future<void> Function() action) async {
    try {
      await action();
    } catch (_) {}
  }
}

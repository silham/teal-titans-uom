import 'dart:math';

import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:pharmalens_api/pharmalens_api.dart';

/// The refresh token and this install's id, kept in the phone's keychain / keystore.
class SecureTokenStore implements TokenStore {
  SecureTokenStore([FlutterSecureStorage? storage]) : _storage = storage ?? const FlutterSecureStorage();
  final FlutterSecureStorage _storage;
  static const _refreshKey = 'pharmalens.refresh_token';
  static const _deviceKey = 'pharmalens.device_id';

  @override
  Future<String?> readRefreshToken() => _storage.read(key: _refreshKey);

  @override
  Future<void> writeRefreshToken(String? token) =>
      token == null ? _storage.delete(key: _refreshKey) : _storage.write(key: _refreshKey, value: token);

  /// A random id made once per install, so the API can tell this phone apart from the patient's others.
  Future<String> deviceId() async {
    final existing = await _storage.read(key: _deviceKey);
    if (existing != null) return existing;
    final random = Random.secure();
    final id = List.generate(16, (_) => random.nextInt(256).toRadixString(16).padLeft(2, '0')).join();
    await _storage.write(key: _deviceKey, value: id);
    return id;
  }
}

/// Small settings that are not secrets, such as the chosen language.
abstract class PrefsStore {
  Future<String?> read(String key);
  Future<void> write(String key, String value);
}

/// Kept in the phone's keychain / keystore, so no further storage plugin is needed.
class SecurePrefsStore implements PrefsStore {
  SecurePrefsStore([FlutterSecureStorage? storage]) : _storage = storage ?? const FlutterSecureStorage();
  final FlutterSecureStorage _storage;
  static const _prefix = 'pharmalens.pref.';

  @override
  Future<String?> read(String key) => _storage.read(key: '$_prefix$key');

  @override
  Future<void> write(String key, String value) => _storage.write(key: '$_prefix$key', value: value);
}

class MemoryPrefsStore implements PrefsStore {
  MemoryPrefsStore([Map<String, String>? values]) : values = {...?values};
  final Map<String, String> values;

  @override
  Future<String?> read(String key) async => values[key];

  @override
  Future<void> write(String key, String value) async => values[key] = value;
}

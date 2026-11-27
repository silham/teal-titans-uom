import 'dart:async';
import 'dart:convert';

import 'package:http/http.dart' as http;

import 'models.dart';

/// Where the refresh token lives between launches (the app uses the phone's secure storage).
abstract class TokenStore {
  Future<String?> readRefreshToken();
  Future<void> writeRefreshToken(String? token);
}

class MemoryTokenStore implements TokenStore {
  String? token;
  @override
  Future<String?> readRefreshToken() async => token;
  @override
  Future<void> writeRefreshToken(String? value) async => token = value;
}

class ApiException implements Exception {
  ApiException(this.status, this.message, {this.code});
  final int status;
  final String message;

  /// A machine-readable reason when the API gives one, e.g. `email_unverified`.
  final String? code;
  @override
  String toString() => message;
}

/// The session ended (the refresh token was refused): the app must sign in again.
class SignedOutException extends ApiException {
  SignedOutException() : super(401, 'Your session has ended. Sign in again.');
}

/// Every endpoint this client calls. test/contract_test.dart checks each against docs/openapi.json.
const endpoints = <(String, String)>[
  ('post', '/api/auth/token'),
  ('post', '/api/auth/refresh'),
  ('post', '/api/auth/revoke'),
  ('post', '/api/auth/register'),
  ('post', '/api/auth/verify-email'),
  ('post', '/api/auth/resend-verification'),
  ('get', '/api/me/profile'),
  ('patch', '/api/me/profile'),
  ('post', '/api/me/entries'),
  ('post', '/api/me/entries/{entry_id}/end'),
  ('post', '/api/me/entries/{entry_id}/dispute'),
  ('get', '/api/me/consent/requests'),
  ('post', '/api/me/consent/requests/{request_id}/approve'),
  ('post', '/api/me/consent/requests/{request_id}/deny'),
  ('get', '/api/me/consent/grants'),
  ('post', '/api/me/consent/grants/{grant_id}/revoke'),
  ('get', '/api/me/access-log'),
  ('post', '/api/me/devices'),
  ('delete', '/api/me/devices/{device_id}'),
  ('post', '/api/me/consent/share-code'),
  ('get', '/api/me/prescriptions'),
  ('post', '/api/me/prescriptions/{erx_id}/code'),
  // The pharmacy scanner app
  ('post', '/api/auth/pair'),
  ('get', '/api/scanner/me'),
  ('get', '/api/scanner/sessions'),
  ('post', '/api/scanner/scans/image'),
  ('post', '/api/scanner/scans/patient-code'),
  ('post', '/api/scanner/scans/e-prescription'),
  ('post', '/api/scanner/unpair'),
];

/// The PharmaLens API for the patient app.
///
/// Access tokens are short-lived and kept in memory; the refresh token is single-use and kept in
/// [TokenStore]. Reusing a refresh token signs every device out, so concurrent requests that hit an
/// expired access token share one refresh, and the new refresh token is saved before it is relied on.
class PharmaLensClient {
  PharmaLensClient({required this.baseUrl, required this.store, http.Client? httpClient, this.onSignedOut})
      : _http = httpClient ?? http.Client();

  final Uri baseUrl;
  final TokenStore store;
  final http.Client _http;
  final void Function()? onSignedOut;
  String? _access;
  Future<bool>? _refreshing;

  bool get hasSession => _access != null;

  // --- sessions --------------------------------------------------------------------

  /// On launch: resume a saved session. False if there is none or it has ended.
  Future<bool> restore() async {
    if (await store.readRefreshToken() == null) return false;
    return _refresh();
  }

  Future<Account> signIn(String identifier, String password) async {
    final json = await _send('post', '/api/auth/token', body: {'identifier': identifier, 'password': password}, auth: false);
    final pair = TokenPair.fromJson(json as Json);
    await store.writeRefreshToken(pair.refreshToken);
    _access = pair.accessToken;
    return pair.account!;
  }

  Future<void> signOut() async {
    final refresh = await store.readRefreshToken();
    _access = null;
    await store.writeRefreshToken(null);
    if (refresh != null) {
      try {
        await _send('post', '/api/auth/revoke', body: {'refresh_token': refresh}, auth: false);
      } catch (_) {
        // Signing out on the phone must not depend on the network; the token expires anyway.
      }
    }
  }

  Future<StatusReply> register({
    required String email, required String password, required String displayName, required String nic,
    required DateTime dateOfBirth, String? sex, String? phone,
  }) async =>
      StatusReply.fromJson(await _send('post', '/api/auth/register', auth: false, body: {
        'email': email, 'password': password, 'display_name': displayName, 'nic': nic,
        'date_of_birth': dateOfBirth.toIso8601String().substring(0, 10),
        if (sex != null) 'sex': sex,
        if (phone != null && phone.isNotEmpty) 'phone': phone,
      }) as Json);

  Future<void> verifyEmail(String email, String code) =>
      _send('post', '/api/auth/verify-email', body: {'email': email, 'code': code}, auth: false);

  Future<void> resendVerification(String email) =>
      _send('post', '/api/auth/resend-verification', body: {'email': email}, auth: false);

  // --- the patient's record ----------------------------------------------------------

  Future<Profile> profile() async => Profile.fromJson(await _send('get', '/api/me/profile') as Json);

  Future<Profile> updateMeasurements({double? weightKg, double? heightCm, String? bloodType}) async =>
      Profile.fromJson(await _send('patch', '/api/me/profile', body: {
        if (weightKg != null) 'weight_kg': weightKg,
        if (heightCm != null) 'height_cm': heightCm,
        if (bloodType != null) 'blood_type': bloodType,
      }) as Json);

  Future<String> addEntry(EntryKind kind, Json body) async =>
      ((await _send('post', '/api/me/entries', body: {'kind': kind.wire, 'body': body})) as Json)['entry_id'] as String;

  Future<void> endEntry(String entryId, {String reason = '', bool enteredInError = false}) =>
      _send('post', '/api/me/entries/$entryId/end', body: {'reason': reason, 'entered_in_error': enteredInError});

  Future<void> disputeEntry(String entryId, String note) =>
      _send('post', '/api/me/entries/$entryId/dispute', body: {'note': note});

  // --- consent -----------------------------------------------------------------------

  Future<List<PendingRequest>> pendingRequests() async =>
      ((await _send('get', '/api/me/consent/requests')) as List).map((e) => PendingRequest.fromJson(e as Json)).toList();

  /// Allow a request, optionally sharing less ([scope]) or for less time than asked.
  Future<ApprovalReply> approve(String requestId, {List<String>? scope, int? durationHours}) async =>
      ApprovalReply.fromJson(await _send('post', '/api/me/consent/requests/$requestId/approve', body: {
        if (scope != null) 'scope': scope,
        if (durationHours != null) 'duration_hours': durationHours,
      }) as Json);

  Future<void> deny(String requestId) => _send('post', '/api/me/consent/requests/$requestId/deny', body: {});

  Future<List<Grant>> grants() async =>
      ((await _send('get', '/api/me/consent/grants')) as List).map((e) => Grant.fromJson(e as Json)).toList();

  Future<void> revokeGrant(String grantId) => _send('post', '/api/me/consent/grants/$grantId/revoke', body: {});

  Future<List<AccessLogEntry>> accessLog() async =>
      ((await _send('get', '/api/me/access-log')) as List).map((e) => AccessLogEntry.fromJson(e as Json)).toList();

  /// A one-time code to show at the pharmacy instead of saying the NIC.
  Future<ShareCode> shareCode() async => ShareCode.fromJson(await _send('post', '/api/me/consent/share-code', body: {}) as Json);

  /// E-prescriptions doctors wrote for this patient, newest first.
  Future<List<PatientEPrescription>> prescriptions() async => ((await _send('get', '/api/me/prescriptions')) as List)
      .map((e) => PatientEPrescription.fromJson(e as Json))
      .toList();

  /// A one-time code to show at the pharmacy for one e-prescription; a new one ends the last.
  Future<EPrescriptionCode> prescriptionCode(String erxId) async =>
      EPrescriptionCode.fromJson(await _send('post', '/api/me/prescriptions/$erxId/code', body: {}) as Json);

  // --- the pharmacy scanner app -------------------------------------------------------

  /// Exchange the code shown on the web for this phone's scanner-only session.
  Future<ScannerPairing> pair(String code, {required String platform, String? label}) async {
    final json = await _send('post', '/api/auth/pair', auth: false,
        body: {'code': code, 'platform': platform, if (label != null) 'label': label}) as Json;
    await store.writeRefreshToken(json['refresh_token'] as String);
    _access = json['access_token'] as String;
    return ScannerPairing.fromJson(json);
  }

  Future<ScannerMe> scannerMe() async => ScannerMe.fromJson(await _send('get', '/api/scanner/me') as Json);

  Future<List<CaptureSessionRef>> waitingSessions() async =>
      ((await _send('get', '/api/scanner/sessions')) as List).map((e) => CaptureSessionRef.fromJson(e as Json)).toList();

  /// A prescription photo, to the page waiting at the desk ([sessionId]) or the pharmacy's tray.
  Future<ScanSent> sendPhoto(List<int> bytes, {required String filename, required String mediaType, String? sessionId,
      Map<String, Object?>? quality}) async {
    final json = await _sendMultipart('/api/scanner/scans/image', fields: {
      if (sessionId != null) 'session_id': sessionId,
      if (quality != null) 'quality': jsonEncode(quality),
    }, file: (field: 'image', bytes: bytes, filename: filename, mediaType: mediaType));
    return ScanSent.fromJson(json as Json);
  }

  Future<ScanSent> sendPatientCode(String code, {String? sessionId}) async => ScanSent.fromJson(await _send(
      'post', '/api/scanner/scans/patient-code', body: {'code': code, if (sessionId != null) 'session_id': sessionId}) as Json);

  /// An e-prescription's code from the patient's app. The pharmacy redeems it; the phone only gets a message.
  Future<ScanSent> sendEPrescriptionCode(String code, {String? sessionId}) async => ScanSent.fromJson(await _send(
      'post', '/api/scanner/scans/e-prescription', body: {'code': code, if (sessionId != null) 'session_id': sessionId})
      as Json);

  /// Unpair this phone and forget its session.
  Future<void> unpair() async {
    try {
      await _send('post', '/api/scanner/unpair', body: {});
    } finally {
      _access = null;
      await store.writeRefreshToken(null);
    }
  }

  // --- this phone --------------------------------------------------------------------

  Future<Device> registerDevice({required String deviceId, required String platform, String? pushToken, String? label}) async =>
      Device.fromJson(await _send('post', '/api/me/devices', body: {
        'device_id': deviceId, 'platform': platform,
        if (pushToken != null) 'push_token': pushToken,
        if (label != null) 'label': label,
      }) as Json);

  Future<void> removeDevice(String deviceId) => _send('delete', '/api/me/devices/$deviceId');

  // --- transport -----------------------------------------------------------------------

  Future<Object?> _send(String method, String path, {Object? body, bool auth = true}) =>
      _authorised((token) => _raw(method, path, body, token), auth: auth);

  Future<Object?> _sendMultipart(String path, {required Map<String, String> fields,
      required ({String field, List<int> bytes, String filename, String mediaType}) file}) =>
      _authorised((token) {
        final request = http.MultipartRequest('POST', baseUrl.resolve(path))
          ..headers['Accept'] = 'application/json'
          ..fields.addAll(fields)
          ..files.add(http.MultipartFile.fromBytes(file.field, file.bytes, filename: file.filename,
              contentType: http.MediaType.parse(file.mediaType)));
        if (token != null) request.headers['Authorization'] = 'Bearer $token';
        return _http.send(request).then(http.Response.fromStream).timeout(const Duration(seconds: 60));
      });

  /// Send with the current access token; on a 401, share one refresh and retry once.
  Future<Object?> _authorised(Future<http.Response> Function(String? token) attempt, {bool auth = true}) async {
    if (auth && _access == null && !await _refresh()) throw SignedOutException();
    final used = _access;
    var response = await attempt(auth ? used : null);
    if (auth && response.statusCode == 401) {
      // Another request may already have refreshed while this one was in flight.
      final renewed = _access != used || await _refresh();
      if (!renewed) throw SignedOutException();
      response = await attempt(_access);
      if (response.statusCode == 401) {
        await _end();
        throw SignedOutException();
      }
    }
    return _decode(response);
  }

  Future<http.Response> _raw(String method, String path, Object? body, String? token) {
    final request = http.Request(method.toUpperCase(), baseUrl.resolve(path))
      ..headers['Accept'] = 'application/json';
    if (token != null) request.headers['Authorization'] = 'Bearer $token';
    if (body != null) {
      request.headers['Content-Type'] = 'application/json';
      request.body = jsonEncode(body);
    }
    return _http.send(request).then(http.Response.fromStream).timeout(const Duration(seconds: 20));
  }

  /// One refresh at a time, shared by every caller that needs it.
  Future<bool> _refresh() => _refreshing ??= _doRefresh().whenComplete(() => _refreshing = null);

  Future<bool> _doRefresh() async {
    final refresh = await store.readRefreshToken();
    if (refresh == null) return false;
    final response = await _raw('post', '/api/auth/refresh', {'refresh_token': refresh}, null);
    if (response.statusCode == 200) {
      final pair = TokenPair.fromJson(jsonDecode(response.body) as Json);
      await store.writeRefreshToken(pair.refreshToken); // saved before anything relies on it
      _access = pair.accessToken;
      return true;
    }
    if (response.statusCode == 401) {
      await _end();
      return false;
    }
    throw _error(response); // a server or network problem is not a sign-out
  }

  Future<void> _end() async {
    _access = null;
    await store.writeRefreshToken(null);
    onSignedOut?.call();
  }

  Object? _decode(http.Response response) {
    if (response.statusCode >= 200 && response.statusCode < 300) {
      return response.body.isEmpty ? null : jsonDecode(response.body);
    }
    throw _error(response);
  }

  ApiException _error(http.Response response) {
    var message = 'Something went wrong (${response.statusCode}). Try again.';
    try {
      final detail = (jsonDecode(response.body) as Json)['detail'];
      if (detail is String) {
        message = detail;
      } else if (detail is Map && detail['message'] is String) {
        message = detail['message'] as String;
      } else if (detail is List && detail.isNotEmpty && detail.first is Map) {
        message = ((detail.first as Map)['msg'] as String?) ?? message;
      }
    } catch (_) {}
    return ApiException(response.statusCode, message, code: response.headers['x-error-code']);
  }
}

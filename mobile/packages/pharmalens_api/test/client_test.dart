import 'dart:async';
import 'dart:convert';

import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:pharmalens_api/pharmalens_api.dart';
import 'package:test/test.dart';

http.Response json(Object body, [int status = 200, Map<String, String> headers = const {}]) =>
    http.Response(jsonEncode(body), status, headers: {'content-type': 'application/json', ...headers});

Map<String, dynamic> pair(String access, String refresh) =>
    {'access_token': access, 'token_type': 'bearer', 'expires_in': 900, 'refresh_token': refresh};

void main() {
  test('on launch, parallel requests share one refresh, and the new refresh token is saved before use', () async {
    var refreshes = 0;
    final store = MemoryTokenStore()..token = 'r1';
    final seenWhenUsed = <String?>[];
    final client = PharmaLensClient(
      baseUrl: Uri.parse('http://api.test/'),
      store: store,
      httpClient: MockClient((request) async {
        if (request.url.path == '/api/auth/refresh') {
          refreshes++;
          expect((jsonDecode(request.body) as Map)['refresh_token'], 'r1');
          await Future<void>.delayed(const Duration(milliseconds: 20));
          return json(pair('a2', 'r2'));
        }
        if (request.headers['Authorization'] == 'Bearer a2') {
          seenWhenUsed.add(store.token);
          return json(<Object>[]);
        }
        return json({'detail': 'expired'}, 401);
      }),
    );
    await Future.wait([client.grants(), client.pendingRequests(), client.accessLog()]);
    expect(refreshes, 1, reason: 'one refresh for all three requests');
    expect(seenWhenUsed, ['r2', 'r2', 'r2'], reason: 'the new refresh token was stored before the access token was used');
  });

  test('a 401 on several requests at once still refreshes once', () async {
    var refreshes = 0;
    final store = MemoryTokenStore()..token = 'r1';
    final client = PharmaLensClient(
      baseUrl: Uri.parse('http://api.test/'),
      store: store,
      httpClient: MockClient((request) async {
        if (request.url.path == '/api/auth/token') return json({...pair('old', 'r1'), 'account': null});
        if (request.url.path == '/api/auth/refresh') {
          refreshes++;
          await Future<void>.delayed(const Duration(milliseconds: 30));
          return json(pair('new', 'r2'));
        }
        if (request.headers['Authorization'] == 'Bearer new') return json(<Object>[]);
        await Future<void>.delayed(const Duration(milliseconds: 5));
        return json({'detail': 'expired'}, 401);
      }),
    );
    try {
      await client.signIn('patient', 'pw');
    } catch (_) {} // account is null in this fake reply; the tokens are still kept
    await Future.wait([client.grants(), client.pendingRequests(), client.accessLog(), client.grants()]);
    expect(refreshes, 1);
    expect(store.token, 'r2');
  });

  test('a refused refresh signs out; a network problem does not', () async {
    var signedOut = 0;
    final store = MemoryTokenStore()..token = 'r1';
    var down = true;
    final client = PharmaLensClient(
      baseUrl: Uri.parse('http://api.test/'),
      store: store,
      onSignedOut: () => signedOut++,
      httpClient: MockClient((request) async {
        if (down) return http.Response('bad gateway', 502);
        return json({'detail': 'Sign in again.'}, 401);
      }),
    );
    await expectLater(client.grants(), throwsA(isA<ApiException>()));
    expect(store.token, 'r1', reason: 'a 502 keeps the session');
    expect(signedOut, 0);
    down = false;
    await expectLater(client.grants(), throwsA(isA<SignedOutException>()));
    expect(store.token, isNull);
    expect(signedOut, 1);
  });

  test('errors carry the message and machine-readable reason', () async {
    final client = PharmaLensClient(
      baseUrl: Uri.parse('http://api.test/'),
      store: MemoryTokenStore(),
      httpClient: MockClient((request) async => json(
          {'detail': 'Verify your email address first.'}, 403, {'x-error-code': 'email_unverified'})),
    );
    try {
      await client.signIn('new@example.test', 'pw');
      fail('should have thrown');
    } on ApiException catch (e) {
      expect(e.status, 403);
      expect(e.code, 'email_unverified');
      expect(e.message, 'Verify your email address first.');
    }
  });
}

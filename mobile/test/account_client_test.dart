import 'dart:async';
import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:lexguard/account_client.dart';
import 'package:lexguard/api.dart';
import 'package:lexguard/main.dart';

final _access = List.filled(40, 'a').join();
final _refresh = List.filled(40, 'r').join();
final _nextAccess = List.filled(40, 'b').join();
final _nextRefresh = List.filled(40, 's').join();

class _MemoryStore implements SessionStore {
  String? value;
  int writes = 0;
  int clears = 0;

  @override
  Future<String?> read() async => value;

  @override
  Future<void> write(String token) async {
    value = token;
    writes++;
  }

  @override
  Future<void> clear() async {
    value = null;
    clears++;
  }
}

class _RecordedRequest {
  _RecordedRequest(this.request)
    : body = request.body.isEmpty
          ? const {}
          : jsonDecode(request.body) as Map<String, dynamic>;

  final http.Request request;
  final Map<String, dynamic> body;
}

http.Response _response(int status, [Object? body]) => http.Response(
  body == null ? '' : jsonEncode(body),
  status,
  headers: {'content-type': 'application/json'},
);

Map<String, Object> _credentials({
  String? access,
  String? refresh,
  int expires = 3600,
}) => {
  'access_token': access ?? _access,
  'refresh_token': refresh ?? _refresh,
  'expires_in': expires,
};

AccountClient _client(
  http.Client transport,
  _MemoryStore store, {
  void Function()? onExpired,
  bool allowTestCodes = false,
  String url = 'https://lexguard.test/api',
}) => AccountClient(
  url,
  store,
  device: 'test-device',
  onExpired: onExpired ?? () {},
  transport: transport,
  allowTestCodes: allowTestCodes,
);

void main() {
  group('AccountClient', () {
    test(
      'transient connection drop retries reads once, never writes',
      () async {
        final calls = <String, int>{};
        final client = _client(
          MockClient((r) async {
            final path = r.url.path;
            final attempt = calls.update(path, (n) => n + 1, ifAbsent: () => 1);
            if (path.endsWith('/login')) return _response(200, _credentials());
            if (attempt == 1 || path.endsWith('/sessions')) {
              throw http.ClientException(
                'Connection closed before full header was received',
              );
            }
            return _response(200, {'teams': []});
          }),
          _MemoryStore(),
        );
        await client.login('guest@example.test', 'example password');
        expect(await client.get('/teams'), {'teams': []});
        await expectLater(
          client.post('/auth/profile', {}),
          throwsA(isA<ApiError>()),
        );
        await expectLater(
          client.get('/auth/sessions'),
          throwsA(isA<ApiError>()),
        );
        expect(calls['/api/teams'], 2);
        expect(calls['/api/auth/profile'], 1);
        expect(calls['/api/auth/sessions'], 2);
      },
    );
    test(
      'public requests omit auth and remembered login stores refresh only',
      () async {
        final requests = <_RecordedRequest>[];
        final store = _MemoryStore();
        final client = _client(
          MockClient((request) async {
            requests.add(_RecordedRequest(request));
            if (request.url.path.endsWith('/auth/code')) {
              return _response(200, {'ok': true, 'dev_code': '123456'});
            }
            return _response(200, _credentials());
          }),
          store,
        );

        final code = await client.sendCode('person@example.com', 'register');
        await client.login('person@example.com', 'secret-password');

        expect(code, {'ok': true});
        expect(
          requests[0].request.headers.containsKey('authorization'),
          isFalse,
        );
        expect(requests[0].body, {
          'email': 'person@example.com',
          'purpose': 'register',
        });
        expect(requests[1].body['device'], 'test-device');
        expect(requests[1].body.containsKey('access_token'), isFalse);
        expect(
          requests[1].request.headers.containsKey('authorization'),
          isFalse,
        );
        expect(store.value, _refresh);
        expect(store.writes, 1);
      },
    );

    test('unremembered login clears persisted refresh token', () async {
      final store = _MemoryStore()..value = 'old-refresh-token';
      final client = _client(
        MockClient((_) async => _response(200, _credentials())),
        store,
      );

      await client.login(
        'person@example.com',
        'secret-password',
        remember: false,
      );
      await client.get('/auth/me');

      expect(store.value, isNull);
      expect(store.clears, 1);
    });

    test(
      'restore preserves session after transient offline failure and can retry',
      () async {
        var offline = true;
        final requests = <_RecordedRequest>[];
        final store = _MemoryStore()..value = _refresh;
        final client = _client(
          MockClient((request) async {
            requests.add(_RecordedRequest(request));
            if (offline) throw http.ClientException('offline');
            return _response(200, _credentials());
          }),
          store,
        );

        await expectLater(client.restore(), throwsA(isA<ApiError>()));
        expect(store.value, _refresh);
        offline = false;
        expect(await client.restore(), isTrue);
        expect(
          requests
              .where((r) => r.request.url.path.endsWith('/auth/refresh'))
              .length,
          2,
        );
        expect(store.value, _refresh);
      },
    );

    test('concurrent calls share a single refresh request', () async {
      final refreshResponse = Completer<http.Response>();
      var refreshes = 0;
      final store = _MemoryStore()..value = _refresh;
      final client = _client(
        MockClient((request) async {
          if (request.url.path.endsWith('/auth/login')) {
            return _response(200, _credentials(expires: 1));
          }
          if (request.url.path.endsWith('/auth/refresh')) {
            refreshes++;
            return refreshResponse.future;
          }
          if (request.url.path.endsWith('/auth/me')) {
            return _response(200, {'email': 'person@example.com'});
          }
          return _response(404);
        }),
        store,
      );
      await client.login('person@example.com', 'secret-password');

      final first = client.get('/auth/me');
      final second = client.get('/auth/me');
      await Future<void>.delayed(Duration.zero);
      expect(refreshes, 1);
      refreshResponse.complete(
        _response(
          200,
          _credentials(access: _nextAccess, refresh: _nextRefresh),
        ),
      );
      expect(await Future.wait([first, second]), hasLength(2));
      expect(refreshes, 1);
      expect(store.value, _nextRefresh);
    });

    test(
      'expired access response clears session and is not replayed',
      () async {
        final requests = <_RecordedRequest>[];
        final store = _MemoryStore();
        var expired = 0;
        final client = _client(
          MockClient((request) async {
            requests.add(_RecordedRequest(request));
            if (request.url.path.endsWith('/auth/login')) {
              return _response(200, _credentials());
            }
            if (request.url.path.endsWith('/auth/me')) return _response(401);
            return _response(200, {});
          }),
          store,
          onExpired: () => expired++,
        );
        await client.login('person@example.com', 'secret-password');

        await expectLater(client.get('/auth/me'), throwsA(isA<ApiError>()));

        expect(
          requests.where((r) => r.request.url.path.endsWith('/auth/me')),
          hasLength(1),
        );
        expect(store.value, isNull);
        expect(expired, 1);
      },
    );

    test('test codes are disclosed only for allowed .test addresses', () async {
      final client = _client(
        MockClient((_) async => _response(200, {'dev_code': '123456'})),
        _MemoryStore(),
        allowTestCodes: true,
      );
      expect(await client.sendCode('person@example.test', 'register'), {
        'dev_code': '123456',
      });
      expect(await client.sendCode('person@example.com', 'register'), isEmpty);
    });

    test('account paths cannot escape the configured server URL', () async {
      final store = _MemoryStore();
      expect(
        () => _client(
          MockClient((_) async => _response(200, {})),
          store,
          url: 'http://lexguard.test',
        ),
        throwsA(isA<ApiError>()),
      );
      final client = _client(
        MockClient((_) async => _response(200, {})),
        store,
      );
      await expectLater(
        client.get('/https://evil.test/auth/me'),
        throwsA(isA<ApiError>()),
      );
      await expectLater(client.get('/auth/../teams'), throwsA(isA<ApiError>()));
    });

    test('logout revokes server session, clears local refresh token and closes private task access', () async {
      final requests = <_RecordedRequest>[];
      final store = _MemoryStore();
      final client = _client(
        MockClient((request) async {
          requests.add(_RecordedRequest(request));
          if (request.url.path.endsWith('/auth/login')) {
            return _response(200, _credentials());
          }
          if (request.url.path.endsWith('/auth/logout')) {
            return _response(200, {'ok': true});
          }
          if (request.url.path.endsWith('/tasks')) return _response(200, []);
          return _response(200, {});
        }),
        store,
      );
      await client.login('person@example.com', 'secret-password');
      expect(await client.api.tasks(), isEmpty);

      await client.logout();
      final logout = requests.singleWhere(
        (r) => r.request.url.path.endsWith('/auth/logout'),
      );
      expect(logout.request.headers['authorization'], 'Bearer $_access');
      expect(store.value, isNull);
      await expectLater(client.api.tasks(), throwsA(isA<ApiError>()));
      expect(
        requests.where((r) => r.request.url.path.endsWith('/tasks')),
        hasLength(1),
      );
    });
  });

  testWidgets(
    'AccountGate restores private tasks, revokes logout and returns to login',
    (tester) async {
      final store = _MemoryStore()..value = _refresh;
      final requests = <_RecordedRequest>[];
      var clientInstances = 0;

      Future<AccountClient> open(void Function() onExpired) async {
        clientInstances++;
        return _client(
          MockClient((request) async {
            requests.add(_RecordedRequest(request));
            if (request.url.path.endsWith('/auth/refresh')) {
              return _response(200, _credentials());
            }
            if (request.url.path.endsWith('/auth/logout')) {
              return _response(200, {'ok': true});
            }
            if (request.url.path.endsWith('/tasks')) return _response(200, []);
            if (request.url.path.endsWith('/auth/me')) {
              return _response(200, {
                'nickname': '测试用户',
                'email': 'person@example.test',
              });
            }
            return _response(404, {});
          }),
          store,
          onExpired: onExpired,
        );
      }

      await tester.pumpWidget(MaterialApp(home: AccountGate(open: open)));
      await tester.pumpAndSettle();
      expect(
        requests.any((r) => r.request.url.path.endsWith('/tasks')),
        isTrue,
      );
      final tasks = requests.singleWhere(
        (r) => r.request.url.path.endsWith('/tasks'),
      );
      expect(tasks.request.headers['authorization'], 'Bearer $_access');

      await tester.tap(find.text('我的'));
      await tester.pumpAndSettle();
      await tester.tap(find.text('退出当前设备'));
      await tester.pumpAndSettle();
      await tester.tap(find.text('退出登录'));
      await tester.pumpAndSettle();

      expect(find.text('欢迎回来'), findsOneWidget);
      expect(store.value, isNull);
      expect(clientInstances, 2);
      final logout = requests.singleWhere(
        (r) => r.request.url.path.endsWith('/auth/logout'),
      );
      expect(logout.request.headers['authorization'], 'Bearer $_access');
    },
  );
}

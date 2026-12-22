import 'dart:typed_data';

import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:lexguard/api.dart';

void main() {
  test('rejects non HTTPS and invalid token', () {
    expect(
      () => LexApi('http://localhost:8443', 'abc'),
      throwsA(isA<ApiError>()),
    );
    expect(
      () => LexApi('https://localhost:8443', '含中文'),
      throwsA(isA<ApiError>()),
    );
  });

  test('uploads multipart and sends bearer token', () async {
    late http.BaseRequest seen;
    final client = MockClient((request) async {
      seen = request;
      return http.Response(
        '{"id":"x","version":"v","decision_version":0}',
        202,
        headers: {'content-type': 'application/json'},
      );
    });
    final api = LexApi('https://localhost:8443', 'secret', client: client);
    final result = await api.upload(Uint8List.fromList([1, 2]), mode: 'rules');
    expect(result['id'], 'x');
    expect(seen.headers['authorization'], 'Bearer secret');
    expect(seen.url.query, 'mode=rules');
  });

  test(
    'detects contract type and sends the confirmed type with task upload',
    () async {
      final requests = <http.BaseRequest>[];
      final client = MockClient((request) async {
        requests.add(request);
        return http.Response(
          '{"contract_type":"lease","label":"房屋租赁合同","reason":"检测依据","method":"rules","id":"lease-1"}',
          request.url.path.endsWith('/detect') ? 200 : 202,
          headers: {'content-type': 'application/json'},
        );
      });
      final api = LexApi('https://example.test', 'secret', client: client);
      final bytes = Uint8List.fromList([1, 2]);
      final detected = await api.detectContract(bytes, mode: 'rules');
      await api.upload(
        bytes,
        mode: 'rules',
        contractType: 'lease',
        perspective: 'tenant',
      );
      expect(detected['contract_type'], 'lease');
      expect(requests.first.url.path, '/contracts/detect');
      expect(requests.first.url.queryParameters['mode'], 'rules');
      expect(requests.last.url.queryParameters['contract_type'], 'lease');
      expect(requests.last.url.queryParameters['perspective'], 'tenant');
    },
  );

  test('maps HTTP errors and rejects redirects', () async {
    final client = MockClient((request) async => http.Response('{}', 409));
    final api = LexApi('https://example.test', 'secret', client: client);
    expect(
      () => api.task('x'),
      throwsA(predicate<ApiError>((e) => e.status == 409)),
    );

    final redirect = MockClient(
      (request) async =>
          http.Response('', 302, headers: {'location': 'https://evil.test'}),
    );
    final api2 = LexApi('https://example.test', 'secret', client: redirect);
    expect(
      () => api2.tasks(),
      throwsA(predicate<ApiError>((e) => e.status == 302)),
    );
  });

  test('sends decision and version fields', () async {
    late String body;
    final client = MockClient((request) async {
      body = request.body;
      return http.Response(
        '{"decision":{"action":"accept"}}',
        200,
        headers: {'content-type': 'application/json'},
      );
    });
    final api = LexApi('https://example.test', 'secret', client: client);
    await api.decide(
      {'id': 't', 'version': 'v', 'decision_version': 2},
      'f',
      'accept',
      confirmed: true,
    );
    expect(body, contains('"decision_version":2'));
    expect(body, contains('"applicability_confirmed":true'));
  });

  test('uploads a new version and persists a team comment', () async {
    final requests = <http.BaseRequest>[];
    final client = MockClient((request) async {
      requests.add(request);
      if (request.url.path.endsWith('/versions')) {
        return http.Response(
          '{"id":"t","version":"new","decision_version":0}',
          202,
          headers: {'content-type': 'application/json'},
        );
      }
      return http.Response(
        '{"id":"comment-1","text":"需要确认付款日"}',
        201,
        headers: {'content-type': 'application/json'},
      );
    });
    final api = LexApi('https://example.test', 'secret', client: client);
    await api.uploadVersion({
      'id': 't',
      'version': 'old',
      'decision_version': 2,
    }, Uint8List.fromList([1, 2]));
    await api.addComment({
      'id': 't',
      'version': 'old',
      'decision_version': 2,
    }, '需要确认付款日');
    expect(requests[0].url.path, '/tasks/t/versions');
    expect(requests[0].url.queryParameters['base_version'], 'old');
    expect((requests[1] as http.Request).body, contains('需要确认付款日'));
  });

  test('calls version export and collaboration workspace APIs', () async {
    final requests = <http.Request>[];
    final client = MockClient((request) async {
      requests.add(request);
      final path = request.url.path;
      if (path.endsWith('/versions/compare/export')) {
        return http.Response.bytes(
          <int>[1, 2, 3],
          200,
          headers: {
            'content-type': 'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
          },
        );
      }
      if (path.endsWith('/collaboration')) {
        return http.Response(
          '{"members":[],"assignments":[],"approval":null}',
          200,
          headers: {'content-type': 'application/json'},
        );
      }
      if (path.endsWith('/audit')) {
        return http.Response(
          '[{"event":"comment_added"}]',
          200,
          headers: {'content-type': 'application/json'},
        );
      }
      if (path.endsWith('/members')) {
        return http.Response(
          '{"member":"reviewer","role":"reviewer"}',
          201,
          headers: {'content-type': 'application/json'},
        );
      }
      if (path.contains('/members/')) {
        return http.Response('', 204);
      }
      if (path.endsWith('/assignments/f-1')) {
        return http.Response(
          '{"finding_id":"f-1","assignee":"reviewer","status":"in_progress"}',
          200,
          headers: {'content-type': 'application/json'},
        );
      }
      if (path.endsWith('/approval')) {
        return http.Response(
          '{"status":"approved","note":"已复核"}',
          200,
          headers: {'content-type': 'application/json'},
        );
      }
      if (path.endsWith('/obligations')) {
        return http.Response(
          '[{"id":"ob-1","status":"unconfirmed"}]',
          200,
          headers: {'content-type': 'application/json'},
        );
      }
      return http.Response(
        '{"id":"ob-1","status":"confirmed","due_date":"2026-03-08"}',
        200,
        headers: {'content-type': 'application/json'},
      );
    });
    final api = LexApi('https://example.test', 'secret', client: client);
    final task = <String, dynamic>{
      'id': 't',
      'version': 'v2',
      'decision_version': 4,
    };

    expect(await api.exportVersionComparison('t', 'v1', 'v2'), <int>[1, 2, 3]);
    expect((await api.collaboration('t'))['members'], isEmpty);
    expect((await api.audit('t')).single['event'], 'comment_added');
    await api.addMember(task, 'reviewer', 'reviewer');
    await api.removeMember(task, 'reviewer');
    await api.updateAssignment(task, 'f-1', 'reviewer', 'in_progress');
    await api.updateApproval(task, 'approved', note: '已复核');
    expect((await api.obligations('t')).single['id'], 'ob-1');
    await api.updateObligation(
      task,
      'ob-1',
      dueDate: '2026-03-08',
      reminderDays: 5,
    );

    expect(requests[0].url.queryParameters, {
      'from_version': 'v1',
      'to_version': 'v2',
    });
    expect(requests[3].method, 'POST');
    expect(requests[3].body, contains('"member":"reviewer"'));
    expect(requests[5].body, contains('"assignee":"reviewer"'));
    expect(requests[6].body, contains('"status":"approved"'));
    expect(requests[8].body, contains('"reminder_days":5'));
  });

  test('enforces upload size before network', () {
    final api = LexApi(
      'https://example.test',
      'secret',
      client: MockClient((_) async => http.Response('{}', 200)),
    );
    expect(
      () => api.upload(Uint8List(LexApi.maxUpload + 1)),
      throwsA(isA<ApiError>()),
    );
  });
}

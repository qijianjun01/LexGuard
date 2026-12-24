import 'dart:convert';
import 'dart:typed_data';

import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:lexguard/api.dart';

void main() {
  test('履约创建重试保留相同请求标识，修改和分页保留版本与筛选', () async {
    final calls = <String>[];
    final data = <String, dynamic>{
      'title': '验收项目',
      'domain': 'acceptance',
      'request_key': 'example-01',
    };
    final api = LexApi(
      'https://example.test/backend',
      'test-token',
      client: MockClient((request) async {
        calls.add(request.method);
        expect(request.headers['authorization'], 'Bearer test-token');
        expect(request.url.path, startsWith('/backend/calendar/obligations'));
        if (request.method == 'POST') {
          expect(request.headers['idempotency-key'], 'example-01');
          expect(jsonDecode(request.body), {
            'title': '验收项目',
            'domain': 'acceptance',
          });
        } else if (request.method == 'PATCH') {
          expect(jsonDecode(request.body)['revision'], 1);
        } else if (request.method == 'GET') {
          expect(request.url.queryParameters, {
            'offset': '50',
            'include_undated': 'false',
          });
        }
        return http.Response('{"items":[],"next_offset":null}', 200);
      }),
    );
    await api.calendarCreate(data);
    await api.calendarCreate(data);
    await api.calendarUpdate('ob01', {'revision': 1, 'status': 'dismissed'});
    await api.calendarList({
      'offset': 50,
      'include_undated': false,
      'start': null,
    });
    expect(calls, ['POST', 'POST', 'PATCH', 'GET']);
  });
  test('合同导入显式选择团队，知识库及法源筛选按服务根路径传递', () async {
    final api = LexApi(
      'https://example.test/backend',
      'test-token',
      client: MockClient((request) async {
        switch (request.url.path) {
          case '/backend/tasks':
            expect(request.url.queryParameters['team_id'], 'my-team');
            return http.Response('{"id":"created"}', 202);
          case '/backend/knowledge':
            expect(request.url.queryParameters['q'], '验收');
            expect(request.url.queryParameters['team_id'], 'my-team');
            return http.Response('{"items":[],"next_offset":null}', 200);
          case '/backend/laws':
            expect(request.url.queryParameters['history'], 'true');
            return http.Response('{"items":[],"next_offset":0}', 200);
          default:
            fail(request.url.path);
        }
      }),
    );
    await api.upload(Uint8List.fromList([1]), teamId: 'my-team');
    await api.knowledgeList({'team_id': 'my-team', 'q': '验收'});
    await expectLater(api.lawList({'history': true}), throwsA(isA<ApiError>()));
  });
}

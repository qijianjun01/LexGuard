import 'dart:convert';
import 'dart:io';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:lexguard/api.dart';
import 'package:lexguard/main.dart';
import 'package:lexguard/task_page.dart';

const actions = [
  {
    'id': 'case-1',
    'kind': 'assignment',
    'title': '核对解约条款',
    'finding_id': 'finding-1',
    'status': 'in_review',
  },
  {
    'id': 'case-2',
    'kind': 'assignment',
    'title': '重办付款条款',
    'finding_id': 'finding-2',
    'status': 'changes_requested',
  },
];

class InboxFake implements ReviewApi {
  int calls = 0;
  bool offline = false;
  @override
  Future<List<Json>> tasks() async => [];
  @override
  Future<List<Json>> todos({int offset = 0}) async {
    calls++;
    if (offline) throw const ApiError(0, '服务器暂时不可用');
    return actions;
  }

  @override
  Future<Json> task(String id) async => throw const ApiError(404, '该合同已移除');
  @override
  dynamic noSuchMethod(Invocation invocation) => super.noSuchMethod(invocation);
}

void main() {
  test('本机调试连接在 Uvicorn 的 5 秒空闲期限前回收，返回待办不复用过期连接', () {
    final transport = HttpClient();
    final api = HttpOverrides.runZoned(
      () => LexApi('https://127.0.0.1:8443', 'test-token'),
      createHttpClient: (_) => transport,
    );
    addTearDown(api.close);
    expect(transport.idleTimeout, lessThan(const Duration(seconds: 5)));
  });

  test('待办接口分页查询，拒绝未关联合同的待办', () async {
    var ok = true;
    final api = LexApi(
      'https://example.test/base',
      'secret',
      client: MockClient((request) async {
        expect(request.method, 'GET');
        expect(request.url.path, '/base/tasks/todos');
        expect(request.url.queryParameters['offset'], '40');
        expect(request.headers['Authorization'], 'Bearer secret');
        return http.Response.bytes(
          utf8.encode(ok ? jsonEncode(actions) : '[{}]'),
          200,
        );
      }),
    );
    expect(await api.todos(offset: 40), actions);
    ok = false;
    await expectLater(api.todos(offset: 40), throwsA(isA<ApiError>()));
  });

  testWidgets('工作台待办按职责筛选，打开指定条款并在返回后同步', (tester) async {
    tester.view.physicalSize = const Size(320, 740);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    final api = InboxFake();
    await tester.pumpWidget(LexGuard(api: api));
    await tester.pumpAndSettle();
    await tester.tap(find.text('我的待办'));
    await tester.pumpAndSettle();
    expect(find.text('核对解约条款'), findsOneWidget);
    await tester.tap(find.widgetWithText(ChoiceChip, '需重办'));
    await tester.pumpAndSettle();
    expect(find.text('核对解约条款'), findsNothing);
    expect(find.text('重办付款条款'), findsOneWidget);
    await tester.tap(find.widgetWithText(ChoiceChip, '待我处理'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('核对解约条款'));
    await tester.pumpAndSettle();
    final task = tester.widget<TaskPage>(find.byType(TaskPage));
    expect(task.id, 'case-1');
    expect(task.initialFindingId, 'finding-1');
    await tester.binding.handlePopRoute();
    await tester.pumpAndSettle();
    expect(api.calls, 2);
    expect(tester.takeException(), isNull);
  });

  testWidgets('待办断线可重试，不能冒充空待办', (tester) async {
    final api = InboxFake()..offline = true;
    await tester.pumpWidget(LexGuard(api: api));
    await tester.pumpAndSettle();
    await tester.tap(find.text('我的待办'));
    await tester.pumpAndSettle();
    expect(find.text('服务器暂时不可用'), findsOneWidget);
    expect(find.text('暂无待办'), findsNothing);
    api.offline = false;
    await tester.tap(find.text('重试'));
    await tester.pumpAndSettle();
    expect(find.text('核对解约条款'), findsOneWidget);
  });
}

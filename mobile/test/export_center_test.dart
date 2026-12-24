import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:lexguard/api.dart';
import 'package:lexguard/export_center.dart';
import 'package:lexguard/files.dart';
import 'package:lexguard/calendar_page.dart';

const channel = MethodChannel('cn.lexguard.lexguard/files');
const task = {
  'id': 'abc',
  'version': 'v2',
  'decision_version': 4,
  'title': '测试开发合同',
  'status': 'confirmed',
};
const word =
    'application/vnd.openxmlformats-officedocument.wordprocessingml.document';
const excel =
    'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet';

final class Fake implements ReviewApi, ExportApi, CalendarApi {
  String? previewId;
  String? chosen;
  Json? filters;
  bool pendingOnly = false;
  Uint8List file() => Uint8List.fromList([80, 75]);

  @override
  Future<Json> revisionPreview(Json task) async => {
    'applied': pendingOnly
        ? []
        : [
            {
              'original': '待删原文',
              'text': '已确认建议',
              'title': '验收',
              'anchor': '第一条',
            },
          ],
    'pending': [
      {'title': '付款', 'anchor': '第二条', 'reason': '存在交叉修订'},
    ],
    'skipped': 1,
    'preview_id': 'digest',
  };
  @override
  Future<Uint8List> trackedDocx(Json task, String previewId) async {
    this.previewId = previewId;
    return file();
  }

  @override
  Future<Uint8List> riskReport(Json task) async => file();
  @override
  Future<Uint8List> calendarExport(Json filters, String format) async {
    this.filters = filters;
    chosen = format;
    return file();
  }

  @override
  Future<Json> calendarList(Json filters) async => {'items': []};
  @override
  dynamic noSuchMethod(Invocation invocation) => super.noSuchMethod(invocation);
}

void main() {
  final calls = <MethodCall>[];
  TestWidgetsFlutterBinding.ensureInitialized();
  final messenger =
      TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger;
  setUp(() {
    calls.clear();
    messenger.setMockMethodCallHandler(channel, (call) async {
      calls.add(call);
      if (call.method == 'pickDocx') {
        return {
          'name': r'F:\临时\合同示例.docx',
          'bytes': Uint8List.fromList([1]),
        };
      }
      return true;
    });
  });
  tearDown(() => messenger.setMockMethodCallHandler(channel, null));
  Future<void> open(WidgetTester t, Fake api, {bool owner = true}) async {
    await t.binding.setSurfaceSize(const Size(344, 735));
    addTearDown(() => t.binding.setSurfaceSize(null));
    await t.pumpWidget(
      MaterialApp(
        home: ExportCenter(
          api: api,
          task: task,
          owner: owner,
          versions: const [
            {'version': 'v2', 'number': 2},
            {'version': 'v1', 'number': 1},
          ],
        ),
      ),
    );
    await t.pumpAndSettle();
  }

  Future<void> tap(WidgetTester t, String label) async {
    await t.ensureVisible(find.text(label));
    await t.tap(find.text(label));
    await t.pumpAndSettle();
  }

  testWidgets('Android 选取保留名称并去除路径，导出原生修订需先预览', (t) async {
    final api = Fake();
    expect((await pickNamedDocx())!.name, '合同示例.docx');
    await open(t, api);
    await tap(t, 'Word 原生修订稿');
    expect(find.text('存在交叉修订'), findsOneWidget);
    expect(find.text('待删原文'), findsOneWidget);
    expect(api.previewId, isNull);
    await tap(t, '确认导出 1 项修订');
    expect(api.previewId, 'digest');
    expect(calls.last.method, 'saveDocx');
    expect(t.takeException(), isNull);
  });
  testWidgets('没有可安全应用的修订时只展示待处理原因', (t) async {
    final api = Fake()..pendingOnly = true;
    await open(t, api);
    await tap(t, 'Word 原生修订稿');
    expect(find.textContaining('没有可安全写入'), findsOneWidget);
    expect(find.textContaining('确认导出'), findsNothing);
    expect(calls, isEmpty);
  });
  testWidgets('协作者可导出风险报告和履约表，禁止导出最终稿', (t) async {
    final api = Fake();
    await open(t, api, owner: false);
    expect(find.text('由合同所有者导出'), findsNWidgets(2));
    await tap(t, '独立风险审查报告');
    expect(calls.single.method, 'saveDocx');
    await t.ensureVisible(find.text('履约待办清单'));
    await t.tap(find.text('履约待办清单'));
    await t.pump();
    await t.pump(const Duration(milliseconds: 500));
    await tap(t, 'Excel 工作簿');
    expect(calls.last.method, 'saveXlsx');
    expect(api.filters, {'task_id': 'abc', 'version': 'v2'});
    expect(api.chosen, 'xlsx');
    expect(t.takeException(), isNull);
  });
  testWidgets('日历导出传递月度及状态筛选，范围不受当前分页影响', (t) async {
    final api = Fake();
    await t.pumpWidget(
      MaterialApp(
        home: ObligationsPage(api: api, rows: const [], onOpen: (_) async {}),
      ),
    );
    await t.pumpAndSettle();
    await t.scrollUntilVisible(
      find.text('已完成'),
      220,
      scrollable: find.byType(Scrollable).first,
    );
    await tap(t, '已完成');
    await t.tap(find.byTooltip('导出当前筛选的履约清单'));
    await t.pump();
    await t.pump(const Duration(milliseconds: 500));
    await tap(t, 'Word 文档');
    expect(api.filters!['status'], 'completed');
    expect(api.filters!['start'], endsWith('-01'));
    expect(api.filters!['include_undated'], isTrue);
    expect(api.filters!.containsKey('offset'), isFalse);
    expect(calls.single.method, 'saveDocx');
  });
  test('上传原文件名、分页搜索、批量操作及导出严格检查文件类型', () async {
    final api = LexApi(
      'https://example.test/api',
      'token',
      client: MockClient((req) async {
        expect(req.headers['Authorization'], 'Bearer token');
        switch (req.url.path) {
          case '/api/tasks':
            expect(
              utf8.decode(req.bodyBytes),
              contains('filename="真实文件名.docx"'),
            );
            return http.Response('{}', 202);
          case '/api/contracts':
            expect(req.url.queryParameters['q'], '验收');
            return http.Response('{"items":[]}', 200);
          case '/api/contracts/batch':
            expect(jsonDecode(req.body)['folder_id'], 'f1');
            return http.Response('{"results":[]}', 200);
          case '/api/calendar/export':
            return http.Response.bytes(
              [80, 75],
              200,
              headers: {'content-type': excel},
            );
          case '/api/tasks/abc/tracked/export':
            expect(jsonDecode(req.body), {
              'version': 'v2',
              'decision_version': 4,
              'preview_id': 'proof',
            });
            return http.Response.bytes(
              [80, 75],
              200,
              headers: {'content-type': word},
            );
          default:
            fail(req.url.path);
        }
      }),
    );
    await api.upload(Uint8List.fromList([1]), filename: '真实文件名.docx');
    await api.getContracts({'q': '验收'});
    await api.batchContracts(
      [
        {'task_id': 'abc', 'version': 'v2'},
      ],
      'move',
      folderId: 'f1',
    );
    expect(await api.trackedDocx(task, 'proof'), [80, 75]);
    expect(await api.calendarExport({}, 'xlsx'), [80, 75]);
    await expectLater(api.calendarExport({}, 'docx'), throwsA(isA<ApiError>()));
  });
}

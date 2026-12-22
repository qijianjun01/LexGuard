import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:lexguard/api.dart';
import 'package:lexguard/main.dart';
import 'package:lexguard/files.dart';

class _HomeApi implements ReviewApi {
  int uploads = 0, deletes = 0;
  String? lastMode;
  @override
  Future<List<Json>> tasks() async => [
    {'id': 'aaaa-1', 'status': 'review', 'created_at': '2026-10-02T15:00:00Z'},
    {'id': 'bbbb-2', 'status': 'confirmed'},
  ];
  @override
  Future<void> delete(String id) async {
    deletes++;
  }

  @override
  Future<Json> upload(Uint8List bytes, {String? mode}) async {
    uploads++;
    lastMode = mode;
    throw const ApiError(0, '网络断开');
  }

  @override
  dynamic noSuchMethod(Invocation invocation) => super.noSuchMethod(invocation);
}

void main() {
  const channel = MethodChannel('cn.lexguard.lexguard/files');
  void mock(Future<Object?> Function(MethodCall)? handle) =>
      TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger
          .setMockMethodCallHandler(channel, handle);
  tearDown(() => mock(null));

  testWidgets('first launch and invalid HTTPS input on a narrow screen', (
    t,
  ) async {
    t.view.physicalSize = const Size(320, 640);
    t.view.devicePixelRatio = 1;
    addTearDown(t.view.reset);
    await t.pumpWidget(const LexGuard());
    await t.pumpAndSettle();
    expect(find.text('尚未连接服务'), findsOneWidget);
    await t.tap(find.text('导入 DOCX 合同'));
    await t.pumpAndSettle();
    expect(find.text('https://127.0.0.1:8443'), findsOneWidget);
    await t.enterText(find.byType(TextField).first, 'http://fake.invalid');
    await t.tap(find.text('连接并同步任务'));
    await t.pumpAndSettle();
    expect(find.textContaining('请输入有效的 HTTPS'), findsOneWidget);
  });

  testWidgets('filters review history and confirms before deleting', (t) async {
    final api = _HomeApi();
    await t.pumpWidget(LexGuard(api: api));
    await t.pumpAndSettle();
    await t.tap(find.text('已确认'));
    await t.pumpAndSettle();
    expect(find.textContaining('AAAA'), findsNothing);
    expect(find.textContaining('BBBB'), findsOneWidget);
    await t.ensureVisible(find.byTooltip('删除合同'));
    await t.tap(find.byTooltip('删除合同'));
    await t.pumpAndSettle();
    await t.tap(find.text('取消'));
    await t.pumpAndSettle();
    expect(api.deletes, 0);
    await t.tap(find.byTooltip('删除合同'));
    await t.pumpAndSettle();
    await t.tap(find.text('永久删除'));
    await t.pumpAndSettle();
    expect(api.deletes, 1);
    expect(find.textContaining('BBBB'), findsNothing);
  });
  testWidgets('upload requires consent and never retries on disconnection', (
    t,
  ) async {
    final api = _HomeApi();
    mock((call) async => Uint8List.fromList([80, 75]));
    await t.pumpWidget(LexGuard(api: api));
    await t.pumpAndSettle();
    await t.tap(find.text('导入 DOCX 合同'));
    await t.pumpAndSettle();
    expect(find.textContaining('可能产生费用'), findsOneWidget);
    await t.tap(find.text('取消'));
    await t.pumpAndSettle();
    expect(api.uploads, 0);
    await t.tap(find.text('导入 DOCX 合同'));
    await t.pumpAndSettle();
    await t.tap(find.text('上传并审查'));
    await t.pumpAndSettle();
    expect(api.uploads, 1);
    expect(api.lastMode, 'dual');
    await t.tap(find.text('导入 DOCX 合同'));
    await t.pumpAndSettle();
    await t.tap(find.text('双路模型审查'));
    await t.pumpAndSettle();
    expect(find.text('仅规则审查'), findsOneWidget);
    await t.tap(find.text('上传并审查'));
    await t.pumpAndSettle();
    expect(api.uploads, 2);
    expect(api.lastMode, 'rules');
    expect(find.textContaining('避免重复上传'), findsOneWidget);
  });
  testWidgets('picker cancellation, size limit and save channel payload', (
    t,
  ) async {
    mock((call) async => null);
    expect(await pickDocx(), isNull);
    expect(await saveDocx(Uint8List(1), 'x.docx'), isFalse);
    mock((call) async => throw PlatformException(code: 'too_large'));
    await expectLater(
      pickDocx(),
      throwsA(
        isA<FilesException>().having(
          (e) => e.message,
          'message',
          contains('20 MB'),
        ),
      ),
    );
    mock((call) async {
      expect(call.method, 'saveDocx');
      expect(call.arguments['name'], 'x.docx');
      expect(call.arguments['bytes'], [80, 75]);
      return true;
    });
    expect(await saveDocx(Uint8List.fromList([80, 75]), 'x.docx'), isTrue);
  });
}

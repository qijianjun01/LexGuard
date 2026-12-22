import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:lexguard/api.dart';
import 'package:lexguard/main.dart';
import 'package:lexguard/files.dart';
import 'package:lexguard/glass.dart';

class _HomeApi implements ReviewApi {
  int uploads = 0, deletes = 0;
  String? lastMode;
  Json detected = const {
    'contract_type': 'software',
    'label': '软件开发合同',
    'reason': '测试用',
    'method': 'rules',
  };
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
  Future<Json> upload(
    Uint8List bytes, {
    String? mode,
    String? contractType,
    String? perspective,
  }) async {
    uploads++;
    lastMode = mode;
    throw const ApiError(0, '网络断开');
  }

  @override
  Future<Json> detectContract(Uint8List bytes, {String? mode}) async => {
    ...detected,
  };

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
    const session = MethodChannel('cn.lexguard.lexguard/session');
    final messenger =
        TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger;
    messenger.setMockMethodCallHandler(
      session,
      (call) async => call.method == 'device' ? 'Android' : null,
    );
    addTearDown(() => messenger.setMockMethodCallHandler(session, null));
    await t.pumpWidget(const LexGuard());
    await t.pumpAndSettle();
    expect(find.text('安全登录'), findsOneWidget);
    expect(find.text('契盾访问令牌'), findsNothing);
    await t.ensureVisible(find.text('本地调试入口'));
    await t.tap(find.text('本地调试入口'));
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
    expect(find.text('确认合同类型和审查身份'), findsOneWidget);
    await t.tap(find.text('确认并审查'));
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
    await t.tap(find.text('确认并审查'));
    await t.pumpAndSettle();
    expect(api.uploads, 2);
    expect(api.lastMode, 'rules');
    expect(find.textContaining('避免重复上传'), findsOneWidget);
  });

  testWidgets(
    'unknown contract type requires explicit type and rental perspective',
    (t) async {
      final api = _HomeApi()
        ..detected = const {
          'contract_type': 'unknown',
          'label': '暂未识别',
          'reason': '类型不明',
          'method': 'unknown',
        };
      mock((call) async => Uint8List.fromList([80, 75]));
      await t.pumpWidget(LexGuard(api: api));
      await t.pumpAndSettle();
      await t.tap(find.text('导入 DOCX 合同'));
      await t.pumpAndSettle();
      await t.tap(find.text('上传并审查'));
      await t.pumpAndSettle();
      expect(find.text('系统无法可靠判断合同类型，请手动选择。'), findsOneWidget);
      expect(find.text('确认并审查'), findsOneWidget);
      expect(
        t
            .widget<GlassButton>(find.widgetWithText(GlassButton, '确认并审查'))
            .onPressed,
        isNull,
      );
      await t.tap(find.byType(DropdownButtonFormField<String>).first);
      await t.pumpAndSettle();
      await t.tap(find.text('房屋租赁合同').last);
      await t.pumpAndSettle();
      expect(
        t
            .widget<GlassButton>(find.widgetWithText(GlassButton, '确认并审查'))
            .onPressed,
        isNull,
      );
      await t.tap(find.byType(DropdownButtonFormField<String>).last);
      await t.pumpAndSettle();
      await t.tap(find.text('承租人').last);
      await t.pumpAndSettle();
      expect(
        t
            .widget<GlassButton>(find.widgetWithText(GlassButton, '确认并审查'))
            .onPressed,
        isNotNull,
      );
      await t.tap(find.text('取消').last);
      await t.pumpAndSettle();
      expect(api.uploads, 0);
    },
  );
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

  testWidgets('unsupported contract type stays blocked with an explanation', (
    t,
  ) async {
    final api = _HomeApi()
      ..detected = const {
        'contract_type': 'unsupported',
        'label': '劳动合同',
        'reason': '识别依据',
        'method': 'rules',
      };
    mock((call) async => Uint8List.fromList([80, 75]));
    await t.pumpWidget(LexGuard(api: api));
    await t.pumpAndSettle();
    await t.tap(find.text('导入 DOCX 合同'));
    await t.pumpAndSettle();
    await t.tap(find.text('上传并审查'));
    await t.pumpAndSettle();
    expect(find.text('该类合同暂未开放专项审查，请核对后重新导入。'), findsOneWidget);
    expect(
      t
          .widget<GlassButton>(find.widgetWithText(GlassButton, '确认并审查'))
          .onPressed,
      isNull,
    );
    await t.tap(find.text('取消').last);
    await t.pumpAndSettle();
    expect(api.uploads, 0);
  });
}

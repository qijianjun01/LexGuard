import 'dart:typed_data';

import 'package:flutter_test/flutter_test.dart';
import 'package:lexguard/api.dart';
import 'package:lexguard/main.dart';

class _WorkbenchApi implements ReviewApi {
  int obligationCalls = 0;
  bool includeThirteenTasks = false;
  bool returnLeaseRiskWithoutObligation = false;
  bool returnDateRule = false;
  final taskValue = <String, dynamic>{
    'id': 'task-1',
    'version': 'version-1',
    'decision_version': 1,
    'status': 'review',
    'step': 'review',
    'mode': 'rules',
    'created_at': '2026-12-21T10:00:00Z',
    'findings': [
      {
        'id': 'finding-1',
        'domain': 'payment',
        'severity': 'high',
        'title': '付款期限不明',
      },
    ],
    'decisions': <String, dynamic>{},
  };

  @override
  Future<List<Json>> tasks() async => includeThirteenTasks
      ? List.generate(13, (index) => {...taskValue, 'id': 'task-$index'})
      : [taskValue];

  @override
  Future<Json> task(String id) async => returnLeaseRiskWithoutObligation
      ? {
          ...taskValue,
          'id': id,
          'contract_type': 'lease',
          'findings': [
            {
              'id': 'risk-rent',
              'domain': 'rent',
              'title': '租金违约风险',
              'severity': 'high',
            },
          ],
        }
      : taskValue;

  @override
  Future<List<Json>> versions(String id) async => [
    {'version': 'version-1', 'label': '当前版本', 'status': 'review'},
  ];

  @override
  Future<Json> uploadVersion(Json task, Uint8List bytes) async => taskValue;

  @override
  Future<Json> compareVersions(
    String id,
    String fromVersion,
    String toVersion,
  ) async => {'counts': {}};
  @override
  Future<Uint8List> exportVersionComparison(
    String id,
    String fromVersion,
    String toVersion,
  ) async => Uint8List(0);

  @override
  Future<List<Json>> comments(String id) async => [];

  @override
  Future<Json> addComment(
    Json task,
    String text, {
    String? findingId,
    String? parentId,
  }) async => {'text': text};
  @override
  Future<Json> collaboration(String id) async => {
    'members': [],
    'assignments': [],
    'approval': null,
  };
  @override
  Future<List<Json>> audit(String id) async => [];
  @override
  Future<Json> addMember(Json task, String member, String role) async => {};
  @override
  Future<void> removeMember(Json task, String member) async {}
  @override
  Future<Json> updateAssignment(
    Json task,
    String findingId,
    String assignee,
    String status,
  ) async => {};
  @override
  Future<Json> updateApproval(
    Json task,
    String status, {
    String note = '',
  }) async => {};
  @override
  Future<List<Json>> obligations(String id) async {
    obligationCalls++;
    if (returnLeaseRiskWithoutObligation) return [];
    return [
      {
        'id': 'ob-1-$id',
        'title': '付款期限不明',
        'domain': 'payment',
        'status': 'unconfirmed',
        'due_date': null,
        if (returnDateRule)
          'date_rule': {'kind': 'relative', 'text': '交接完成后7个自然日内'},
      },
    ];
  }

  @override
  Future<Json> updateObligation(
    Json task,
    String obligationId, {
    String status = 'confirmed',
    String? dueDate,
    int reminderDays = 0,
  }) async => {};

  @override
  Future<Json> upload(
    Uint8List bytes, {
    String? mode,
    String? contractType,
    String? perspective,
  }) async => taskValue;
  @override
  Future<Json> detectContract(Uint8List bytes, {String? mode}) async => {
    'contract_type': 'software',
    'label': '软件开发合同',
    'reason': '测试',
    'method': 'rules',
  };

  @override
  Future<Json> decide(
    Json task,
    String findingId,
    String action, {
    String text = '',
    bool confirmed = false,
  }) async => taskValue;

  @override
  Future<Json> confirm(Json task) async => taskValue;

  @override
  Future<Json> retry(Json task) async => taskValue;

  @override
  Future<Json> restore(String id) async => taskValue;

  @override
  Future<Uint8List> export(Json task) async => Uint8List(0);

  @override
  Future<void> delete(String id) async {}

  @override
  void close() {}
}

void main() {
  testWidgets(
    'workbench navigation opens contract, obligation and knowledge pages',
    (tester) async {
      final api = _WorkbenchApi();
      await tester.pumpWidget(LexGuard(api: api));
      await tester.pumpAndSettle();

      expect(find.text('工作台'), findsOneWidget);
      await tester.tap(find.text('合同'));
      await tester.pumpAndSettle();
      expect(find.text('合同空间'), findsOneWidget);
      expect(find.textContaining('合同 TASK-1'), findsOneWidget);

      await tester.tap(find.text('履约'));
      await tester.pumpAndSettle();
      expect(find.text('履约事项'), findsOneWidget);
      expect(find.text('付款期限不明'), findsOneWidget);

      await tester.tap(find.text('知识库'));
      await tester.pumpAndSettle();
      expect(find.text('团队条款库'), findsOneWidget);
      expect(find.text('验收条款'), findsOneWidget);
    },
  );

  testWidgets('履约页加载第十二份合同之后的分期事项', (tester) async {
    final api = _WorkbenchApi()..includeThirteenTasks = true;
    await tester.pumpWidget(LexGuard(api: api));
    await tester.pumpAndSettle();
    await tester.tap(find.text('履约'));
    await tester.pumpAndSettle();
    expect(api.obligationCalls, 13);
  });

  testWidgets('租赁风险发现不会变成日期待办', (tester) async {
    final api = _WorkbenchApi()..returnLeaseRiskWithoutObligation = true;
    await tester.pumpWidget(LexGuard(api: api));
    await tester.pumpAndSettle();
    await tester.tap(find.text('履约'));
    await tester.pumpAndSettle();
    expect(find.text('租金违约风险'), findsNothing);
    expect(find.text('还没有履约事项'), findsOneWidget);
  });

  testWidgets('租赁履约列表显示原文日期规则', (tester) async {
    final api = _WorkbenchApi()..returnDateRule = true;
    await tester.pumpWidget(LexGuard(api: api));
    await tester.pumpAndSettle();
    await tester.tap(find.text('履约'));
    await tester.pumpAndSettle();
    expect(find.textContaining('交接完成后7个自然日内'), findsOneWidget);
  });

  testWidgets('履约日历支持查看上月和下月并回到本月', (tester) async {
    final api = _WorkbenchApi();
    await tester.pumpWidget(LexGuard(api: api));
    await tester.pumpAndSettle();
    await tester.tap(find.text('履约'));
    await tester.pumpAndSettle();
    final now = DateTime.now();
    final current = '${now.year}年${now.month}月';
    final next = DateTime(now.year, now.month + 1);
    final nextLabel = '${next.year}年${next.month}月';
    expect(find.text(current), findsOneWidget);
    await tester.tap(find.byTooltip('下月'));
    await tester.pumpAndSettle();
    expect(find.text(nextLabel), findsOneWidget);
    await tester.tap(find.byTooltip('本月'));
    await tester.pumpAndSettle();
    expect(find.text(current), findsOneWidget);
  });

  testWidgets('account page shows connection state', (tester) async {
    await tester.pumpWidget(LexGuard(api: _WorkbenchApi()));
    await tester.pumpAndSettle();
    await tester.tap(find.text('我的'));
    await tester.pumpAndSettle();
    expect(find.text('审查服务已连接'), findsOneWidget);
    expect(find.text('数据与隐私'), findsOneWidget);
  });
}

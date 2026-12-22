import 'dart:typed_data';

import 'package:flutter_test/flutter_test.dart';
import 'package:lexguard/api.dart';
import 'package:lexguard/main.dart';

class _WorkbenchApi implements ReviewApi {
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
  Future<List<Json>> tasks() async => [taskValue];

  @override
  Future<Json> task(String id) async => taskValue;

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
  }) async =>
      {'text': text};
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
  Future<Json> updateApproval(Json task, String status, {String note = ''}) async => {};
  @override
  Future<List<Json>> obligations(String id) async => [
    {
      'id': 'ob-1',
      'title': '付款期限不明',
      'domain': 'payment',
      'status': 'unconfirmed',
      'due_date': null,
    },
  ];
  @override
  Future<Json> updateObligation(
    Json task,
    String obligationId, {
    String status = 'confirmed',
    String? dueDate,
    int reminderDays = 0,
  }) async => {};

  @override
  Future<Json> upload(Uint8List bytes, {String? mode}) async => taskValue;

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

  testWidgets('account page shows connection state', (tester) async {
    await tester.pumpWidget(LexGuard(api: _WorkbenchApi()));
    await tester.pumpAndSettle();
    await tester.tap(find.text('我的'));
    await tester.pumpAndSettle();
    expect(find.text('审查服务已连接'), findsOneWidget);
    expect(find.text('数据与隐私'), findsOneWidget);
  });
}

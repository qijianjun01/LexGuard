import 'dart:typed_data';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:lexguard/api.dart';
import 'package:lexguard/review.dart';

Json sampleTask() => {
  'id': 'task1',
  'version': 'v1',
  'decision_version': 0,
  'status': 'review',
  'mapping_available': true,
  'decisions': <String, dynamic>{},
  'clauses': [
    {'id': 'c1', 'anchor': '正文第一条', 'text': '甲方按时支付尾款。'},
    {'id': 'c2', 'anchor': '正文第二条', 'text': '成果归甲方。'},
  ],
  'findings': [
    {
      'id': 'f1',
      'clause_id': 'c1',
      'domain': 'payment',
      'severity': 'high',
      'title': '付款期限不明',
      'risk_type': 'commercial',
      'reason': '付款时间不明确',
      'evidence': '按时支付尾款',
      'suggestion': '甲方应于十日内支付尾款。',
      'message': '建议明确付款期限。',
      'verified': true,
      'issues': [],
      'citation': {
        'law': '民法典',
        'article': '第五百七十九条',
        'quote': '可以请求其支付',
        'version': '2020',
        'effective': '2021-01-01',
        'url': 'https://example.test/law',
      },
    },
    {
      'id': 'f2',
      'clause_id': 'c2',
      'domain': 'ip',
      'severity': 'medium',
      'title': '权属待核实',
      'risk_type': 'legal',
      'reason': '范围不清',
      'evidence': '成果归甲方',
      'suggestion': '明确权属。',
      'message': '请明确权属。',
      'verified': false,
      'issues': ['缺少依据'],
      'citation': null,
    },
  ],
};

class FakeReviewApi implements ReviewApi {
  Json current = sampleTask();
  int calls = 0, reads = 0;
  Object? failure;
  String? action;
  Json workspace = {
    'my_role': 'owner',
    'my_id': 'owner',
    'version': 'v1',
    'decision_version': 0,
  };

  @override
  Future<Json> collaboration(String id) async => workspace;

  @override
  Future<List<Json>> todos({int offset = 0}) async => [];

  @override
  Future<Json> task(String id) async {
    reads++;
    return current;
  }

  @override
  Future<List<Json>> versions(String id) async => [];
  @override
  Future<Json> uploadVersion(Json task, Uint8List bytes) async => current;
  @override
  Future<Json> compareVersions(
    String id,
    String fromVersion,
    String toVersion,
  ) async => {};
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
  Future<Json> decide(
    Json task,
    String findingId,
    String action, {
    String text = '',
    bool confirmed = false,
  }) async {
    calls++;
    this.action = action;
    if (failure != null) throw failure!;
    final decision = {
      'action': action,
      'text': text,
      'applicability_confirmed': confirmed,
      'issue': action == 'skip' ? '已跳过' : null,
    };
    current = {
      ...current,
      'decision_version': (current['decision_version'] as int) + 1,
      'decisions': {...current['decisions'] as Json, findingId: decision},
    };
    return {...current, 'decision': decision};
  }

  @override
  dynamic noSuchMethod(Invocation invocation) => super.noSuchMethod(invocation);
}

Future<void> tapVisible(WidgetTester tester, Finder finder) async {
  tester.view.physicalSize = const Size(800, 1000);
  tester.view.devicePixelRatio = 1;
  await tester.pumpAndSettle();
  final bounds = tester.view.physicalSize / tester.view.devicePixelRatio;
  final viewport = Rect.fromLTWH(0, 0, bounds.width, bounds.height);
  for (var i = 0; i < 8; i++) {
    if (finder.evaluate().isNotEmpty &&
        tester.getRect(finder).overlaps(viewport)) {
      break;
    }
    await tester.drag(find.byType(ListView), const Offset(0, -360));
    await tester.pumpAndSettle();
  }
  await tester.ensureVisible(finder);
  await tester.tap(finder);
  await tester.pumpAndSettle();
}

void main() {
  test('缺失角色时禁止从成员列表推断 owner', () {
    expect(ReviewAccess.canDecide({'members': []}, 'f1'), isFalse);
  });

  testWidgets('协作状态版本不一致时禁止复核写入', (tester) async {
    final api = FakeReviewApi()..workspace['decision_version'] = 9;
    await tester.pumpWidget(
      MaterialApp(
        home: ReviewPage(
          api: api,
          task: api.current,
          index: 0,
          workspace: api.workspace,
        ),
      ),
    );
    await tester.pumpAndSettle();
    expect(find.text('跳过此条'), findsNothing);
    await tester.scrollUntilVisible(
      find.bySemanticsLabel('查询最新状态'),
      400,
      scrollable: find.byType(Scrollable).first,
    );
    expect(find.bySemanticsLabel('查询最新状态'), findsOneWidget);
    expect(api.calls, 0);
  });
  test('复核人只能保存本人被指派的审查项', () {
    final workspace = <String, dynamic>{
      'my_role': 'reviewer',
      'my_id': 'me',
      'assignments': [
        {'finding_id': 'f1', 'assignee': 'me', 'status': 'open'},
        {'finding_id': 'f2', 'assignee': 'other', 'status': 'in_review'},
      ],
    };
    expect(ReviewAccess.canDecide(workspace, 'f1'), isTrue);
    expect(ReviewAccess.canDecide(workspace, 'f2'), isFalse);
    expect(ReviewAccess.canDecide(workspace, 'f3'), isFalse);
    expect(ReviewAccess.canDecide(null, 'f1'), isFalse);
    expect(ReviewAccess.canDecide(<String, dynamic>{}, 'f1'), isFalse);
  });
  testWidgets(
    'requires applicability before submitting and shows saved decision',
    (tester) async {
      final api = FakeReviewApi();
      await tester.pumpWidget(
        MaterialApp(
          home: ReviewPage(
            api: api,
            task: api.current,
            index: 0,
            workspace: api.workspace,
          ),
        ),
      );
      expect(find.textContaining('关联原文'), findsOneWidget);
      await tapVisible(tester, find.text('我已核对引文、版本及法律适用性'));
      await tapVisible(tester, find.bySemanticsLabel('采纳建议'));
      expect(api.calls, 1);
      expect(api.action, 'accept');
      expect(find.textContaining('决定已保存'), findsOneWidget);
      await tapVisible(tester, find.text('下一条'));
      expect(find.textContaining('当前只能跳过'), findsOneWidget);
      expect(find.text('采纳建议'), findsNothing);
      await tapVisible(tester, find.bySemanticsLabel('跳过此条'));
      expect(api.action, 'skip');
    },
  );

  testWidgets('conflict reloads and requires another review', (tester) async {
    final api = FakeReviewApi()..failure = const ApiError(409, '版本变化');
    await tester.pumpWidget(
      MaterialApp(
        home: ReviewPage(
          api: api,
          task: api.current,
          index: 0,
          workspace: api.workspace,
        ),
      ),
    );
    await tapVisible(tester, find.text('我已核对引文、版本及法律适用性'));
    await tapVisible(tester, find.bySemanticsLabel('采纳建议'));
    expect(api.reads, 1);
    expect(find.textContaining('请检查当前决定'), findsOneWidget);
    expect(api.calls, 1);
  });

  testWidgets('network failure blocks resubmission until status is queried', (
    tester,
  ) async {
    final api = FakeReviewApi()..failure = const ApiError(0, '超时');
    await tester.pumpWidget(
      MaterialApp(
        home: ReviewPage(
          api: api,
          task: api.current,
          index: 0,
          workspace: api.workspace,
        ),
      ),
    );
    await tapVisible(tester, find.bySemanticsLabel('跳过此条'));
    expect(find.textContaining('决定可能已保存'), findsOneWidget);
    expect(find.text('跳过此条'), findsNothing);
    await tapVisible(tester, find.bySemanticsLabel('查询最新状态'));
    expect(api.reads, 1);
    expect(api.calls, 1);
  });

  testWidgets('confirmed task is read only', (tester) async {
    final api = FakeReviewApi();
    final confirmedTask = sampleTask()
      ..['status'] = 'confirmed'
      ..['decisions'] = {
        'f1': {
          'action': 'edit',
          'text': '确认后的编辑稿',
          'applicability_confirmed': true,
        },
      };
    await tester.pumpWidget(
      MaterialApp(
        home: ReviewPage(
          api: api,
          task: confirmedTask,
          index: 0,
          workspace: api.workspace,
        ),
      ),
    );
    expect(find.text('采纳建议'), findsNothing);
    expect(find.text('跳过此条'), findsNothing);
    await tapVisible(tester, find.text('修订建议'));
    expect(find.text('编辑建议'), findsNothing);
    expect(find.text('确认后的编辑稿'), findsOneWidget);
    expect(find.text('甲方应于十日内支付尾款。'), findsNothing);
  });

  testWidgets('switching findings warns and discards an unsaved edit', (
    tester,
  ) async {
    final api = FakeReviewApi();
    await tester.pumpWidget(
      MaterialApp(
        home: ReviewPage(
          api: api,
          task: api.current,
          index: 0,
          workspace: api.workspace,
        ),
      ),
    );
    await tapVisible(tester, find.text('修订建议'));
    await tapVisible(tester, find.text('编辑建议'));
    await tester.enterText(find.byType(TextField), '未保存草稿');
    await tapVisible(tester, find.text('下一条'));
    expect(find.text('放弃未保存的编辑？'), findsOneWidget);
    await tapVisible(tester, find.text('继续编辑'));
    expect(find.text('未保存草稿'), findsOneWidget);
    await tapVisible(tester, find.text('下一条'));
    await tapVisible(tester, find.text('放弃编辑'));
    expect(find.text('权属待核实'), findsOneWidget);
    expect(find.text('未保存草稿'), findsNothing);
    expect(find.textContaining('法律风险'), findsOneWidget);
  });
}

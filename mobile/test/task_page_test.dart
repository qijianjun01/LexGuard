import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:lexguard/api.dart';
import 'package:lexguard/glass.dart';
import 'package:lexguard/task_page.dart';
import 'package:lexguard/version_comparison.dart';

class FakeApi implements ReviewApi {
  List<Json> versionValues = [];
  final compared = <List<String>>[];
  final exported = <List<String>>[];
  Json comparisonValue = {};
  int calls = 0;
  int retries = 0, restores = 0, confirms = 0;
  final removedMembers = <String>[];
  Json collaborationValue = {
    'my_role': 'owner',
    'my_id': 'owner',
    'members': [],
    'assignments': [],
  };
  bool failNextTask = false;
  int? failOnCall;
  Json? nextValue;
  Json value = {
    'id': 't1',
    'version': 'v1',
    'decision_version': 0,
    'status': 'review',
    'step': '待复核',
    'mapping_available': true,
    'clauses': [
      {'id': 'c1', 'anchor': '第 1 段', 'text': '甲方应在收到交付物后十日内完成验收。'},
    ],
    'findings': [
      {
        'id': 'f1',
        'severity': 'high',
        'domain': 'payment',
        'clause_id': 'c1',
        'title': '尾款期限不明确',
        'verified': true,
        'issues': [],
      },
      {
        'id': 'f2',
        'severity': 'medium',
        'domain': 'ip',
        'title': '既有工具归属',
        'verified': false,
        'issues': ['缺少可核验的适用依据'],
      },
    ],
    'decisions': <String, dynamic>{},
  };
  @override
  Future<List<Json>> tasks() async => [value];
  @override
  Future<List<Json>> todos({int offset = 0}) async => [];
  @override
  Future<Json> upload(
    Uint8List bytes, {
    String? mode,
    String? contractType,
    String? perspective,
  }) async => value;
  @override
  Future<Json> detectContract(Uint8List bytes, {String? mode}) async => {};
  @override
  Future<List<Json>> versions(String id) async => versionValues;
  @override
  Future<Json> uploadVersion(Json task, Uint8List bytes) async => value;
  @override
  Future<Json> compareVersions(
    String id,
    String fromVersion,
    String toVersion,
  ) async {
    compared.add([fromVersion, toVersion]);
    return comparisonValue;
  }

  @override
  Future<Uint8List> exportVersionComparison(
    String id,
    String fromVersion,
    String toVersion,
  ) async {
    exported.add([fromVersion, toVersion]);
    return Uint8List.fromList([80, 75]);
  }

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
    'version': value['version'],
    'decision_version': value['decision_version'],
    ...collaborationValue,
  };
  @override
  Future<List<Json>> audit(String id) async => [];
  @override
  Future<Json> addMember(Json task, String member, String role) async => {};
  @override
  Future<void> removeMember(Json task, String member) async {
    removedMembers.add(member);
  }

  @override
  Future<Json> updateAssignment(
    Json task,
    String findingId,
    String assignee,
    String status,
  ) async => {};
  @override
  Future<List<Json>> obligations(String id) async => [];
  @override
  Future<Json> updateObligation(
    Json task,
    String obligationId, {
    String status = 'confirmed',
    String? dueDate,
    int reminderDays = 0,
  }) async => {};
  @override
  Future<Json> task(String id) async {
    calls++;
    if (failNextTask || calls == failOnCall) {
      failNextTask = false;
      throw const ApiError(0, 'offline');
    }
    if (nextValue != null) {
      final v = nextValue!;
      nextValue = null;
      return v;
    }
    return value;
  }

  @override
  Future<Json> decide(
    Json task,
    String id,
    String action, {
    String text = '',
    bool confirmed = false,
  }) async => {
    'decision': {'action': action},
    'decision_version': 1,
  };
  @override
  Future<Json> confirm(Json task) async {
    confirms++;
    value = {...value, 'status': 'confirmed'};
    return {'id': 't1', 'status': 'confirmed'};
  }

  @override
  Future<Json> retry(Json task) async {
    retries++;
    value = {...value, 'status': 'review'};
    return {'id': 't1', 'status': 'queued'};
  }

  @override
  Future<Json> restore(String id) async {
    restores++;
    return {'id': 't1', 'status': 'review'};
  }

  @override
  Future<Uint8List> export(Json task) async => Uint8List(0);
  @override
  Future<void> delete(String id) async {}
  @override
  void close() {}
}

void main() {
  testWidgets('待重办指派阻止个人合同确认', (tester) async {
    final api = FakeApi()
      ..value['decisions'] = {'f1': {}, 'f2': {}}
      ..collaborationValue = {
        'my_role': 'owner',
        'my_id': 'owner1',
        'members': [],
        'assignments': [
          {
            'finding_id': 'f1',
            'assignee': 'reviewer',
            'status': 'changes_requested',
          },
        ],
      };
    await tester.pumpWidget(
      MaterialApp(
        home: TaskPage(api: api, id: 't1'),
      ),
    );
    await tester.pumpAndSettle();
    await tester.scrollUntilVisible(
      find.text('确认全部决定'),
      400,
      scrollable: find.byType(Scrollable).first,
    );
    await tester.tap(find.text('确认全部决定'));
    await tester.pumpAndSettle();
    expect(find.text('确认全部决定？'), findsNothing);
    expect(find.textContaining('完成所有指派'), findsOneWidget);
  });

  testWidgets('已有正式决定的未指派项不能由复核人认领', (tester) async {
    final api = FakeApi()
      ..value['decisions'] = {
        'f1': {'action': 'skip'},
      }
      ..collaborationValue = {
        'my_role': 'reviewer',
        'my_id': 'reviewer',
        'members': [],
        'assignments': [],
      };
    await tester.pumpWidget(
      MaterialApp(
        home: TaskPage(api: api, id: 't1', initialSection: 3),
      ),
    );
    await tester.pumpAndSettle();
    expect(find.text('认领并开始处理'), findsOneWidget);
    // The only remaining claim is the undecided second finding.
    expect(find.text('认领并开始处理'), findsNWidgets(1));
  });
  testWidgets('历史版本选择决定比较和导出的版本', (tester) async {
    final api = FakeApi()
      ..versionValues = [
        {'version': 'v3', 'number': 3, 'status': 'review'},
        {'version': 'v2', 'number': 2, 'status': 'review'},
        {'version': 'v1', 'number': 1, 'status': 'review'},
      ]
      ..comparisonValue = {
        'counts': {'changed': 1},
        'changes': [
          {
            'kind': 'unchanged',
            'moved': true,
            'renumbered': true,
            'old': {'text': '付款', 'anchor': '第二条'},
            'new': {'text': '付款', 'anchor': '第三条'},
          },
        ],
        'movement_counts': {'moved': 1, 'renumbered': 1},
        'risk_comparison': {
          'status': 'partial',
          'notice': '部分历史风险待核实',
          'before': {'high': 1, 'medium': 0, 'low': 0, 'total': 1},
          'after': {'high': 0, 'medium': 0, 'low': 0, 'total': 0},
          'counts': {'resolved': 1},
          'changes': [
            {
              'kind': 'resolved',
              'old': {'title': '付款期限', 'severity': 'high'},
              'new': null,
            },
          ],
        },
      };
    final messenger =
        TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger;
    messenger.setMockMethodCallHandler(
      const MethodChannel('cn.lexguard.lexguard/files'),
      (_) async => true,
    );
    addTearDown(
      () => messenger.setMockMethodCallHandler(
        const MethodChannel('cn.lexguard.lexguard/files'),
        null,
      ),
    );
    await tester.pumpWidget(
      MaterialApp(
        home: TaskPage(api: api, id: 't1'),
      ),
    );
    await tester.pumpAndSettle();
    await tester.tap(find.text('版本'));
    await tester.pumpAndSettle();
    await tester.ensureVisible(find.byKey(const ValueKey('version-from')));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const ValueKey('version-from')));
    await tester.pumpAndSettle();
    await tester.tap(find.text('版本 1').last);
    await tester.pumpAndSettle();
    await tester.ensureVisible(find.text('比较所选版本'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('比较所选版本'));
    await tester.pumpAndSettle();
    expect(api.compared, [
      ['v1', 'v3'],
    ]);
    expect(find.textContaining('已消除（新版未检出）'), findsWidgets);
    expect(find.textContaining('重新编号'), findsWidgets);
    await tester.ensureVisible(find.text('导出版本修订稿'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('导出版本修订稿'));
    await tester.pumpAndSettle();
    expect(api.exported, [
      ['v1', 'v3'],
    ]);
    await tester.ensureVisible(find.byKey(const ValueKey('version-to')));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const ValueKey('version-to')));
    await tester.pumpAndSettle();
    await tester.tap(find.text('版本 2').last);
    await tester.pumpAndSettle();
    expect(find.textContaining('部分历史风险待核实'), findsNothing);
    await tester.ensureVisible(find.byKey(const ValueKey('version-from')));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const ValueKey('version-from')));
    await tester.pumpAndSettle();
    await tester.tap(find.text('版本 2').last);
    await tester.pumpAndSettle();
    await tester.ensureVisible(find.text('比较所选版本'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('比较所选版本'));
    await tester.pumpAndSettle();
    expect(api.compared.last, ['v2', 'v1']);
  });
  testWidgets('缺少报告不展示零风险变化，窄屏仍显示条款差异', (tester) async {
    await tester.binding.setSurfaceSize(const Size(320, 680));
    addTearDown(() => tester.binding.setSurfaceSize(null));
    await tester.pumpWidget(
      const MaterialApp(
        home: Scaffold(
          body: SingleChildScrollView(
            child: VersionComparison(
              value: {
                'risk_comparison': {
                  'status': 'unavailable',
                  'before': {'high': 1, 'medium': 0, 'low': 0, 'total': 1},
                  'after': null,
                  'counts': {'added': 0, 'resolved': 0},
                },
                'changes': [
                  {
                    'kind': 'changed',
                    'old': {'text': '原付款期限'},
                    'new': {'text': '调整付款期限'},
                  },
                ],
              },
            ),
          ),
        ),
      ),
    );
    expect(find.textContaining('暂无统计'), findsOneWidget);
    expect(find.textContaining('已消除 0'), findsNothing);
    expect(find.textContaining('调整付款期限'), findsOneWidget);
    expect(tester.takeException(), isNull);
  });
  testWidgets('协作页提供非 owner 成员移除入口', (tester) async {
    final api = FakeApi()
      ..collaborationValue = {
        'my_role': 'owner',
        'my_id': 'owner',
        'members': [
          {'member': 'owner', 'role': 'owner', 'status': 'active'},
          {'member': 'reviewer', 'role': 'reviewer', 'status': 'active'},
        ],
        'assignments': [],
      };
    await tester.pumpWidget(
      MaterialApp(
        home: TaskPage(api: api, id: 't1'),
      ),
    );
    await tester.pumpAndSettle();
    await tester.tap(find.text('协作'));
    await tester.pump();
    expect(find.byTooltip('移除成员'), findsOneWidget);
    await tester.tap(find.byTooltip('移除成员'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('移除').last);
    await tester.pumpAndSettle();
    expect(api.removedMembers, ['reviewer']);
  });

  testWidgets('任务页显示风险并可筛选待核实', (tester) async {
    await tester.pumpWidget(
      MaterialApp(
        home: TaskPage(api: FakeApi(), id: 't1'),
      ),
    );
    await tester.pumpAndSettle();
    expect(find.text('风险列表'), findsOneWidget);
    expect(find.text('尾款期限不明确'), findsOneWidget);
    await tester.tap(find.text('待核实'));
    await tester.pump();
    expect(find.text('既有工具归属'), findsOneWidget);
    expect(find.text('尾款期限不明确'), findsNothing);
  });

  testWidgets('summary 操作后重新读取完整任务，警告不显示重试', (tester) async {
    final api = FakeApi();
    api.value['warnings'] = ['存在附件提示'];
    api.value['decisions'] = {
      'f1': {'action': 'skip'},
      'f2': {'action': 'skip'},
    };
    await tester.pumpWidget(
      MaterialApp(
        home: TaskPage(api: api, id: 't1'),
      ),
    );
    await tester.pumpAndSettle();
    expect(find.text('重试审查'), findsNothing);
    expect(find.textContaining('已处理 2 / 2'), findsOneWidget);
    await tester.drag(find.byType(ListView), const Offset(0, -700));
    await tester.pump();
    await tester.tap(find.text('确认全部决定'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('确认').last);
    await tester.pumpAndSettle();
    expect(api.confirms, 1);
    expect(find.text('导出 DOCX 对照稿'), findsOneWidget);
    expect(api.calls, greaterThanOrEqualTo(2));
  });

  testWidgets('详情加载失败显示可点击重试', (tester) async {
    final api = FakeApi()..failNextTask = true;
    await tester.pumpWidget(
      MaterialApp(
        home: TaskPage(api: api, id: 't1'),
      ),
    );
    await tester.pump();
    expect(find.text('重新加载'), findsOneWidget);
    await tester.tap(find.text('重新加载'));
    await tester.pump(const Duration(seconds: 2));
    expect(find.text('风险列表'), findsOneWidget);
  });

  testWidgets('仅有质量 errors 且决策版本为零时允许重试', (tester) async {
    final api = FakeApi();
    api.value['metrics'] = {
      'errors': ['payment/law_unavailable'],
    };
    api.value['decision_version'] = 0;
    await tester.pumpWidget(
      MaterialApp(
        home: TaskPage(api: api, id: 't1'),
      ),
    );
    await tester.pumpAndSettle();
    expect(find.text('重试审查'), findsOneWidget);
    await tester.tap(find.text('重试审查'));
    await tester.pumpAndSettle();
    expect(api.retries, 1);
    expect(api.calls, greaterThanOrEqualTo(2));
  });

  testWidgets('处理中下拉刷新后仍继续串行轮询', (tester) async {
    final api = FakeApi()
      ..value = {
        'id': 't1',
        'status': 'processing',
        'step': 'scanning',
        'findings': [],
        'decisions': {},
      };
    await tester.pumpWidget(
      MaterialApp(
        home: TaskPage(api: api, id: 't1'),
      ),
    );
    await tester.pump();
    await tester.drag(find.byType(ListView), const Offset(0, 360));
    await tester.pump(const Duration(seconds: 1));
    final before = api.calls;
    await tester.pump(const Duration(seconds: 2));
    await tester.pump();
    expect(api.calls, greaterThan(before));
    await tester.pumpWidget(const SizedBox());
  });

  testWidgets('映射缺失时不能导出', (tester) async {
    final api = FakeApi()
      ..value = {
        'id': 't1',
        'status': 'confirmed',
        'mapping_available': false,
        'findings': [],
        'decisions': {},
      };
    await tester.pumpWidget(
      MaterialApp(
        home: TaskPage(api: api, id: 't1'),
      ),
    );
    await tester.pumpAndSettle();
    expect(find.text('脱敏映射缺失，请先恢复后再导出。'), findsOneWidget);
    expect(find.text('导出 DOCX 对照稿'), findsNothing);
  });

  testWidgets('已跳过项目同时计入待核实数量和筛选', (tester) async {
    final api = FakeApi();
    api.value['findings'] = [api.value['findings'][0]];
    api.value['decisions'] = {
      'f1': {'action': 'skip', 'issue': '已跳过'},
    };
    await tester.pumpWidget(
      MaterialApp(
        home: TaskPage(api: api, id: 't1'),
      ),
    );
    await tester.pumpAndSettle();
    expect(find.textContaining('待核实 1'), findsOneWidget);
    await tester.tap(find.text('待核实'));
    await tester.pump();
    expect(find.text('尾款期限不明确'), findsOneWidget);
  });

  testWidgets('任务 warnings 在详情中展示', (tester) async {
    final api = FakeApi()..value['warnings'] = ['正文解析有缺口'];
    await tester.pumpWidget(
      MaterialApp(
        home: TaskPage(api: api, id: 't1'),
      ),
    );
    await tester.pumpAndSettle();
    expect(find.text('正文解析有缺口'), findsOneWidget);
  });

  testWidgets('断线后确认按钮不提交陈旧决定', (tester) async {
    final api = FakeApi()
      ..failOnCall = 2
      ..value['decisions'] = {
        'f1': {'action': 'skip'},
        'f2': {'action': 'skip'},
      };
    await tester.pumpWidget(
      MaterialApp(
        home: TaskPage(api: api, id: 't1'),
      ),
    );
    await tester.pump();
    await tester.drag(find.byType(ListView), const Offset(0, 350));
    await tester.pump(const Duration(seconds: 1));
    await tester.pumpAndSettle();
    await tester.drag(find.byType(ListView), const Offset(0, -700));
    await tester.pump();
    await tester.tap(find.text('确认全部决定'));
    await tester.pumpAndSettle();
    expect(api.confirms, 0);
    expect(find.text('确认全部决定？'), findsNothing);
    await tester.tap(find.text('尾款期限不明确'));
    await tester.pumpAndSettle();
    expect(find.text('逐条复核'), findsNothing);
  });

  testWidgets('320 宽度详情无横向溢出且 step 展示中文', (tester) async {
    tester.view.physicalSize = const Size(320, 800);
    tester.view.devicePixelRatio = 1;
    final api = FakeApi()..value['step'] = 'scanning';
    await tester.pumpWidget(
      MaterialApp(
        home: TaskPage(api: api, id: '1234567890abcdef'),
      ),
    );
    await tester.pumpAndSettle();
    expect(find.textContaining('规则扫描'), findsOneWidget);
    expect(tester.takeException(), isNull);
    tester.view.resetPhysicalSize();
    tester.view.resetDevicePixelRatio();
  });

  testWidgets('任务详情可以查看条款、版本、履约和操作记录', (tester) async {
    final api = FakeApi();
    await tester.pumpWidget(
      MaterialApp(
        home: TaskPage(api: api, id: 't1'),
      ),
    );
    await tester.pumpAndSettle();

    await tester.tap(find.text('条款'));
    await tester.pump();
    expect(find.text('合同条款'), findsOneWidget);
    expect(find.text('甲方应在收到交付物后十日内完成验收。'), findsOneWidget);
    expect(find.text('1 条审查项'), findsOneWidget);

    await tester.tap(find.text('版本'));
    await tester.pump();
    expect(find.text('当前版本'), findsOneWidget);
    expect(find.text(versionTitle(api.value)), findsOneWidget);

    await tester.tap(find.text('协作'));
    await tester.pump();
    expect(find.text('协作复核'), findsOneWidget);
    expect(find.text('合同成员'), findsOneWidget);

    await tester.tap(find.text('履约'));
    await tester.pump();
    expect(find.text('履约事项'), findsOneWidget);
    expect(find.text('尾款期限不明确'), findsOneWidget);

    await tester.tap(find.text('记录'));
    await tester.pump();
    expect(find.text('操作记录'), findsOneWidget);
    expect(find.textContaining('决定版本'), findsWidgets);
  });

  testWidgets('租赁风险没有提取成履约事项时详情页保持为空', (tester) async {
    final api = FakeApi();
    api.value = {
      ...api.value,
      'contract_type': 'lease',
      'perspective': 'tenant',
      'findings': [
        {
          'id': 'risk-rent',
          'severity': 'high',
          'domain': 'rent',
          'clause_id': 'c1',
          'title': '租金违约风险',
          'verified': true,
          'issues': [],
        },
      ],
    };
    await tester.pumpWidget(
      MaterialApp(
        home: TaskPage(api: api, id: 't1'),
      ),
    );
    await tester.pumpAndSettle();
    await tester.tap(find.text('履约').last);
    await tester.pumpAndSettle();
    expect(find.text('租金违约风险'), findsNothing);
    expect(find.textContaining('不会自动作为日期待办'), findsOneWidget);
  });
}

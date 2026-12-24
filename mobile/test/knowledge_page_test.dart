import 'dart:typed_data';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:lexguard/api.dart';
import 'package:lexguard/knowledge_page.dart';
import 'package:lexguard/review.dart';

class KnowledgeFake implements ReviewApi, KnowledgeApi {
  final List<Json> saved = [];
  final List<Json> previews = [];
  final List<Json> fromDecisions = [];
  final List<Json> filters = [];
  bool favorite = false;
  bool deleted = false;
  final rows = <Json>[
    {
      'id': 'c1',
      'kind': 'clause',
      'contract_type': 'software',
      'title': '验收条款',
      'body': '验收期限十日',
      'enabled': false,
      'version': 1,
    },
  ];
  @override
  Future<List<Json>> knowledgeTeams() async => [
    {'id': 't1', 'name': '研发团队', 'role': 'owner'},
    {'id': 't2', 'name': '外部团队', 'role': 'reviewer'},
  ];
  @override
  Future<Json> knowledgeList(Json data) async {
    filters.add(Map.of(data));
    if (data['team_id'] != null) {
      return {
        'items': [
          {
            'id': 's1',
            'team_id': data['team_id'],
            'kind': 'standard',
            'contract_type': 'software',
            'title': '验收标准',
            'body': '十个工作日',
            'enabled': true,
            'domain': 'acceptance',
            'version': 2,
          },
        ],
      };
    }
    return {'items': rows};
  }

  @override
  Future<Json> knowledgeSave(Json data, {String? id}) async {
    saved.add({'id': id, ...data});
    if (id != null) {
      rows.first.addAll(data);
    } else {
      rows.add({'id': 'c2', 'version': 1, ...data});
    }
    return rows.last;
  }

  @override
  Future<void> knowledgeDelete(String id, int version) async {
    deleted = true;
    rows.removeWhere((r) => r['id'] == id);
  }

  @override
  Future<void> knowledgeFavorite(String id, bool value) async {
    favorite = value;
    rows.first['favorite'] = value;
  }

  @override
  Future<List<Json>> knowledgeVersions(String id) async => rows;
  @override
  Future<Uint8List> knowledgeDocx(String id) async => Uint8List(0);
  @override
  Future<Json> knowledgePreview(Json data) async {
    previews.add(data);
    return {'title': '验收条款', 'body': '【待填写】应在十日内验收', 'source_version': 'v1'};
  }

  @override
  Future<Json> knowledgeFromDecision(Json data) async {
    fromDecisions.add(data);
    return {'id': 'c3'};
  }

  @override
  Future<Json> lawList(Json data) async {
    filters.add(Map.of(data));
    return {
      'items': [
        {
          'id': 'l1',
          'law': '民法典',
          'article': '第五百八十五条',
          'quote': '违约金约定',
          'version': '2021',
          'effective': '2021-01-01',
          'url': 'https://example.test/law',
          'current': true,
        },
      ],
    };
  }

  @override
  dynamic noSuchMethod(Invocation invocation) => super.noSuchMethod(invocation);
}

void main() {
  testWidgets('团队标准按合同类型选择领域并保留录入内容', (tester) async {
    final api = KnowledgeFake();
    await tester.pumpWidget(MaterialApp(home: KnowledgePage(api: api)));
    await tester.pumpAndSettle();
    await tester.tap(find.byType(DropdownButtonFormField<String>).first);
    await tester.pumpAndSettle();
    await tester.tap(find.text('研发团队').last);
    await tester.pumpAndSettle();
    await tester.tap(find.text('新增条目'));
    await tester.pumpAndSettle();

    final fields = find.descendant(
      of: find.byType(AlertDialog),
      matching: find.byType(DropdownButtonFormField<String>),
    );
    Future<void> choose(int index, String label) async {
      await tester.ensureVisible(fields.at(index));
      await tester.tap(fields.at(index));
      await tester.pumpAndSettle();
      await tester.tap(find.text(label).last);
      await tester.pumpAndSettle();
    }

    await choose(0, '团队标准');
    await tester.ensureVisible(fields.last);
    await tester.tap(fields.last);
    await tester.pumpAndSettle();
    expect(find.text('租金'), findsNothing);
    await tester.tap(find.text('验收').last);
    await tester.pumpAndSettle();
    await tester.enterText(
      find.byKey(const ValueKey('knowledge-title')),
      '验收标准',
    );
    await tester.enterText(
      find.byKey(const ValueKey('knowledge-body')),
      '期限十日',
    );
    await choose(1, '房屋租赁');
    expect(find.text('验收'), findsNothing);
    expect(find.text('验收标准'), findsWidgets);
    expect(find.text('期限十日'), findsOneWidget);
    await choose(2, '租金');
    await tester.ensureVisible(find.text('保存'));
    await tester.tap(find.text('保存'));
    await tester.pumpAndSettle();
    expect(api.saved.single['contract_type'], 'lease');
    expect(api.saved.single['domain'], 'rent');
    expect(api.saved.single['title'], '验收标准');
    expect(api.saved.single['body'], '期限十日');
  });

  testWidgets('连接服务时仍可查看内置条款参考', (tester) async {
    await tester.pumpWidget(
      MaterialApp(home: KnowledgePage(api: KnowledgeFake())),
    );
    await tester.pumpAndSettle();
    await tester.scrollUntilVisible(
      find.text('内置条款参考'),
      300,
      scrollable: find.byType(Scrollable).first,
    );
    await tester.tap(find.text('内置条款参考'));
    await tester.pumpAndSettle();
    expect(find.text('知识产权条款'), findsOneWidget);
    expect(find.text('违约责任条款'), findsOneWidget);
  });

  Future<void> reveal(WidgetTester tester, Finder target) async {
    await tester.scrollUntilVisible(
      target,
      250,
      scrollable: find.byType(Scrollable).first,
    );
    await tester.pumpAndSettle();
  }

  void narrow(WidgetTester tester) {
    tester.view.physicalSize = const Size(320, 760);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
  }

  testWidgets('个人条款新增、编辑、收藏和删除', (tester) async {
    narrow(tester);
    final api = KnowledgeFake();
    await tester.pumpWidget(MaterialApp(home: KnowledgePage(api: api)));
    await tester.pumpAndSettle();
    await tester.tap(find.byTooltip('收藏'));
    await tester.pumpAndSettle();
    expect(api.favorite, isTrue);
    await tester.tap(find.text('验收条款'));
    await tester.pumpAndSettle();
    await reveal(tester, find.text('编辑'));
    await tester.tap(find.text('编辑'));
    await tester.pumpAndSettle();
    await tester.enterText(find.byType(TextField).last, '验收期限十五日');
    await tester.tap(find.text('保存'));
    await tester.pumpAndSettle();
    expect(api.saved.last['version'], 1);
    expect(api.saved.last.containsKey('kind'), isFalse);
    expect(api.saved.last['body'], '验收期限十五日');
    await reveal(tester, find.text('删除'));
    await tester.tap(find.text('删除'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('删除').last);
    await tester.pumpAndSettle();
    expect(api.deleted, isTrue);
    await tester.tap(find.text('新增条目'));
    await tester.pumpAndSettle();
    await tester.enterText(
      find.byKey(const ValueKey('knowledge-title')),
      '付款条款',
    );
    await tester.enterText(
      find.byKey(const ValueKey('knowledge-body')),
      '付款期限十日',
    );
    await tester.pumpAndSettle();
    await tester.tap(find.text('保存'));
    await tester.pumpAndSettle();
    expect(api.saved.last['kind'], 'clause');
    expect(tester.takeException(), isNull);
  });

  testWidgets('团队标准按权限显示编辑入口，法源支持历史检索', (tester) async {
    narrow(tester);
    final api = KnowledgeFake();
    await tester.pumpWidget(MaterialApp(home: KnowledgePage(api: api)));
    await tester.pumpAndSettle();
    await tester.tap(find.byType(DropdownButtonFormField<String>).first);
    await tester.pumpAndSettle();
    await tester.tap(find.text('外部团队').last);
    await tester.pumpAndSettle();
    expect(find.text('新增条目'), findsNothing);
    await tester.tap(find.text('验收标准'));
    await tester.pumpAndSettle();
    expect(find.text('编辑'), findsNothing);
    await tester.tap(find.byType(DropdownButtonFormField<String>).first);
    await tester.pumpAndSettle();
    await tester.tap(find.text('研发团队').last);
    await tester.pumpAndSettle();
    expect(find.text('新增条目'), findsOneWidget);
    await tester.tap(find.text('验收标准'));
    await tester.pumpAndSettle();
    await reveal(tester, find.text('编辑'));
    expect(find.text('编辑'), findsOneWidget);
    await reveal(tester, find.text('法律法规'));
    await tester.tap(find.text('法律法规'));
    await tester.pumpAndSettle();
    await reveal(tester, find.text('包含历史版本'));
    await tester.tap(find.text('包含历史版本'));
    await tester.pumpAndSettle();
    expect(api.filters.last['history'], isTrue);
    await reveal(tester, find.textContaining('民法典'));
    await tester.tap(find.textContaining('民法典'));
    await tester.pumpAndSettle();
    expect(find.text('违约金约定'), findsOneWidget);
    expect(tester.takeException(), isNull);
  });

  testWidgets('已确认建议预览脱敏后保存并显示团队商业标准', (tester) async {
    narrow(tester);
    final api = KnowledgeFake();
    final task = <String, dynamic>{
      'id': 'task1',
      'version': 'v1',
      'decision_version': 1,
      'status': 'confirmed',
      'findings': [
        {
          'id': 'f1',
          'title': '验收风险',
          'domain': 'acceptance',
          'verified': true,
          'suggestion': '十日内验收',
          'reason': '期限不清',
        },
      ],
      'decisions': {
        'f1': {'action': 'accept', 'issue': null},
      },
      'team_standards': [
        {
          'title': '团队验收标准',
          'body': '十个工作日',
          'version': 2,
          'finding_ids': ['f1'],
        },
      ],
    };
    await tester.pumpWidget(
      MaterialApp(
        home: ReviewPage(api: api, task: task, index: 0),
      ),
    );
    await tester.pumpAndSettle();
    expect(find.text('团队商业标准'), findsOneWidget);
    await reveal(tester, find.text('保存到知识库'));
    await tester.tap(find.text('保存到知识库'));
    await tester.pumpAndSettle();
    expect(api.previews.single['finding_id'], 'f1');
    await tester.tap(find.byType(DropdownButtonFormField<String>));
    await tester.pumpAndSettle();
    await tester.tap(find.text('研发团队').last);
    await tester.pumpAndSettle();
    await tester.tap(find.text('确认保存'));
    await tester.pumpAndSettle();
    expect(api.fromDecisions.single['team_id'], 't1');
    expect(api.fromDecisions.single['source_version'], 'v1');
    expect(api.fromDecisions.single['confirmed'], isTrue);
    expect(api.fromDecisions.single['body'], contains('【待填写】'));
    expect(tester.takeException(), isNull);
  });
}

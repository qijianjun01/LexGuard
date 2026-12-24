import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:lexguard/api.dart';
import 'package:lexguard/workbench.dart';

class _LibraryApi implements ContractLibraryApi {
  final calls = <Json>[];
  final actions = <Json>[];
  final renamed = <String>[];
  var folderRows = <Json>[
    {'id': 'folder-a', 'name': '研发项目', 'count': 1},
  ];
  var page = <Json>[
    {
      'id': 'contract-a',
      'version': 'v1',
      'title': '软件外包合同',
      'original_filename': '软件外包.docx',
      'contract_type': 'software',
      'status': 'review',
      'created_at': '2026-12-23T10:00:00Z',
      'risks': {'high': 1, 'medium': 2, 'low': 1, 'pending': 1, 'total': 5},
      'favorite': false,
      'folder_id': null,
      'can_rename': true,
      'can_delete': true,
      'assignees': [
        {'id': 'member-a', 'role': 'reviewer'},
      ],
    },
  ];
  bool hasMore = false;
  List<Json> batchResults = [];
  var deletedFolder = '';
  String? failFolderAction;
  bool failAssignees = false;

  @override
  Future<Json> getContracts(Json filters) async {
    calls.add(Map.of(filters));
    return {
      'items': page,
      'next_offset': hasMore ? 40 : null,
      'total_after_filters': page.length,
    };
  }

  @override
  Future<List<Json>> contractFolders() async => folderRows;

  @override
  Future<List<Json>> contractAssignees() async => [
    if (failAssignees) throw const ApiError(503, '成员列表暂不可用'),
    {'id': 'member-a', 'name': '林律师', 'role': 'reviewer'},
  ];

  @override
  Future<void> createContractFolder(String name) async {
    if (failFolderAction == 'create') throw const ApiError(409, '文件夹已存在');
    folderRows = [
      ...folderRows,
      {'id': 'folder-new', 'name': name, 'count': 0},
    ];
  }

  @override
  Future<void> renameContractFolder(String id, String name) async {
    if (failFolderAction == 'rename') throw const ApiError(409, '文件夹已存在');
    folderRows = folderRows
        .map((e) => e['id'] == id ? {...e, 'name': name} : e)
        .toList();
  }

  @override
  Future<void> deleteContractFolder(String id) async {
    if (failFolderAction == 'delete') throw const ApiError(409, '文件夹非空');
    deletedFolder = id;
    folderRows = folderRows.where((e) => e['id'] != id).toList();
  }

  @override
  Future<void> renameContract(String id, String version, String title) async {
    renamed.add('$id/$version/$title');
  }

  @override
  Future<Json> batchContracts(
    List<Json> items,
    String action, {
    String? folderId,
  }) async {
    actions.add({'items': items, 'action': action, 'folder_id': ?folderId});
    return {'results': batchResults};
  }
}

Widget _app(_LibraryApi api) => MaterialApp(
  home: ContractListPage(
    rows: const [],
    onOpen: (_) async {},
    onDelete: (_) async {},
    onUpload: () {},
    api: api,
  ),
);

void main() {
  testWidgets('返回详情或导入后刷新当前合同列表', (tester) async {
    final api = _LibraryApi();
    await tester.pumpWidget(
      MaterialApp(
        home: ContractListPage(
          rows: const [],
          onOpen: (_) async {
            api.page = [
              {...api.page.first, 'title': '复核后合同'},
            ];
          },
          onDelete: (_) async {},
          onUpload: () async {
            await Future<void>.delayed(const Duration(milliseconds: 50));
            api.page = [
              {...api.page.first, 'title': '新导入的合同'},
            ];
          },
          api: api,
        ),
      ),
    );
    await tester.pumpAndSettle();
    await tester.tap(find.text('软件外包合同'));
    await tester.pumpAndSettle();
    expect(find.text('复核后合同'), findsOneWidget);
    await tester.tap(find.text('导入'));
    await tester.pump(const Duration(milliseconds: 100));
    await tester.pumpAndSettle();
    expect(find.text('新导入的合同'), findsOneWidget);
  });

  testWidgets('点击合同摘要和标题可交替选择和取消选择', (tester) async {
    final api = _LibraryApi();
    await tester.pumpWidget(_app(api));
    await tester.pumpAndSettle();
    await tester.tap(find.text('多选'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('软件外包合同'));
    await tester.pumpAndSettle();
    final subtitle = find.textContaining('软件开发合同 ·');
    await tester.ensureVisible(subtitle);
    await tester.tap(subtitle);
    await tester.pumpAndSettle();
    expect(find.text('已选 0 份合同'), findsOneWidget);
  });

  testWidgets('server search and page filters are sent together', (
    tester,
  ) async {
    final api = _LibraryApi();
    await tester.pumpWidget(_app(api));
    await tester.pumpAndSettle();
    expect(find.text('软件外包合同'), findsOneWidget);
    await tester.enterText(find.byType(TextField).first, '付款');
    await tester.testTextInput.receiveAction(TextInputAction.search);
    await tester.pumpAndSettle();
    expect(api.calls.last['q'], '付款');
    expect(api.calls.last['limit'], 40);
    expect(api.calls.last['offset'], 0);
  });

  testWidgets('filter dialog sends status type risk and assignee to server', (
    tester,
  ) async {
    final api = _LibraryApi();
    await tester.pumpWidget(_app(api));
    await tester.pumpAndSettle();
    await tester.tap(find.byTooltip('更多筛选'));
    await tester.pumpAndSettle();
    await tester.tap(
      find
          .descendant(
            of: find.byType(BottomSheet).last,
            matching: find.byType(DropdownButtonFormField<String>),
          )
          .first,
    );
    await tester.pumpAndSettle();
    await tester.tap(find.text('房屋租赁').last);
    await tester.pumpAndSettle();
    await tester.tap(find.text('显示结果'));
    await tester.pumpAndSettle();
    expect(api.calls.last['contract_type'], 'lease');
  });

  testWidgets(
    'rename, favorites and multi selection use version checked batches',
    (tester) async {
      final api = _LibraryApi();
      await tester.pumpWidget(_app(api));
      await tester.pumpAndSettle();
      await tester.tap(find.byTooltip('收藏合同'));
      await tester.pumpAndSettle();
      expect(api.actions.first['action'], 'favorite');
      await tester.tap(find.text('多选'));
      await tester.pumpAndSettle();
      await tester.tap(find.text('软件外包合同'));
      await tester.pumpAndSettle();
      await tester.tap(find.text('移动').last);
      await tester.pumpAndSettle();
      await tester.tap(find.text('研发项目').last);
      await tester.pumpAndSettle();
      expect(api.actions.last['folder_id'], 'folder-a');
      expect((api.actions.last['items'] as List).single['version'], 'v1');
    },
  );

  testWidgets('contract owners can rename with the current version', (
    tester,
  ) async {
    final api = _LibraryApi();
    await tester.pumpWidget(_app(api));
    await tester.pumpAndSettle();
    await tester.tap(find.byTooltip('合同操作'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('重命名'));
    await tester.pumpAndSettle();
    await tester.enterText(find.byType(TextField).last, '新版合同名称');
    await tester.tap(find.text('保存').last);
    await tester.pumpAndSettle();
    expect(api.renamed, ['contract-a/v1/新版合同名称']);
  });

  testWidgets('older contracts load by server pagination', (tester) async {
    final api = _LibraryApi()..hasMore = true;
    await tester.pumpWidget(_app(api));
    await tester.pumpAndSettle();
    await tester.tap(find.text('加载更多合同'));
    await tester.pumpAndSettle();
    expect(api.calls.last['offset'], 40);
  });

  testWidgets('folder deletion explains contracts are preserved', (
    tester,
  ) async {
    final api = _LibraryApi();
    await tester.pumpWidget(_app(api));
    await tester.pumpAndSettle();
    await tester.tap(find.byTooltip('管理文件夹'));
    await tester.pumpAndSettle();
    await tester.tap(find.byType(PopupMenuButton<String>).last);
    await tester.pumpAndSettle();
    await tester.tap(find.text('删除文件夹'));
    await tester.pumpAndSettle();
    expect(find.textContaining('不会删除合同'), findsOneWidget);
    await tester.tap(find.text('删除文件夹').last);
    await tester.pumpAndSettle();
    expect(api.deletedFolder, 'folder-a');
  });

  testWidgets('remove from folder sends remove action without folder id', (
    tester,
  ) async {
    final api = _LibraryApi();
    await tester.pumpWidget(_app(api));
    await tester.pumpAndSettle();
    await tester.tap(find.text('多选'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('软件外包合同'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('移出文件夹').last);
    await tester.pumpAndSettle();
    expect(api.actions.last['action'], 'remove');
    expect(api.actions.last.containsKey('folder_id'), isFalse);
  });

  testWidgets('deleting selected folder resets scope to all contracts', (
    tester,
  ) async {
    final api = _LibraryApi();
    await tester.pumpWidget(_app(api));
    await tester.pumpAndSettle();
    await tester.tap(find.text('全部合同').first);
    await tester.pumpAndSettle();
    await tester.tap(find.text('研发项目').last);
    await tester.pumpAndSettle();
    await tester.tap(find.byTooltip('管理文件夹'));
    await tester.pumpAndSettle();
    await tester.tap(find.byType(PopupMenuButton<String>).last);
    await tester.pumpAndSettle();
    await tester.tap(find.text('删除文件夹'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('删除文件夹').last);
    await tester.pumpAndSettle();
    expect(tester.takeException(), isNull);
    await tester.binding.handlePopRoute();
    await tester.pumpAndSettle();
    expect(
      api.calls.last.containsKey('folder_id'),
      isFalse,
      reason: '${api.calls}',
    );
  });

  testWidgets('folder management reports API errors', (tester) async {
    final api = _LibraryApi()..failFolderAction = 'create';
    await tester.pumpWidget(_app(api));
    await tester.pumpAndSettle();
    await tester.tap(find.byTooltip('管理文件夹'));
    await tester.pumpAndSettle();
    await tester.tap(find.byTooltip('新建文件夹'));
    await tester.pumpAndSettle();
    await tester.enterText(find.byType(TextField).last, '研发项目');
    await tester.tap(find.text('保存').last);
    await tester.pumpAndSettle();
    expect(find.text('文件夹已存在'), findsOneWidget);
  });

  testWidgets('failed assignee refresh resets stale filter dropdown value', (
    tester,
  ) async {
    final api = _LibraryApi();
    await tester.pumpWidget(_app(api));
    await tester.pumpAndSettle();
    await tester.tap(find.byTooltip('更多筛选'));
    await tester.pumpAndSettle();
    final dropdowns = find.descendant(
      of: find.byType(BottomSheet).last,
      matching: find.byType(DropdownButtonFormField<String>),
    );
    await tester.tap(dropdowns.last);
    await tester.pumpAndSettle();
    await tester.tap(find.text('林律师 · 复核人').last);
    await tester.pumpAndSettle();
    await tester.tap(find.text('显示结果'));
    await tester.pumpAndSettle();
    api.failAssignees = true;
    await tester.tap(find.byTooltip('更多筛选'));
    await tester.pumpAndSettle();
    expect(tester.takeException(), isNull);
    expect(find.text('所有负责人'), findsOneWidget);
  });

  testWidgets('incomplete risk scan is clearly marked for verification', (
    tester,
  ) async {
    final api = _LibraryApi()
      ..page = [
        {
          'id': 'contract-a',
          'version': 'v1',
          'title': '扫描不完整合同',
          'status': 'review',
          'risk_incomplete': true,
          'risks': const {'high': 0, 'medium': 0, 'low': 0, 'total': 0},
          'can_rename': true,
          'can_delete': true,
        },
      ];
    await tester.pumpWidget(_app(api));
    await tester.pumpAndSettle();
    expect(find.text('审查结果不完整，待核实'), findsOneWidget);
  });

  testWidgets('selection is capped at one hundred contracts', (tester) async {
    final api = _LibraryApi()
      ..page = [
        for (var i = 0; i < 101; i++)
          {
            'id': 'contract-$i',
            'version': 'v1',
            'title': '合同 $i',
            'status': 'review',
            'risks': const {},
            'can_rename': true,
            'can_delete': true,
          },
      ];
    await tester.pumpWidget(_app(api));
    await tester.pumpAndSettle();
    await tester.tap(find.text('多选'));
    await tester.pumpAndSettle();
    for (var i = 0; i < 101; i++) {
      final item = find.text('合同 $i');
      await tester.ensureVisible(item);
      await tester.tap(item);
      await tester.pump();
    }
    expect(find.text('已选 100 份合同'), findsOneWidget);
    expect(find.textContaining('最多选择 100'), findsOneWidget);
  });

  testWidgets('incompatible batch operation is reported', (tester) async {
    final api = _LibraryApi()
      ..batchResults = [
        {'task_id': 'contract-a', 'success': false, 'error': 'forbidden'},
      ];
    await tester.pumpWidget(_app(api));
    await tester.pumpAndSettle();
    await tester.tap(find.byTooltip('收藏合同'));
    await tester.pumpAndSettle();
    expect(api.actions, isNotEmpty);
    expect(find.textContaining('未处理'), findsOneWidget);
  });
}

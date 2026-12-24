import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:lexguard/api.dart';
import 'package:lexguard/calendar_page.dart';
import 'package:lexguard/workbench.dart';

class FakeCalendar implements ReviewApi, CalendarApi {
  final queries = <Json>[];
  final changes = <Json>[];
  final creations = <Json>[];
  final deletions = <String>[];
  bool fail = false;
  @override
  Future<Json> calendarList(Json filters) async {
    queries.add(Map.of(filters));
    if (fail) throw const ApiError(409, '数据已变化');
    final offset = filters['offset'] as int? ?? 0;
    return {
      'items': [
        {
          'id': offset == 0 ? 'first' : 'second',
          'task_id': null,
          'revision': 2,
          'title': offset == 0 ? '验收交付物' : '第二期付款',
          'domain': 'acceptance',
          'due_date': null,
          'status': 'unconfirmed',
          'manual': true,
          'can_edit': true,
          'version_status': 'current',
        },
      ],
      'next_offset': offset == 0 ? 1 : null,
    };
  }

  @override
  Future<Json> calendarCreate(Json data) async {
    creations.add(data);
    return {'items': []};
  }

  @override
  Future<Json> calendarUpdate(String id, Json data) async {
    changes.add({'id': id, ...data});
    return {};
  }

  @override
  Future<void> calendarDelete(String id, int revision) async {
    deletions.add(id);
  }

  @override
  Future<Json> calendarHistory(String id) async => {'items': []};
  @override
  Future<Json> calendarMigrate(String id, int revision) async => {};
  @override
  dynamic noSuchMethod(Invocation invocation) => super.noSuchMethod(invocation);
}

void main() {
  testWidgets('撤销完成时无日期回到待确认，有日期恢复已确认', (tester) async {
    final api = FakeCalendar();
    for (final due in [null, '2027-02-15']) {
      await tester.pumpWidget(
        MaterialApp(
          home: Builder(
            builder: (context) => Scaffold(
              body: TextButton(
                onPressed: () => showCalendarItem(context, api, {
                  'id': 'item',
                  'revision': 2,
                  'title': '付款',
                  'status': 'completed',
                  'can_edit': true,
                  'due_date': due,
                }),
                child: const Text('打开'),
              ),
            ),
          ),
        ),
      );
      await tester.tap(find.text('打开'));
      await tester.pumpAndSettle();
      await tester.tap(find.text('撤销完成'));
      await tester.pumpAndSettle();
    }
    expect(api.changes.map((e) => e['status']), ['unconfirmed', 'confirmed']);
    expect(api.changes.every((e) => e['actual_date'] == null), isTrue);
  });

  testWidgets('逾期事项在月历日期上显示红色', (tester) async {
    final api = OverdueCalendar();
    await tester.pumpWidget(
      MaterialApp(
        home: ObligationsPage(api: api, rows: const [], onOpen: (_) async {}),
      ),
    );
    await tester.pumpAndSettle();
    final day = tester.widget<Text>(find.text('15').first);
    expect(day.style?.color, Colors.red);
  });

  testWidgets('履约日历通过分页接口加载并按月份查询', (tester) async {
    final api = FakeCalendar();
    await tester.pumpWidget(
      MaterialApp(
        home: ObligationsPage(api: api, rows: const [], onOpen: (_) async {}),
      ),
    );
    await tester.pumpAndSettle();
    await tester.scrollUntilVisible(
      find.text('验收交付物'),
      300,
      scrollable: find.byType(Scrollable).first,
    );
    expect(find.text('验收交付物'), findsOneWidget);
    expect(api.queries.single['include_undated'], isTrue);
    await Scrollable.ensureVisible(
      tester.element(find.text('加载更多')),
      alignment: 0.5,
    );
    await tester.pumpAndSettle();
    await tester.tap(find.text('加载更多'));
    await tester.pumpAndSettle();
    expect(find.text('第二期付款'), findsOneWidget);
    expect(api.queries.last['offset'], 1);
    await Scrollable.ensureVisible(
      tester.element(find.byTooltip('下月')),
      alignment: 0.5,
    );
    await tester.pumpAndSettle();
    await tester.tap(find.byTooltip('下月'));
    await tester.pumpAndSettle();
    expect(api.queries.last['offset'], 0);
    expect(api.queries.first['start'], isNot(api.queries.last['start']));
  });

  testWidgets('手工事项可标记完成和撤销完成', (tester) async {
    final api = FakeCalendar();
    await tester.pumpWidget(
      MaterialApp(
        home: ObligationsPage(api: api, rows: const [], onOpen: (_) async {}),
      ),
    );
    await tester.pumpAndSettle();
    await tester.scrollUntilVisible(
      find.text('验收交付物'),
      300,
      scrollable: find.byType(Scrollable).first,
    );
    await tester.tap(find.text('验收交付物'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('标记完成'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('OK'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('确认完成').last);
    await tester.pumpAndSettle();
    expect(api.changes.single['status'], 'completed');
    expect(api.changes.single['revision'], 2);
    expect(api.changes.single['actual_date'], isNotNull);
  });
}

class OverdueCalendar extends FakeCalendar {
  @override
  Future<Json> calendarList(Json filters) async {
    final now = DateTime.now();
    final due = DateTime(now.year, now.month, 15);
    return {
      'items': [
        {
          'id': 'late',
          'title': '逾期付款',
          'due_date': due.toIso8601String(),
          'status': 'overdue',
          'revision': 1,
        },
      ],
      'next_offset': null,
    };
  }
}

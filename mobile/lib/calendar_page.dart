import 'dart:convert';
import 'dart:math';

import 'package:flutter/material.dart';

import 'api.dart';
import 'domain_labels.dart';
import 'export_center.dart';

const _ink = Color(0xff102f32);
const _green = Color(0xff006a60);
const _muted = Color(0xff536d69);
const _bg = Color(0xffeff6f3);

String calendarDate(DateTime d) =>
    '${d.year.toString().padLeft(4, '0')}-${d.month.toString().padLeft(2, '0')}-${d.day.toString().padLeft(2, '0')}';

String _text(dynamic value) => value?.toString() ?? '';
DateTime? _date(dynamic value) => DateTime.tryParse(_text(value));
String _error(Object e) => e is ApiError ? e.message : '履约事项操作失败，请刷新后重试';
String _status(dynamic status) => switch (status) {
  'confirmed' => '日期已确认',
  'completed' => '已完成',
  'dismissed' => '已忽略',
  'overdue' => '已逾期',
  _ => '待确认',
};

class ObligationsPage extends StatefulWidget {
  const ObligationsPage({
    super.key,
    required this.api,
    required this.rows,
    required this.onOpen,
  });

  final ReviewApi? api;
  final List<Json> rows;
  final Future<void> Function(String id) onOpen;

  @override
  State<ObligationsPage> createState() => _ObligationsPageState();
}

class _ObligationsPageState extends State<ObligationsPage> {
  DateTime month = DateTime(DateTime.now().year, DateTime.now().month);
  DateTime? selected;
  List<Json> items = [];
  int? nextOffset;
  bool loading = false;
  bool exporting = false;
  bool historical = false;
  String? error;
  String status = 'all';
  int generation = 0;

  CalendarApi? get api =>
      widget.api is CalendarApi ? widget.api as CalendarApi : null;

  @override
  void initState() {
    super.initState();
    _load();
  }

  @override
  void didUpdateWidget(covariant ObligationsPage oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (oldWidget.api != widget.api) _load();
  }

  Future<void> _load({bool append = false}) async {
    final current = ++generation;
    final service = api;
    if (service == null) {
      setState(() {
        items = [];
        loading = false;
        error = '履约服务未连接，请检查服务地址。';
      });
      return;
    }
    final offset = append ? nextOffset ?? 0 : 0;
    setState(() {
      loading = true;
      error = null;
      if (!append) {
        items = [];
        nextOffset = null;
      }
    });
    try {
      final result = await service.calendarList({
        'start': calendarDate(month),
        'end': calendarDate(DateTime(month.year, month.month + 1, 0)),
        'offset': offset,
        'limit': 50,
        'include_undated': true,
        'include_historical': historical,
      });
      if (!mounted || current != generation) return;
      final rows = result['items'];
      if (rows is! List || rows.any((r) => r is! Json)) {
        throw const ApiError(0, '服务返回的履约事项无效');
      }
      setState(() {
        final seen = items.map((e) => e['id']).toSet();
        items.addAll(rows.whereType<Json>().where((e) => seen.add(e['id'])));
        nextOffset = result['next_offset'] as int?;
      });
    } catch (e) {
      if (mounted && current == generation) setState(() => error = _error(e));
    } finally {
      if (mounted && current == generation) setState(() => loading = false);
    }
  }

  void _move(int delta) {
    setState(() {
      month = DateTime(month.year, month.month + delta);
      selected = null;
    });
    _load();
  }

  Future<void> _exportFiltered() async {
    if (exporting || loading || widget.api is! ExportApi) return;
    setState(() => exporting = true);
    try {
      final result = await exportCalendar(context, widget.api as ExportApi, {
        'start': calendarDate(selected ?? month),
        'end': calendarDate(
          selected ?? DateTime(month.year, month.month + 1, 0),
        ),
        'include_undated': selected == null,
        'include_historical': historical,
        'status': status,
      });
      if (mounted && result.isNotEmpty) {
        ScaffoldMessenger.of(context)
            .showSnackBar(SnackBar(content: Text(result)));
      }
    } finally {
      if (mounted) setState(() => exporting = false);
    }
  }

  Future<void> _create() async {
    final service = api;
    if (service == null) return;
    final saved = await showCalendarEditor(
      context,
      service,
      initialDate: selected,
    );
    if (saved && mounted) await _load();
  }

  Future<void> _open(Json item) async {
    final service = api;
    if (service == null) return;
    final changed = await showCalendarItem(
      context,
      service,
      item,
      onOpen: widget.onOpen,
    );
    if (changed && mounted) await _load();
  }

  @override
  Widget build(BuildContext context) {
    final visible = items.where((item) {
      final date = _date(item['due_date']);
      final matchesDate =
          selected == null ||
          (date != null && calendarDate(date) == calendarDate(selected!));
      final matchesStatus = status == 'all' || item['status'] == status;
      return matchesDate && matchesStatus;
    }).toList();
    return Scaffold(
      backgroundColor: _bg,
      appBar: AppBar(
        backgroundColor: _bg,
        title: const Text('履约事项'),
        actions: [
          if (widget.api is ExportApi)
            IconButton(
              tooltip: '导出当前筛选的履约清单',
              onPressed: loading || exporting ? null : _exportFiltered,
              icon: exporting
                  ? const SizedBox.square(
                      dimension: 18,
                      child: CircularProgressIndicator(strokeWidth: 2),
                    )
                  : const Icon(Icons.ios_share),
            ),
          IconButton(
            tooltip: '新增履约事项',
            onPressed: api == null ? null : _create,
            icon: const Icon(Icons.add),
          ),
          IconButton(
            tooltip: '刷新',
            onPressed: loading ? null : () => _load(),
            icon: const Icon(Icons.refresh),
          ),
        ],
      ),
      body: RefreshIndicator(
        onRefresh: () => _load(),
        child: ListView(
          physics: const AlwaysScrollableScrollPhysics(),
          padding: const EdgeInsets.fromLTRB(16, 8, 16, 28),
          children: [
            _calendar(),
            SwitchListTile(
              contentPadding: EdgeInsets.zero,
              title: const Text('显示历史版本事项'),
              value: historical,
              onChanged: (value) {
                setState(() => historical = value);
                _load();
              },
            ),
            const SizedBox(height: 12),
            Wrap(
              spacing: 6,
              runSpacing: 6,
              children: [
                for (final entry in const {
                  'all': '全部',
                  'unconfirmed': '待确认',
                  'confirmed': '日期已确认',
                  'completed': '已完成',
                  'overdue': '已逾期',
                  'dismissed': '已忽略',
                }.entries)
                  ChoiceChip(
                    label: Text(entry.value),
                    selected: status == entry.key,
                    onSelected: (_) => setState(() => status = entry.key),
                  ),
              ],
            ),
            const SizedBox(height: 10),
            Text(
              selected == null
                  ? '本月及日期待确认事项'
                  : '${calendarDate(selected!)} 的事项',
              style: const TextStyle(fontSize: 17, fontWeight: FontWeight.w700),
            ),
            if (error != null)
              Card(
                child: ListTile(
                  title: Text(
                    error!,
                    style: const TextStyle(color: Colors.red),
                  ),
                  trailing: TextButton(
                    onPressed: () => _load(),
                    child: const Text('重试'),
                  ),
                ),
              ),
            for (final item in visible)
              Card(
                child: ListTile(
                  onTap: () => _open(item),
                  leading: Icon(
                    item['status'] == 'completed'
                        ? Icons.check_circle_outline
                        : item['status'] == 'overdue'
                        ? Icons.warning_amber
                        : Icons.event_note,
                    color: item['status'] == 'overdue' ? Colors.red : _green,
                  ),
                  title: Text(_text(item['title'])),
                  subtitle: Text(
                    [
                      if (_text(item['task_title']).isNotEmpty)
                        _text(item['task_title']),
                      domainLabel(_text(item['domain'])),
                      _date(item['due_date']) == null
                          ? '日期待确认'
                          : _text(item['due_date']),
                      _status(item['status']),
                      if (item['version_status'] == 'historical') '历史版本',
                    ].join(' · '),
                  ),
                  trailing: const Icon(Icons.chevron_right),
                ),
              ),
            if (loading) const Center(child: CircularProgressIndicator()),
            if (!loading && error == null && visible.isEmpty)
              const Padding(
                padding: EdgeInsets.all(24),
                child: Center(child: Text('暂无履约事项')),
              ),
            if (!loading && nextOffset != null)
              TextButton(
                onPressed: () => _load(append: true),
                child: const Text('加载更多'),
              ),
          ],
        ),
      ),
    );
  }

  Widget _calendar() {
    final days = DateTime(month.year, month.month + 1, 0).day;
    final leading = month.weekday - 1;
    final marked = <int>{
      for (final item in items)
        if (_date(item['due_date']) case final date?)
          if (date.year == month.year && date.month == month.month) date.day,
    };
    final overdue = <int>{
      for (final item in items)
        if (item['status'] == 'overdue')
          if (_date(item['due_date']) case final date?)
            if (date.year == month.year && date.month == month.month) date.day,
    };
    return Card(
      child: Padding(
        padding: const EdgeInsets.all(12),
        child: Column(
          children: [
            Row(
              children: [
                IconButton(
                  tooltip: '上月',
                  onPressed: () => _move(-1),
                  icon: const Icon(Icons.chevron_left),
                ),
                Expanded(
                  child: Center(
                    child: Text(
                      '${month.year}年${month.month}月',
                      style: const TextStyle(fontWeight: FontWeight.w700),
                    ),
                  ),
                ),
                IconButton(
                  tooltip: '下月',
                  onPressed: () => _move(1),
                  icon: const Icon(Icons.chevron_right),
                ),
                IconButton(
                  tooltip: '本月',
                  onPressed: () {
                    final now = DateTime.now();
                    setState(() {
                      month = DateTime(now.year, now.month);
                      selected = null;
                    });
                    _load();
                  },
                  icon: const Icon(Icons.today),
                ),
              ],
            ),
            Row(
              children: [
                for (final day in const ['一', '二', '三', '四', '五', '六', '日'])
                  Expanded(
                    child: Center(
                      child: Text(day, style: const TextStyle(color: _muted)),
                    ),
                  ),
              ],
            ),
            GridView.builder(
              shrinkWrap: true,
              physics: const NeverScrollableScrollPhysics(),
              gridDelegate: const SliverGridDelegateWithFixedCrossAxisCount(
                crossAxisCount: 7,
                childAspectRatio: 1.15,
              ),
              itemCount: leading + days,
              itemBuilder: (_, index) {
                final day = index - leading + 1;
                if (day < 1) return const SizedBox.shrink();
                final date = DateTime(month.year, month.month, day);
                final active =
                    selected != null &&
                    calendarDate(selected!) == calendarDate(date);
                return InkWell(
                  onTap: () => setState(() => selected = active ? null : date),
                  child: Center(
                    child: Container(
                      width: 30,
                      height: 30,
                      alignment: Alignment.center,
                      decoration: BoxDecoration(
                        color: active
                            ? _green
                            : overdue.contains(day)
                            ? const Color(0xffffe1dc)
                            : marked.contains(day)
                            ? const Color(0xffd5eee4)
                            : Colors.transparent,
                        borderRadius: BorderRadius.circular(9),
                      ),
                      child: Text(
                        '$day',
                        style: TextStyle(
                          color: active
                              ? Colors.white
                              : overdue.contains(day)
                              ? Colors.red
                              : _ink,
                        ),
                      ),
                    ),
                  ),
                );
              },
            ),
            if (selected != null)
              TextButton(
                onPressed: () => setState(() => selected = null),
                child: const Text('显示整月'),
              ),
            const Text(
              '选择日期查看当日事项。',
              style: TextStyle(color: _muted, fontSize: 12),
            ),
          ],
        ),
      ),
    );
  }
}

Future<bool> showCalendarItem(
  BuildContext context,
  CalendarApi api,
  Json item, {
  Future<void> Function(String id)? onOpen,
}) async {
  final changed = await showDialog<bool>(
    context: context,
    builder: (_) => _CalendarItemDialog(api: api, item: item, onOpen: onOpen),
  );
  return changed ?? false;
}

class _CalendarItemDialog extends StatefulWidget {
  const _CalendarItemDialog({
    required this.api,
    required this.item,
    this.onOpen,
  });
  final CalendarApi api;
  final Json item;
  final Future<void> Function(String id)? onOpen;

  @override
  State<_CalendarItemDialog> createState() => _CalendarItemDialogState();
}

class _CalendarItemDialogState extends State<_CalendarItemDialog> {
  bool busy = false;
  String? error;
  Json get item => widget.item;
  String get id => _text(item['id']);
  int get revision => item['revision'] as int? ?? -1;
  bool get editable =>
      item['can_edit'] == true && item['version_status'] != 'historical';

  Future<void> _run(Future<void> Function() action) async {
    if (busy) return;
    setState(() {
      busy = true;
      error = null;
    });
    try {
      await action();
      if (mounted) Navigator.pop(context, true);
    } catch (e) {
      if (mounted) setState(() => error = _error(e));
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  Future<void> _complete() async {
    final picked = await showDatePicker(
      context: context,
      initialDate: DateTime.now(),
      firstDate: DateTime(1900),
      lastDate: DateTime(2100),
      helpText: '实际完成日期',
    );
    if (picked == null || !mounted) return;
    final amount = TextEditingController(text: _text(item['amount']));
    final ok = await showDialog<bool>(
      context: context,
      builder: (c) => AlertDialog(
        title: const Text('确认完成'),
        content: SingleChildScrollView(
          child: Column(
            mainAxisSize: MainAxisSize.min,
            children: [
              Text('实际完成日期 ${calendarDate(picked)}'),
              TextField(
                controller: amount,
                maxLength: 100,
                decoration: const InputDecoration(labelText: '实际金额（选填）'),
              ),
            ],
          ),
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(c, false),
            child: const Text('取消'),
          ),
          FilledButton(
            onPressed: () => Navigator.pop(c, true),
            child: const Text('确认完成'),
          ),
        ],
      ),
    );
    final actualAmount = amount.text.trim();
    amount.dispose();
    if (ok != true || !mounted) return;
    await _run(() async {
      await widget.api.calendarUpdate(id, {
        'revision': revision,
        'status': 'completed',
        'actual_date': calendarDate(picked),
        if (actualAmount.isNotEmpty) 'actual_amount': actualAmount,
      });
    });
  }

  Future<void> _delete() async {
    final ok = await showDialog<bool>(
      context: context,
      builder: (c) => AlertDialog(
        title: const Text('删除手工事项？'),
        content: const Text('删除后无法在日历中查看此事项。'),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(c, false),
            child: const Text('取消'),
          ),
          FilledButton(
            onPressed: () => Navigator.pop(c, true),
            child: const Text('删除'),
          ),
        ],
      ),
    );
    if (ok == true && mounted) {
      await _run(() => widget.api.calendarDelete(id, revision));
    }
  }

  Future<void> _history() async {
    setState(() {
      busy = true;
      error = null;
    });
    try {
      final result = await widget.api.calendarHistory(id);
      if (!mounted) return;
      final entries = (result['items'] as List? ?? []).whereType<Json>();
      await showDialog<void>(
        context: context,
        builder: (c) => AlertDialog(
          title: const Text('履约变更记录'),
          content: SizedBox(
            width: 380,
            child: ListView(
              shrinkWrap: true,
              children: [
                if (entries.isEmpty) const Text('暂无变更记录'),
                for (final entry in entries)
                  ListTile(
                    title: Text(
                      '版本 ${_text(entry['revision'])} · ${_status((entry['entry'] as Json?)?['status'])}',
                    ),
                    subtitle: Text(_text(entry['changed_at'])),
                  ),
              ],
            ),
          ),
          actions: [
            TextButton(
              onPressed: () => Navigator.pop(c),
              child: const Text('关闭'),
            ),
          ],
        ),
      );
    } catch (e) {
      if (mounted) setState(() => error = _error(e));
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  @override
  Widget build(BuildContext context) => AlertDialog(
    title: Text(_text(item['title'])),
    content: SingleChildScrollView(
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        mainAxisSize: MainAxisSize.min,
        children: [
          Text(
            '${domainLabel(_text(item['domain']))} · ${_status(item['status'])}',
          ),
          Text(
            '计划日期 · ${_date(item['due_date']) == null ? '待确认' : _text(item['due_date'])}',
          ),
          if (_text(item['actual_date']).isNotEmpty)
            Text('实际日期 · ${item['actual_date']}'),
          if (_text(item['amount']).isNotEmpty)
            Text('计划金额 · ${item['amount']}'),
          if (_text(item['actual_amount']).isNotEmpty)
            Text('实际金额 · ${item['actual_amount']}'),
          if (item['date_rule'] is Json)
            Text(_text((item['date_rule'] as Json)['text'])),
          if (_text(item['source']).isNotEmpty)
            Text('来源 · ${_text(item['source'])}'),
          if (item['version_status'] == 'historical')
            const Text(
              '历史版本事项，可核对后复制到当前合同版本。',
              style: TextStyle(color: _muted),
            ),
          if (error != null)
            Text(error!, style: const TextStyle(color: Colors.red)),
        ],
      ),
    ),
    actions: [
      TextButton(
        onPressed: busy ? null : () => Navigator.pop(context, false),
        child: const Text('关闭'),
      ),
      TextButton(onPressed: busy ? null : _history, child: const Text('变更记录')),
      if (widget.onOpen != null && _text(item['task_id']).isNotEmpty)
        TextButton(
          onPressed: busy
              ? null
              : () async {
                  final open = widget.onOpen!;
                  final taskId = _text(item['task_id']);
                  Navigator.pop(context, false);
                  await open(taskId);
                },
          child: const Text('查看合同'),
        ),
      if (item['can_migrate'] == true && item['version_status'] == 'historical')
        FilledButton(
          onPressed: busy
              ? null
              : () => _run(() async {
                  await widget.api.calendarMigrate(id, revision);
                }),
          child: const Text('复制到当前版本'),
        ),
      if (editable) ...[
        if (item['status'] == 'unconfirmed' &&
            (_text(item['due_date']).isNotEmpty ||
                _text(item['depends_on']).isNotEmpty))
          FilledButton(
            onPressed: busy
                ? null
                : () => _run(() async {
                    await widget.api.calendarUpdate(id, {
                      'revision': revision,
                      'status': 'confirmed',
                    });
                  }),
            child: const Text('确认日期'),
          ),
        if (item['status'] == 'dismissed')
          TextButton(
            onPressed: busy
                ? null
                : () => _run(() async {
                    await widget.api.calendarUpdate(id, {
                      'revision': revision,
                      'status': 'unconfirmed',
                    });
                  }),
            child: const Text('恢复事项'),
          ),
        if (item['status'] != 'dismissed' && item['status'] != 'completed')
          TextButton(
            onPressed: busy
                ? null
                : () => _run(() async {
                    await widget.api.calendarUpdate(id, {
                      'revision': revision,
                      'status': 'dismissed',
                    });
                  }),
            child: const Text('忽略事项'),
          ),
        TextButton(
          onPressed: busy
              ? null
              : () async {
                  final saved = await showCalendarEditor(
                    context,
                    widget.api,
                    item: item,
                  );
                  if (saved && context.mounted) Navigator.pop(context, true);
                },
          child: const Text('编辑'),
        ),
        if (item['status'] == 'completed')
          FilledButton(
            onPressed: busy
                ? null
                : () => _run(() async {
                    await widget.api.calendarUpdate(id, {
                      'revision': revision,
                      'status':
                          _text(item['due_date']).isNotEmpty ||
                              _text(item['depends_on']).isNotEmpty
                          ? 'confirmed'
                          : 'unconfirmed',
                      'actual_date': null,
                      'actual_amount': null,
                    });
                  }),
            child: const Text('撤销完成'),
          )
        else
          FilledButton(
            onPressed: busy ? null : _complete,
            child: const Text('标记完成'),
          ),
        if (item['manual'] == true)
          TextButton(onPressed: busy ? null : _delete, child: const Text('删除')),
      ],
    ],
  );
}

Future<bool> showCalendarEditor(
  BuildContext context,
  CalendarApi api, {
  Json? item,
  String? taskId,
  DateTime? initialDate,
}) async =>
    await showDialog<bool>(
      context: context,
      builder: (_) => _CalendarEditor(
        api: api,
        item: item,
        taskId: taskId,
        initialDate: initialDate,
      ),
    ) ??
    false;

class _CalendarEditor extends StatefulWidget {
  const _CalendarEditor({
    required this.api,
    this.item,
    this.taskId,
    this.initialDate,
  });
  final CalendarApi api;
  final Json? item;
  final String? taskId;
  final DateTime? initialDate;
  @override
  State<_CalendarEditor> createState() => _CalendarEditorState();
}

class _CalendarEditorState extends State<_CalendarEditor> {
  final form = GlobalKey<FormState>();
  late final TextEditingController title, amount, offset, interval, count;
  String domain = 'payment', unit = 'days', recurrenceUnit = 'months';
  String? dependency;
  DateTime? date;
  bool recurring = false, relative = false, busy = false;
  String? requestKey, requestFingerprint;
  String? error;
  List<Json> candidates = [];
  bool loadingCandidates = false;
  bool get editing => widget.item != null;
  bool get manual => !editing || widget.item!['manual'] == true;
  static const domains = [
    'acceptance',
    'payment',
    'liability',
    'ip',
    'rent',
    'deposit',
    'lease_term',
    'other',
  ];

  @override
  void initState() {
    super.initState();
    final item = widget.item ?? {};
    title = TextEditingController(text: _text(item['title']));
    amount = TextEditingController(text: _text(item['amount']));
    offset = TextEditingController(
      text: _text(item['offset_count']).isEmpty
          ? '0'
          : _text(item['offset_count']),
    );
    interval = TextEditingController(text: '1');
    count = TextEditingController(text: '2');
    domain = domains.contains(item['domain'])
        ? item['domain'] as String
        : editing
        ? 'other'
        : 'payment';
    date = _date(item['due_date']) ?? widget.initialDate;
    dependency = _text(item['depends_on']).isEmpty
        ? null
        : _text(item['depends_on']);
    relative = dependency != null;
    unit = ['days', 'months', 'working_days'].contains(item['offset_unit'])
        ? item['offset_unit'] as String
        : 'days';
  }

  @override
  void dispose() {
    for (final c in [title, amount, offset, interval, count]) {
      c.dispose();
    }
    super.dispose();
  }

  Future<void> _loadCandidates() async {
    if (loadingCandidates) return;
    setState(() => loadingCandidates = true);
    try {
      final found = <Json>[];
      int? page = 0;
      final seen = <int>{};
      while (page != null && seen.add(page)) {
        final result = await widget.api.calendarList({
          'start': '1900-01-01',
          'end': '2100-12-31',
          'offset': page,
          'limit': 50,
          'include_undated': true,
          if (widget.item?['task_id'] != null || widget.taskId != null)
            'task_id': widget.item?['task_id'] ?? widget.taskId,
        });
        found.addAll(
          (result['items'] as List? ?? []).whereType<Json>().where(
            (r) =>
                r['id'] != widget.item?['id'] &&
                (r['task_id'] == (widget.item?['task_id'] ?? widget.taskId)) &&
                r['version_status'] != 'historical',
          ),
        );
        page = result['next_offset'] as int?;
      }
      if (mounted) setState(() => candidates = found);
    } catch (e) {
      if (mounted) setState(() => error = _error(e));
    } finally {
      if (mounted) setState(() => loadingCandidates = false);
    }
  }

  Future<void> _pickDate() async {
    final chosen = await showDatePicker(
      context: context,
      initialDate: date ?? DateTime.now(),
      firstDate: DateTime(1900),
      lastDate: DateTime(2100),
    );
    if (chosen != null && mounted) setState(() => date = chosen);
  }

  String? _number(String? s, {int? min, int? max}) {
    final value = int.tryParse(s ?? '');
    if (value == null ||
        (min != null && value < min) ||
        (max != null && value > max)) {
      return '请输入有效整数${min != null ? '（$min 至 $max）' : ''}';
    }
    return null;
  }

  Future<void> _save() async {
    if (busy || !form.currentState!.validate()) return;
    if (relative && dependency == null) {
      setState(() => error = '请选择前置事项。');
      return;
    }
    setState(() {
      busy = true;
      error = null;
    });
    final fields = <String, dynamic>{
      if (manual) 'title': title.text.trim(),
      if (manual) 'domain': domain,
      'amount': amount.text.trim().isEmpty ? null : amount.text.trim(),
      'due_date': relative || date == null ? null : calendarDate(date!),
      'depends_on': relative ? dependency : null,
      'offset_count': relative ? int.parse(offset.text) : null,
      'offset_unit': relative ? unit : null,
    };
    try {
      if (editing) {
        await widget.api.calendarUpdate(_text(widget.item!['id']), {
          'revision': widget.item!['revision'],
          ...fields,
        });
      } else {
        final data = <String, dynamic>{
          if (widget.taskId != null) 'task_id': widget.taskId,
          ...fields,
          if (recurring)
            'recurrence': {
              'unit': recurrenceUnit,
              'interval': int.parse(interval.text),
              'count': int.parse(count.text),
            },
        };
        final fingerprint = jsonEncode(data);
        if (requestFingerprint != fingerprint) {
          final random = Random.secure();
          requestKey = List.generate(
            24,
            (_) => random.nextInt(256).toRadixString(16).padLeft(2, '0'),
          ).join();
          requestFingerprint = fingerprint;
        }
        await widget.api.calendarCreate({...data, 'request_key': requestKey});
      }
      if (mounted) Navigator.pop(context, true);
    } catch (e) {
      if (mounted) setState(() => error = _error(e));
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final options = <String, String>{
      for (final candidate in candidates)
        _text(candidate['id']): _text(candidate['title']),
      if (dependency != null && !candidates.any((c) => c['id'] == dependency))
        dependency!: '当前前置事项',
    };
    return AlertDialog(
      title: Text(editing ? '编辑履约事项' : '新增履约事项'),
      content: SizedBox(
        width: 380,
        child: Form(
          key: form,
          child: SingleChildScrollView(
            child: Column(
              mainAxisSize: MainAxisSize.min,
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                if (manual) ...[
                  TextFormField(
                    controller: title,
                    maxLength: 200,
                    decoration: const InputDecoration(labelText: '事项名称'),
                    validator: (v) =>
                        v == null || v.trim().isEmpty ? '请填写事项名称' : null,
                  ),
                  DropdownButtonFormField<String>(
                    initialValue: domain,
                    decoration: const InputDecoration(labelText: '事项类型'),
                    items: [
                      for (final d in domains)
                        DropdownMenuItem(
                          value: d,
                          child: Text(d == 'other' ? '其他' : domainLabel(d)),
                        ),
                    ],
                    onChanged: busy
                        ? null
                        : (v) => setState(() => domain = v ?? domain),
                  ),
                ],
                TextFormField(
                  controller: amount,
                  maxLength: 100,
                  decoration: const InputDecoration(labelText: '计划金额（选填）'),
                ),
                SwitchListTile(
                  contentPadding: EdgeInsets.zero,
                  title: const Text('根据前置事项计算日期'),
                  value: relative,
                  onChanged: busy
                      ? null
                      : (v) {
                          setState(() => relative = v);
                          if (v) _loadCandidates();
                        },
                ),
                if (relative) ...[
                  if (loadingCandidates) const LinearProgressIndicator(),
                  DropdownButtonFormField<String>(
                    isExpanded: true,
                    initialValue: dependency,
                    decoration: const InputDecoration(labelText: '前置事项'),
                    items: [
                      for (final entry in options.entries)
                        DropdownMenuItem(
                          value: entry.key,
                          child: Text(
                            entry.value,
                            overflow: TextOverflow.ellipsis,
                          ),
                        ),
                    ],
                    onChanged: busy
                        ? null
                        : (v) => setState(() => dependency = v),
                  ),
                  TextFormField(
                    controller: offset,
                    decoration: const InputDecoration(labelText: '间隔（可为负数）'),
                    keyboardType: const TextInputType.numberWithOptions(
                      signed: true,
                    ),
                    validator: (v) => _number(v, min: -3650, max: 3650),
                  ),
                  DropdownButtonFormField<String>(
                    initialValue: unit,
                    decoration: const InputDecoration(labelText: '间隔单位'),
                    items: const [
                      DropdownMenuItem(value: 'days', child: Text('自然日')),
                      DropdownMenuItem(value: 'months', child: Text('月')),
                      DropdownMenuItem(
                        value: 'working_days',
                        child: Text('工作日（待核实）'),
                      ),
                    ],
                    onChanged: busy
                        ? null
                        : (v) => setState(() => unit = v ?? unit),
                  ),
                ] else
                  TextButton.icon(
                    onPressed: busy ? null : _pickDate,
                    icon: const Icon(Icons.event),
                    label: Text(
                      date == null ? '选择计划日期（可稍后确认）' : calendarDate(date!),
                    ),
                  ),
                if (!editing && !relative) ...[
                  SwitchListTile(
                    contentPadding: EdgeInsets.zero,
                    title: const Text('周期事项'),
                    value: recurring,
                    onChanged: busy
                        ? null
                        : (v) => setState(() => recurring = v),
                  ),
                  if (recurring) ...[
                    DropdownButtonFormField<String>(
                      initialValue: recurrenceUnit,
                      decoration: const InputDecoration(labelText: '周期单位'),
                      items: const [
                        DropdownMenuItem(value: 'days', child: Text('天')),
                        DropdownMenuItem(value: 'months', child: Text('月')),
                        DropdownMenuItem(value: 'years', child: Text('年')),
                      ],
                      onChanged: busy
                          ? null
                          : (v) => setState(
                              () => recurrenceUnit = v ?? recurrenceUnit,
                            ),
                    ),
                    TextFormField(
                      controller: interval,
                      keyboardType: TextInputType.number,
                      decoration: const InputDecoration(labelText: '每隔多少单位'),
                      validator: (v) => _number(v, min: 1, max: 120),
                    ),
                    TextFormField(
                      controller: count,
                      keyboardType: TextInputType.number,
                      decoration: const InputDecoration(labelText: '总期数'),
                      validator: (v) => _number(v, min: 1, max: 120),
                    ),
                  ],
                ],
                if (error != null)
                  Text(error!, style: const TextStyle(color: Colors.red)),
              ],
            ),
          ),
        ),
      ),
      actions: [
        TextButton(
          onPressed: busy ? null : () => Navigator.pop(context, false),
          child: const Text('取消'),
        ),
        FilledButton(onPressed: busy ? null : _save, child: const Text('保存')),
      ],
    );
  }
}

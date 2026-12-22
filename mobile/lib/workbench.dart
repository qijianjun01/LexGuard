import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import 'api.dart';
import 'domain_labels.dart';
import 'glass.dart';

const _workInk = Color(0xff102f32);
const _workGreen = Color(0xff006a60);
const _workMuted = Color(0xff536d69);
const _workBg = Color(0xffeff6f3);
const _workGold = Color(0xff906300);
const _workCoral = Color(0xffb5483c);

typedef OpenContract = Future<void> Function(String id);
typedef DeleteContract = Future<void> Function(String id);

class ContractListPage extends StatefulWidget {
  const ContractListPage({
    super.key,
    required this.rows,
    required this.onOpen,
    required this.onDelete,
    required this.onUpload,
  });

  final List<Json> rows;
  final OpenContract onOpen;
  final DeleteContract onDelete;
  final VoidCallback onUpload;

  @override
  State<ContractListPage> createState() => _ContractListPageState();
}

class _ContractListPageState extends State<ContractListPage> {
  String filter = '全部';

  String status(Json row) => switch (row['status']) {
    'review' => '待复核',
    'confirmed' => '已确认',
    'failed' => '审查失败',
    'queued' => '排队中',
    _ => '审查中',
  };

  String date(Json row) {
    final value = DateTime.tryParse(row['created_at'] ?? '')?.toLocal();
    if (value == null) return '创建时间待同步';
    final month = value.month.toString().padLeft(2, '0');
    final day = value.day.toString().padLeft(2, '0');
    return '$month 月 $day 日  ${value.hour.toString().padLeft(2, '0')}:${value.minute.toString().padLeft(2, '0')}';
  }

  @override
  Widget build(BuildContext context) {
    final visible = widget.rows
        .where((row) => filter == '全部' || status(row) == filter)
        .toList();
    return Scaffold(
      backgroundColor: _workBg,
      appBar: AppBar(title: const Text('合同空间'), backgroundColor: _workBg),
      body: ListView(
        padding: const EdgeInsets.fromLTRB(16, 8, 16, 28),
        children: [
          _hero(visible.length),
          const SizedBox(height: 16),
          SingleChildScrollView(
            scrollDirection: Axis.horizontal,
            child: Row(
              children: ['全部', '待复核', '已确认', '审查中', '审查失败']
                  .map(
                    (value) => Padding(
                      padding: const EdgeInsets.only(right: 8),
                      child: ChoiceChip(
                        label: Text(value),
                        selected: filter == value,
                        onSelected: (_) => setState(() => filter = value),
                      ),
                    ),
                  )
                  .toList(),
            ),
          ),
          const SizedBox(height: 12),
          if (visible.isEmpty)
            _empty(
              title: widget.rows.isEmpty ? '还没有合同空间' : '当前筛选没有合同',
              subtitle: widget.rows.isEmpty
                  ? '导入 DOCX 后会在这里形成合同工作区'
                  : '切换筛选条件查看其他合同',
              action: widget.rows.isEmpty,
            )
          else
            ...visible.map((row) => _contractCard(row)),
        ],
      ),
    );
  }

  Widget _hero(int count) => Container(
    padding: const EdgeInsets.all(18),
    decoration: BoxDecoration(
      borderRadius: BorderRadius.circular(22),
      gradient: const LinearGradient(
        colors: [Color(0xff004f4b), Color(0xff078a77)],
        begin: Alignment.topLeft,
        end: Alignment.bottomRight,
      ),
    ),
    child: Row(
      children: [
        const Expanded(
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text(
                '合同工作区',
                style: TextStyle(color: Color(0xffbff1e4), fontSize: 13),
              ),
              SizedBox(height: 7),
              Text(
                '把每一份合同的判断、决定和文件放在一起',
                style: TextStyle(
                  color: Colors.white,
                  fontSize: 19,
                  fontWeight: FontWeight.w800,
                ),
              ),
            ],
          ),
        ),
        Text(
          '$count\n份合同',
          textAlign: TextAlign.center,
          style: const TextStyle(
            color: Colors.white,
            fontSize: 16,
            fontWeight: FontWeight.w800,
            height: 1.35,
          ),
        ),
      ],
    ),
  );

  Widget _contractCard(Json row) {
    final id = row['id'] as String? ?? '';
    final state = status(row);
    final stateColor = row['status'] == 'failed' ? _workCoral : _workGreen;
    return Card(
      margin: const EdgeInsets.only(bottom: 10),
      color: Colors.white,
      shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(18)),
      child: InkWell(
        borderRadius: BorderRadius.circular(18),
        onTap: () => widget.onOpen(id),
        child: Padding(
          padding: const EdgeInsets.fromLTRB(15, 14, 5, 14),
          child: Row(
            children: [
              Container(
                width: 45,
                height: 52,
                decoration: BoxDecoration(
                  color: _workBg,
                  borderRadius: BorderRadius.circular(13),
                ),
                child: const Icon(
                  Icons.description_outlined,
                  color: _workGreen,
                ),
              ),
              const SizedBox(width: 12),
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(
                      '合同 ${(id.length > 8 ? id.substring(0, 8) : id).toUpperCase()}',
                      style: const TextStyle(
                        color: _workInk,
                        fontWeight: FontWeight.w800,
                      ),
                    ),
                    const SizedBox(height: 5),
                    Text(
                      '${date(row)}  ·  ${row['contract_type'] == 'lease'
                          ? '房屋租赁合同'
                          : row['contract_type'] == 'software'
                          ? '软件开发合同'
                          : '合同类型待确认'}  ·  ${row['mode'] == 'dual' ? '双路审查' : '规则审查'}',
                      style: const TextStyle(color: _workMuted, fontSize: 12),
                    ),
                    const SizedBox(height: 7),
                    Text(
                      state,
                      style: TextStyle(
                        color: stateColor,
                        fontSize: 12,
                        fontWeight: FontWeight.w700,
                      ),
                    ),
                  ],
                ),
              ),
              IconButton(
                tooltip: '删除合同',
                onPressed: () => widget.onDelete(id),
                icon: const Icon(
                  Icons.delete_outline_rounded,
                  color: _workMuted,
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }

  Widget _empty({
    required String title,
    required String subtitle,
    required bool action,
  }) => Container(
    padding: const EdgeInsets.fromLTRB(20, 34, 20, 30),
    decoration: BoxDecoration(
      color: Colors.white,
      borderRadius: BorderRadius.circular(22),
    ),
    child: Column(
      children: [
        const Icon(Icons.folder_copy_outlined, size: 40, color: _workGreen),
        const SizedBox(height: 12),
        Text(
          title,
          style: const TextStyle(fontSize: 17, fontWeight: FontWeight.w800),
        ),
        const SizedBox(height: 6),
        Text(subtitle, style: const TextStyle(color: _workMuted)),
        if (action) ...[
          const SizedBox(height: 18),
          GlassButton(
            label: '导入 DOCX 合同',
            icon: Icons.add,
            onPressed: widget.onUpload,
          ),
        ],
      ],
    ),
  );
}

class ObligationsPage extends StatefulWidget {
  const ObligationsPage({
    super.key,
    required this.api,
    required this.rows,
    required this.onOpen,
  });

  final ReviewApi? api;
  final List<Json> rows;
  final OpenContract onOpen;

  @override
  State<ObligationsPage> createState() => _ObligationsPageState();
}

class _ObligationsPageState extends State<ObligationsPage> {
  bool loading = false;
  DateTime calendarMonth = DateTime(DateTime.now().year, DateTime.now().month);
  String? notice;
  List<Json> items = [];

  @override
  void initState() {
    super.initState();
    _load();
  }

  @override
  void didUpdateWidget(covariant ObligationsPage oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (oldWidget.rows.length != widget.rows.length ||
        oldWidget.api != widget.api) {
      _load();
    }
  }

  Future<void> _load() async {
    final api = widget.api;
    if (api == null || widget.rows.isEmpty) {
      setState(() => items = []);
      return;
    }
    setState(() {
      loading = true;
      notice = null;
    });
    try {
      final values = <List<Json>>[];
      for (var start = 0; start < widget.rows.length; start += 8) {
        final batch = widget.rows.skip(start).take(8);
        values.addAll(
          await Future.wait(
            batch.map((row) async {
              try {
                final task = await api.task(row['id'] as String);
                List<Json> saved;
                try {
                  saved = await api.obligations(row['id'] as String);
                } catch (_) {
                  saved = [];
                }
                if (saved.isEmpty) return _fromTask(task);
                return saved
                    .map(
                      (item) => <String, dynamic>{
                        ...item,
                        'task_id': task['id'],
                        'task': task,
                        'domain': _domain(item['domain']),
                        'date_label':
                            item['due_date'] ?? _dateRuleText(item) ?? '日期待确认',
                        'done': item['status'] == 'confirmed',
                      },
                    )
                    .toList();
              } catch (_) {
                return <Json>[];
              }
            }),
          ),
        );
      }
      if (mounted) {
        setState(() => items = values.expand((item) => item).toList());
      }
    } catch (_) {
      if (mounted) setState(() => notice = '履约事项暂时无法同步，请稍后刷新。');
    } finally {
      if (mounted) setState(() => loading = false);
    }
  }

  List<Json> _fromTask(Json task) {
    if (task['contract_type'] == 'lease') return [];
    final findings = (task['findings'] as List? ?? []).whereType<Json>();
    final decisions = task['decisions'] as Json? ?? {};
    return findings
        .where(
          (finding) => [
            'acceptance',
            'payment',
            'liability',
            'ip',
          ].contains(finding['domain']),
        )
        .map(
          (finding) => <String, dynamic>{
            'task_id': task['id'],
            'title': finding['title'] ?? '待确认合同事项',
            'domain': _domain(finding['domain']),
            'severity': finding['severity'],
            'done': decisions.containsKey(finding['id']),
            'date_label': '日期待从合同补充',
            'task': task,
          },
        )
        .toList();
  }

  String? _dateRuleText(Json item) {
    final rule = item['date_rule'];
    if (rule is! Json) return null;
    final text = rule['text'];
    return text is String && text.isNotEmpty ? text : null;
  }

  String _domain(dynamic value) => domainLabel(value);

  @override
  Widget build(BuildContext context) => Scaffold(
    backgroundColor: _workBg,
    appBar: AppBar(
      title: const Text('履约事项'),
      backgroundColor: _workBg,
      actions: [
        IconButton(
          onPressed: loading ? null : _load,
          icon: const Icon(Icons.refresh_rounded),
        ),
      ],
    ),
    body: RefreshIndicator(
      onRefresh: _load,
      child: ListView(
        physics: const AlwaysScrollableScrollPhysics(),
        padding: const EdgeInsets.fromLTRB(16, 8, 16, 28),
        children: [
          _summary(),
          if (notice != null) ...[
            const SizedBox(height: 12),
            _notice(notice!, _workGold),
          ],
          if (loading)
            const Padding(
              padding: EdgeInsets.all(28),
              child: Center(child: CircularProgressIndicator()),
            ),
          if (!loading && items.isEmpty) _empty(),
          if (!loading) ...items.map(_item),
          if (!loading && items.isNotEmpty) _calendar(),
        ],
      ),
    ),
  );

  Widget _summary() => Container(
    padding: const EdgeInsets.all(18),
    decoration: BoxDecoration(
      color: Colors.white,
      borderRadius: BorderRadius.circular(22),
    ),
    child: Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Text(
          '把合同里的时间和动作集中起来',
          style: TextStyle(fontSize: 19, fontWeight: FontWeight.w800),
        ),
        const SizedBox(height: 7),
        Text(
          widget.rows.any((row) => row['contract_type'] == 'lease')
              ? '履约事项来自合同约定及日期信息。租赁风险发现会单独展示，不作为日期待办。'
              : '履约事项来自已识别的验收、回款、违约责任和知识产权条款。具体日期需要人工确认。',
          style: const TextStyle(color: _workMuted, height: 1.5),
        ),
      ],
    ),
  );

  Widget _item(Json item) {
    final done = item['done'] == true;
    final overdue = item['status'] == 'overdue';
    final severity = item['severity'] == 'high'
        ? _workCoral
        : item['severity'] == 'medium'
        ? _workGold
        : _workGreen;
    final stateColor = overdue
        ? _workCoral
        : done
        ? _workGreen
        : severity;
    return Card(
      margin: const EdgeInsets.only(top: 10),
      color: Colors.white,
      shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(17)),
      child: InkWell(
        borderRadius: BorderRadius.circular(17),
        onTap: () => widget.onOpen(item['task_id'] as String),
        child: Padding(
          padding: const EdgeInsets.all(15),
          child: Row(
            children: [
              Icon(
                overdue
                    ? Icons.warning_amber_rounded
                    : done
                    ? Icons.check_circle_outline
                    : Icons.schedule_outlined,
                color: stateColor,
              ),
              const SizedBox(width: 12),
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(
                      item['title'] as String,
                      style: const TextStyle(fontWeight: FontWeight.w700),
                    ),
                    const SizedBox(height: 5),
                    Text(
                      '${item['domain']}  ·  ${item['date_label']}',
                      style: const TextStyle(color: _workMuted, fontSize: 12),
                    ),
                  ],
                ),
              ),
              Column(
                crossAxisAlignment: CrossAxisAlignment.end,
                children: [
                  Text(
                    overdue
                        ? '已逾期'
                        : done
                        ? '已确认'
                        : '待确认',
                    style: TextStyle(
                      color: stateColor,
                      fontSize: 12,
                      fontWeight: FontWeight.w700,
                    ),
                  ),
                  if (item['id'] != null && item['task'] is Json)
                    TextButton(
                      onPressed: () => _confirmDate(item),
                      child: Text(done ? '调整日期' : '确认日期'),
                    ),
                ],
              ),
            ],
          ),
        ),
      ),
    );
  }

  Future<void> _confirmDate(Json item) async {
    final task = item['task'] as Json?;
    final api = widget.api;
    final id = item['id']?.toString();
    if (api == null || task == null || id == null) return;
    final initial =
        DateTime.tryParse(item['due_date']?.toString() ?? '') ?? DateTime.now();
    final picked = await showDatePicker(
      context: context,
      firstDate: DateTime(2020),
      lastDate: DateTime(2100),
      initialDate: initial,
    );
    if (picked == null || !mounted) return;
    final dueDate =
        '${picked.year.toString().padLeft(4, '0')}-${picked.month.toString().padLeft(2, '0')}-${picked.day.toString().padLeft(2, '0')}';
    setState(() => loading = true);
    try {
      await api.updateObligation(task, id, dueDate: dueDate);
      await _load();
    } catch (_) {
      if (mounted) setState(() => notice = '履约日期保存失败，请重新查询后再试。');
    } finally {
      if (mounted) setState(() => loading = false);
    }
  }

  void _moveCalendar(int months) => setState(() {
    calendarMonth = DateTime(calendarMonth.year, calendarMonth.month + months);
  });

  void _showCurrentMonth() => setState(() {
    final now = DateTime.now();
    calendarMonth = DateTime(now.year, now.month);
  });

  Widget _calendar() {
    final first = DateTime(calendarMonth.year, calendarMonth.month, 1);
    final days = DateTime(calendarMonth.year, calendarMonth.month + 1, 0).day;
    final marked = <int>{
      for (final item in items)
        if (DateTime.tryParse(item['due_date']?.toString() ?? '')?.year ==
                calendarMonth.year &&
            DateTime.tryParse(item['due_date']?.toString() ?? '')?.month ==
                calendarMonth.month)
          DateTime.parse(item['due_date'].toString()).day,
    };
    final overdueDays = <int>{
      for (final item in items)
        if (item['status'] == 'overdue' &&
            DateTime.tryParse(item['due_date']?.toString() ?? '')?.year ==
                calendarMonth.year &&
            DateTime.tryParse(item['due_date']?.toString() ?? '')?.month ==
                calendarMonth.month)
          DateTime.parse(item['due_date'].toString()).day,
    };
    return Container(
      margin: const EdgeInsets.only(top: 12),
      padding: const EdgeInsets.all(16),
      decoration: BoxDecoration(
        color: Colors.white,
        borderRadius: BorderRadius.circular(20),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              const Expanded(
                child: Text(
                  '履约日历',
                  style: TextStyle(fontSize: 17, fontWeight: FontWeight.w800),
                ),
              ),
              IconButton(
                tooltip: '上月',
                onPressed: () => _moveCalendar(-1),
                icon: const Icon(Icons.chevron_left_rounded),
              ),
              Text('${calendarMonth.year}年${calendarMonth.month}月'),
              IconButton(
                tooltip: '下月',
                onPressed: () => _moveCalendar(1),
                icon: const Icon(Icons.chevron_right_rounded),
              ),
              IconButton(
                tooltip: '本月',
                onPressed: _showCurrentMonth,
                icon: const Icon(Icons.today_outlined),
              ),
            ],
          ),
          const SizedBox(height: 10),
          Row(
            mainAxisAlignment: MainAxisAlignment.spaceAround,
            children: ['一', '二', '三', '四', '五', '六', '日']
                .map(
                  (day) => SizedBox(width: 30, child: Center(child: Text(day))),
                )
                .toList(),
          ),
          const SizedBox(height: 6),
          GridView.builder(
            shrinkWrap: true,
            physics: const NeverScrollableScrollPhysics(),
            itemCount: first.weekday - 1 + days,
            gridDelegate: const SliverGridDelegateWithFixedCrossAxisCount(
              crossAxisCount: 7,
              childAspectRatio: 1.2,
            ),
            itemBuilder: (_, index) {
              final day = index - first.weekday + 2;
              if (day < 1 || day > days) return const SizedBox.shrink();
              final active = marked.contains(day);
              final overdue = overdueDays.contains(day);
              return Center(
                child: Container(
                  width: 28,
                  height: 28,
                  alignment: Alignment.center,
                  decoration: BoxDecoration(
                    color: overdue
                        ? _workCoral
                        : active
                        ? _workGreen
                        : Colors.transparent,
                    borderRadius: BorderRadius.circular(9),
                  ),
                  child: Text(
                    '$day',
                    style: TextStyle(
                      color: active || overdue ? Colors.white : _workInk,
                      fontWeight: active || overdue
                          ? FontWeight.w800
                          : FontWeight.w400,
                    ),
                  ),
                ),
              );
            },
          ),
          const SizedBox(height: 8),
          const Text(
            '未确认日期的事项会显示在下方，并保留为待确认状态。',
            style: TextStyle(color: _workMuted, fontSize: 12),
          ),
        ],
      ),
    );
  }

  Widget _empty() => Container(
    margin: const EdgeInsets.only(top: 12),
    padding: const EdgeInsets.all(28),
    decoration: BoxDecoration(
      color: Colors.white,
      borderRadius: BorderRadius.circular(22),
    ),
    child: const Column(
      children: [
        Icon(Icons.event_note_outlined, size: 42, color: _workGreen),
        SizedBox(height: 12),
        Text(
          '还没有履约事项',
          style: TextStyle(fontWeight: FontWeight.w800, fontSize: 17),
        ),
        SizedBox(height: 6),
        Text(
          '完成合同审查后，识别出的验收和回款事项会出现在这里。',
          textAlign: TextAlign.center,
          style: TextStyle(color: _workMuted),
        ),
      ],
    ),
  );

  Widget _notice(String value, Color color) => Container(
    padding: const EdgeInsets.all(13),
    decoration: BoxDecoration(
      color: color.withAlpha(25),
      borderRadius: BorderRadius.circular(14),
    ),
    child: Text(value, style: TextStyle(color: color)),
  );
}

class KnowledgePage extends StatelessWidget {
  const KnowledgePage({super.key});

  static const _templates = [
    ('验收条款', '把验收标准、期限、反馈方式和逾期后果写进同一条款。', '建议明确验收标准、验收期限和一次性反馈机制。'),
    ('付款条款', '把付款比例、付款节点、发票和逾期责任关联起来。', '建议约定付款日期，并将无争议部分的付款义务独立出来。'),
    ('知识产权条款', '区分既有工具、通用组件和本项目成果的权利范围。', '建议明确权利转移的付款、验收和交付前提。'),
    ('违约责任条款', '把责任范围、上限、直接损失和可归责条件分开描述。', '建议约定责任上限，并排除无法预见的间接损失。'),
  ];

  @override
  Widget build(BuildContext context) => Scaffold(
    backgroundColor: _workBg,
    appBar: AppBar(title: const Text('知识库'), backgroundColor: _workBg),
    body: ListView(
      padding: const EdgeInsets.fromLTRB(16, 8, 16, 28),
      children: [
        Container(
          padding: const EdgeInsets.all(18),
          decoration: BoxDecoration(
            borderRadius: BorderRadius.circular(22),
            gradient: const LinearGradient(
              colors: [Color(0xff004f4b), Color(0xff078a77)],
            ),
          ),
          child: const Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text(
                '团队条款库',
                style: TextStyle(color: Color(0xffbff1e4), fontSize: 13),
              ),
              SizedBox(height: 7),
              Text(
                '把审查经验沉淀成下一份合同可以复用的文字',
                style: TextStyle(
                  color: Colors.white,
                  fontSize: 19,
                  fontWeight: FontWeight.w800,
                ),
              ),
              SizedBox(height: 7),
              Text(
                '首期提供软件外包合同的常用条款和沟通建议。',
                style: TextStyle(color: Color(0xffd8f7ef)),
              ),
            ],
          ),
        ),
        const SizedBox(height: 18),
        const Text(
          '常用条款',
          style: TextStyle(fontSize: 19, fontWeight: FontWeight.w800),
        ),
        const SizedBox(height: 10),
        ..._templates.map(
          (template) => _card(context, template.$1, template.$2, template.$3),
        ),
      ],
    ),
  );

  Widget _card(
    BuildContext context,
    String title,
    String body,
    String suggestion,
  ) => Card(
    margin: const EdgeInsets.only(bottom: 10),
    color: Colors.white,
    shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(18)),
    child: ExpansionTile(
      leading: const Icon(Icons.menu_book_outlined, color: _workGreen),
      title: Text(title, style: const TextStyle(fontWeight: FontWeight.w800)),
      subtitle: Text(
        body,
        maxLines: 2,
        overflow: TextOverflow.ellipsis,
        style: const TextStyle(color: _workMuted, fontSize: 12),
      ),
      childrenPadding: const EdgeInsets.fromLTRB(16, 0, 16, 14),
      children: [
        Container(
          width: double.infinity,
          padding: const EdgeInsets.all(12),
          decoration: BoxDecoration(
            color: _workBg,
            borderRadius: BorderRadius.circular(12),
          ),
          child: Text(
            suggestion,
            style: const TextStyle(color: _workInk, height: 1.55),
          ),
        ),
        Align(
          alignment: Alignment.centerRight,
          child: TextButton.icon(
            onPressed: () async {
              await Clipboard.setData(ClipboardData(text: suggestion));
              if (context.mounted) {
                ScaffoldMessenger.of(context)
                    .showSnackBar(const SnackBar(content: Text('条款建议已复制')));
              }
            },
            icon: const Icon(Icons.copy_outlined),
            label: const Text('复制建议'),
          ),
        ),
      ],
    ),
  );
}

class AccountPage extends StatelessWidget {
  const AccountPage({
    super.key,
    required this.connected,
    required this.onConnect,
  });

  final bool connected;
  final VoidCallback onConnect;

  @override
  Widget build(BuildContext context) => Scaffold(
    backgroundColor: _workBg,
    appBar: AppBar(title: const Text('我的'), backgroundColor: _workBg),
    body: ListView(
      padding: const EdgeInsets.fromLTRB(16, 8, 16, 28),
      children: [
        Container(
          padding: const EdgeInsets.all(18),
          decoration: BoxDecoration(
            color: Colors.white,
            borderRadius: BorderRadius.circular(22),
          ),
          child: Row(
            children: [
              Container(
                width: 50,
                height: 50,
                decoration: BoxDecoration(
                  color: _workBg,
                  borderRadius: BorderRadius.circular(16),
                ),
                child: const Icon(
                  Icons.shield_outlined,
                  color: _workGreen,
                  size: 30,
                ),
              ),
              const SizedBox(width: 14),
              const Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(
                      '契盾 LexGuard',
                      style: TextStyle(
                        fontWeight: FontWeight.w900,
                        fontSize: 18,
                      ),
                    ),
                    SizedBox(height: 4),
                    Text(
                      '乙方软件外包合同工作台',
                      style: TextStyle(color: _workMuted, fontSize: 12),
                    ),
                  ],
                ),
              ),
            ],
          ),
        ),
        const SizedBox(height: 12),
        Card(
          color: Colors.white,
          shape: RoundedRectangleBorder(
            borderRadius: BorderRadius.circular(18),
          ),
          child: ListTile(
            leading: Icon(
              connected ? Icons.verified_user_outlined : Icons.link_outlined,
              color: _workGreen,
            ),
            title: Text(
              connected ? '审查服务已连接' : '尚未连接审查服务',
              style: const TextStyle(fontWeight: FontWeight.w700),
            ),
            subtitle: Text(
              connected ? '上传和任务查询可以正常使用' : '连接后可以继续上次的复核',
              style: const TextStyle(color: _workMuted),
            ),
            trailing: const Icon(Icons.chevron_right),
            onTap: onConnect,
          ),
        ),
        const SizedBox(height: 12),
        const _SettingCard(
          icon: Icons.security_outlined,
          title: '数据与隐私',
          body: '合同原文由受控后端处理，访问令牌仅保存在应用进程内存中。',
        ),
        const _SettingCard(
          icon: Icons.fact_check_outlined,
          title: '审查口径',
          body: '页面区分法律风险、商业风险和一般优化建议，所有建议都保留原文证据。',
        ),
        const _SettingCard(
          icon: Icons.info_outline,
          title: '关于 LexGuard',
          body: '当前版本重点覆盖软件开发外包合同的验收、回款、违约责任和知识产权。',
        ),
      ],
    ),
  );
}

class _SettingCard extends StatelessWidget {
  const _SettingCard({
    required this.icon,
    required this.title,
    required this.body,
  });

  final IconData icon;
  final String title;
  final String body;

  @override
  Widget build(BuildContext context) => Card(
    color: Colors.white,
    margin: const EdgeInsets.only(bottom: 10),
    shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(18)),
    child: ListTile(
      leading: Icon(icon, color: _workGreen),
      title: Text(title, style: const TextStyle(fontWeight: FontWeight.w700)),
      subtitle: Text(
        body,
        style: const TextStyle(color: _workMuted, height: 1.45),
      ),
    ),
  );
}

import 'dart:async';

import 'package:flutter/material.dart';

import 'api.dart';
import 'calendar_page.dart';
import 'domain_labels.dart';
import 'export_center.dart';
import 'files.dart';
import 'glass.dart';
import 'review.dart';
import 'version_comparison.dart';

class TaskPage extends StatefulWidget {
  const TaskPage({
    super.key,
    required this.api,
    required this.id,
    this.initialSection = 0,
    this.initialFindingId,
  });
  final ReviewApi api;
  final String id;
  final int initialSection;
  final String? initialFindingId;
  @override
  State<TaskPage> createState() => _TaskPageState();
}

class _TaskPageState extends State<TaskPage> {
  static const bg = Color(0xffeff6f3),
      ink = Color(0xff102f32),
      teal = Color(0xff006a60),
      muted = Color(0xff536d69);
  static const coral = Color(0xffb5483c), gold = Color(0xff906300);
  Json? task;
  Timer? _timer;
  bool busy = false, _polling = false;
  int _generation = 0;
  bool disconnected = false;
  String? error;
  String filter = '全部';
  int section = 0;
  List<Json> versionRows = [];
  List<Json> commentRows = [];
  List<Json> memberRows = [];
  List<Json> assignmentRows = [];
  List<Json> obligationRows = [];
  List<Json> auditRows = [];
  Json? workspace;
  bool _initialFindingOpened = false;
  Json? comparison;
  String? compareFrom, compareTo;
  Json? replyTarget;
  final commentEditor = TextEditingController();

  List<Json> get findings =>
      (task?['findings'] as List? ?? []).whereType<Json>().toList();
  List<Json> get clauses =>
      (task?['clauses'] as List? ?? []).whereType<Json>().toList();
  Json decisions() => task?['decisions'] as Json? ?? {};
  String s(dynamic v) => v is String ? v : '';
  bool get processing => ['queued', 'processing'].contains(task?['status']);
  bool get allDecided =>
      findings.every((f) => decisions().containsKey(f['id']));
  int get decidedCount =>
      findings.where((f) => decisions().containsKey(f['id'])).length;
  bool get _owner => ReviewAccess.role(workspace) == 'owner';
  bool get _assignmentsReady =>
      assignmentRows.every((a) => a['status'] == 'approved');
  bool get _canConfirm =>
      _owner &&
      allDecided &&
      _assignmentsReady &&
      workspace != null;

  @override
  void initState() {
    super.initState();
    section = widget.initialSection.clamp(0, 5);
    _load();
  }

  @override
  void dispose() {
    _stopPolling();
    commentEditor.dispose();
    super.dispose();
  }

  Future<void> _load() async {
    _stopPolling();
    final generation = ++_generation;
    setState(() {
      busy = true;
      error = null;
    });
    try {
      await _fetch(generation);
      await _fetchWorkspace(generation);
    } catch (e) {
      if (mounted && generation == _generation) {
        setState(() => error = e is ApiError ? e.message : '网络连接失败，请重试');
        _networkLost();
      }
    } finally {
      if (mounted && generation == _generation) {
        setState(() => busy = false);
        final findingId = widget.initialFindingId;
        if (!_initialFindingOpened && findingId != null) {
          _initialFindingOpened = true;
          final index = findings.indexWhere((f) => f['id'] == findingId);
          if (index >= 0) {
            WidgetsBinding.instance.addPostFrameCallback((_) {
              if (mounted) _review(index);
            });
          }
        }
      }
    }
  }

  Future<void> _fetchWorkspace(int generation) async {
    if (!mounted || generation != _generation || task == null) return;
    Future<T> safe<T>(Future<T> request, T fallback) async {
      try {
        return await request;
      } catch (_) {
        return fallback;
      }
    }

    final values = await Future.wait<dynamic>([
      safe(widget.api.versions(widget.id), <Json>[]),
      safe(widget.api.comments(widget.id), <Json>[]),
      safe<Json?>(widget.api.collaboration(widget.id), null),
      safe(widget.api.obligations(widget.id), <Json>[]),
      safe(widget.api.audit(widget.id), <Json>[]),
    ]);
    if (!mounted || generation != _generation) return;
    setState(() {
      versionRows = (values[0] as List).whereType<Json>().toList();
      _syncVersionSelection();
      commentRows = (values[1] as List).whereType<Json>().toList();
      final candidate = values[2] as Json?;
      final stale =
          candidate != null && !ReviewAccess.matches(candidate, task!);
      workspace = stale ? null : candidate;
      memberRows = (workspace?['members'] as List? ?? [])
          .whereType<Json>()
          .toList();
      assignmentRows = (workspace?['assignments'] as List? ?? [])
          .whereType<Json>()
          .toList();
      if (stale) error = '合同或决策版本已变化，请重新查询。';
      obligationRows = (values[3] as List).whereType<Json>().toList();
      auditRows = (values[4] as List).whereType<Json>().toList();
    });
  }

  Future<void> _fetch(int generation) async {
    final value = await widget.api.task(widget.id);
    if (!mounted || generation != _generation) return;
    setState(() {
      if (task?['version'] != value['version'] ||
          task?['decision_version'] != value['decision_version']) {
        workspace = null;
        memberRows = [];
        assignmentRows = [];
      }
      task = value;
      disconnected = false;
    });
    if (['queued', 'processing'].contains(value['status'])) {
      _startPolling();
    } else {
      _stopPolling();
    }
  }

  void _networkLost() {
    disconnected = true;
    _stopPolling();
  }

  void _startPolling() {
    if (_polling) return;
    _polling = true;
    final generation = _generation;
    void schedule() {
      if (!mounted || !_polling || generation != _generation) return;
      _timer = Timer(const Duration(seconds: 2), () async {
        if (!mounted || generation != _generation || !_polling) return;
        try {
          final value = await widget.api.task(widget.id);
          if (!mounted || generation != _generation) return;
          setState(() {
            if (task?['version'] != value['version'] ||
                task?['decision_version'] != value['decision_version']) {
              workspace = null;
              memberRows = [];
              assignmentRows = [];
            }
            task = value;
            disconnected = false;
            error = null;
          });
          if (!processing) {
            _stopPolling();
            await _fetchWorkspace(generation);
          } else {
            schedule();
          }
        } catch (e) {
          if (mounted && generation == _generation) {
            setState(() {
              error = e is ApiError ? e.message : '连接中断，请恢复连接后查询任务';
              disconnected = true;
            });
            _stopPolling();
          }
        }
      });
    }

    schedule();
  }

  void _stopPolling() {
    _timer?.cancel();
    _timer = null;
    _polling = false;
  }

  Future<void> _restore() async {
    await _run(() async {
      await widget.api.restore(widget.id);
      await _loadAfterAction();
    });
  }

  Future<void> _retry() async {
    if (task == null) {
      return;
    }
    await _run(() async {
      await widget.api.retry(task!);
      await _loadAfterAction();
    });
  }

  Future<void> _loadAfterAction() async {
    final generation = _generation;
    try {
      await _fetch(generation);
      await _fetchWorkspace(generation);
    } catch (e) {
      if (mounted) {
        setState(() => error = e is ApiError ? e.message : '操作已提交，查询状态失败');
        _networkLost();
      }
    }
  }

  Future<void> _uploadVersion() async {
    if (task == null || busy || disconnected || processing) return;
    await _run(() async {
      final bytes = await pickDocx();
      if (bytes == null || !mounted) return;
      await widget.api.uploadVersion(task!, bytes);
      comparison = null;
      compareFrom = compareTo = null;
      await _loadAfterAction();
    });
  }

  void _syncVersionSelection() {
    final ids = versionRows
        .map((row) => s(row['version']))
        .where((id) => id.isNotEmpty)
        .toSet()
        .toList();
    if (ids.length < 2) {
      compareFrom = compareTo = null;
      comparison = null;
      return;
    }
    if (!ids.contains(compareFrom) ||
        !ids.contains(compareTo) ||
        compareFrom == compareTo) {
      compareFrom = ids[1];
      compareTo = ids[0];
      comparison = null;
    }
  }

  void _selectVersion(bool isFrom, String? id) {
    if (id == null || busy) return;
    setState(() {
      if (isFrom) {
        if (id == compareTo) compareTo = compareFrom;
        compareFrom = id;
      } else {
        if (id == compareFrom) compareFrom = compareTo;
        compareTo = id;
      }
      comparison = null;
    });
  }

  Future<void> _compareSelected() async {
    final from = compareFrom;
    final to = compareTo;
    if (task == null ||
        busy ||
        disconnected ||
        from == null ||
        to == null ||
        from == to) {
      return;
    }
    await _run(() async {
      final result = await widget.api.compareVersions(widget.id, from, to);
      if (mounted && compareFrom == from && compareTo == to) {
        setState(() => comparison = result);
      }
    });
  }

  Future<void> _exportComparison() async {
    final from = compareFrom;
    final to = compareTo;
    if (busy || disconnected || from == null || to == null || from == to) {
      return;
    }
    await _run(() async {
      final bytes = await widget.api.exportVersionComparison(
        widget.id,
        from,
        to,
      );
      final saved = await saveDocx(
        bytes,
        'lexguard-${widget.id}-versions-${from.length > 8 ? from.substring(0, 8) : from}-${to.length > 8 ? to.substring(0, 8) : to}.docx',
      );
      if (mounted) {
        ScaffoldMessenger.of(
          context,
        ).showSnackBar(SnackBar(content: Text(saved ? '版本修订稿已保存' : '已取消保存')));
      }
    });
  }

  Future<void> _addMember() async {
    if (task == null || busy || disconnected) return;
    final member = TextEditingController();
    var role = 'reviewer';
    final result = await showDialog<bool>(
      context: context,
      builder: (dialogContext) => StatefulBuilder(
        builder: (dialogContext, update) => AlertDialog(
          title: const Text('添加合同成员'),
          content: Column(
            mainAxisSize: MainAxisSize.min,
            children: [
              TextField(
                controller: member,
                autofocus: true,
                keyboardType: TextInputType.emailAddress,
                decoration: const InputDecoration(labelText: '团队成员邮箱'),
              ),
              const SizedBox(height: 10),
              DropdownButtonFormField<String>(
                initialValue: role,
                decoration: const InputDecoration(labelText: '角色'),
                items: const [
                  DropdownMenuItem(value: 'reviewer', child: Text('复核人')),
                ],
                onChanged: (value) => update(() => role = value ?? role),
              ),
            ],
          ),
          actions: [
            TextButton(
              onPressed: () => Navigator.pop(dialogContext, false),
              child: const Text('取消'),
            ),
            FilledButton(
              onPressed: () =>
                  Navigator.pop(dialogContext, member.text.trim().isNotEmpty),
              child: const Text('添加'),
            ),
          ],
        ),
      ),
    );
    final value = member.text.trim();
    member.dispose();
    if (result != true || value.isEmpty || !mounted) return;
    await _run(() async {
      await widget.api.addMember(task!, value, role);
      await _fetchWorkspace(_generation);
    });
  }

  Future<void> _removeMember(Json member) async {
    if (task == null || busy || disconnected) return;
    final name = s(member['member']);
    final confirmed =
        await showDialog<bool>(
          context: context,
          builder: (dialogContext) => AlertDialog(
            title: const Text('移除合同成员？'),
            content: Text('移除 ${member['nickname'] ?? name} 后，该成员将无法继续访问当前合同。'),
            actions: [
              TextButton(
                onPressed: () => Navigator.pop(dialogContext, false),
                child: const Text('取消'),
              ),
              FilledButton(
                onPressed: () => Navigator.pop(dialogContext, true),
                child: const Text('移除'),
              ),
            ],
          ),
        ) ??
        false;
    if (!confirmed || !mounted) return;
    await _run(() async {
      await widget.api.removeMember(task!, name);
      await _fetchWorkspace(_generation);
    });
  }

  Future<void> _updateAssignment(
    String findingId,
    String assignee,
    String status,
  ) async {
    if (task == null || busy || disconnected) return;
    await _run(() async {
      await widget.api.updateAssignment(task!, findingId, assignee, status);
      await _loadAfterAction();
    });
  }

  Future<void> _confirmObligation(Json obligation) async {
    if (task == null || busy || disconnected) return;
    final current =
        DateTime.tryParse(s(obligation['due_date'])) ?? DateTime.now();
    final picked = await showDatePicker(
      context: context,
      firstDate: DateTime(2020),
      lastDate: DateTime(2100),
      initialDate: current,
    );
    if (picked == null || !mounted) return;
    final dueDate =
        '${picked.year.toString().padLeft(4, '0')}-${picked.month.toString().padLeft(2, '0')}-${picked.day.toString().padLeft(2, '0')}';
    await _run(() async {
      await widget.api.updateObligation(
        task!,
        s(obligation['id']),
        dueDate: dueDate,
      );
      await _fetchWorkspace(_generation);
    });
  }

  Future<void> _addComment() async {
    if (task == null ||
        busy ||
        disconnected ||
        commentEditor.text.trim().isEmpty) {
      return;
    }
    final text = commentEditor.text.trim();
    await _run(() async {
      await widget.api.addComment(
        task!,
        text,
        parentId: replyTarget == null ? null : s(replyTarget!['id']),
      );
      commentEditor.clear();
      replyTarget = null;
      await _fetchWorkspace(_generation);
    });
  }

  Future<void> _run(Future<void> Function() action) async {
    if (busy) return;
    setState(() {
      busy = true;
      error = null;
    });
    try {
      await action();
      if (mounted) setState(() {});
    } catch (e) {
      if (mounted) {
        setState(() {
          error = e is ApiError ? e.message : '操作失败，请重新查询';
          if (e is! ApiError || e.status == 0 || e.status == 409) {
            workspace = null;
            _networkLost();
          }
        });
      }
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  Future<void> _review(int index) async {
    if (task == null || disconnected || busy) return;
    await Navigator.push(
      context,
      MaterialPageRoute(
        builder: (_) => ReviewPage(
          api: widget.api,
          task: task!,
          index: index,
          workspace: workspace ?? <String, dynamic>{},
        ),
      ),
    );
    await _load();
  }

  Future<void> _confirm() async {
    if (task == null ||
        !_canConfirm ||
        disconnected ||
        task?['mapping_available'] == false ||
        busy) {
      return;
    }
    final ok =
        await showDialog<bool>(
          context: context,
          builder: (c) => AlertDialog(
            title: const Text('确认全部决定？'),
            content: const Text('确认后将锁定人工决定。未核实、跳过或依据不足的项目会列入未决事项。'),
            actions: [
              TextButton(
                onPressed: () => Navigator.pop(c, false),
                child: const Text('返回复核'),
              ),
              FilledButton(
                onPressed: () => Navigator.pop(c, true),
                child: const Text('确认'),
              ),
            ],
          ),
        ) ??
        false;
    if (ok) {
      await _run(() async {
        await widget.api.confirm(task!);
        await _loadAfterAction();
      });
    }
  }

  Future<void> _export() async {
    if (task == null ||
        !_owner ||
        task?['status'] != 'confirmed' ||
        disconnected ||
        task?['mapping_available'] == false ||
        busy) {
      return;
    }
    await _run(() async {
      final bytes = await widget.api.export(task!);
      final saved = await saveDocx(bytes, 'lexguard-${widget.id}.docx');
      if (mounted) {
        ScaffoldMessenger.of(context)
            .showSnackBar(SnackBar(content: Text(saved ? '对照稿已保存' : '已取消保存')));
      }
    });
  }

  String _level(Json f) =>
      {'high': '高风险', 'medium': '中风险', 'low': '低风险'}[f['severity']] ?? '风险';
  Color _color(Json f) => f['severity'] == 'high'
      ? coral
      : f['severity'] == 'medium'
      ? gold
      : teal;
  String _domain(Json f) => domainLabel(f['domain']);
  String _step(Json t) {
    final value = s(t['step']).isEmpty ? s(t['status']) : s(t['step']);
    return {
          'queued': '排队中',
          'processing': '处理中',
          'scanning': '规则扫描',
          'analyzing': '条款分析',
          'verifying': '证据核验',
          'review': '待人工复核',
          'confirmed': '已确认',
          'failed': '审查失败',
        }[value] ??
        value;
  }

  bool _pending(Json f) {
    final d = decisions()[f['id']];
    return f['verified'] != true ||
        (f['issues'] as List? ?? []).isNotEmpty ||
        (d is Json && (d['issue'] != null || d['action'] == 'skip'));
  }

  bool _matches(Json f) {
    if (filter == '待核实') return _pending(f);
    if (filter == '未处理') return !decisions().containsKey(f['id']);
    return filter == '全部' || _level(f) == filter || _domain(f) == filter;
  }

  Widget _detailSections() => SingleChildScrollView(
    scrollDirection: Axis.horizontal,
    child: Row(
      children: ['风险', '条款', '版本', '协作', '履约', '记录']
          .asMap()
          .entries
          .map(
            (entry) => Padding(
              padding: const EdgeInsets.only(right: 8),
              child: ChoiceChip(
                label: Text(entry.value),
                selected: section == entry.key,
                onSelected: (_) => setState(() => section = entry.key),
              ),
            ),
          )
          .toList(),
    ),
  );

  List<Widget> _versionSection(Json t) {
    final version = s(t['version']);
    final current = versionRows
        .where((row) => row['version'] == version)
        .firstOrNull;
    final created = s(current?['created_at'] ?? t['created_at']);
    final canCompare =
        !busy && !disconnected && compareFrom != null && compareTo != null;
    return [
      if (compareFrom != null && compareTo != null)
        _panel(
          '版本对比',
          Column(
            children: [
              VersionSelector(
                rows: versionRows,
                from: compareFrom,
                to: compareTo,
                enabled: canCompare,
                onSelect: _selectVersion,
              ),
              const SizedBox(height: 16),
              GlassButton(
                label: '比较所选版本',
                icon: Icons.compare_arrows_outlined,
                busy: busy,
                onPressed: canCompare ? _compareSelected : null,
              ),
              const SizedBox(height: 8),
              GlassButton(
                label: '导出版本修订稿',
                icon: Icons.download_outlined,
                primary: false,
                busy: busy,
                onPressed: canCompare ? _exportComparison : null,
              ),
              if (comparison != null) VersionComparison(value: comparison!),
            ],
          ),
        ),
      _panel(
        '当前版本',
        Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(
              version.isEmpty ? '版本 待同步' : versionTitle(current ?? t),
              style: const TextStyle(fontSize: 18, fontWeight: FontWeight.w700),
            ),
            const SizedBox(height: 8),
            Text(
              created.isEmpty ? '创建时间待同步' : '创建时间 · $created',
              style: const TextStyle(color: muted),
            ),
            const SizedBox(height: 8),
            Text(
              '审查结果与合同版本绑定。重新导入新文件后，应生成新的版本并重新核验已有决定。',
              style: const TextStyle(color: muted, height: 1.5),
            ),
            if (t['status'] != 'confirmed') ...[
              const SizedBox(height: 12),
              GlassButton(
                label: '导入新版本',
                icon: Icons.upload_file_outlined,
                primary: false,
                busy: busy,
                onPressed: busy || disconnected || processing
                    ? null
                    : _uploadVersion,
              ),
            ],
          ],
        ),
      ),
      if (versionRows.isNotEmpty)
        _panel(
          '版本历史',
          Column(
            children: [
              ...versionRows.map(
                (row) => ListTile(
                  contentPadding: EdgeInsets.zero,
                  leading: Icon(
                    row['version']?.toString() == version
                        ? Icons.radio_button_checked
                        : Icons.history_outlined,
                    color: teal,
                  ),
                  title: Text(
                    versionTitle(row),
                    style: const TextStyle(fontWeight: FontWeight.w700),
                  ),
                  subtitle: Text(
                    '${_step(row)} · ${row['created_at'] ?? '时间待同步'}',
                    style: const TextStyle(color: muted, fontSize: 12),
                  ),
                  trailing: row['summary'] is Json
                      ? Text(
                          _versionSummary(row['summary'] as Json),
                          style: const TextStyle(color: muted, fontSize: 11),
                        )
                      : null,
                ),
              ),
            ],
          ),
        ),
      _panel(
        '版本检查点',
        Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            _timelineRow(Icons.upload_file_outlined, '文档已导入', 'DOCX 解析结果已保存'),
            _timelineRow(
              Icons.fact_check_outlined,
              '审查已完成',
              '${findings.length} 条审查项 · ${_step(t)}',
            ),
            _timelineRow(
              Icons.lock_outline,
              '决定版本',
              '当前为 ${t['decision_version'] ?? 0}，用于防止旧页面覆盖新决定',
            ),
          ],
        ),
      ),
    ];
  }

  List<Widget> _clauseSection() {
    if (clauses.isEmpty) {
      return [
        _panel(
          '合同条款',
          const Text(
            '当前任务没有可展示的正文条款，可能是文档解析未完成。',
            style: TextStyle(color: muted),
          ),
        ),
      ];
    }
    final findingCounts = <String, int>{};
    for (final finding in findings) {
      final clauseId = s(finding['clause_id']);
      if (clauseId.isNotEmpty) {
        findingCounts[clauseId] = (findingCounts[clauseId] ?? 0) + 1;
      }
    }
    return [
      _panel(
        '合同条款',
        Column(
          children: clauses.map((clause) {
            final id = s(clause['id']);
            final count = findingCounts[id] ?? 0;
            return Container(
              width: double.infinity,
              margin: const EdgeInsets.only(bottom: 10),
              padding: const EdgeInsets.all(12),
              decoration: BoxDecoration(
                color: const Color(0xfff5faf7),
                borderRadius: BorderRadius.circular(13),
              ),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Row(
                    children: [
                      Expanded(
                        child: Text(
                          s(clause['anchor']).isEmpty
                              ? '未命名条款'
                              : s(clause['anchor']),
                          style: const TextStyle(
                            color: teal,
                            fontWeight: FontWeight.w700,
                          ),
                        ),
                      ),
                      Text(
                        count == 0 ? '未发现风险' : '$count 条审查项',
                        style: TextStyle(
                          color: count == 0 ? muted : gold,
                          fontSize: 12,
                          fontWeight: FontWeight.w700,
                        ),
                      ),
                    ],
                  ),
                  const SizedBox(height: 7),
                  Text(s(clause['text']), style: const TextStyle(height: 1.5)),
                ],
              ),
            );
          }).toList(),
        ),
      ),
    ];
  }

  String _versionSummary(Json value) {
    final changed = value['changed'] ?? 0;
    final added = value['added'] ?? 0;
    final removed = value['removed'] ?? 0;
    return '改 $changed · 增 $added · 删 $removed';
  }

  List<Widget> _collaborationSection(Json t) {
    final role = ReviewAccess.role(workspace);
    final me = s(workspace?['my_id']);
    final editable = t['status'] == 'review' && !busy && !disconnected;
    final assigned = <String, Json>{
      for (final row in assignmentRows) s(row['finding_id']): row,
    };
    final activeMembers = memberRows
        .where((row) => s(row['status']).isEmpty || row['status'] == 'active')
        .toList();
    final assignable = activeMembers
        .where((m) => m['role'] == 'owner' || m['role'] == 'reviewer')
        .toList();
    final names = {
      for (final m in activeMembers)
        s(m['member']): s(m['nickname'] ?? m['member']),
    };
    return [
      _panel(
        '协作复核',
        Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(
              t['status'] == 'confirmed' ? '已确认' : '协作复核中',
              style: const TextStyle(fontWeight: FontWeight.w700),
            ),
            const SizedBox(height: 10),
            if (activeMembers.length <= 1)
              const Text(
                '请先在“我的”里邀请对方加入团队，再单独授予这份合同的访问权限。',
                style: TextStyle(color: muted),
              ),
            ...activeMembers.map(
              (member) => ListTile(
                contentPadding: EdgeInsets.zero,
                leading: const Icon(Icons.person_outline, color: teal),
                title: Text(s(member['nickname'] ?? member['member'])),
                subtitle: Text(
                  member['role'] == 'owner' ? '所有者' : '复核人',
                  style: const TextStyle(color: muted),
                ),
                trailing: !_owner || !editable || member['role'] == 'owner'
                    ? null
                    : IconButton(
                        tooltip: '移除成员',
                        onPressed: () => _removeMember(member),
                        icon: const Icon(Icons.person_remove_outlined),
                      ),
              ),
            ),
            if (_owner && editable)
              GlassButton(
                label: '添加成员',
                icon: Icons.person_add_alt_outlined,
                primary: false,
                busy: busy,
                onPressed: _addMember,
              ),
          ],
        ),
      ),
      _panel(
        '条款指派',
        Column(
          children: findings.map((finding) {
            final findingId = s(finding['id']);
            final current = assigned[findingId];
            final assignee = s(current?['assignee']);
            final assignmentStatus = s(current?['status']);
            final label =
                {
                  'open': '待处理',
                  'in_review': '处理中',
                  'approved': '已处理',
                  'changes_requested': '需重办',
                }[assignmentStatus] ??
                '尚未指派';
            return Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  s(finding['title']),
                  style: const TextStyle(fontWeight: FontWeight.w700),
                ),
                Text(
                  assignee.isEmpty
                      ? label
                      : '${names[assignee] ?? assignee} · $label',
                  style: const TextStyle(color: muted),
                ),
                if (editable && role == 'owner' && assignable.isNotEmpty)
                  DropdownButton<String>(
                    value: assignable.any((m) => m['member'] == assignee)
                        ? assignee
                        : null,
                    hint: const Text('指派复核人'),
                    isExpanded: true,
                    items: assignable
                        .map(
                          (m) => DropdownMenuItem(
                            value: s(m['member']),
                            child: Text(
                              s(m['nickname'] ?? m['member']),
                              overflow: TextOverflow.ellipsis,
                            ),
                          ),
                        )
                        .toList(),
                    onChanged: (value) {
                      if (value != null && value != assignee) {
                        _updateAssignment(findingId, value, 'open');
                      }
                    },
                  ),
                if (editable &&
                    role == 'owner' &&
                    assignee.isNotEmpty &&
                    assignmentStatus == 'approved')
                  TextButton(
                    onPressed: () => _updateAssignment(
                      findingId,
                      assignee,
                      'changes_requested',
                    ),
                    child: const Text('要求重办'),
                  ),
                if (editable &&
                    role == 'reviewer' &&
                    me.isNotEmpty &&
                    (assignee.isEmpty || assignee == me) &&
                    (assignee.isNotEmpty ||
                        !decisions().containsKey(findingId)) &&
                    assignmentStatus != 'in_review' &&
                    assignmentStatus != 'approved')
                  TextButton(
                    onPressed: () =>
                        _updateAssignment(findingId, me, 'in_review'),
                    child: Text(assignee.isEmpty ? '认领并开始处理' : '开始处理'),
                  ),
                if (ReviewAccess.canDecide(workspace, findingId))
                  TextButton(
                    onPressed: busy || disconnected
                        ? null
                        : () => _review(
                            findings.indexWhere((f) => f['id'] == findingId),
                          ),
                    child: const Text('查看复核项'),
                  ),
                const Divider(),
              ],
            );
          }).toList(),
        ),
      ),
    ];
  }

  List<Widget> _obligationSection(Json t) {
    final lease = task?['contract_type'] == 'lease';
    final obligations = findings
        .where(
          (f) =>
              (lease
                      ? [
                          'rent',
                          'deposit',
                          'lease_liability',
                          'housing',
                          'privacy',
                          'lease_term',
                        ]
                      : ['acceptance', 'payment', 'liability', 'ip'])
                  .contains(f['domain']),
        )
        .toList();
    final stored = obligationRows;
    final calendar = widget.api is CalendarApi
        ? widget.api as CalendarApi
        : null;
    return [
      _notice('请核对计划日期。完成履约时请记录实际日期。', gold),
      if (calendar != null && _owner && !busy && !disconnected)
        TextButton.icon(
          onPressed: () async {
            final saved = await showCalendarEditor(
              context,
              calendar,
              taskId: widget.id,
            );
            if (saved && mounted) await _loadAfterAction();
          },
          icon: const Icon(Icons.add),
          label: const Text('新增履约事项'),
        ),
      if (stored.isNotEmpty)
        _panel(
          '履约日历事项',
          Column(
            children: stored.map((obligation) {
              final status = s(obligation['status']);
              final dueDate = s(obligation['due_date']);
              final confirmed = status == 'confirmed' && dueDate.isNotEmpty;
              final overdue = status == 'overdue';
              if (calendar != null) {
                return ListTile(
                  contentPadding: EdgeInsets.zero,
                  title: Text(s(obligation['title'])),
                  subtitle: Text(
                    '${domainLabel(obligation['domain'])} · ${dueDate.isNotEmpty ? dueDate : '日期待确认'} · '
                    '${status == 'completed'
                        ? '已完成'
                        : overdue
                        ? '已逾期'
                        : confirmed
                        ? '日期已确认'
                        : '待确认'}',
                  ),
                  trailing: const Icon(Icons.chevron_right),
                  onTap: busy || disconnected
                      ? null
                      : () async {
                          final changed = await showCalendarItem(
                            context,
                            calendar,
                            obligation,
                          );
                          if (changed && mounted) await _loadAfterAction();
                        },
                );
              }
              return ListTile(
                contentPadding: EdgeInsets.zero,
                leading: Icon(
                  overdue
                      ? Icons.warning_amber_rounded
                      : confirmed
                      ? Icons.event_available_outlined
                      : Icons.event_outlined,
                  color: overdue
                      ? coral
                      : confirmed
                      ? teal
                      : gold,
                ),
                title: Text(s(obligation['title'])),
                subtitle: Text(
                  '${domainLabel(obligation['domain'])} · ${dueDate.isNotEmpty ? dueDate : (obligation['date_rule'] as Json?)?['text'] ?? '日期待确认'}',
                  style: const TextStyle(color: muted),
                ),
                trailing: TextButton(
                  onPressed: busy || disconnected
                      ? null
                      : () => _confirmObligation(obligation),
                  child: Text(
                    overdue
                        ? '已逾期 · 调整'
                        : confirmed
                        ? '调整日期'
                        : '确认日期',
                  ),
                ),
              );
            }).toList(),
          ),
        )
      else if (lease || obligations.isEmpty)
        _panel(
          '履约事项',
          Text(
            lease
                ? '暂未提取到需要确认日期的履约事项。风险发现保留在风险页，不会自动作为日期待办。'
                : '当前合同没有识别出需要人工确认日期的履约事项。',
            style: const TextStyle(color: muted),
          ),
        )
      else
        _panel(
          '履约事项',
          Column(
            children: obligations.map((f) {
              final decided = decisions().containsKey(f['id']);
              return ListTile(
                contentPadding: EdgeInsets.zero,
                leading: Icon(
                  decided
                      ? Icons.check_circle_outline
                      : Icons.schedule_outlined,
                  color: decided ? teal : _color(f),
                ),
                title: Text(
                  s(f['title']),
                  style: const TextStyle(fontWeight: FontWeight.w700),
                ),
                subtitle: Text(
                  '${_domain(f)} · 日期待确认',
                  style: const TextStyle(color: muted),
                ),
                trailing: Text(
                  decided ? '已处理' : '待确认',
                  style: TextStyle(
                    color: decided ? teal : _color(f),
                    fontSize: 12,
                    fontWeight: FontWeight.w700,
                  ),
                ),
              );
            }).toList(),
          ),
        ),
    ];
  }

  List<Widget> _recordSection(Json t) => [
    _panel(
      '操作记录',
      Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          _timelineRow(Icons.description_outlined, '合同导入', '原文已完成受控解析'),
          _timelineRow(
            Icons.search_outlined,
            '审查运行',
            '${_step(t)} · ${t['mode'] == 'dual' ? '双路模型审查' : '规则审查'}',
          ),
          _timelineRow(
            Icons.fact_check_outlined,
            '人工决定',
            '已保存 $decidedCount 条决定 · 决定版本 ${t['decision_version'] ?? 0}',
          ),
          _timelineRow(
            t['status'] == 'confirmed'
                ? Icons.verified_outlined
                : Icons.pending_outlined,
            '当前状态',
            _step(t),
          ),
        ],
      ),
    ),
    _panel(
      '团队备注',
      Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          if (commentRows.isEmpty)
            const Text(
              '还没有备注。可以记录谈判重点、待确认事项或内部处理意见。',
              style: TextStyle(color: muted, height: 1.5),
            ),
          ...commentRows.map(_commentRow),
          if (t['status'] != 'confirmed') ...[
            const SizedBox(height: 10),
            TextField(
              controller: commentEditor,
              maxLength: 4000,
              maxLines: 3,
              decoration: const InputDecoration(
                hintText: '写一条团队备注',
                border: OutlineInputBorder(),
              ),
            ),
            if (replyTarget != null)
              Align(
                alignment: Alignment.centerLeft,
                child: TextButton(
                  onPressed: () => setState(() => replyTarget = null),
                  child: Text('正在回复 ${s(replyTarget!['author'])}，取消回复'),
                ),
              ),
            const SizedBox(height: 8),
            GlassButton(
              label: '保存备注',
              icon: Icons.save_outlined,
              busy: busy,
              onPressed: busy || disconnected ? null : _addComment,
            ),
          ],
        ],
      ),
    ),
    _panel(
      '协作审计',
      auditRows.isEmpty
          ? const Text('当前版本还没有协作操作记录。', style: TextStyle(color: muted))
          : Column(
              children: auditRows.take(12).map((event) {
                final action = switch (s(event['action'])) {
                  'risk_report_exported' => '导出风险审查报告',
                  'calendar_exported' => '导出履约待办清单',
                  'tracked_docx_exported' => '导出 Word 原生修订稿',
                  'docx_exported' => '导出修订对照稿',
                  'decision_saved' => '保存复核决定',
                  'member_added' => '添加成员',
                  'member_removed' => '移除成员',
                  'assignment_updated' => '更新条款指派',
                  'comment_added' => '新增团队备注',
                  _ => s(event['action']),
                };
                return _timelineRow(
                  Icons.history_outlined,
                  action,
                  '${s(event['actor'])} · ${s(event['created_at'])}',
                );
              }).toList(),
            ),
    ),
  ];

  Widget _commentRow(Json comment) {
    final nested = s(comment['parent_id']).isNotEmpty;
    return Container(
      width: double.infinity,
      margin: EdgeInsets.only(bottom: 9, left: nested ? 24 : 0),
      padding: const EdgeInsets.all(11),
      decoration: BoxDecoration(
        color: const Color(0xfff5faf7),
        borderRadius: BorderRadius.circular(12),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(
            '${s(comment['author']).isEmpty ? '团队成员' : s(comment['author'])} · ${comment['created_at'] ?? '刚刚'}',
            style: const TextStyle(color: muted, fontSize: 11),
          ),
          if (nested)
            const Padding(
              padding: EdgeInsets.only(top: 3),
              child: Text('线程回复', style: TextStyle(color: teal, fontSize: 11)),
            ),
          const SizedBox(height: 5),
          Text(s(comment['text']), style: const TextStyle(height: 1.5)),
          if (task?['status'] != 'confirmed')
            Align(
              alignment: Alignment.centerRight,
              child: TextButton(
                onPressed: busy || disconnected
                    ? null
                    : () => setState(() => replyTarget = comment),
                child: const Text('回复'),
              ),
            ),
        ],
      ),
    );
  }

  Widget _panel(String title, Widget child) => Container(
    width: double.infinity,
    margin: const EdgeInsets.only(top: 10),
    padding: const EdgeInsets.all(16),
    decoration: BoxDecoration(
      color: Colors.white,
      borderRadius: BorderRadius.circular(18),
      border: Border.all(color: const Color(0xffdce9e4)),
    ),
    child: Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Text(
          title,
          style: const TextStyle(
            color: ink,
            fontSize: 18,
            fontWeight: FontWeight.w700,
          ),
        ),
        const SizedBox(height: 10),
        child,
      ],
    ),
  );

  Widget _timelineRow(IconData icon, String title, String detail) => Padding(
    padding: const EdgeInsets.only(bottom: 12),
    child: Row(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Icon(icon, size: 20, color: teal),
        const SizedBox(width: 10),
        Expanded(
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text(title, style: const TextStyle(fontWeight: FontWeight.w700)),
              const SizedBox(height: 3),
              Text(detail, style: const TextStyle(color: muted, fontSize: 13)),
            ],
          ),
        ),
      ],
    ),
  );

  @override
  Widget build(BuildContext context) {
    final t = task;
    return Scaffold(
      backgroundColor: bg,
      appBar: AppBar(
        backgroundColor: bg,
        foregroundColor: ink,
        title: const Text('任务详情'),
        actions: [
          if (t != null &&
              widget.api is ExportApi &&
              (t['status'] == 'review' || t['status'] == 'confirmed'))
            TextButton.icon(
              icon: const Icon(Icons.ios_share, size: 18),
              label: const Text('导出中心'),
              onPressed: busy || disconnected
                  ? null
                  : () async {
                      await Navigator.push(
                        context,
                        MaterialPageRoute(
                          builder: (_) => ExportCenter(
                            api: widget.api,
                            task: t,
                            owner: _owner,
                            versions: versionRows,
                            from: compareFrom,
                            to: compareTo,
                          ),
                        ),
                      );
                      if (mounted) await _loadAfterAction();
                    },
            ),
        ],
      ),
      body: SafeArea(
        child: busy && t == null
            ? const Center(child: CircularProgressIndicator())
            : RefreshIndicator(
                onRefresh: _load,
                child: ListView(
                  padding: const EdgeInsets.fromLTRB(16, 8, 16, 28),
                  children: [
                    if (error != null) _notice(error!, coral),
                    if (disconnected && t == null)
                      GlassButton(
                        label: '重新加载',
                        icon: Icons.refresh,
                        primary: false,
                        busy: busy,
                        onPressed: busy ? null : _load,
                      ),
                    if (t == null) ...[
                      const SizedBox(height: 80),
                      Center(child: Text('无法加载任务')),
                    ] else
                      ..._content(t),
                  ],
                ),
              ),
      ),
    );
  }

  List<Widget> _content(Json t) {
    final status = s(t['status']);
    final pct = status == 'confirmed'
        ? 1.0
        : status == 'review'
        ? (findings.isEmpty ? 1.0 : decidedCount / findings.length)
        : null;
    final unresolved = findings.where(_pending).length;
    final visible = findings
        .asMap()
        .entries
        .where((e) => _matches(e.value))
        .toList();
    return [
      Text(
        t['title'] as String? ?? '合同审查任务',
        style: const TextStyle(
          color: ink,
          fontSize: 21,
          fontWeight: FontWeight.w700,
        ),
      ),
      const SizedBox(height: 6),
      Text(
        '编号 ${s(t['id']).length > 8 ? s(t['id']).substring(0, 8) : s(t['id'])} · ${_step(t)}',
        style: const TextStyle(color: Color(0xff526b69)),
      ),
      const SizedBox(height: 5),
      Text(
        '${t['contract_type'] == 'lease'
            ? '房屋租赁合同'
            : t['contract_type'] == 'software'
            ? '软件开发合同'
            : '合同类型待确认'} · ${t['perspective'] == 'tenant'
            ? '承租人视角'
            : t['perspective'] == 'landlord'
            ? '出租人视角'
            : t['perspective'] == 'developer'
            ? '软件开发乙方视角'
            : '审查身份待确认'}',
        style: const TextStyle(color: Color(0xff526b69)),
      ),
      const SizedBox(height: 12),
      Text(
        '已处理 $decidedCount / ${findings.length} · 待核实 $unresolved',
        style: const TextStyle(color: Color(0xff526b69)),
      ),
      const SizedBox(height: 8),
      LinearProgressIndicator(
        value: pct,
        color: teal,
        backgroundColor: const Color(0xffd7e9e2),
      ),
      if ((t['warnings'] as List? ?? []).isNotEmpty) ...[
        _notice('审查提示', gold),
        ...((t['warnings'] as List).map((w) => _notice(s(w), gold))),
      ],
      if ((t['missing_attachments'] as List? ?? []).isNotEmpty)
        _notice('缺失附件：${(t['missing_attachments'] as List).join('、')}', gold),
      if (t['mapping_available'] == false) _notice('脱敏映射缺失，请先恢复后再导出。', coral),
      if (processing) _notice('任务处理中，页面会自动查询最新状态。断线后可下拉刷新。', teal),
      if (status == 'failed' ||
          (status == 'review' &&
              (t['metrics'] as Json? ?? {})['errors'] is List &&
              ((t['metrics'] as Json)['errors'] as List).isNotEmpty &&
              (t['decision_version'] ?? 0) == 0)) ...[
        _notice('审查存在异常，可重试失败项。', gold),
        GlassButton(
          label: '重试审查',
          icon: Icons.refresh,
          busy: busy,
          onPressed: busy || disconnected ? null : _retry,
        ),
        const SizedBox(height: 8),
      ],
      if (t['mapping_available'] == false) ...[
        GlassButton(
          label: '恢复脱敏映射',
          icon: Icons.restore,
          primary: false,
          busy: busy,
          onPressed: busy || disconnected ? null : _restore,
        ),
        const SizedBox(height: 8),
      ],
      if (!processing) ...[
        const SizedBox(height: 8),
        _detailSections(),
        if (section == 0) ...[
          for (final standard
              in (t['team_standards'] as List? ?? []).whereType<Json>())
            Card(
              color: Colors.white,
              child: ExpansionTile(
                title: Text('团队标准 · ${standard['title']}'),
                subtitle: Text(
                  '商业参考 · 第 ${standard['version']} 版'
                  '${standard['notice'] == null ? '' : '\n${standard['notice']}'}',
                  style: TextStyle(
                    color: standard['notice'] == null ? muted : gold,
                  ),
                ),
                expandedCrossAxisAlignment: CrossAxisAlignment.start,
                childrenPadding: const EdgeInsets.fromLTRB(16, 0, 16, 16),
                children: [
                  SelectableText(s(standard['body'])),
                  const SizedBox(height: 6),
                  Text(
                    (standard['anchors'] as List? ?? [])
                        .whereType<Json>()
                        .map((row) => s(row['anchor']))
                        .join('、'),
                    style: const TextStyle(color: muted, fontSize: 13),
                  ),
                ],
              ),
            ),
          const SizedBox(height: 8),
          const Text(
            '风险列表',
            style: TextStyle(
              color: ink,
              fontSize: 19,
              fontWeight: FontWeight.w700,
            ),
          ),
          const SizedBox(height: 8),
          SingleChildScrollView(
            scrollDirection: Axis.horizontal,
            child: Row(
              children: ['全部', '高风险', '中风险', '低风险', '待核实', '未处理']
                  .map(
                    (x) => Padding(
                      padding: const EdgeInsets.only(right: 8),
                      child: ChoiceChip(
                        label: Text(x),
                        selected: filter == x,
                        onSelected: (_) => setState(() => filter = x),
                      ),
                    ),
                  )
                  .toList(),
            ),
          ),
          const SizedBox(height: 10),
          ...visible.map((e) => _findingCard(e.key, e.value)),
          if (visible.isEmpty)
            const Padding(padding: EdgeInsets.all(20), child: Text('当前筛选无项目。')),
        ] else if (section == 1) ...[
          ..._clauseSection(),
        ] else if (section == 2) ...[
          ..._versionSection(t),
        ] else if (section == 3) ...[
          ..._collaborationSection(t),
        ] else if (section == 4) ...[
          ..._obligationSection(t),
        ] else ...[
          ..._recordSection(t),
        ],
      ],
      if (status == 'review' && _owner) ...[
        const SizedBox(height: 12),
        if (!_assignmentsReady) _notice('请先完成所有指派，再确认全部决定。', gold),
        GlassButton(
          label: allDecided ? '确认全部决定' : '请先逐条处理',
          icon: Icons.done_all,
          busy: busy,
          onPressed:
              _canConfirm &&
                  !busy &&
                  !disconnected &&
                  t['mapping_available'] != false
              ? _confirm
              : null,
        ),
      ],
      if (status == 'confirmed' && t['mapping_available'] != false) ...[
        const SizedBox(height: 12),
        _notice('已确认。导出文件会同时列出修订项与未决事项。', teal),
        GlassButton(
          label: '导出 DOCX 对照稿',
          icon: Icons.download,
          busy: busy,
          onPressed: busy || disconnected || !_owner ? null : _export,
        ),
      ],
      if (disconnected) ...[
        const SizedBox(height: 8),
        GlassButton(
          label: '重新连接并查询',
          icon: Icons.refresh,
          primary: false,
          busy: busy,
          onPressed: busy ? null : _load,
        ),
      ],
    ];
  }

  Widget _findingCard(int index, Json f) {
    final d = decisions()[f['id']];
    final decided = d is Json;
    final pending = _pending(f);
    final state = pending
        ? '待核实 · ${(f['issues'] as List? ?? []).join('；')}'
        : decided
        ? (d['action'] == 'skip' ? '已跳过' : '已处理')
        : '待复核';
    return Card(
      color: Colors.white,
      margin: const EdgeInsets.only(bottom: 10),
      shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(18)),
      child: InkWell(
        borderRadius: BorderRadius.circular(18),
        onTap: disconnected || busy ? null : () => _review(index),
        child: Padding(
          padding: const EdgeInsets.all(16),
          child: Row(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Container(
                width: 5,
                height: 64,
                decoration: BoxDecoration(
                  color: _color(f),
                  borderRadius: BorderRadius.circular(5),
                ),
              ),
              const SizedBox(width: 12),
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(
                      '${_level(f)} · ${_domain(f)}',
                      style: TextStyle(
                        color: _color(f),
                        fontWeight: FontWeight.w700,
                      ),
                    ),
                    const SizedBox(height: 4),
                    Text(
                      {
                            'legal': '法律风险',
                            'commercial': '商业风险',
                            'optimization': '一般优化建议',
                          }[f['risk_type']] ??
                          '风险类型待核实',
                      style: const TextStyle(
                        color: Color(0xff526b69),
                        fontSize: 13,
                      ),
                    ),
                    const SizedBox(height: 5),
                    Text(
                      s(f['title']),
                      style: const TextStyle(
                        color: ink,
                        fontSize: 16,
                        fontWeight: FontWeight.w700,
                      ),
                    ),
                    const SizedBox(height: 5),
                    Text(
                      state,
                      style: TextStyle(
                        color: pending ? gold : const Color(0xff526b69),
                      ),
                    ),
                  ],
                ),
              ),
              const Icon(Icons.chevron_right, color: teal),
            ],
          ),
        ),
      ),
    );
  }

  Widget _notice(String text, Color color) => Container(
    margin: const EdgeInsets.symmetric(vertical: 10),
    padding: const EdgeInsets.all(13),
    decoration: BoxDecoration(
      color: color.withValues(alpha: .10),
      borderRadius: BorderRadius.circular(14),
    ),
    child: Text(text, style: TextStyle(color: color, height: 1.4)),
  );
}

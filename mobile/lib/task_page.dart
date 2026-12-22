import 'dart:async';

import 'package:flutter/material.dart';

import 'api.dart';
import 'domain_labels.dart';
import 'files.dart';
import 'glass.dart';
import 'review.dart';

class TaskPage extends StatefulWidget {
  const TaskPage({super.key, required this.api, required this.id});
  final ReviewApi api;
  final String id;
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
  Json? approval;
  Json? comparison;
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

  @override
  void initState() {
    super.initState();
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
      if (mounted && generation == _generation) setState(() => busy = false);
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
      safe(widget.api.collaboration(widget.id), <String, dynamic>{}),
      safe(widget.api.obligations(widget.id), <Json>[]),
      safe(widget.api.audit(widget.id), <Json>[]),
    ]);
    if (!mounted || generation != _generation) return;
    setState(() {
      versionRows = (values[0] as List).whereType<Json>().toList();
      commentRows = (values[1] as List).whereType<Json>().toList();
      final workspace = values[2] as Json;
      memberRows = (workspace['members'] as List? ?? [])
          .whereType<Json>()
          .toList();
      assignmentRows = (workspace['assignments'] as List? ?? [])
          .whereType<Json>()
          .toList();
      approval = workspace['approval'] as Json?;
      obligationRows = (values[3] as List).whereType<Json>().toList();
      auditRows = (values[4] as List).whereType<Json>().toList();
    });
  }

  Future<void> _fetch(int generation) async {
    final value = await widget.api.task(widget.id);
    if (!mounted || generation != _generation) return;
    setState(() {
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
            task = value;
            disconnected = false;
            error = null;
          });
          if (!processing) {
            _stopPolling();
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
      await _loadAfterAction();
    });
  }

  Future<void> _compareLatest() async {
    if (task == null || busy || versionRows.length < 2) return;
    await _run(() async {
      final current = versionRows.first['version']?.toString();
      final previous = versionRows[1]['version']?.toString();
      if (current == null || previous == null) return;
      final result = await widget.api.compareVersions(
        widget.id,
        previous,
        current,
      );
      if (mounted) setState(() => comparison = result);
    });
  }

  Future<void> _exportComparison() async {
    if (versionRows.length < 2 || busy || disconnected) return;
    await _run(() async {
      final from = versionRows[1]['version']?.toString();
      final to = versionRows[0]['version']?.toString();
      if (from == null || to == null) return;
      final bytes = await widget.api.exportVersionComparison(
        widget.id,
        from,
        to,
      );
      final saved = await saveDocx(
        bytes,
        'lexguard-${widget.id}-versions-${from.substring(0, 8)}-${to.substring(0, 8)}.docx',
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
                  DropdownMenuItem(value: 'approver', child: Text('审批人')),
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

  Future<void> _updateApproval(String status) async {
    if (task == null || busy || disconnected) return;
    await _run(() async {
      await widget.api.updateApproval(task!, status);
      await _fetchWorkspace(_generation);
    });
  }

  Future<void> _updateAssignment(String findingId, String assignee) async {
    if (task == null || busy || disconnected) return;
    await _run(() async {
      await widget.api.updateAssignment(
        task!,
        findingId,
        assignee,
        'in_review',
      );
      await _fetchWorkspace(_generation);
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
        setState(() => error = e is ApiError ? e.message : '操作失败，请重试');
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
        builder: (_) => ReviewPage(api: widget.api, task: task!, index: index),
      ),
    );
    await _load();
  }

  Future<void> _confirm() async {
    if (task == null ||
        !allDecided ||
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
    final created = s(t['created_at']);
    final versionLabel = version.isEmpty
        ? '待同步'
        : (version.length > 8 ? version.substring(0, 8) : version)
              .toUpperCase();
    return [
      _panel(
        '当前版本',
        Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(
              '版本 $versionLabel',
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
                    s(row['label']).isEmpty ? '合同版本' : s(row['label']),
                    style: const TextStyle(fontWeight: FontWeight.w700),
                  ),
                  subtitle: Text(
                    '${s(row['status'])} · ${row['created_at'] ?? '时间待同步'}',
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
              if (versionRows.length >= 2)
                GlassButton(
                  label: '比较最近两个版本',
                  icon: Icons.compare_arrows_outlined,
                  primary: false,
                  busy: busy,
                  onPressed: busy ? null : _compareLatest,
                ),
              if (versionRows.length >= 2)
                GlassButton(
                  label: '导出版本修订稿',
                  icon: Icons.download_outlined,
                  primary: false,
                  busy: busy,
                  onPressed: busy || disconnected ? null : _exportComparison,
                ),
              if (comparison != null) _comparisonCard(comparison!),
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

  Widget _comparisonCard(Json value) {
    final counts = value['counts'] as Json? ?? {};
    final changes = (value['changes'] as List? ?? [])
        .whereType<Json>()
        .toList();
    return Container(
      width: double.infinity,
      margin: const EdgeInsets.only(top: 12),
      padding: const EdgeInsets.all(12),
      decoration: BoxDecoration(
        color: const Color(0xffe7f5f0),
        borderRadius: BorderRadius.circular(13),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(
            '最近版本差异\n修改 ${counts['changed'] ?? 0} 条 · 新增 ${counts['added'] ?? 0} 条 · 删除 ${counts['removed'] ?? 0} 条 · 未变 ${counts['unchanged'] ?? 0} 条',
            style: const TextStyle(color: teal, height: 1.6),
          ),
          if (changes.isNotEmpty) ...[
            const SizedBox(height: 10),
            ...changes
                .where((change) => change['kind'] != 'unchanged')
                .map(_diffRow),
          ],
        ],
      ),
    );
  }

  Widget _diffRow(Json change) {
    final kind = s(change['kind']);
    final color = kind == 'added'
        ? teal
        : kind == 'removed'
        ? coral
        : gold;
    final oldText = (change['old'] as Json?)?['text']?.toString() ?? '';
    final newText = (change['new'] as Json?)?['text']?.toString() ?? '';
    return Container(
      width: double.infinity,
      margin: const EdgeInsets.only(bottom: 8),
      padding: const EdgeInsets.all(10),
      decoration: BoxDecoration(
        color: Colors.white.withValues(alpha: .72),
        borderRadius: BorderRadius.circular(11),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(
            '${s(change['anchor']).isEmpty ? '未命名条款' : s(change['anchor'])} · ${switch (kind) {
              'added' => '新增',
              'removed' => '删除',
              'changed' => '修改',
              _ => '变化',
            }}',
            style: TextStyle(color: color, fontWeight: FontWeight.w700),
          ),
          if (oldText.isNotEmpty) ...[
            const SizedBox(height: 5),
            Text(
              '原版本  $oldText',
              style: const TextStyle(color: muted, height: 1.4),
            ),
          ],
          if (newText.isNotEmpty) ...[
            const SizedBox(height: 5),
            Text('新版本  $newText', style: TextStyle(color: color, height: 1.4)),
          ],
        ],
      ),
    );
  }

  List<Widget> _collaborationSection(Json t) {
    final approvalStatus = s(approval?['status']).isEmpty
        ? '未提交审批'
        : switch (approval?['status']) {
            'approved' => '已批准',
            'changes_requested' => '需要修改',
            'pending' => '审批中',
            _ => '待处理',
          };
    final assigned = <String, Json>{
      for (final row in assignmentRows) s(row['finding_id']): row,
    };
    final activeMembers = memberRows
        .where((row) => s(row['status']).isEmpty || row['status'] == 'active')
        .toList();
    final names = {
      for (final m in activeMembers)
        s(m['member']): s(m['nickname'] ?? m['member']),
    };
    return [
      _panel(
        '协作审批',
        Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              children: [
                const Icon(Icons.approval_outlined, color: teal),
                const SizedBox(width: 8),
                Expanded(
                  child: Text(
                    approvalStatus,
                    style: const TextStyle(fontWeight: FontWeight.w700),
                  ),
                ),
                if (approval?['updated_at'] != null)
                  Text(
                    s(approval?['updated_at']),
                    style: const TextStyle(color: muted, fontSize: 11),
                  ),
              ],
            ),
            if (approval?['note'] != null &&
                s(approval?['note']).isNotEmpty) ...[
              const SizedBox(height: 7),
              Text(s(approval?['note']), style: const TextStyle(color: muted)),
            ],
            const SizedBox(height: 10),
            Wrap(
              spacing: 8,
              runSpacing: 8,
              children: [
                if (t['status'] == 'review')
                  GlassButton(
                    label: '提交审批',
                    icon: Icons.send_outlined,
                    primary: false,
                    busy: busy,
                    onPressed: busy || disconnected
                        ? null
                        : () => _updateApproval('pending'),
                  ),
                if (approval?['status'] == 'pending')
                  GlassButton(
                    label: '批准',
                    icon: Icons.check_circle_outline,
                    busy: busy,
                    onPressed: busy || disconnected
                        ? null
                        : () => _updateApproval('approved'),
                  ),
                if (approval?['status'] == 'pending')
                  GlassButton(
                    label: '退回修改',
                    icon: Icons.undo_outlined,
                    primary: false,
                    busy: busy,
                    onPressed: busy || disconnected
                        ? null
                        : () => _updateApproval('changes_requested'),
                  ),
              ],
            ),
          ],
        ),
      ),
      _panel(
        '合同成员',
        Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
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
                  s(member['role']),
                  style: const TextStyle(color: muted),
                ),
                trailing: s(member['role']) == 'owner'
                    ? null
                    : IconButton(
                        tooltip: '移除成员',
                        onPressed: busy || disconnected
                            ? null
                            : () => _removeMember(member),
                        icon: const Icon(Icons.person_remove_outlined),
                      ),
              ),
            ),
            const SizedBox(height: 4),
            GlassButton(
              label: '添加成员',
              icon: Icons.person_add_alt_outlined,
              primary: false,
              busy: busy,
              onPressed: busy || disconnected ? null : _addMember,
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
            final currentAssignee = current == null
                ? null
                : s(current['assignee']);
            return ListTile(
              contentPadding: EdgeInsets.zero,
              title: Text(s(finding['title'])),
              subtitle: Text(
                current == null
                    ? '尚未指派'
                    : '${names[currentAssignee] ?? currentAssignee} · ${s(current['status'])}',
                style: const TextStyle(color: muted),
              ),
              trailing: activeMembers.isEmpty
                  ? null
                  : DropdownButton<String>(
                      value:
                          activeMembers.any(
                            (member) => s(member['member']) == currentAssignee,
                          )
                          ? currentAssignee
                          : null,
                      hint: const Text('指派'),
                      items: activeMembers
                          .map(
                            (member) => DropdownMenuItem<String>(
                              value: s(member['member']),
                              child: SizedBox(
                                width: 82,
                                child: Text(
                                  s(member['nickname'] ?? member['member']),
                                  maxLines: 1,
                                  overflow: TextOverflow.ellipsis,
                                ),
                              ),
                            ),
                          )
                          .toList(),
                      onChanged: (value) {
                        if (value != null) _updateAssignment(findingId, value);
                      },
                    ),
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
    return [
      _notice('履约日期以人工确认结果为准，未确认的事项不会进入提醒。', gold),
      if (stored.isNotEmpty)
        _panel(
          '履约日历事项',
          Column(
            children: stored.map((obligation) {
              final status = s(obligation['status']);
              final dueDate = s(obligation['due_date']);
              final confirmed = status == 'confirmed' && dueDate.isNotEmpty;
              final overdue = status == 'overdue';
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
                  'member_added' => '添加成员',
                  'member_removed' => '移除成员',
                  'assignment_updated' => '更新条款指派',
                  'approval_updated' => '更新审批状态',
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
        '合同审查任务',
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
      if (status == 'review') ...[
        const SizedBox(height: 12),
        GlassButton(
          label: allDecided ? '确认全部决定' : '请先逐条处理',
          icon: Icons.done_all,
          busy: busy,
          onPressed:
              allDecided &&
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
          onPressed: busy || disconnected ? null : _export,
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

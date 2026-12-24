import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import 'api.dart';
import 'glass.dart';
import 'knowledge_page.dart';

/// Permissions shown by the client are always checked again by the server.
class ReviewAccess {
  static String role(Json? workspace) =>
      workspace?['my_role']?.toString() ?? '';

  static bool matches(Json? workspace, Json task) =>
      workspace != null &&
      task['version'] != null &&
      task['decision_version'] is int &&
      workspace['version'] == task['version'] &&
      workspace['decision_version'] == task['decision_version'];

  static bool canDecide(Json? workspace, String findingId) {
    final roleName = role(workspace);
    if (roleName == 'owner') return true;
    if (roleName != 'reviewer') return false;
    final id = workspace?['my_id']?.toString() ?? '';
    final assignments = (workspace?['assignments'] as List? ?? [])
        .whereType<Json>();
    return id.isNotEmpty &&
        assignments.any(
          (a) => a['finding_id'] == findingId && a['assignee'] == id,
        );
  }
}

class ReviewPage extends StatefulWidget {
  final ReviewApi api;
  final Json task;
  final int index;
  final Json? workspace;

  const ReviewPage({
    super.key,
    required this.api,
    required this.task,
    required this.index,
    this.workspace,
  });

  @override
  State<ReviewPage> createState() => _ReviewPageState();
}

class _ReviewPageState extends State<ReviewPage> {
  static const ink = Color(0xff102f32);
  static const teal = Color(0xff006a60);
  static const muted = Color(0xff526b69);
  static const coral = Color(0xffb5483c);
  static const gold = Color(0xff906300);
  late Json task;
  Json? workspace;
  late int index;
  final editor = TextEditingController();
  final scroll = ScrollController();
  int tab = 0;
  bool editing = false, applicable = false, busy = false, needsRefresh = false;
  String? notice;
  String editBaseline = '';

  List<Json> get findings =>
      (task['findings'] as List? ?? []).whereType<Json>().toList();
  Json get finding => findings[index];
  Json get decisions => task['decisions'] as Json? ?? {};
  Json? get decision => decisions[finding['id']] as Json?;
  bool get writable =>
      task['status'] == 'review' &&
      !needsRefresh &&
      ReviewAccess.matches(workspace, task) &&
      ReviewAccess.canDecide(workspace, str(finding['id']));
  bool get verified =>
      finding['verified'] == true && task['mapping_available'] != false;
  String str(dynamic value) => value is String ? value : '';

  @override
  void initState() {
    super.initState();
    task = Map<String, dynamic>.from(widget.task);
    workspace = widget.workspace;
    needsRefresh = !ReviewAccess.matches(workspace, task);
    index = widget.index;
    if (findings.isNotEmpty && index >= 0 && index < findings.length) _reset();
  }

  void _reset() {
    final d = decision;
    editing = d?['action'] == 'edit';
    editor.text = editing ? str(d?['text']) : str(finding['suggestion']);
    editBaseline = editor.text;
    applicable = false;
    tab = 0;
  }

  @override
  void dispose() {
    editor.dispose();
    scroll.dispose();
    super.dispose();
  }

  Future<void> _refresh() async {
    if (busy) return;
    setState(() {
      busy = true;
      needsRefresh = true;
    });
    try {
      final id = str(task['id']);
      final oldId = findings.isEmpty ? null : finding['id'];
      final latest = await widget.api.task(id);
      final latestWorkspace = await widget.api.collaboration(id);
      if (!mounted) return;
      setState(() {
        task = latest;
        workspace = latestWorkspace;
        final pos = findings.indexWhere((f) => f['id'] == oldId);
        index = pos >= 0 ? pos : 0;
        needsRefresh = !ReviewAccess.matches(latestWorkspace, latest);
        if (findings.isNotEmpty) {
          _reset();
        }
        notice = needsRefresh ? '协作状态版本已变化，请重新查询。' : '已查询最新状态，请检查当前决定后再操作。';
      });
    } catch (_) {
      if (mounted) {
        setState(() {
          notice = '查询失败，请恢复连接后重试。';
        });
      }
    } finally {
      if (mounted) {
        setState(() {
          busy = false;
        });
      }
    }
  }

  Future<void> _decide(String action) async {
    if (busy ||
        needsRefresh ||
        !writable ||
        (action != 'skip' && (!verified || !applicable))) {
      return;
    }
    final value = editor.text.trim();
    if (action == 'edit' && (value.isEmpty || value.length > 4000)) {
      return;
    }
    final id = str(finding['id']);
    setState(() {
      busy = true;
      notice = null;
    });
    try {
      final result = await widget.api.decide(
        task,
        id,
        action,
        text: action == 'edit' ? value : '',
        confirmed: action != 'skip' && applicable,
      );
      if (!mounted) return;
      if (result['decision'] is! Json || result['decision_version'] is! int) {
        setState(() {
          needsRefresh = true;
          notice = '响应不完整，请查询任务状态。';
        });
        return;
      }
      setState(() {
        final updated = Map<String, dynamic>.from(decisions);
        updated[id] = result['decision'];
        task = {...task, ...result, 'decisions': updated};
        workspace = {
          ...?workspace,
          'decision_version': result['decision_version'],
        };
        _reset();
        notice = (result['decision'] as Json)['issue'] != null
            ? '决定已保存：${str((result['decision'] as Json)['issue'])}'
            : '决定已保存。';
      });
    } catch (e) {
      if (!mounted) return;
      if (e is ApiError && e.status == 409) {
        setState(() {
          busy = false;
        });
        await _refresh();
      } else if (e is ApiError && e.status > 0) {
        setState(() {
          notice = e.message;
        });
      } else {
        setState(() {
          needsRefresh = true;
          notice = '连接中断，决定可能已保存。请先查询任务状态。';
        });
      }
    } finally {
      if (mounted) {
        setState(() {
          busy = false;
        });
      }
    }
  }

  Future<void> _copy(String value) async {
    try {
      await Clipboard.setData(ClipboardData(text: value));
      if (mounted) {
        setState(() {
          notice = '已复制到剪贴板。';
        });
      }
    } catch (_) {
      if (mounted) {
        setState(() {
          notice = '复制失败，可长按文本选择复制。';
        });
      }
    }
  }

  bool get hasUnsavedEdit =>
      editing && editor.text.trim() != editBaseline.trim();

  Future<void> _move(int delta) async {
    if (busy || index + delta < 0 || index + delta >= findings.length) return;
    if (hasUnsavedEdit) {
      final discard = await showDialog<bool>(
        context: context,
        builder: (context) => AlertDialog(
          title: const Text('放弃未保存的编辑？'),
          content: const Text('切换审查项会丢弃当前草稿。'),
          actions: [
            TextButton(
              onPressed: () => Navigator.pop(context, false),
              child: const Text('继续编辑'),
            ),
            TextButton(
              onPressed: () => Navigator.pop(context, true),
              child: const Text('放弃编辑'),
            ),
          ],
        ),
      );
      if (discard != true || !mounted) return;
    }
    setState(() {
      index += delta;
      notice = null;
      _reset();
    });
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (mounted && scroll.hasClients) scroll.jumpTo(0);
    });
  }

  Widget _paper(Widget child) => Container(
    width: double.infinity,
    margin: const EdgeInsets.only(bottom: 14),
    padding: const EdgeInsets.all(18),
    decoration: BoxDecoration(
      color: Colors.white,
      borderRadius: BorderRadius.circular(18),
      border: Border.all(color: const Color(0xffdce9e4)),
    ),
    child: child,
  );

  Widget _heading(String value) => Padding(
    padding: const EdgeInsets.only(bottom: 10),
    child: Text(
      value,
      style: const TextStyle(
        color: ink,
        fontSize: 18,
        fontWeight: FontWeight.w700,
      ),
    ),
  );

  Widget _text(String value, {Color color = ink}) => SelectableText(
    value,
    style: TextStyle(color: color, fontSize: 15, height: 1.55),
  );

  Widget _original(Json f) {
    final clauses = (task['clauses'] as List? ?? []).whereType<Json>();
    final linked = [
      f['clause_id'],
      ...(f['related_clause_ids'] as List? ?? []),
    ];
    final matches = clauses.where((c) => linked.contains(c['id'])).toList();
    if (matches.isEmpty) {
      return _paper(
        Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            _heading('关联原文'),
            _text('未找到可定位的原文。', color: muted),
          ],
        ),
      );
    }
    return Column(
      children: matches.map((c) {
        final original = str(c['text']), quote = str(f['evidence']);
        final pos = c['id'] == f['clause_id'] && quote.isNotEmpty
            ? original.indexOf(quote)
            : -1;
        return _paper(
          Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              _heading('关联原文 · ${str(c['anchor'])}'),
              if (pos < 0)
                _text(original)
              else
                SelectableText.rich(
                  TextSpan(
                    style: const TextStyle(
                      color: ink,
                      fontSize: 15,
                      height: 1.6,
                    ),
                    children: [
                      TextSpan(text: original.substring(0, pos)),
                      TextSpan(
                        text: quote,
                        style: const TextStyle(
                          backgroundColor: Color(0xffbceadd),
                          fontWeight: FontWeight.w700,
                        ),
                      ),
                      TextSpan(text: original.substring(pos + quote.length)),
                    ],
                  ),
                ),
            ],
          ),
        );
      }).toList(),
    );
  }

  Widget _evidence(Json f) {
    final citation = f['citation'] as Json?;
    return Column(
      children: [
        _original(f),
        _paper(
          Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              _heading('法源依据'),
              if (citation == null)
                _text('尚无可核验的引文，请标记为待核实。', color: gold)
              else ...[
                _text('${str(citation['law'])} · ${str(citation['article'])}'),
                const SizedBox(height: 8),
                _text(str(citation['quote'])),
                const SizedBox(height: 8),
                _text(
                  '版本：${str(citation['version'])}\n生效：${str(citation['effective'])}'
                  '${citation['expires'] == null ? '' : '\n失效：${str(citation['expires'])}'}',
                  color: muted,
                ),
                if (str(citation['applicability']).isNotEmpty) ...[
                  const SizedBox(height: 8),
                  _text('适用说明：${str(citation['applicability'])}', color: muted),
                ],
                const SizedBox(height: 8),
                _text(str(citation['url']), color: teal),
                TextButton.icon(
                  onPressed: () => _copy(str(citation['url'])),
                  icon: const Icon(Icons.copy),
                  label: const Text('复制来源链接'),
                ),
              ],
            ],
          ),
        ),
      ],
    );
  }

  Widget _suggestion(Json f) => _paper(
    Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        _heading('建议修订文本'),
        if (editing && writable && verified)
          TextField(
            controller: editor,
            maxLines: null,
            maxLength: 4000,
            decoration: const InputDecoration(
              border: OutlineInputBorder(),
              hintText: '输入确认文本',
            ),
            onChanged: (_) => setState(() {
              applicable = false;
            }),
          )
        else
          _text(
            !writable && decision?['action'] == 'edit'
                ? str(decision?['text'])
                : str(f['suggestion']),
          ),
        if (writable && verified)
          TextButton.icon(
            onPressed: busy || needsRefresh
                ? null
                : () => setState(() {
                    editing = !editing;
                    editor.text = str(f['suggestion']);
                    applicable = false;
                  }),
            icon: Icon(editing ? Icons.undo : Icons.edit),
            label: Text(editing ? '使用原建议' : '编辑建议'),
          ),
        if (editing) _text('修改后需重新核对依据和适用性。', color: muted),
      ],
    ),
  );

  @override
  Widget build(BuildContext context) {
    if (findings.isEmpty || index < 0 || index >= findings.length) {
      return Scaffold(
        appBar: AppBar(title: const Text('逐条复核')),
        body: const Center(child: Text('暂无审查项')),
      );
    }
    final f = finding, d = decision;
    final count = findings
        .where((item) => decisions.containsKey(item['id']))
        .length;
    final level = str(f['severity']);
    final color = level == 'high'
        ? coral
        : level == 'medium'
        ? gold
        : teal;
    final levelLabel =
        {'high': '高风险', 'medium': '中风险', 'low': '低风险'}[level] ?? '风险';
    final riskType =
        {
          'legal': '法律风险',
          'commercial': '商业风险',
          'optimization': '一般优化建议',
        }[f['risk_type']] ??
        '风险性质待核实';
    final domain =
        {
          'acceptance': '验收',
          'payment': '回款',
          'liability': '违约责任',
          'ip': '知识产权',
        }[f['domain']] ??
        '合同';
    final stateLabel = d == null
        ? '待复核'
        : d['action'] == 'skip'
        ? '已跳过'
        : '已处理';
    return Scaffold(
      backgroundColor: const Color(0xffeff6f3),
      appBar: AppBar(
        backgroundColor: const Color(0xffeff6f3),
        foregroundColor: ink,
        title: const Text('逐条复核'),
        centerTitle: false,
      ),
      body: SafeArea(
        child: ListView(
          controller: scroll,
          padding: const EdgeInsets.fromLTRB(16, 8, 16, 24),
          children: [
            Text(
              '复核进度 · $count / ${findings.length}',
              style: const TextStyle(color: muted),
            ),
            const SizedBox(height: 8),
            LinearProgressIndicator(
              value: count / findings.length,
              color: teal,
              backgroundColor: const Color(0xffd8e8e2),
            ),
            const SizedBox(height: 16),
            _paper(
              Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Wrap(
                    spacing: 8,
                    runSpacing: 6,
                    children: [
                      Text(
                        '$levelLabel · $riskType · $domain',
                        style: TextStyle(
                          color: color,
                          fontWeight: FontWeight.w700,
                        ),
                      ),
                      Text(
                        '第 ${index + 1} 条 · $stateLabel',
                        style: const TextStyle(color: muted),
                      ),
                    ],
                  ),
                  const SizedBox(height: 10),
                  Text(
                    str(f['title']),
                    style: const TextStyle(
                      color: ink,
                      fontSize: 22,
                      fontWeight: FontWeight.w700,
                    ),
                  ),
                  const SizedBox(height: 8),
                  _text(str(f['reason'])),
                  if (!verified) ...[
                    const SizedBox(height: 10),
                    _text(
                      '待核实：${(f['issues'] as List? ?? []).join('；')}。当前只能跳过。',
                      color: gold,
                    ),
                  ],
                  if (d?['issue'] != null) ...[
                    const SizedBox(height: 8),
                    _text(str(d?['issue']), color: muted),
                  ],
                ],
              ),
            ),
            if ((task['team_standards'] as List? ?? []).whereType<Json>().any(
              (standard) =>
                  (standard['finding_ids'] as List? ?? []).contains(f['id']),
            ))
              _paper(
                Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    _heading('团队商业标准'),
                    _text('以下内容为合同导入时启用的团队标准，适用性由人工核对。', color: muted),
                    for (final standard
                        in (task['team_standards'] as List).whereType<Json>())
                      if ((standard['finding_ids'] as List? ?? []).contains(
                        f['id'],
                      )) ...[
                        const SizedBox(height: 10),
                        _text(
                          '${str(standard['title'])} · V${standard['version']}',
                        ),
                        _text(str(standard['body']), color: muted),
                      ],
                  ],
                ),
              ),
            Wrap(
              spacing: 8,
              children: [
                for (var i = 0; i < 3; i++)
                  ChoiceChip(
                    label: Text(['原文与依据', '修订建议', '沟通话术'][i]),
                    selected: tab == i,
                    selectedColor: const Color(0xffbceadd),
                    onSelected: (_) => setState(() {
                      tab = i;
                    }),
                  ),
              ],
            ),
            const SizedBox(height: 12),
            if (tab == 0)
              _evidence(f)
            else if (tab == 1)
              _suggestion(f)
            else
              _paper(
                Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    _heading('沟通话术'),
                    _text(str(f['message'])),
                    TextButton.icon(
                      onPressed: () => _copy(str(f['message'])),
                      icon: const Icon(Icons.copy),
                      label: const Text('复制话术'),
                    ),
                  ],
                ),
              ),
            if (writable && verified)
              CheckboxListTile(
                contentPadding: EdgeInsets.zero,
                value: applicable,
                activeColor: teal,
                controlAffinity: ListTileControlAffinity.leading,
                title: const Text(
                  '我已核对引文、版本及法律适用性',
                  style: TextStyle(color: ink),
                ),
                onChanged: busy || needsRefresh
                    ? null
                    : (v) => setState(() {
                        applicable = v ?? false;
                      }),
              ),
            if (notice != null)
              Padding(
                padding: const EdgeInsets.symmetric(vertical: 8),
                child: Text(notice!, style: const TextStyle(color: muted)),
              ),
            if (widget.api is KnowledgeApi &&
                task['status'] == 'confirmed' &&
                (d?['action'] == 'accept' || d?['action'] == 'edit') &&
                d?['issue'] == null)
              TextButton.icon(
                onPressed: busy
                    ? null
                    : () => saveDecisionToKnowledge(
                        context,
                        widget.api as KnowledgeApi,
                        str(task['id']),
                        str(f['id']),
                      ),
                icon: const Icon(Icons.bookmark_add_outlined),
                label: const Text('保存到知识库'),
              ),
            if (widget.api is KnowledgeApi &&
                (d?['action'] == 'accept' || d?['action'] == 'edit') &&
                (task['status'] != 'confirmed' || d?['issue'] != null))
              _text(
                task['status'] != 'confirmed'
                    ? '请先确认合同，再将已核验的建议保存到知识库。'
                    : '此建议仍需核验，暂不能保存到知识库。',
                color: muted,
              ),
            if (needsRefresh)
              GlassButton(
                label: '查询最新状态',
                icon: Icons.refresh,
                busy: busy,
                onPressed: busy ? null : _refresh,
              )
            else if (writable) ...[
              if (verified)
                GlassButton(
                  label: editing ? '保存编辑并确认' : '采纳建议',
                  icon: Icons.check,
                  busy: busy,
                  onPressed:
                      busy ||
                          !applicable ||
                          (editing && editor.text.trim().isEmpty)
                      ? null
                      : () => _decide(editing ? 'edit' : 'accept'),
                ),
              const SizedBox(height: 8),
              GlassButton(
                label: '跳过此条',
                primary: false,
                icon: Icons.skip_next,
                onPressed: busy ? null : () => _decide('skip'),
              ),
            ] else
              _text(
                task['status'] == 'confirmed'
                    ? '任务已确认，当前仅供查看。'
                    : '当前仅供查看。请由合同所有者或被指派的复核人处理。',
                color: muted,
              ),
            const SizedBox(height: 14),
            Row(
              children: [
                Expanded(
                  child: TextButton.icon(
                    onPressed: busy || index == 0 ? null : () => _move(-1),
                    icon: const Icon(Icons.chevron_left),
                    label: const Text('上一条'),
                  ),
                ),
                Expanded(
                  child: TextButton.icon(
                    onPressed: busy || index == findings.length - 1
                        ? null
                        : () => _move(1),
                    icon: const Icon(Icons.chevron_right),
                    label: const Text('下一条'),
                  ),
                ),
              ],
            ),
          ],
        ),
      ),
    );
  }
}

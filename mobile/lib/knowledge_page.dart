import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import 'api.dart';
import 'files.dart';

const _ink = Color(0xff102f32);
const _green = Color(0xff006a60);
const _muted = Color(0xff536d69);
const _bg = Color(0xffeff6f3);

const knowledgeDomains = <String, String>{
  'acceptance': '验收',
  'payment': '回款',
  'liability': '违约责任',
  'ip': '知识产权',
  'rent': '租金',
  'deposit': '押金',
  'lease_liability': '租赁违约',
  'housing': '房屋',
  'privacy': '隐私',
  'lease_term': '租期',
};
const _standardDomains = <String, Set<String>>{
  'software': {'acceptance', 'payment', 'liability', 'ip'},
  'lease': {
    'rent',
    'deposit',
    'lease_liability',
    'housing',
    'privacy',
    'lease_term',
  },
};
const knowledgeTypes = {'software': '软件开发', 'lease': '房屋租赁'};
const knowledgeKinds = {'clause': '条款', 'standard': '团队标准', 'template': '合同模板'};
const _examples = [
  ('验收条款', '明确验收标准、期限、反馈方式和逾期后果。'),
  ('付款条款', '约定付款日期，并将无争议部分的付款义务独立出来。'),
  ('知识产权条款', '区分既有工具、通用组件和本项目成果的权利范围。'),
  ('违约责任条款', '约定责任上限、可归责条件和损失范围。'),
];

/// Preview the server-redacted text before choosing where to save a decision.
Future<void> saveDecisionToKnowledge(
  BuildContext context,
  KnowledgeApi api,
  String taskId,
  String findingId,
) async {
  try {
    final data = <String, dynamic>{'task_id': taskId, 'finding_id': findingId};
    final preview = await api.knowledgePreview(data);
    final teams = await api.knowledgeTeams();
    if (!context.mounted) return;
    var title = preview['title']?.toString() ?? '';
    var body = preview['body']?.toString() ?? '';
    String? team;
    final result = await showDialog<Json>(
      context: context,
      builder: (context) => StatefulBuilder(
        builder: (context, update) => AlertDialog(
          title: const Text('保存到知识库'),
          content: SingleChildScrollView(
            child: Column(
              mainAxisSize: MainAxisSize.min,
              children: [
                const Text('请核对脱敏内容，删除客户名称、金额等敏感信息后确认保存。'),
                DropdownButtonFormField<String>(
                  initialValue: team ?? '',
                  decoration: const InputDecoration(labelText: '保存范围'),
                  items: [
                    const DropdownMenuItem(value: '', child: Text('我的条款库')),
                    for (final t in teams)
                      if (t['role'] == 'owner' || t['my_role'] == 'owner')
                        DropdownMenuItem(
                          value: t['id'] as String,
                          child: Text('${t['name']}'),
                        ),
                  ],
                  onChanged: (v) => update(() => team = v == '' ? null : v),
                ),
                TextFormField(
                  key: const ValueKey('knowledge-title'),
                  initialValue: title,
                  maxLength: 160,
                  decoration: const InputDecoration(labelText: '标题'),
                  onChanged: (v) => update(() => title = v),
                ),
                TextFormField(
                  key: const ValueKey('knowledge-body'),
                  initialValue: body,
                  maxLines: 5,
                  maxLength: 12000,
                  decoration: const InputDecoration(labelText: '脱敏正文'),
                  onChanged: (v) => update(() => body = v),
                ),
              ],
            ),
          ),
          actions: [
            TextButton(
              onPressed: () => Navigator.pop(context),
              child: const Text('取消'),
            ),
            FilledButton(
              onPressed: title.trim().isEmpty || body.trim().isEmpty
                  ? null
                  : () => Navigator.pop(context, {
                      ...data,
                      'team_id': ?team,
                      'source_version': preview['source_version'],
                      'title': title.trim(),
                      'body': body.trim(),
                      'confirmed': true,
                    }),
              child: const Text('确认保存'),
            ),
          ],
        ),
      ),
    );
    if (result == null || !context.mounted) return;
    await api.knowledgeFromDecision(result);
    if (context.mounted) {
      ScaffoldMessenger.of(context)
          .showSnackBar(const SnackBar(content: Text('已保存到知识库')));
    }
  } catch (e) {
    if (context.mounted) {
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(content: Text(e is ApiError ? e.message : '保存失败，请重新预览后重试。')),
      );
    }
  }
}

class KnowledgePage extends StatefulWidget {
  const KnowledgePage({super.key, required this.api});
  final ReviewApi? api;
  @override
  State<KnowledgePage> createState() => _KnowledgePageState();
}

class _KnowledgePageState extends State<KnowledgePage> {
  KnowledgeApi? get api =>
      widget.api is KnowledgeApi ? widget.api as KnowledgeApi : null;
  final search = TextEditingController();
  List<Json> entries = [], teams = [];
  String? team, kind, type, lawDomain, error;
  bool favorites = false,
      laws = false,
      history = false,
      busy = false,
      more = false;
  int offset = 0, generation = 0;
  @override
  void initState() {
    super.initState();
    if (api != null) _initialize();
  }

  Future<void> _initialize() async {
    try {
      final result = await api!.knowledgeTeams();
      if (mounted) setState(() => teams = result);
    } catch (_) {
      // Personal entries remain available when teams cannot be loaded.
    }
    if (mounted) await _load();
  }

  @override
  void dispose() {
    search.dispose();
    super.dispose();
  }

  Future<void> _load({bool append = false}) async {
    if (api == null) return;
    final token = ++generation;
    setState(() {
      busy = true;
      error = null;
      if (!append) {
        offset = 0;
        entries = [];
      }
    });
    final filters = <String, dynamic>{
      if (search.text.trim().isNotEmpty) 'q': search.text.trim(),
      if (!laws && type != null) 'contract_type': type,
      if (!laws && team != null) 'team_id': team,
      if (!laws && kind != null) 'kind': kind,
      if (!laws && favorites) 'favorites': true,
      if (laws && lawDomain != null) 'domain': lawDomain,
      if (laws && history) 'history': true,
      'offset': offset,
    };
    try {
      final result = laws
          ? await api!.lawList(filters)
          : await api!.knowledgeList(filters);
      if (!mounted || token != generation) return;
      final rows = (result['items'] as List? ?? []).whereType<Json>().toList();
      setState(() {
        entries.addAll(rows);
        final next = result['next_offset'];
        more = next is int && next > offset;
        if (more) offset = next;
      });
    } catch (e) {
      if (mounted && token == generation) {
        setState(() => error = e is ApiError ? e.message : '知识库同步失败，请重试。');
      }
    } finally {
      if (mounted && token == generation) setState(() => busy = false);
    }
  }

  Future<void> _action(Future<void> Function() action) async {
    if (busy) return;
    setState(() => busy = true);
    try {
      await action();
      if (mounted) {
        setState(() => busy = false);
        await _load();
      }
    } catch (e) {
      if (mounted) {
        setState(() {
          busy = false;
          error = e is ApiError ? e.message : '操作失败，请刷新后重试。';
        });
      }
    }
  }

  bool get canWrite =>
      team == null ||
      teams.any(
        (t) =>
            t['id'] == team &&
            (t['role'] == 'owner' || t['my_role'] == 'owner'),
      );

  String teamName(Json t) => (t['name'] ?? t['id'] ?? '').toString();

  Future<void> _edit([Json? entry]) async {
    var title = entry?['title']?.toString() ?? '';
    var body = entry?['body']?.toString() ?? '';
    String selectedKind = entry?['kind']?.toString() ?? kind ?? 'clause';
    if (team == null && selectedKind == 'standard') selectedKind = 'clause';
    String selectedType =
        entry?['contract_type']?.toString() ?? type ?? 'software';
    String? domain = entry?['domain'] as String?;
    bool enabled = entry?['enabled'] == true;
    final saved = await showDialog<Json>(
      context: context,
      builder: (context) => StatefulBuilder(
        builder: (context, update) => AlertDialog(
          title: Text(entry == null ? '新增知识条目' : '编辑知识条目'),
          content: SingleChildScrollView(
            child: Column(
              mainAxisSize: MainAxisSize.min,
              children: [
                if (entry == null)
                  DropdownButtonFormField<String>(
                    initialValue: selectedKind,
                    decoration: const InputDecoration(labelText: '条目类型'),
                    items: [
                      for (final k in knowledgeKinds.entries)
                        if (k.key != 'standard' || team != null)
                          DropdownMenuItem(value: k.key, child: Text(k.value)),
                    ],
                    onChanged: (v) =>
                        update(() => selectedKind = v ?? 'clause'),
                  ),
                if (entry == null)
                  DropdownButtonFormField<String>(
                    initialValue: selectedType,
                    decoration: const InputDecoration(labelText: '合同类型'),
                    items: [
                      for (final t in knowledgeTypes.entries)
                        DropdownMenuItem(value: t.key, child: Text(t.value)),
                    ],
                    onChanged: (v) => update(() {
                      final next = v ?? 'software';
                      if (next != selectedType) {
                        selectedType = next;
                        domain = null;
                      }
                    }),
                  ),
                if (selectedKind == 'standard') ...[
                  DropdownButtonFormField<String>(
                    key: ValueKey('knowledge-domain-$selectedType'),
                    initialValue: knowledgeDomains.containsKey(domain)
                        ? domain
                        : null,
                    decoration: const InputDecoration(labelText: '审查领域'),
                    items: [
                      for (final d in knowledgeDomains.entries)
                        if (_standardDomains[selectedType]?.contains(d.key) ==
                            true)
                          DropdownMenuItem(value: d.key, child: Text(d.value)),
                    ],
                    onChanged: (v) => update(() => domain = v),
                  ),
                  SwitchListTile(
                    title: const Text('启用为团队标准'),
                    value: enabled,
                    onChanged: (v) => update(() => enabled = v),
                  ),
                ],
                TextFormField(
                  key: const ValueKey('knowledge-title'),
                  initialValue: title,
                  maxLength: 160,
                  decoration: const InputDecoration(labelText: '标题'),
                  onChanged: (v) => update(() => title = v),
                ),
                TextFormField(
                  key: const ValueKey('knowledge-body'),
                  initialValue: body,
                  maxLines: 5,
                  maxLength: 12000,
                  decoration: const InputDecoration(labelText: '正文'),
                  onChanged: (v) => update(() => body = v),
                ),
              ],
            ),
          ),
          actions: [
            TextButton(
              onPressed: () => Navigator.pop(context),
              child: const Text('取消'),
            ),
            FilledButton(
              onPressed:
                  title.trim().isEmpty ||
                      body.trim().isEmpty ||
                      (selectedKind == 'standard' && domain == null)
                  ? null
                  : () => Navigator.pop(context, {
                      if (entry == null && team != null) 'team_id': team,
                      if (entry == null) 'kind': selectedKind,
                      if (entry == null) 'contract_type': selectedType,
                      'title': title.trim(),
                      'body': body.trim(),
                      if (selectedKind == 'standard') 'domain': domain,
                      'enabled': selectedKind == 'standard' && enabled,
                      if (entry != null) 'version': entry['version'],
                    }),
              child: const Text('保存'),
            ),
          ],
        ),
      ),
    );
    if (saved != null && mounted) {
      await _action(() async {
        await api!.knowledgeSave(saved, id: entry?['id'] as String?);
      });
    }
  }

  Future<void> _delete(Json entry) async {
    final ok = await showDialog<bool>(
      context: context,
      builder: (context) => AlertDialog(
        title: const Text('删除知识条目？'),
        content: Text('将删除「${entry['title']}」。'),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(context, false),
            child: const Text('取消'),
          ),
          FilledButton(
            onPressed: () => Navigator.pop(context, true),
            child: const Text('删除'),
          ),
        ],
      ),
    );
    if (ok == true && mounted) {
      await _action(
        () => api!.knowledgeDelete(
          entry['id'] as String,
          entry['version'] as int,
        ),
      );
    }
  }

  Future<void> _versions(Json entry) async {
    try {
      final rows = await api!.knowledgeVersions(entry['id'] as String);
      if (!mounted) return;
      await showDialog<void>(
        context: context,
        builder: (context) => AlertDialog(
          title: const Text('版本记录'),
          content: SizedBox(
            width: 420,
            child: ListView(
              shrinkWrap: true,
              children: [
                for (final row in rows)
                  ExpansionTile(
                    title: Text('版本 ${row['version']} · ${row['title']}'),
                    children: [
                      Padding(
                        padding: const EdgeInsets.all(12),
                        child: SelectableText('${row['body'] ?? ''}'),
                      ),
                    ],
                  ),
                if (rows.isEmpty) const Text('暂无历史版本'),
              ],
            ),
          ),
          actions: [
            TextButton(
              onPressed: () => Navigator.pop(context),
              child: const Text('关闭'),
            ),
          ],
        ),
      );
    } catch (_) {
      if (mounted) setState(() => error = '版本记录读取失败，请重试。');
    }
  }

  Widget _card(Json row) {
    if (laws) {
      return Card(
        child: ExpansionTile(
          title: Text('${row['law'] ?? ''} · ${row['article'] ?? ''}'),
          subtitle: Text(
            '版本 ${row['version'] ?? ''} · ${row['current'] == true ? '有效' : '历史或待核实'}',
          ),
          children: [
            Padding(
              padding: const EdgeInsets.all(14),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  SelectableText('${row['quote'] ?? ''}'),
                  Text(
                    '生效 ${row['effective'] ?? ''} · 失效 ${row['expires'] ?? '未注明'}',
                  ),
                  SelectableText('${row['url'] ?? ''}'),
                  TextButton(
                    onPressed: () => Clipboard.setData(
                      ClipboardData(text: '${row['url'] ?? ''}'),
                    ),
                    child: const Text('复制来源链接'),
                  ),
                ],
              ),
            ),
          ],
        ),
      );
    }
    final writable = canWrite;
    return Card(
      child: ExpansionTile(
        key: ValueKey('knowledge/${team ?? 'personal'}/${row['id']}'),
        title: Text(
          '${row['title'] ?? ''}',
          style: const TextStyle(fontWeight: FontWeight.w700),
        ),
        subtitle: Text(
          '${knowledgeKinds[row['kind']] ?? ''} · ${knowledgeTypes[row['contract_type']] ?? ''} · V${row['version']}'
          '${row['enabled'] == true ? ' · 已启用' : ''}',
        ),
        trailing: IconButton(
          tooltip: row['favorite'] == true ? '取消收藏' : '收藏',
          onPressed: busy
              ? null
              : () => _action(
                  () => api!.knowledgeFavorite(
                    row['id'] as String,
                    row['favorite'] != true,
                  ),
                ),
          icon: Icon(
            row['favorite'] == true ? Icons.star : Icons.star_border,
            color: _green,
          ),
        ),
        childrenPadding: const EdgeInsets.all(14),
        children: [
          Align(
            alignment: Alignment.centerLeft,
            child: SelectableText(
              '${row['body'] ?? ''}',
              style: const TextStyle(color: _ink, height: 1.5),
            ),
          ),
          Wrap(
            spacing: 4,
            children: [
              TextButton(
                onPressed: busy ? null : () => _versions(row),
                child: const Text('版本记录'),
              ),
              if (row['kind'] == 'template')
                TextButton(
                  onPressed: busy
                      ? null
                      : () => _action(() async {
                          final bytes = await api!.knowledgeDocx(
                            row['id'] as String,
                          );
                          await saveDocx(bytes, 'lexguard-template.docx');
                        }),
                  child: const Text('下载 DOCX'),
                ),
              if (writable) ...[
                TextButton(
                  onPressed: busy ? null : () => _edit(row),
                  child: const Text('编辑'),
                ),
                TextButton(
                  onPressed: busy ? null : () => _delete(row),
                  child: const Text('删除'),
                ),
              ],
            ],
          ),
        ],
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    if (api == null) {
      return Scaffold(
        appBar: AppBar(title: const Text('知识库')),
        body: ListView(
          padding: const EdgeInsets.all(16),
          children: [
            const Padding(
              padding: EdgeInsets.only(bottom: 12),
              child: Text('团队条款库'),
            ),
            for (final example in _examples)
              Card(
                child: ListTile(
                  title: Text(example.$1),
                  subtitle: Text(example.$2),
                  trailing: IconButton(
                    icon: const Icon(Icons.copy),
                    onPressed: () =>
                        Clipboard.setData(ClipboardData(text: example.$2)),
                  ),
                ),
              ),
          ],
        ),
      );
    }
    return Scaffold(
      backgroundColor: _bg,
      appBar: AppBar(
        title: const Text('知识库'),
        backgroundColor: _bg,
        actions: [
          IconButton(
            tooltip: '刷新',
            onPressed: busy ? null : () => _load(),
            icon: const Icon(Icons.refresh),
          ),
        ],
      ),
      floatingActionButton: !laws && canWrite
          ? FloatingActionButton.extended(
              backgroundColor: _green,
              foregroundColor: Colors.white,
              onPressed: busy ? null : () => _edit(),
              icon: const Icon(Icons.add),
              label: const Text('新增条目'),
            )
          : null,
      body: RefreshIndicator(
        onRefresh: () => _load(),
        child: ListView(
          physics: const AlwaysScrollableScrollPhysics(),
          padding: const EdgeInsets.fromLTRB(16, 8, 16, 90),
          children: [
            Wrap(
              spacing: 8,
              children: [
                ChoiceChip(
                  label: const Text('条款与模板'),
                  selected: !laws,
                  onSelected: (_) {
                    setState(() {
                      laws = false;
                      search.clear();
                    });
                    _load();
                  },
                ),
                ChoiceChip(
                  label: const Text('法律法规'),
                  selected: laws,
                  onSelected: (_) {
                    setState(() {
                      laws = true;
                      type = null;
                      search.clear();
                    });
                    _load();
                  },
                ),
              ],
            ),
            if (!laws) ...[
              DropdownButtonFormField<String>(
                initialValue: team ?? '',
                decoration: const InputDecoration(labelText: '知识范围'),
                items: [
                  const DropdownMenuItem(value: '', child: Text('我的条款库')),
                  for (final t in teams)
                    DropdownMenuItem(
                      value: t['id'] as String,
                      child: Text(teamName(t)),
                    ),
                ],
                onChanged: (v) {
                  setState(() {
                    team = v == '' ? null : v;
                    kind = null;
                    favorites = false;
                  });
                  _load();
                },
              ),
              Wrap(
                spacing: 6,
                children: [
                  ChoiceChip(
                    label: const Text('全部'),
                    selected: kind == null && !favorites,
                    onSelected: (_) {
                      setState(() {
                        kind = null;
                        favorites = false;
                      });
                      _load();
                    },
                  ),
                  for (final k in knowledgeKinds.entries)
                    if (k.key != 'standard' || team != null)
                      ChoiceChip(
                        label: Text(k.value),
                        selected: kind == k.key && !favorites,
                        onSelected: (_) {
                          setState(() {
                            kind = k.key;
                            favorites = false;
                          });
                          _load();
                        },
                      ),
                  ChoiceChip(
                    label: const Text('收藏'),
                    selected: favorites,
                    onSelected: (v) {
                      setState(() => favorites = v);
                      _load();
                    },
                  ),
                ],
              ),
            ],
            if (laws) ...[
              DropdownButtonFormField<String>(
                initialValue: lawDomain ?? '',
                decoration: const InputDecoration(labelText: '法源领域'),
                items: [
                  const DropdownMenuItem(value: '', child: Text('全部领域')),
                  for (final d in knowledgeDomains.entries)
                    DropdownMenuItem(value: d.key, child: Text(d.value)),
                ],
                onChanged: (v) {
                  setState(() => lawDomain = v == '' ? null : v);
                  _load();
                },
              ),
              SwitchListTile(
                contentPadding: EdgeInsets.zero,
                title: const Text('包含历史版本'),
                value: history,
                onChanged: (v) {
                  setState(() => history = v);
                  _load();
                },
              ),
            ],
            if (!laws)
              DropdownButtonFormField<String>(
                initialValue: type ?? '',
                decoration: const InputDecoration(labelText: '合同类型'),
                items: [
                  const DropdownMenuItem(value: '', child: Text('全部类型')),
                  for (final t in knowledgeTypes.entries)
                    DropdownMenuItem(value: t.key, child: Text(t.value)),
                ],
                onChanged: (v) {
                  setState(() => type = v == '' ? null : v);
                  _load();
                },
              ),
            TextField(
              controller: search,
              textInputAction: TextInputAction.search,
              decoration: InputDecoration(
                hintText: laws ? '搜索法规或条文' : '搜索标题或正文',
                suffixIcon: IconButton(
                  tooltip: '搜索',
                  onPressed: () => _load(),
                  icon: const Icon(Icons.search),
                ),
              ),
              onSubmitted: (_) => _load(),
            ),
            const SizedBox(height: 14),
            if (busy) const Center(child: CircularProgressIndicator()),
            if (error != null) ...[
              Text(error!, style: const TextStyle(color: Colors.red)),
              TextButton(onPressed: () => _load(), child: const Text('重试')),
            ],
            if (!busy && error == null && entries.isEmpty)
              const Text('暂无匹配的知识条目'),
            ...entries.map(_card),
            if (!laws &&
                team == null &&
                kind == null &&
                !favorites &&
                type == null &&
                search.text.trim().isEmpty)
              Card(
                child: ExpansionTile(
                  title: const Text('内置条款参考'),
                  subtitle: const Text(
                    '通用审查提示，可复制后自行调整。',
                    style: TextStyle(color: _muted),
                  ),
                  children: [
                    for (final example in _examples)
                      ListTile(
                        title: Text(example.$1),
                        subtitle: Text(example.$2),
                        trailing: IconButton(
                          tooltip: '复制参考',
                          icon: const Icon(Icons.copy),
                          onPressed: () => Clipboard.setData(
                            ClipboardData(text: example.$2),
                          ),
                        ),
                      ),
                  ],
                ),
              ),
            if (!busy && more)
              TextButton(
                onPressed: () => _load(append: true),
                child: const Text('加载更多'),
              ),
          ],
        ),
      ),
    );
  }
}

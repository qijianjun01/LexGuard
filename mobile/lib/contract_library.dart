import 'dart:async';

import 'package:flutter/material.dart';

import 'api.dart';
import 'glass.dart';

const _ink = Color(0xff102f32);
const _green = Color(0xff006a60);
const _muted = Color(0xff536d69);
const _bg = Color(0xffeff6f3);
const _coral = Color(0xffb5483c);
const _gold = Color(0xff9c6a00);

class ContractLibraryPage extends StatefulWidget {
  const ContractLibraryPage({
    super.key,
    required this.api,
    required this.onOpen,
    required this.onUpload,
    this.onChanged,
  });

  final ContractLibraryApi api;
  final Future<void> Function(String id) onOpen;
  final FutureOr<void> Function() onUpload;
  final Future<void> Function()? onChanged;

  @override
  State<ContractLibraryPage> createState() => _ContractLibraryPageState();
}

class _ContractLibraryPageState extends State<ContractLibraryPage> {
  final search = TextEditingController();
  final selected = <String>{};
  List<Json> rows = [], folders = [], assignees = [];
  String status = '', type = '', risk = '', assignee = '';
  String? folderId;
  bool favorites = false, loading = false, more = false, selecting = false;
  int offset = 0, generation = 0, total = 0;
  String? error;

  @override
  void initState() {
    super.initState();
    _folders();
    _load();
  }

  @override
  void dispose() {
    search.dispose();
    super.dispose();
  }

  String get folderName {
    if (favorites) return '我的收藏';
    final id = folderId;
    if (id == null) return '全部合同';
    return folders
            .where((e) => e['id'] == id)
            .map((e) => e['name'] as String? ?? '合同文件夹')
            .firstOrNull ??
        '合同文件夹';
  }

  Future<void> _load({bool append = false}) async {
    if (!mounted) return;
    final request = ++generation;
    final next = append ? offset : 0;
    setState(() {
      loading = true;
      error = null;
      if (!append) {
        rows = [];
        offset = 0;
        total = 0;
        selected.clear();
      }
    });
    try {
      final result = await widget.api.getContracts({
        if (search.text.trim().isNotEmpty) 'q': search.text.trim(),
        if (status.isNotEmpty) 'status': status,
        if (type.isNotEmpty) 'contract_type': type,
        if (risk.isNotEmpty) 'risk': risk,
        if (assignee.isNotEmpty) 'assignee': assignee,
        if (folderId != null) 'folder_id': folderId,
        if (favorites) 'favorites': true,
        'offset': next,
        'limit': 40,
      });
      if (!mounted || request != generation) return;
      final data = result['items'];
      if (data is! List || data.any((e) => e is! Json)) {
        throw const ApiError(0, '合同列表数据无效，请刷新重试');
      }
      setState(() {
        rows = [...(append ? rows : <Json>[]), ...data.cast<Json>()];
        total = result['total_after_filters'] as int? ?? rows.length;
        final nextOffset = result['next_offset'];
        more = nextOffset is int && nextOffset > next;
        if (more) offset = nextOffset as int;
      });
    } catch (e) {
      if (mounted && request == generation) {
        setState(() => error = e is ApiError ? e.message : '合同列表读取失败，请重试。');
      }
    } finally {
      if (mounted && request == generation) setState(() => loading = false);
    }
  }

  Future<void> _folders() async {
    try {
      final result = await widget.api.contractFolders();
      if (mounted) {
        setState(() {
          folders = result;
          if (folderId != null && !folders.any((e) => e['id'] == folderId)) {
            folderId = null;
            favorites = false;
          }
        });
      }
    } catch (e) {
      if (mounted) {
        setState(() => error = _message(e));
        await _load();
      }
    }
  }

  String _message(Object e) => e is ApiError ? e.message : '操作失败，请稍后重试。';

  Future<void> _perform(Future<void> Function() action) async {
    if (!mounted || loading) return;
    setState(() {
      loading = true;
      error = null;
    });
    try {
      await action();
      if (widget.onChanged != null) await widget.onChanged!();
      if (mounted) {
        await _folders();
        await _load();
      }
    } catch (e) {
      if (mounted) {
        await _folders();
        await _load();
        if (mounted) setState(() => error = _message(e));
      }
    } finally {
      if (mounted) setState(() => loading = false);
    }
  }

  Future<void> _rename(Json row) async {
    final title = await showDialog<String>(
      context: context,
      builder: (context) => _FolderNameDialog(
        initial: '${row['title'] ?? ''}',
        title: '重命名合同',
        label: '合同名称',
        maxLength: 160,
      ),
    );
    if (title == null || title.trim().isEmpty) return;
    await _perform(
      () => widget.api.renameContract(
        '${row['id']}',
        '${row['version']}',
        title.trim(),
      ),
    );
  }

  Future<void> _confirmDelete(Json row) async {
    final accepted = await showDialog<bool>(
      context: context,
      builder: (context) => AlertDialog(
        title: const Text('删除合同？'),
        content: Text('将删除“${row['title'] ?? '未命名合同'}”及其审查记录。此操作无法撤销。'),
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
    if (accepted != true) return;
    await _batch('delete', [row]);
  }

  Future<void> _batch(String action, [List<Json>? target]) async {
    final items =
        target ?? rows.where((e) => selected.contains('${e['id']}')).toList();
    if (items.isEmpty) return;
    String? destination;
    var effectiveAction = action;
    if (action == 'move') {
      destination = await _chooseFolder();
      if (destination == null) return;
      if (destination.isEmpty) {
        effectiveAction = 'remove';
        destination = null;
      }
    }
    await _perform(() async {
      final result = await widget.api.batchContracts(
        [
          for (final e in items) {'task_id': e['id'], 'version': e['version']},
        ],
        effectiveAction,
        folderId: destination,
      );
      _checkBatch(result['results']);
    });
  }

  void _checkBatch(dynamic results) {
    if (results is List) {
      final failed = results
          .whereType<Json>()
          .where((e) => e['success'] != true)
          .length;
      if (failed > 0) {
        throw ApiError(409, '$failed 份合同未处理，请检查权限或刷新版本后重试');
      }
    }
  }

  Future<String?> _chooseFolder() async {
    await _folders();
    if (!mounted) return null;
    return showDialog<String>(
      context: context,
      builder: (context) => SimpleDialog(
        title: const Text('移动到文件夹'),
        children: [
          SimpleDialogOption(
            onPressed: () => Navigator.pop(context, ''),
            child: const Text('移出文件夹'),
          ),
          for (final folder in folders)
            SimpleDialogOption(
              onPressed: () => Navigator.pop(context, '${folder['id']}'),
              child: Text('${folder['name']}'),
            ),
        ],
      ),
    );
  }

  Future<void> _manageFolders() async {
    await _folders();
    if (!mounted) return;
    await showModalBottomSheet<void>(
      context: context,
      isScrollControlled: true,
      builder: (context) => SafeArea(
        child: StatefulBuilder(
          builder: (context, refresh) => Padding(
            padding: const EdgeInsets.fromLTRB(18, 18, 18, 28),
            child: SizedBox(
              height: MediaQuery.sizeOf(context).height * .72,
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Row(
                    children: [
                      const Expanded(
                        child: Text(
                          '合同文件夹',
                          style: TextStyle(
                            fontSize: 18,
                            fontWeight: FontWeight.w800,
                          ),
                        ),
                      ),
                      IconButton(
                        tooltip: '新建文件夹',
                        onPressed: () async {
                          final name = await _folderNameDialog();
                          if (name == null || !mounted) return;
                          try {
                            await widget.api.createContractFolder(name);
                            if (!mounted) return;
                            await _folders();
                            if (mounted) refresh(() {});
                          } catch (e) {
                            if (mounted) _showError(e);
                          }
                        },
                        icon: const Icon(Icons.create_new_folder_outlined),
                      ),
                    ],
                  ),
                  Expanded(
                    child: ListView(
                      children: [
                        for (final folder in folders)
                          ListTile(
                            leading: const Icon(
                              Icons.folder_outlined,
                              color: _green,
                            ),
                            title: Text('${folder['name']}'),
                            subtitle: Text('${folder['count'] ?? 0} 份合同'),
                            trailing: PopupMenuButton<String>(
                              onSelected: (action) async {
                                try {
                                  if (action == 'rename') {
                                    final name = await _folderNameDialog(
                                      '${folder['name']}',
                                    );
                                    if (name != null) {
                                      await widget.api.renameContractFolder(
                                        '${folder['id']}',
                                        name,
                                      );
                                    }
                                  } else if (action == 'delete') {
                                    final ok = await _confirmFolderRemoval(
                                      '${folder['name']}',
                                    );
                                    if (ok) {
                                      await widget.api.deleteContractFolder(
                                        '${folder['id']}',
                                      );
                                    }
                                  }
                                } catch (e) {
                                  if (mounted) _showError(e);
                                }
                                if (!mounted) return;
                                await _folders();
                                if (mounted) refresh(() {});
                              },
                              itemBuilder: (_) => const [
                                PopupMenuItem(
                                  value: 'rename',
                                  child: Text('重命名'),
                                ),
                                PopupMenuItem(
                                  value: 'delete',
                                  child: Text('删除文件夹'),
                                ),
                              ],
                            ),
                          ),
                        if (folders.isEmpty)
                          const Padding(
                            padding: EdgeInsets.all(18),
                            child: Text('还没有文件夹'),
                          ),
                      ],
                    ),
                  ),
                ],
              ),
            ),
          ),
        ),
      ),
    );
    await _folders();
    await _load();
  }

  void _showError(Object error) {
    if (!mounted) return;
    ScaffoldMessenger.of(context)
        .showSnackBar(SnackBar(content: Text(_message(error))));
  }

  Future<String?> _folderNameDialog([String initial = '']) async {
    final value = await showDialog<String>(
      context: context,
      builder: (context) => _FolderNameDialog(
        initial: initial,
        title: initial.isEmpty ? '新建文件夹' : '重命名文件夹',
        label: '文件夹名称',
        maxLength: 80,
      ),
    );
    return value?.isEmpty == true ? null : value;
  }

  Future<bool> _confirmFolderRemoval(String name) async =>
      await showDialog<bool>(
        context: context,
        builder: (context) => AlertDialog(
          title: const Text('删除文件夹？'),
          content: Text('“$name”中的合同会移回全部合同，不会删除合同。'),
          actions: [
            TextButton(
              onPressed: () => Navigator.pop(context, false),
              child: const Text('取消'),
            ),
            FilledButton(
              onPressed: () => Navigator.pop(context, true),
              child: const Text('删除文件夹'),
            ),
          ],
        ),
      ) ??
      false;

  String _status(Json row) => switch (row['status']) {
    'review' => '待复核',
    'confirmed' => '已确认',
    'failed' => '审查失败',
    'queued' => '排队中',
    _ => '审查中',
  };

  String _date(Json row) {
    final value = DateTime.tryParse('${row['created_at'] ?? ''}')?.toLocal();
    if (value == null) return '创建时间待同步';
    return '${value.year}-${value.month.toString().padLeft(2, '0')}-${value.day.toString().padLeft(2, '0')}';
  }

  Future<void> _filters() async {
    try {
      assignees = await widget.api.contractAssignees();
    } catch (_) {
      assignees = [];
    }
    if (!mounted) return;
    final chosen = await showModalBottomSheet<Json>(
      context: context,
      isScrollControlled: true,
      builder: (context) {
        const statuses = {
          '',
          'review',
          'confirmed',
          'queued',
          'processing',
          'failed',
        };
        const types = {'', 'software', 'lease'};
        const risks = {'', 'high', 'medium', 'low', 'pending'};
        var nextStatus = statuses.contains(status) ? status : '';
        var nextType = types.contains(type) ? type : '';
        var nextRisk = risks.contains(risk) ? risk : '';
        var nextAssignee = assignees.any((e) => '${e['id']}' == assignee)
            ? assignee
            : '';
        return StatefulBuilder(
          builder: (context, refresh) => SafeArea(
            child: Padding(
              padding: const EdgeInsets.all(20),
              child: Column(
                mainAxisSize: MainAxisSize.min,
                children: [
                  const Text(
                    '筛选合同',
                    style: TextStyle(fontSize: 18, fontWeight: FontWeight.w800),
                  ),
                  DropdownButtonFormField<String>(
                    initialValue: nextType,
                    decoration: const InputDecoration(labelText: '合同类型'),
                    items: const [
                      DropdownMenuItem(value: '', child: Text('全部类型')),
                      DropdownMenuItem(value: 'software', child: Text('软件开发')),
                      DropdownMenuItem(value: 'lease', child: Text('房屋租赁')),
                    ],
                    onChanged: (v) => refresh(() => nextType = v ?? ''),
                  ),
                  DropdownButtonFormField<String>(
                    initialValue: nextRisk,
                    decoration: const InputDecoration(labelText: '风险等级'),
                    items: const [
                      DropdownMenuItem(value: '', child: Text('全部风险')),
                      DropdownMenuItem(value: 'high', child: Text('高风险')),
                      DropdownMenuItem(value: 'medium', child: Text('中风险')),
                      DropdownMenuItem(value: 'low', child: Text('低风险')),
                      DropdownMenuItem(value: 'pending', child: Text('待核实')),
                    ],
                    onChanged: (v) => refresh(() => nextRisk = v ?? ''),
                  ),
                  DropdownButtonFormField<String>(
                    initialValue: nextStatus,
                    decoration: const InputDecoration(labelText: '审查状态'),
                    items: const [
                      DropdownMenuItem(value: '', child: Text('全部状态')),
                      DropdownMenuItem(value: 'review', child: Text('待复核')),
                      DropdownMenuItem(value: 'confirmed', child: Text('已确认')),
                      DropdownMenuItem(value: 'queued', child: Text('排队中')),
                      DropdownMenuItem(value: 'processing', child: Text('审查中')),
                      DropdownMenuItem(value: 'failed', child: Text('审查失败')),
                    ],
                    onChanged: (v) => refresh(() => nextStatus = v ?? ''),
                  ),
                  DropdownButtonFormField<String>(
                    initialValue: nextAssignee,
                    isExpanded: true,
                    decoration: const InputDecoration(labelText: '负责人'),
                    items: [
                      const DropdownMenuItem(value: '', child: Text('所有负责人')),
                      for (final person in assignees)
                        DropdownMenuItem(
                          value: '${person['id']}',
                          child: Text(
                            '${person['name'] ?? person['id']} · ${switch (person['role']) {
                              'owner' => '所有者',
                              'reviewer' => '复核人',
                              _ => '成员',
                            }}',
                            overflow: TextOverflow.ellipsis,
                          ),
                        ),
                    ],
                    onChanged: (v) => refresh(() => nextAssignee = v ?? ''),
                  ),
                  const SizedBox(height: 14),
                  Row(
                    children: [
                      TextButton(
                        onPressed: () =>
                            Navigator.pop(context, {'clear': true}),
                        child: const Text('清除筛选'),
                      ),
                      const Spacer(),
                      FilledButton(
                        onPressed: () => Navigator.pop(context, {
                          'status': nextStatus,
                          'type': nextType,
                          'risk': nextRisk,
                          'assignee': nextAssignee,
                        }),
                        child: const Text('显示结果'),
                      ),
                    ],
                  ),
                ],
              ),
            ),
          ),
        );
      },
    );
    if (chosen == null) return;
    setState(() {
      status = chosen['clear'] == true ? '' : '${chosen['status']}';
      type = chosen['clear'] == true ? '' : '${chosen['type']}';
      risk = chosen['clear'] == true ? '' : '${chosen['risk']}';
      assignee = chosen['clear'] == true ? '' : '${chosen['assignee']}';
    });
    await _load();
  }

  Future<void> _toggleFavorite(Json row) => _perform(() async {
    final result = await widget.api.batchContracts([
      {'task_id': row['id'], 'version': row['version']},
    ], row['favorite'] == true ? 'unfavorite' : 'favorite');
    _checkBatch(result['results']);
  });

  Widget _risk(Json row, String key, String label, Color color) {
    final risks = row['risks'] is Json
        ? row['risks'] as Json
        : const <String, dynamic>{};
    return Text(
      '$label ${risks[key] ?? 0}',
      style: TextStyle(color: color, fontSize: 12, fontWeight: FontWeight.w700),
    );
  }

  Future<void> _upload() async {
    await widget.onUpload();
    if (mounted) await _load();
  }

  Future<void> _openOrSelect(String id) async {
    if (!selecting) {
      await widget.onOpen(id);
      if (mounted) await _load();
    } else if (selected.contains(id)) {
      setState(() => selected.remove(id));
    } else if (selected.length >= 100) {
      _showError(const ApiError(400, '最多选择 100 份合同，请分批操作。'));
    } else {
      setState(() => selected.add(id));
    }
  }

  Widget _contract(Json row) {
    final id = '${row['id'] ?? ''}';
    final state = _status(row);
    final risks = row['risks'] is Json
        ? row['risks'] as Json
        : const <String, dynamic>{};
    final assignees = row['assignees'] is List
        ? (row['assignees'] as List).whereType<Json>().toList()
        : <Json>[];
    return Card(
      margin: const EdgeInsets.only(bottom: 10),
      color: Colors.white,
      shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(18)),
      child: Padding(
        padding: const EdgeInsets.all(13),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              children: [
                if (selecting)
                  Checkbox(
                    value: selected.contains(id),
                    onChanged: (_) => _openOrSelect(id),
                  )
                else
                  IconButton(
                    tooltip: row['favorite'] == true ? '取消收藏' : '收藏合同',
                    onPressed: () => _toggleFavorite(row),
                    icon: Icon(
                      row['favorite'] == true
                          ? Icons.star_rounded
                          : Icons.star_border_rounded,
                      color: _gold,
                    ),
                  ),
                Expanded(
                  child: InkWell(
                    onTap: () => _openOrSelect(id),
                    child: Text(
                      '${row['title'] ?? row['original_filename'] ?? '未命名合同'}',
                      maxLines: 2,
                      overflow: TextOverflow.ellipsis,
                      style: const TextStyle(
                        color: _ink,
                        fontWeight: FontWeight.w800,
                      ),
                    ),
                  ),
                ),
                PopupMenuButton<String>(
                  tooltip: '合同操作',
                  onSelected: (v) {
                    if (v == 'rename') _rename(row);
                    if (v == 'delete') _confirmDelete(row);
                    if (v == 'favorite') _toggleFavorite(row);
                    if (v == 'move') _batch('move', [row]);
                  },
                  itemBuilder: (_) => [
                    if (row['can_rename'] == true)
                      const PopupMenuItem(value: 'rename', child: Text('重命名')),
                    const PopupMenuItem(value: 'move', child: Text('移动到文件夹')),
                    PopupMenuItem(
                      value: 'favorite',
                      child: Text(row['favorite'] == true ? '取消收藏' : '加入收藏'),
                    ),
                    if (row['can_delete'] == true)
                      const PopupMenuItem(value: 'delete', child: Text('删除')),
                  ],
                ),
              ],
            ),
            InkWell(
              onTap: () => _openOrSelect(id),
              child: Padding(
                padding: const EdgeInsets.only(left: 48, right: 6, bottom: 4),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(
                      '${row['contract_type'] == 'lease' ? '房屋租赁合同' : '软件开发合同'} · ${_date(row)}',
                      style: const TextStyle(color: _muted, fontSize: 12),
                    ),
                    if (assignees.isNotEmpty) ...[
                      const SizedBox(height: 5),
                      Text(
                        '负责人 ${assignees.map((e) => e['name'] ?? e['nickname'] ?? e['id']).join('、')}',
                        maxLines: 1,
                        overflow: TextOverflow.ellipsis,
                        style: const TextStyle(color: _muted, fontSize: 12),
                      ),
                    ],
                    const SizedBox(height: 6),
                    if (row['risk_incomplete'] == true)
                      const Padding(
                        padding: EdgeInsets.only(bottom: 6),
                        child: Text(
                          '审查结果不完整，待核实',
                          style: TextStyle(
                            color: _coral,
                            fontSize: 12,
                            fontWeight: FontWeight.w700,
                          ),
                        ),
                      ),
                    Wrap(
                      spacing: 12,
                      children: [
                        _risk(row, 'high', '高', _coral),
                        _risk(row, 'medium', '中', _gold),
                        _risk(row, 'low', '低', _green),
                        _risk(row, 'pending', '待核实', _muted),
                        Text(
                          '共 ${risks['total'] ?? 0}',
                          style: const TextStyle(color: _muted, fontSize: 12),
                        ),
                      ],
                    ),
                    const SizedBox(height: 6),
                    Container(
                      padding: const EdgeInsets.symmetric(
                        horizontal: 9,
                        vertical: 4,
                      ),
                      decoration: BoxDecoration(
                        color: row['status'] == 'failed'
                            ? const Color(0xffffe6e2)
                            : const Color(0xffdcefe7),
                        borderRadius: BorderRadius.circular(16),
                      ),
                      child: Text(
                        state,
                        style: TextStyle(
                          color: row['status'] == 'failed' ? _coral : _green,
                          fontSize: 12,
                          fontWeight: FontWeight.w700,
                        ),
                      ),
                    ),
                  ],
                ),
              ),
            ),
          ],
        ),
      ),
    );
  }

  @override
  Widget build(BuildContext context) => Scaffold(
    backgroundColor: _bg,
    appBar: AppBar(
      backgroundColor: _bg,
      title: Text(selecting ? '已选 ${selected.length} 份合同' : '合同管理'),
      actions: [
        IconButton(
          tooltip: '刷新',
          onPressed: loading
              ? null
              : () async {
                  await _folders();
                  await _load();
                },
          icon: const Icon(Icons.refresh),
        ),
        TextButton(
          onPressed: () => setState(() {
            selecting = !selecting;
            selected.clear();
          }),
          child: Text(selecting ? '取消' : '多选'),
        ),
      ],
    ),
    body: RefreshIndicator(
      onRefresh: () async {
        await _folders();
        await _load();
      },
      child: ListView(
        padding: const EdgeInsets.fromLTRB(16, 8, 16, 28),
        children: [
          Row(
            children: [
              Expanded(
                child: Container(
                  padding: const EdgeInsets.all(17),
                  decoration: BoxDecoration(
                    borderRadius: BorderRadius.circular(20),
                    gradient: const LinearGradient(
                      colors: [Color(0xff004f4b), Color(0xff078a77)],
                    ),
                  ),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      const Text(
                        '合同工作区',
                        style: TextStyle(color: Color(0xffbff1e4)),
                      ),
                      const SizedBox(height: 5),
                      Text(
                        '$total 份当前结果',
                        style: const TextStyle(
                          color: Colors.white,
                          fontSize: 19,
                          fontWeight: FontWeight.w800,
                        ),
                      ),
                    ],
                  ),
                ),
              ),
              const SizedBox(width: 10),
              SizedBox(
                width: 88,
                child: GlassButton(
                  label: '导入',
                  icon: Icons.add,
                  onPressed: _upload,
                ),
              ),
            ],
          ),
          const SizedBox(height: 12),
          TextField(
            controller: search,
            textInputAction: TextInputAction.search,
            onSubmitted: (_) => _load(),
            decoration: InputDecoration(
              prefixIcon: const Icon(Icons.search),
              hintText: '搜索合同名称',
              suffixIcon: IconButton(
                tooltip: '清空搜索',
                onPressed: () {
                  search.clear();
                  _load();
                },
                icon: const Icon(Icons.close),
              ),
              filled: true,
              fillColor: Colors.white,
              border: OutlineInputBorder(
                borderRadius: BorderRadius.circular(16),
                borderSide: BorderSide.none,
              ),
            ),
          ),
          const SizedBox(height: 8),
          Row(
            children: [
              Expanded(
                child: DropdownButtonFormField<String>(
                  initialValue: favorites ? 'favorites' : folderId ?? '',
                  decoration: const InputDecoration(labelText: '范围'),
                  items: [
                    const DropdownMenuItem(value: '', child: Text('全部合同')),
                    const DropdownMenuItem(
                      value: 'favorites',
                      child: Text('我的收藏'),
                    ),
                    for (final folder in folders)
                      DropdownMenuItem(
                        value: '${folder['id']}',
                        child: Text('${folder['name']}'),
                      ),
                  ],
                  onChanged: (v) {
                    setState(() {
                      favorites = v == 'favorites';
                      folderId = favorites || v == null || v.isEmpty ? null : v;
                    });
                    _load();
                  },
                ),
              ),
              IconButton(
                tooltip: '管理文件夹',
                onPressed: _manageFolders,
                icon: const Icon(Icons.create_new_folder_outlined),
              ),
              IconButton(
                tooltip: '更多筛选',
                onPressed: _filters,
                icon: Badge(
                  isLabelVisible: [
                    status,
                    type,
                    risk,
                    assignee,
                  ].any((e) => e.isNotEmpty),
                  child: const Icon(Icons.tune),
                ),
              ),
            ],
          ),
          const SizedBox(height: 6),
          SingleChildScrollView(
            scrollDirection: Axis.horizontal,
            child: Row(
              children: [
                for (final pair in const {
                  '': '全部',
                  'review': '待复核',
                  'confirmed': '已确认',
                  'processing': '审查中',
                  'failed': '审查失败',
                }.entries)
                  Padding(
                    padding: const EdgeInsets.only(right: 6),
                    child: ChoiceChip(
                      label: Text(pair.value),
                      selected: status == pair.key,
                      onSelected: (_) {
                        setState(() => status = pair.key);
                        _load();
                      },
                    ),
                  ),
              ],
            ),
          ),
          if (selecting && selected.isNotEmpty) ...[
            const SizedBox(height: 6),
            Wrap(
              spacing: 6,
              children: [
                ActionChip(
                  label: const Text('移动'),
                  onPressed: () => _batch('move'),
                ),
                ActionChip(
                  label: const Text('收藏'),
                  onPressed: () => _batch('favorite'),
                ),
                ActionChip(
                  label: const Text('取消收藏'),
                  onPressed: () => _batch('unfavorite'),
                ),
                ActionChip(
                  label: const Text('移出文件夹'),
                  onPressed: () => _batch('remove'),
                ),
                ActionChip(
                  label: const Text('删除'),
                  onPressed: () async {
                    final ok = await showDialog<bool>(
                      context: context,
                      builder: (c) => AlertDialog(
                        title: const Text('删除已选合同？'),
                        content: Text('将逐份删除 ${selected.length} 份合同及其审查记录。'),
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
                    if (ok == true) await _batch('delete');
                  },
                ),
              ],
            ),
          ],
          if (error != null)
            Card(
              child: ListTile(
                leading: const Icon(Icons.error_outline, color: _coral),
                title: Text(error!),
                trailing: TextButton(
                  onPressed: () async {
                    await _folders();
                    await _load();
                  },
                  child: const Text('重试'),
                ),
              ),
            ),
          const SizedBox(height: 9),
          if (!loading && rows.isEmpty && error == null)
            Card(
              child: Padding(
                padding: const EdgeInsets.all(22),
                child: Column(
                  children: [
                    const Icon(
                      Icons.folder_open_outlined,
                      size: 42,
                      color: _green,
                    ),
                    const SizedBox(height: 8),
                    Text(
                      favorites ||
                              folderId != null ||
                              search.text.isNotEmpty ||
                              [
                                status,
                                type,
                                risk,
                                assignee,
                              ].any((e) => e.isNotEmpty)
                          ? '没有符合条件的合同'
                          : '还没有合同',
                      style: const TextStyle(fontWeight: FontWeight.w700),
                    ),
                    const SizedBox(height: 8),
                    GlassButton(
                      label: '导入 DOCX 合同',
                      icon: Icons.add,
                      onPressed: _upload,
                    ),
                  ],
                ),
              ),
            ),
          for (final row in rows) _contract(row),
          if (loading)
            const Center(
              child: Padding(
                padding: EdgeInsets.all(18),
                child: CircularProgressIndicator(),
              ),
            ),
          if (!loading && more)
            Center(
              child: TextButton(
                onPressed: () => _load(append: true),
                child: const Text('加载更多合同'),
              ),
            ),
          if (!loading && rows.isNotEmpty)
            Center(
              child: Text(
                '${rows.length} 份合同 · $folderName',
                style: const TextStyle(color: _muted, fontSize: 12),
              ),
            ),
        ],
      ),
    ),
  );
}

class _FolderNameDialog extends StatefulWidget {
  const _FolderNameDialog({
    required this.initial,
    required this.title,
    required this.label,
    required this.maxLength,
  });

  final String initial;
  final String title;
  final String label;
  final int maxLength;

  @override
  State<_FolderNameDialog> createState() => _FolderNameDialogState();
}

class _FolderNameDialogState extends State<_FolderNameDialog> {
  late final TextEditingController controller;

  @override
  void initState() {
    super.initState();
    controller = TextEditingController(text: widget.initial);
  }

  @override
  void dispose() {
    controller.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => AlertDialog(
    title: Text(widget.title),
    content: TextField(
      controller: controller,
      autofocus: true,
      maxLength: widget.maxLength,
      decoration: InputDecoration(labelText: widget.label),
    ),
    actions: [
      TextButton(
        onPressed: () => Navigator.pop(context),
        child: const Text('取消'),
      ),
      FilledButton(
        onPressed: () => Navigator.pop(context, controller.text.trim()),
        child: const Text('保存'),
      ),
    ],
  );
}

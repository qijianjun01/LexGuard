import 'package:flutter/material.dart';

import 'api.dart';
import 'glass.dart';
import 'task_page.dart';

class TodoPage extends StatefulWidget {
  const TodoPage({super.key, required this.api});
  final ReviewApi api;
  @override
  State<TodoPage> createState() => _TodoPageState();
}

class _TodoPageState extends State<TodoPage> {
  static const labels = ['全部', '待我处理', '需重办'];
  static const titles = {
    'review': '继续复核合同',
  };
  int group(Json row) =>
      row['status'] == 'changes_requested' ? 2 : 1;

  int selected = 0, offset = 0;
  bool busy = false, more = false;
  String? error;
  final List<Json> items = [];

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load({bool append = false}) async {
    if (busy) return;
    setState(() {
      busy = true;
      error = null;
      if (!append) {
        items.clear();
        more = false;
        offset = 0;
      }
    });
    try {
      final next = await widget.api.todos(offset: offset);
      if (!mounted) return;
      final seen = items.map(keyFor).toSet();
      items.addAll(next.where((item) => seen.add(keyFor(item))));
      offset += next.length;
      more = next.length == 40;
    } catch (e) {
      error = e is ApiError ? e.message : '待办同步失败，请稍后重试';
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  String keyFor(Json r) => "${r['id']}/${r['kind']}/${r['finding_id']}";

  Future<void> _open(Json item) async {
    if (busy) return;
    await Navigator.push(
      context,
      MaterialPageRoute<void>(
        builder: (_) => TaskPage(
          api: widget.api,
          id: item['id'] as String,
          initialSection: 0,
          initialFindingId: item['kind'] == 'assignment'
              ? item['finding_id'] as String?
              : null,
        ),
      ),
    );
    if (mounted) await _load();
  }

  Widget _card(Json row) {
    final id = (row['id'] as String).split('-').first.toUpperCase();
    final label = row['contract_type'] == 'lease' ? '房屋租赁合同' : '软件开发合同';
    final category = group(row);
    final color = category == 2
        ? const Color(0xffaa4939)
        : const Color(0xff006a60);
    final state = row['kind'] == 'assignment'
        ? switch (row['status']) {
            'in_review' => '处理中',
            'changes_requested' => '需重办',
            _ => '待处理',
          }
        : labels[category];
    return Card(
      margin: const EdgeInsets.only(bottom: 10),
      shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(18)),
      child: ListTile(
        contentPadding: const EdgeInsets.symmetric(horizontal: 16, vertical: 8),
        title: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(
              state,
              style: TextStyle(
                fontSize: 13,
                fontWeight: FontWeight.w600,
                color: color,
              ),
            ),
            const SizedBox(height: 4),
            Text(
              titles[row['kind']] ?? row['title']?.toString() ?? '条款复核',
              style: const TextStyle(fontWeight: FontWeight.w700),
            ),
          ],
        ),
        subtitle: Padding(
          padding: const EdgeInsets.only(top: 5),
          child: Text('$label · $id'),
        ),
        trailing: const Icon(Icons.chevron_right),
        onTap: busy ? null : () => _open(row),
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final visible = items
        .where((item) => selected == 0 || selected == group(item))
        .toList();
    return Scaffold(
      backgroundColor: const Color(0xffeff6f3),
      appBar: AppBar(
        title: const Text('我的待办'),
        actions: [
          IconButton(
            icon: const Icon(Icons.refresh_rounded),
            tooltip: '刷新待办',
            onPressed: busy ? null : () => _load(),
          ),
        ],
      ),
      body: SafeArea(
        child: RefreshIndicator(
          onRefresh: () => _load(),
          child: ListView(
            padding: const EdgeInsets.fromLTRB(16, 8, 16, 26),
            physics: const AlwaysScrollableScrollPhysics(),
            children: [
              Wrap(
                spacing: 6,
                runSpacing: 6,
                children: [
                  for (final (index, label) in labels.indexed)
                    ChoiceChip(
                      label: Text(label),
                      showCheckmark: false,
                      selected: selected == index,
                      onSelected: (_) => setState(() => selected = index),
                    ),
                ],
              ),
              const SizedBox(height: 16),
              ...visible.map(_card),
              if (busy)
                const Center(child: CircularProgressIndicator())
              else if (error != null) ...[
                Text(error!, style: const TextStyle(color: Color(0xffaa4939))),
                const SizedBox(height: 12),
                GlassButton(label: '重试', onPressed: () => _load()),
              ] else if (more)
                GlassButton(
                  label: '加载更多待办',
                  primary: false,
                  onPressed: () => _load(append: true),
                )
              else if (visible.isEmpty)
                Center(child: Text(selected == 0 ? '暂无待办' : '此分类暂无待办')),
            ],
          ),
        ),
      ),
    );
  }
}

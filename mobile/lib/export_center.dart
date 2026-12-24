import 'dart:typed_data';

import 'package:flutter/material.dart';

import 'api.dart';
import 'files.dart';
import 'glass.dart';
import 'version_comparison.dart';

const _teal = Color(0xff006a60);
const _ink = Color(0xff102f32);
const _muted = Color(0xff536d69);
const _bg = Color(0xffeff6f3);
const _red = Color(0xffa33931);

Future<String?> _format(BuildContext context) => showModalBottomSheet<String>(
  context: context,
  useSafeArea: true,
  builder: (ctx) => Column(
    mainAxisSize: MainAxisSize.min,
    children: [
      const ListTile(
        title: Text(
          '履约待办清单',
          style: TextStyle(fontSize: 19, fontWeight: FontWeight.w700),
        ),
      ),
      ListTile(
        leading: const Icon(Icons.table_view, color: _teal),
        title: const Text('Excel 工作簿'),
        subtitle: const Text('XLSX · 统计和筛选各期金额'),
        onTap: () => Navigator.pop(ctx, 'xlsx'),
      ),
      ListTile(
        leading: const Icon(Icons.article_outlined, color: _teal),
        title: const Text('Word 文档'),
        subtitle: const Text('DOCX · 查阅与打印'),
        onTap: () => Navigator.pop(ctx, 'docx'),
      ),
      const SizedBox(height: 12),
    ],
  ),
);

String _error(Object e) => switch (e) {
  ApiError() => e.message,
  FilesException() => e.message,
  _ => '文件生成失败，请重新打开导出中心后重试',
};

Future<String> _save(
  BuildContext context,
  Future<Uint8List> file,
  String name,
) async {
  final bytes = await file;
  if (!context.mounted) return '';
  if (bytes.isEmpty) throw const FilesException('服务返回了空文件，请重试');
  return await saveExport(bytes, name) ? '文件已保存' : '已取消保存';
}

Future<String> exportCalendar(
  BuildContext context,
  ExportApi api,
  Json filters,
) async {
  final format = await _format(context);
  if (format == null || !context.mounted) return '';
  try {
    return await _save(
      context,
      api.calendarExport(filters, format),
      'LexGuard-履约待办清单.$format',
    );
  } on ApiError catch (e) {
    if (e.status == 422) return '没有可导出的履约事项，请检查日期和筛选条件';
    return e.message;
  } catch (e) {
    return _error(e);
  }
}

class ExportCenter extends StatefulWidget {
  const ExportCenter({
    super.key,
    required this.api,
    required this.task,
    required this.owner,
    required this.versions,
    this.from,
    this.to,
  });
  final ReviewApi api;
  final Json task;
  final bool owner;
  final List<Json> versions;
  final String? from, to;
  @override
  State<ExportCenter> createState() => _ExportCenterState();
}

class _ExportCenterState extends State<ExportCenter> {
  bool busy = false;
  String? notice;
  String? from, to;
  ExportApi get service => widget.api as ExportApi;
  Json get task => widget.task;
  String get id => task['id'] as String;

  @override
  void initState() {
    super.initState();
    if (widget.versions.length > 1) {
      from = widget.from ?? widget.versions[1]['version'] as String?;
      to = widget.to ?? widget.versions.first['version'] as String?;
    }
  }

  Future<void> _run(Future<String> Function() action) async {
    if (busy) return;
    setState(() {
      busy = true;
      notice = null;
    });
    try {
      final result = await action();
      if (mounted && result.isNotEmpty) {
        ScaffoldMessenger.of(context)
          ..hideCurrentSnackBar()
          ..showSnackBar(SnackBar(content: Text(result)));
      }
    } catch (e) {
      if (mounted) setState(() => notice = _error(e));
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  Future<String> _tracked() async {
    final preview = await service.revisionPreview(task);
    if (!mounted) return '';
    final applied = (preview['applied'] as List).whereType<Json>().toList();
    final pending = (preview['pending'] as List).whereType<Json>().toList();
    final approved = await Navigator.of(context).push<bool>(
      MaterialPageRoute(
        builder: (context) => _TrackedPreview(
          applied: applied,
          pending: pending,
          skipped: preview['skipped'] as int,
        ),
      ),
    );
    if (!mounted || approved != true || applied.isEmpty) return '';
    return _save(
      context,
      service.trackedDocx(task, preview['preview_id'] as String),
      'LexGuard-原生修订稿.docx',
    );
  }

  void _version(bool first, String? value) {
    if (value == null) return;
    setState(() {
      if (first) {
        if (to == value) to = from;
        from = value;
      } else {
        if (from == value) from = to;
        to = value;
      }
    });
  }

  Widget _file(
    IconData icon,
    String name,
    String subtitle,
    Future<String> Function()? action, {
    Widget? child,
  }) => Card(
    elevation: 0,
    margin: const EdgeInsets.only(bottom: 10),
    color: Colors.white,
    shape: RoundedRectangleBorder(
      borderRadius: BorderRadius.circular(18),
      side: const BorderSide(color: Color(0xffd9e8e1)),
    ),
    child: Column(
      children: [
        ListTile(
          contentPadding: const EdgeInsets.symmetric(
            horizontal: 14,
            vertical: 7,
          ),
          title: Text(
            name,
            style: const TextStyle(fontWeight: FontWeight.w700),
          ),
          subtitle: Text(
            subtitle,
            style: const TextStyle(height: 1.5, color: _muted, fontSize: 13),
          ),
          leading: Icon(icon, color: action == null ? _muted : _teal),
          trailing: Icon(
            action == null ? Icons.lock_outline : Icons.chevron_right,
            size: 21,
          ),
          enabled: action != null && !busy,
          onTap: busy || action == null ? null : () => _run(action),
        ),
        if (child != null)
          Padding(
            padding: const EdgeInsets.fromLTRB(13, 2, 13, 14),
            child: child,
          ),
      ],
    ),
  );

  @override
  Widget build(BuildContext context) {
    final confirmed = task['status'] == 'confirmed';
    final restored = task['mapping_available'] != false;
    final ready = confirmed && widget.owner && restored;
    final blocked = !restored
        ? '请先恢复脱敏映射'
        : !widget.owner
        ? '由合同所有者导出'
        : '请先完成复核和合同确认';
    final canCompare = from != null && to != null && from != to;
    final current = widget.versions
        .where((r) => r['version'] == task['version'])
        .firstOrNull;
    return Scaffold(
      backgroundColor: _bg,
      appBar: AppBar(title: const Text('导出中心'), backgroundColor: _bg),
      body: SafeArea(
        child: ListView(
          padding: const EdgeInsets.fromLTRB(16, 6, 16, 30),
          children: [
            Container(
              padding: const EdgeInsets.all(19),
              decoration: BoxDecoration(
                borderRadius: BorderRadius.circular(21),
                gradient: const LinearGradient(
                  colors: [Color(0xff004f4b), Color(0xff078a77)],
                ),
              ),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(
                    '${task['title'] ?? '合同审查'}',
                    style: const TextStyle(
                      color: Colors.white,
                      fontSize: 20,
                      fontWeight: FontWeight.bold,
                    ),
                  ),
                  const SizedBox(height: 8),
                  Text(
                    [
                      if (current != null) versionTitle(current),
                      confirmed ? '已确认' : '待复核',
                      '决定版本 ${task['decision_version']}',
                    ].join('  ·  '),
                    style: const TextStyle(color: Color(0xffd5f1e8)),
                  ),
                ],
              ),
            ),
            const SizedBox(height: 15),
            if (busy) const LinearProgressIndicator(color: _teal),
            if (notice != null)
              Padding(
                padding: const EdgeInsets.all(10),
                child: Text(notice!, style: const TextStyle(color: _red)),
              ),
            _file(
              Icons.compare_outlined,
              '修订对照稿',
              ready ? 'DOCX · 原文、确认文本、依据和未决事项' : blocked,
              ready
                  ? () => _save(
                      context,
                      widget.api.export(task),
                      'LexGuard-修订对照稿.docx',
                    )
                  : null,
            ),
            _file(
              Icons.rate_review_outlined,
              'Word 原生修订稿',
              ready ? 'DOCX · 先预览，在 Word 中逐条接受或拒绝' : blocked,
              ready ? _tracked : null,
            ),
            _file(
              Icons.fact_check_outlined,
              '独立风险审查报告',
              !restored
                  ? blocked
                  : confirmed
                  ? 'DOCX · 风险、证据、法源和复核记录'
                  : 'DOCX · 标注待复核状态，供审查参考',
              restored
                  ? () => _save(
                      context,
                      service.riskReport(task),
                      'LexGuard-风险审查报告.docx',
                    )
                  : null,
            ),
            _file(
              Icons.event_note_outlined,
              '履约待办清单',
              'DOCX / XLSX · 当前合同版本的全部履约事项',
              () => exportCalendar(context, service, {
                'task_id': id,
                'version': task['version'],
              }),
            ),
            _file(
              Icons.difference_outlined,
              '版本差异对照稿',
              canCompare ? 'DOCX · 选择两个版本后点此导出' : '需至少两个合同版本',
              canCompare
                  ? () => _save(
                      context,
                      widget.api.exportVersionComparison(id, from!, to!),
                      'LexGuard-版本差异对照稿.docx',
                    )
                  : null,
              child: canCompare
                  ? VersionSelector(
                      key: ValueKey('$from-$to'),
                      rows: widget.versions,
                      from: from,
                      to: to,
                      enabled: !busy,
                      onSelect: _version,
                    )
                  : null,
            ),
            const Text(
              '导出文件可能含合同原文和个人信息，请确认保存位置及接收方权限。',
              style: TextStyle(fontSize: 13, color: _muted),
            ),
          ],
        ),
      ),
    );
  }
}

class _TrackedPreview extends StatelessWidget {
  const _TrackedPreview({
    required this.applied,
    required this.pending,
    required this.skipped,
  });
  final List<Json> applied, pending;
  final int skipped;
  @override
  Widget build(BuildContext context) => Scaffold(
    backgroundColor: _bg,
    appBar: AppBar(title: const Text('原生修订预览'), backgroundColor: _bg),
    body: SafeArea(
      child: ListView(
        padding: const EdgeInsets.fromLTRB(16, 8, 16, 28),
        children: [
          Text(
            '可写入 ${applied.length} 项  ·  待处理 ${pending.length} 项  ·  已跳过 $skipped 项',
            style: const TextStyle(
              fontWeight: FontWeight.bold,
              color: _ink,
              fontSize: 16,
            ),
          ),
          const SizedBox(height: 10),
          const Text(
            '仅修改合同副本。请逐项核对删除和新增内容，再导出供 Word 审阅。',
            style: TextStyle(color: _muted),
          ),
          if (pending.isNotEmpty) ...[
            const SizedBox(height: 16),
            const Text(
              '以下内容保留原文',
              style: TextStyle(
                color: Color(0xff906300),
                fontWeight: FontWeight.w700,
              ),
            ),
            for (final item in pending)
              Card(
                elevation: 0,
                color: const Color(0xfffff4dc),
                child: ListTile(
                  title: Text("${item['anchor']} · ${item['title']}"),
                  subtitle: Text("${item['reason']}"),
                ),
              ),
          ],
          if (applied.isEmpty)
            const Padding(
              padding: EdgeInsets.symmetric(vertical: 24),
              child: Text('没有可安全写入的修订。请返回查看修订对照稿。'),
            ),
          for (final item in applied)
            Card(
              color: Colors.white,
              margin: const EdgeInsets.only(top: 12),
              elevation: 0,
              child: Padding(
                padding: const EdgeInsets.all(16),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(
                      "${item['anchor']} · ${item['title']}",
                      style: const TextStyle(
                        color: _ink,
                        fontWeight: FontWeight.bold,
                      ),
                    ),
                    const SizedBox(height: 10),
                    const Text(
                      '删除',
                      style: TextStyle(color: _red, fontSize: 12),
                    ),
                    SelectableText(
                      "${item['original']}",
                      style: const TextStyle(
                        color: _red,
                        decoration: TextDecoration.lineThrough,
                        decorationColor: _red,
                        height: 1.6,
                      ),
                    ),
                    const SizedBox(height: 10),
                    const Text(
                      '新增',
                      style: TextStyle(color: _teal, fontSize: 12),
                    ),
                    SelectableText(
                      "${item['text']}",
                      style: const TextStyle(
                        color: _teal,
                        decoration: TextDecoration.underline,
                        decorationColor: _teal,
                        height: 1.6,
                      ),
                    ),
                  ],
                ),
              ),
            ),
          if (applied.isNotEmpty) ...[
            const SizedBox(height: 18),
            GlassButton(
              label: '确认导出 ${applied.length} 项修订',
              icon: Icons.file_download_outlined,
              onPressed: () => Navigator.pop(context, true),
            ),
          ],
        ],
      ),
    ),
  );
}

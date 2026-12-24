import 'package:flutter/material.dart';

import 'api.dart';

String versionTitle(Json row) {
  final number = row['number'];
  if (number != null) return '版本 $number';
  final id = row['version']?.toString() ?? '';
  return id.isEmpty ? '合同版本' : '版本 ${id.length > 8 ? id.substring(0, 8) : id}';
}

class VersionSelector extends StatelessWidget {
  const VersionSelector({
    super.key,
    required this.rows,
    required this.from,
    required this.to,
    required this.enabled,
    required this.onSelect,
  });

  final List<Json> rows;
  final String? from, to;
  final bool enabled;
  final void Function(bool, String?) onSelect;

  @override
  Widget build(BuildContext context) {
    final seen = <String>{};
    final options = rows.where((r) {
      final id = r['version']?.toString() ?? '';
      return id.isNotEmpty && seen.add(id);
    }).toList();
    Widget selector(bool isFrom) => DropdownButtonFormField<String>(
      key: ValueKey(isFrom ? 'version-from' : 'version-to'),
      initialValue: isFrom ? from : to,
      isExpanded: true,
      decoration: InputDecoration(labelText: isFrom ? '原版本' : '目标版本'),
      items: [
        for (final row in options)
          DropdownMenuItem(
            value: row['version'].toString(),
            child: Text(versionTitle(row), overflow: TextOverflow.ellipsis),
          ),
      ],
      onChanged: enabled ? (value) => onSelect(isFrom, value) : null,
    );
    return LayoutBuilder(
      builder: (context, size) {
        if (size.maxWidth < 245 ||
            MediaQuery.textScalerOf(context).scale(16) > 21) {
          return Column(
            children: [
              selector(true),
              const SizedBox(height: 8),
              selector(false),
            ],
          );
        }
        return Row(
          children: [
            Expanded(child: selector(true)),
            const Padding(
              padding: EdgeInsets.symmetric(horizontal: 6),
              child: Icon(Icons.arrow_forward, size: 18),
            ),
            Expanded(child: selector(false)),
          ],
        );
      },
    );
  }
}

class VersionComparison extends StatelessWidget {
  const VersionComparison({super.key, required this.value});
  final Json value;

  static const ink = Color(0xff006a60);
  static const muted = Color(0xff536d69);
  static const alert = Color(0xffb5483c);

  Json _map(dynamic data) => data is Json ? data : <String, dynamic>{};
  List<Json> _rows(dynamic data) =>
      data is List ? data.whereType<Json>().toList() : <Json>[];
  String _text(dynamic data) => data?.toString() ?? '';

  Widget _line(String text, {Color color = muted}) => Padding(
    padding: const EdgeInsets.only(top: 4),
    child: Text(text, style: TextStyle(color: color, height: 1.45)),
  );

  Widget _box(List<Widget> children) => Container(
    width: double.infinity,
    margin: const EdgeInsets.only(top: 8),
    padding: const EdgeInsets.all(10),
    decoration: BoxDecoration(
      color: Colors.white.withValues(alpha: .75),
      borderRadius: BorderRadius.circular(10),
    ),
    child: Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: children,
    ),
  );

  Widget _stats(Json risk) {
    Widget row(String label, List<String> cells, {bool header = false}) =>
        Padding(
          padding: const EdgeInsets.symmetric(vertical: 4),
          child: Row(
            children: [
              Expanded(
                flex: 2,
                child: Text(label, style: const TextStyle(color: muted)),
              ),
              for (final cell in cells)
                Expanded(
                  child: Text(
                    cell,
                    textAlign: TextAlign.center,
                    style: TextStyle(
                      color: header ? muted : ink,
                      fontWeight: header ? FontWeight.normal : FontWeight.w700,
                    ),
                  ),
                ),
            ],
          ),
        );
    Widget values(String label, dynamic stats) {
      if (stats is! Json) return _line('$label  暂无统计');
      return row(label, [
        for (final key in ['high', 'medium', 'low', 'total'])
          stats[key]?.toString() ?? '—',
      ]);
    }

    return _box([
      row('风险等级', ['高', '中', '低', '合计'], header: true),
      values('原版本', risk['before']),
      values('目标版本', risk['after']),
    ]);
  }

  Widget _riskRow(Json row) {
    final kind = _text(row['kind']);
    final label =
        {
          'added': '新增',
          'resolved': '已消除（新版未检出）',
          'upgraded': '等级升高',
          'downgraded': '等级降低',
          'unchanged': '等级未变',
          'uncertain': '待核实',
        }[kind] ??
        '待核实';
    final old = _map(row['old']);
    final next = _map(row['new']);
    String describe(Json item) {
      final level =
          {'high': '高', 'medium': '中', 'low': '低'}[item['severity']] ?? '';
      return [
        if (level.isNotEmpty) level,
        _text(item['title']),
        _text(item['anchor']),
      ].where((v) => v.isNotEmpty).join(' · ');
    }

    return _box([
      Text(
        label,
        style: TextStyle(
          color: kind == 'added' || kind == 'upgraded' ? alert : ink,
          fontWeight: FontWeight.w700,
        ),
      ),
      if (old.isNotEmpty) _line('原版本  ${describe(old)}'),
      if (next.isNotEmpty) _line('目标版本  ${describe(next)}'),
      if (_text(row['notice']).isNotEmpty) _line(_text(row['notice'])),
    ]);
  }

  Widget _diffRow(Json row) {
    final kind = _text(row['kind']);
    final moved = row['moved'] == true;
    final renumbered = row['renumbered'] == true;
    final old = _map(row['old']);
    final next = _map(row['new']);
    final labels = <String>[
      if (kind != 'unchanged') ...[
        {'added': '新增', 'removed': '删除', 'changed': '修改'}[kind] ?? '变化',
      ],
      if (moved) '移动',
      if (renumbered) '重新编号',
    ];
    return _box([
      Text(
        labels.join(' · '),
        style: const TextStyle(color: ink, fontWeight: FontWeight.w700),
      ),
      if (row['ambiguous'] == true) _line('条款匹配待核实'),
      if (old.isNotEmpty)
        _line('原版本 · ${_text(old['anchor'])}\n${_text(old['text'])}'),
      if (next.isNotEmpty)
        _line('目标版本 · ${_text(next['anchor'])}\n${_text(next['text'])}'),
    ]);
  }

  @override
  Widget build(BuildContext context) {
    final counts = _map(value['counts']);
    final movement = _map(value['movement_counts']);
    final risk = _map(value['risk_comparison']);
    final riskCounts = _map(risk['counts']);
    final changes = _rows(value['changes'])
        .where(
          (r) =>
              r['kind'] != 'unchanged' ||
              r['moved'] == true ||
              r['renumbered'] == true,
        )
        .toList();
    final status =
        {
          'complete': '统计完整',
          'partial': '部分数据待核实',
          'unavailable': '暂无可用风险对比',
        }[risk['status']] ??
        '风险数据待同步';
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
          const Text(
            '版本差异',
            style: TextStyle(color: ink, fontWeight: FontWeight.w700),
          ),
          _line(
            '修改 ${counts['changed'] ?? 0} · 新增 ${counts['added'] ?? 0} · 删除 ${counts['removed'] ?? 0} · 未变 ${counts['unchanged'] ?? 0}',
            color: ink,
          ),
          _line(
            '移动 ${movement['moved'] ?? 0} · 重新编号 ${movement['renumbered'] ?? 0}',
          ),
          const SizedBox(height: 12),
          const Text(
            '风险变化',
            style: TextStyle(color: ink, fontWeight: FontWeight.w700),
          ),
          _line(status),
          if (_text(risk['notice']).isNotEmpty) _line(_text(risk['notice'])),
          if (risk.isNotEmpty) _stats(risk),
          if (risk['status'] == 'partial' || risk['status'] == 'complete') ...[
            _line(
              '新增 ${riskCounts['added'] ?? 0} · 已消除 ${riskCounts['resolved'] ?? 0} · 升高 ${riskCounts['upgraded'] ?? 0} · 降低 ${riskCounts['downgraded'] ?? 0} · 未变 ${riskCounts['unchanged'] ?? 0} · 待核实 ${riskCounts['uncertain'] ?? 0}',
            ),
            ..._rows(risk['changes']).map(_riskRow),
          ],
          if (changes.isNotEmpty) ...[
            const SizedBox(height: 12),
            const Text(
              '条款变化',
              style: TextStyle(color: ink, fontWeight: FontWeight.w700),
            ),
            ...changes.map(_diffRow),
          ],
        ],
      ),
    );
  }
}

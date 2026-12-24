import 'dart:async';

import 'package:flutter/material.dart';

import 'api.dart';
import 'contract_library.dart';
export 'calendar_page.dart';
import 'glass.dart';

const _workInk = Color(0xff102f32);
const _workGreen = Color(0xff006a60);
const _workMuted = Color(0xff536d69);
const _workBg = Color(0xffeff6f3);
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
    this.api,
    this.onChanged,
  });

  final List<Json> rows;
  final OpenContract onOpen;
  final DeleteContract onDelete;
  final FutureOr<void> Function() onUpload;
  final ContractLibraryApi? api;
  final Future<void> Function()? onChanged;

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
    if (widget.api != null) {
      return ContractLibraryPage(
        api: widget.api!,
        onOpen: widget.onOpen,
        onUpload: widget.onUpload,
        onChanged: widget.onChanged,
      );
    }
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

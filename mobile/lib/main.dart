import 'package:flutter/foundation.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_localizations/flutter_localizations.dart';

import 'account_client.dart';
import 'account_pages.dart';
import 'api.dart';
import 'session_store.dart';
import 'files.dart';
import 'glass.dart';
import 'knowledge_page.dart';
import 'task_page.dart';
import 'todo_page.dart';
import 'workbench.dart';

void main() => runApp(const LexGuard());

const ink = Color(0xff102f32),
    green = Color(0xff006a60),
    muted = Color(0xff536d69),
    bg = Color(0xffeff6f3);

class LexGuard extends StatelessWidget {
  const LexGuard({super.key, this.api});
  final ReviewApi? api;
  @override
  Widget build(BuildContext context) => MaterialApp(
    title: '契盾 LexGuard',
    debugShowCheckedModeBanner: false,
    locale: const Locale('zh', 'CN'),
    supportedLocales: const [Locale('zh', 'CN')],
    localizationsDelegates: GlobalMaterialLocalizations.delegates,
    theme: ThemeData(
      useMaterial3: true,
      scaffoldBackgroundColor: bg,
      colorScheme: ColorScheme.fromSeed(seedColor: green)
          .copyWith(primary: green, onSurface: ink, surface: Colors.white),
      appBarTheme: const AppBarTheme(
        backgroundColor: bg,
        foregroundColor: ink,
        centerTitle: false,
        surfaceTintColor: Colors.transparent,
      ),
      cardTheme: const CardThemeData(
        elevation: 0,
        color: Colors.white,
        surfaceTintColor: Colors.transparent,
      ),
      inputDecorationTheme: InputDecorationTheme(
        filled: true,
        fillColor: bg,
        border: OutlineInputBorder(
          borderRadius: BorderRadius.circular(14),
          borderSide: BorderSide.none,
        ),
      ),
    ),
    home: api == null ? const AccountGate() : Home(api: api),
  );
}

class AccountGate extends StatefulWidget {
  const AccountGate({super.key, this.open = openAccount});
  final Future<AccountClient> Function(VoidCallback) open;

  @override
  State<AccountGate> createState() => _AccountGateState();
}

class _AccountGateState extends State<AccountGate> with WidgetsBindingObserver {
  AccountClient? client;
  bool loading = true, signedIn = false;
  String? error;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
    _start();
  }

  Future<void> _start({bool discard = false}) async {
    setState(() {
      loading = true;
      error = null;
    });
    try {
      final current = client ??= await widget.open(_signOut);
      if (!mounted) {
        current.close();
        return;
      }
      if (discard) await current.forget();
      signedIn = !discard && await current.restore();
    } catch (e) {
      error = e is ApiError ? e.message : '无法初始化登录，请检查设备安全设置';
    } finally {
      if (mounted) setState(() => loading = false);
    }
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) async {
    if (!signedIn || state != AppLifecycleState.resumed) return;
    try {
      await client?.get('/auth/me');
    } on ApiError {
      // A revoked session already returned to login. Network loss can be retried.
    }
  }

  void _signOut() {
    if (!mounted || !signedIn) return;
    Navigator.of(context).popUntil((route) => route.isFirst);
    ScaffoldMessenger.of(context).clearSnackBars();
    client?.close();
    client = null;
    signedIn = false;
    _start();
  }

  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
    client?.close();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    if (loading) {
      return const Scaffold(body: Center(child: CircularProgressIndicator()));
    }
    if (error != null) {
      return Scaffold(
        body: SafeArea(
          child: Center(
            child: Padding(
              padding: const EdgeInsets.all(24),
              child: Column(
                mainAxisSize: MainAxisSize.min,
                children: [
                  Text(error!, textAlign: TextAlign.center),
                  const SizedBox(height: 18),
                  GlassButton(label: '重试', onPressed: _start),
                  if (client != null)
                    TextButton(
                      onPressed: () => _start(discard: true),
                      child: const Text('清除本机登录凭据并重新登录'),
                    ),
                ],
              ),
            ),
          ),
        ),
      );
    }
    final account = client!;
    if (signedIn) {
      return Home(api: account.api, account: account, onLogout: _signOut);
    }
    return AccountLogin(
      client: account,
      onLogin: () => setState(() => signedIn = true),
      onDebug: kDebugMode
          ? () =>
                Navigator.of(context)
                    .push(MaterialPageRoute<void>(builder: (_) => const Home()))
          : null,
    );
  }
}

class Home extends StatefulWidget {
  const Home({super.key, this.api, this.account, this.onLogout});
  final ReviewApi? api;
  final AccountClient? account;
  final VoidCallback? onLogout;
  @override
  State<Home> createState() => _HomeState();
}

class _HomeState extends State<Home> {
  ReviewApi? api;
  List<Json> rows = [];
  bool busy = false;
  String? notice;
  String filter = '全部';
  String url = 'https://127.0.0.1:8443';
  int section = 0;
  @override
  void initState() {
    super.initState();
    api = widget.api;
    url = widget.account?.url ?? url;
    if (api != null) {
      refresh();
    }
  }

  @override
  void dispose() {
    if (widget.api == null) {
      api?.close();
    }
    super.dispose();
  }

  Future<void> connect() async {
    if (busy) return;
    if (widget.account != null) {
      setState(() => section = 4);
      return;
    }
    final result = await showModalBottomSheet<_Connection>(
      context: context,
      isScrollControlled: true,
      useSafeArea: true,
      builder: (_) => _Connect(url),
    );
    if (!mounted || result == null) return;
    if (widget.api == null) {
      api?.close();
    }
    setState(() {
      api = result.api;
      url = result.url;
      rows = result.tasks;
      notice = null;
      filter = '全部';
    });
  }

  Future<void> refresh() async {
    if (busy || !mounted || api == null) return;
    setState(() {
      busy = true;
      notice = null;
    });
    try {
      final list = await api!.tasks();
      if (mounted) setState(() => rows = list);
    } on ApiError catch (e) {
      if (mounted) setState(() => notice = e.message);
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  Future<void> open(String id) async {
    await Navigator.push(
      context,
      MaterialPageRoute(
        builder: (_) => TaskPage(api: api!, id: id),
      ),
    );
    if (mounted) await refresh();
  }

  Future<void> upload() async {
    if (busy) return;
    if (api == null) {
      await connect();
      if (!mounted || api == null) return;
    }
    setState(() {
      busy = true;
      notice = null;
    });
    String? created;
    try {
      final file = await pickNamedDocx();
      if (file == null || !mounted) return;
      final bytes = file.bytes;
      var model = true;
      final mode = await showDialog<String>(
        context: context,
        builder: (ctx) => StatefulBuilder(
          builder: (ctx, update) => AlertDialog(
            scrollable: true,
            title: const Text('开始审查这份合同？'),
            content: Column(
              mainAxisSize: MainAxisSize.min,
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text('文件将上传至 $url。请确认你有权处理这份文件。'),
                const SizedBox(height: 10),
                SwitchListTile.adaptive(
                  contentPadding: EdgeInsets.zero,
                  value: model,
                  title: Text(model ? '双路模型审查' : '仅规则审查'),
                  onChanged: (v) => update(() => model = v),
                ),
                Text(
                  model
                      ? '合同会先上传至服务端。类型识别和审查可能调用模型，条款将经过脱敏，可能产生费用。'
                      : '合同会先上传至服务端。识别和审查仅使用本地规则，不调用模型。',
                  style: const TextStyle(fontSize: 14, color: muted),
                ),
              ],
            ),
            actions: [
              TextButton(
                onPressed: () => Navigator.pop(ctx),
                child: const Text('取消'),
              ),
              GlassButton(
                label: '上传并审查',
                onPressed: () => Navigator.pop(ctx, model ? 'dual' : 'rules'),
              ),
            ],
          ),
        ),
      );
      if (mode == null || !mounted) return;
      final detected = await api!.detectContract(bytes, mode: mode);
      if (!mounted) return;
      final selection = await _chooseContract(detected);
      if (selection == null || !mounted) return;
      final client = api!;
      final result = client is LexApi
          ? await client.upload(
              bytes,
              mode: mode,
              contractType: selection.$1,
              perspective: selection.$2,
              teamId: selection.$3,
              filename: file.name,
            )
          : await client.upload(
              bytes,
              mode: mode,
              contractType: selection.$1,
              perspective: selection.$2,
            );
      created = result['id'] as String?;
      if (created == null) throw const ApiError(0, '无法获取任务编号');
    } on FilesException catch (e) {
      if (mounted) setState(() => notice = e.message);
    } on ApiError catch (e) {
      if (mounted) {
        setState(
          () => notice = e.status == 0
              ? '${e.message}。请先刷新最近审查，避免重复上传。'
              : e.message,
        );
      }
    } finally {
      if (mounted) setState(() => busy = false);
    }
    if (mounted && created != null) await open(created);
  }

  Future<(String, String, String?)?> _chooseContract(Json detected) async {
    final detectedType = switch (detected['contract_type']) {
      'lease' => 'lease',
      'software' => 'software',
      _ => null,
    };
    final client = api;
    List<Json> teams = [];
    bool unavailable = false;
    if (client is LexApi && detected['contract_type'] != 'unsupported') {
      try {
        teams = await client.knowledgeTeams();
      } on ApiError {
        unavailable = true;
      }
    }
    if (!mounted) return null;
    final type = await showDialog<(String, String, String?)>(
      context: context,
      barrierDismissible: false,
      builder: (dialogContext) {
        String? selectedType = detectedType;
        String? team;
        String? perspective = detectedType == 'software' ? 'developer' : null;
        return StatefulBuilder(
          builder: (context, update) {
            final lease = selectedType == 'lease';
            final blockedUnsupported =
                detected['contract_type'] == 'unsupported';
            final ready = lease
                ? (perspective == 'tenant' || perspective == 'landlord') &&
                      !blockedUnsupported
                : selectedType == 'software' &&
                      perspective == 'developer' &&
                      !blockedUnsupported;
            return AlertDialog(
              scrollable: true,
              title: const Text('确认合同类型和审查身份'),
              content: Column(
                mainAxisSize: MainAxisSize.min,
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text('识别结果：${detected['label'] ?? '暂未识别'}'),
                  const SizedBox(height: 5),
                  Text(
                    '${detected['reason'] ?? '请确认合同内容。'}',
                    style: const TextStyle(color: muted),
                  ),
                  if (detected['contract_type'] == 'unsupported') ...[
                    const SizedBox(height: 8),
                    Text('该类合同暂未开放专项审查，请核对后重新导入。'),
                  ],
                  if (detected['contract_type'] == 'unknown') ...[
                    const SizedBox(height: 8),
                    const Text('系统无法可靠判断合同类型，请手动选择。'),
                  ],
                  const SizedBox(height: 14),
                  DropdownButtonFormField<String>(
                    initialValue: selectedType,
                    decoration: const InputDecoration(labelText: '合同类型'),
                    items: const [
                      DropdownMenuItem(value: 'lease', child: Text('房屋租赁合同')),
                      DropdownMenuItem(
                        value: 'software',
                        child: Text('软件开发合同'),
                      ),
                    ],
                    onChanged: (value) => update(() {
                      selectedType = value;
                      perspective = value == 'software' ? 'developer' : null;
                    }),
                  ),
                  const SizedBox(height: 12),
                  if (lease)
                    DropdownButtonFormField<String>(
                      initialValue: perspective,
                      decoration: const InputDecoration(labelText: '你的身份'),
                      items: const [
                        DropdownMenuItem(value: 'tenant', child: Text('承租人')),
                        DropdownMenuItem(value: 'landlord', child: Text('出租人')),
                      ],
                      onChanged: (value) => update(() => perspective = value),
                    )
                  else if (selectedType == 'software')
                    const ListTile(
                      contentPadding: EdgeInsets.zero,
                      leading: Icon(Icons.person_outline, color: green),
                      title: Text('软件开发乙方'),
                      subtitle: Text('当前专项审查视角'),
                    ),
                  if (selectedType != null) ...[
                    if (teams.isNotEmpty) ...[
                      DropdownButtonFormField<String>(
                        initialValue: '',
                        isExpanded: true,
                        decoration: const InputDecoration(labelText: '团队审查标准'),
                        items: [
                          const DropdownMenuItem(
                            value: '',
                            child: Text('不引用团队标准'),
                          ),
                          for (final row in teams)
                            DropdownMenuItem(
                              value: row['id'] as String,
                              child: Text(
                                row['name'] as String,
                                overflow: TextOverflow.ellipsis,
                              ),
                            ),
                        ],
                        onChanged: (id) =>
                            update(() => team = id == '' ? null : id),
                      ),
                      const Text(
                        '仅匹配所选团队已启用的标准。选择团队不会分享合同。',
                        style: TextStyle(fontSize: 13, color: muted),
                      ),
                    ],
                    if (unavailable) const Text('团队列表暂不可用。继续将不引用团队标准，也可取消后重试。'),
                    const SizedBox(height: 12),
                    Text(
                      lease
                          ? '本次将检查租金、押金、违约责任、房屋交付与维修、入户隐私、租期和退租。'
                          : '本次将检查软件开发合同的验收、回款、违约责任和知识产权。',
                      style: const TextStyle(color: muted, height: 1.45),
                    ),
                  ],
                ],
              ),
              actions: [
                TextButton(
                  onPressed: () => Navigator.pop(dialogContext),
                  child: const Text('取消'),
                ),
                SizedBox(
                  width: 190,
                  child: GlassButton(
                    label: '确认并审查',
                    onPressed: ready
                        ? () => Navigator.pop(dialogContext, (
                            selectedType!,
                            perspective!,
                            team,
                          ))
                        : null,
                  ),
                ),
              ],
            );
          },
        );
      },
    );
    return type;
  }

  Future<void> remove(String id) async {
    if (busy) return;
    final ok = await showDialog<bool>(
      context: context,
      builder: (c) => AlertDialog(
        title: const Text('删除这份合同？'),
        content: Text('将永久删除任务 ${shortId(id)} 的原文、审查记录及服务端对照稿。已保存到手机的文件不受影响。'),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(c),
            child: const Text('取消'),
          ),
          TextButton(
            onPressed: () => Navigator.pop(c, true),
            child: const Text(
              '永久删除',
              style: TextStyle(color: Color(0xffb5483c)),
            ),
          ),
        ],
      ),
    );
    if (ok != true || !mounted || busy) return;
    setState(() {
      busy = true;
      notice = null;
    });
    try {
      await api!.delete(id);
      if (mounted) {
        setState(() => rows = rows.where((e) => e['id'] != id).toList());
      }
    } on ApiError catch (e) {
      if (mounted) setState(() => notice = e.message);
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  String shortId(String id) => id.split('-').first.toUpperCase();
  String status(Json r) => switch (r['status']) {
    'review' => '待复核',
    'confirmed' => '已确认',
    'failed' => '审查失败',
    'queued' => '排队中',
    _ => '审查中',
  };
  String date(Json r) {
    final dt = DateTime.tryParse(r['created_at'] ?? '')?.toLocal();
    if (dt == null) return '软件开发合同';
    String n(int v) => v.toString().padLeft(2, '0');
    return '${dt.month}月${dt.day}日  ${n(dt.hour)}:${n(dt.minute)}';
  }

  @override
  Widget build(BuildContext context) {
    if (section != 0) {
      return Scaffold(
        backgroundColor: bg,
        body: _sectionPage(),
        bottomNavigationBar: _navigationBar(),
      );
    }
    return _dashboardScaffold();
  }

  Widget _sectionPage() => switch (section) {
    1 => ContractListPage(
      api: api is ContractLibraryApi ? api as ContractLibraryApi : null,
      onChanged: refresh,
      rows: rows,
      onOpen: open,
      onDelete: remove,
      onUpload: upload,
    ),
    2 => ObligationsPage(api: api, rows: rows, onOpen: open),
    3 => KnowledgePage(api: api),
    _ =>
      widget.account == null
          ? AccountPage(connected: api != null, onConnect: connect)
          : SafeArea(
              child: ListView(
                padding: const EdgeInsets.all(20),
                children: [
                  AccountCenter(
                    client: widget.account!,
                    onLogout: widget.onLogout!,
                  ),
                ],
              ),
            ),
  };

  Widget _navigationBar() => NavigationBar(
    selectedIndex: section,
    backgroundColor: Colors.white,
    indicatorColor: const Color(0xffbceadd),
    onDestinationSelected: busy
        ? null
        : (value) => setState(() => section = value),
    destinations: const [
      NavigationDestination(
        icon: Icon(Icons.home_outlined),
        selectedIcon: Icon(Icons.home),
        label: '工作台',
      ),
      NavigationDestination(
        icon: Icon(Icons.folder_outlined),
        selectedIcon: Icon(Icons.folder),
        label: '合同',
      ),
      NavigationDestination(
        icon: Icon(Icons.event_note_outlined),
        selectedIcon: Icon(Icons.event_note),
        label: '履约',
      ),
      NavigationDestination(
        icon: Icon(Icons.menu_book_outlined),
        selectedIcon: Icon(Icons.menu_book),
        label: '知识库',
      ),
      NavigationDestination(
        icon: Icon(Icons.person_outline),
        selectedIcon: Icon(Icons.person),
        label: '我的',
      ),
    ],
  );

  Widget _dashboardScaffold() {
    final artScale =
        ((MediaQuery.sizeOf(context).width -
                    110 -
                    MediaQuery.textScalerOf(context).scale(130)) /
                145)
            .clamp(0.0, 1.0);
    final items = rows
        .where((r) => filter == '全部' || status(r) == filter)
        .toList();
    return Scaffold(
      body: SafeArea(
        child: Center(
          child: ConstrainedBox(
            constraints: const BoxConstraints(maxWidth: 640),
            child: RefreshIndicator(
              onRefresh: refresh,
              child: ListView(
                physics: const AlwaysScrollableScrollPhysics(),
                padding: const EdgeInsets.fromLTRB(20, 14, 20, 32),
                children: [
                  Row(
                    children: [
                      const Icon(Icons.shield_outlined, size: 30, color: green),
                      const SizedBox(width: 6),
                      const Text(
                        '契盾',
                        style: TextStyle(
                          fontSize: 22,
                          fontWeight: FontWeight.w900,
                          letterSpacing: 1,
                        ),
                      ),
                      const SizedBox(width: 8),
                      const Expanded(
                        child: FittedBox(
                          fit: BoxFit.scaleDown,
                          alignment: Alignment.centerLeft,
                          child: Text(
                            'LexGuard',
                            style: TextStyle(
                              fontSize: 15,
                              fontWeight: FontWeight.w600,
                              color: muted,
                            ),
                          ),
                        ),
                      ),
                      if (api != null)
                        TextButton.icon(
                          icon: const Icon(Icons.checklist_rounded, size: 19),
                          label: const Text('我的待办'),
                          onPressed: busy
                              ? null
                              : () async {
                                  await Navigator.of(context).push(
                                    MaterialPageRoute<void>(
                                      builder: (_) => TodoPage(api: api!),
                                    ),
                                  );
                                  if (mounted) await refresh();
                                },
                        ),
                      IconButton.filledTonal(
                        tooltip: widget.account == null ? '服务连接' : '我的账号',
                        onPressed: busy ? null : connect,
                        icon: Icon(
                          widget.account == null
                              ? Icons.tune_rounded
                              : Icons.person_outline,
                        ),
                        style: IconButton.styleFrom(
                          backgroundColor: Colors.white,
                          foregroundColor: green,
                        ),
                      ),
                    ],
                  ),
                  const SizedBox(height: 20),
                  Container(
                    clipBehavior: Clip.antiAlias,
                    decoration: BoxDecoration(
                      borderRadius: BorderRadius.circular(28),
                      gradient: const LinearGradient(
                        begin: Alignment.topLeft,
                        end: Alignment.bottomRight,
                        colors: [
                          Color(0xff103f42),
                          Color(0xff00665f),
                          Color(0xff18917e),
                        ],
                      ),
                    ),
                    child: Stack(
                      children: [
                        Positioned(
                          right: -10,
                          top: 4,
                          child: Transform.scale(
                            alignment: Alignment.centerRight,
                            scale: artScale,
                            child: const CustomPaint(
                              size: Size(150, 165),
                              painter: _PaperArt(),
                            ),
                          ),
                        ),
                        Padding(
                          padding: const EdgeInsets.all(20),
                          child: Column(
                            crossAxisAlignment: CrossAxisAlignment.start,
                            children: [
                              const Text(
                                '软件开发  /  房屋租赁',
                                style: TextStyle(
                                  fontSize: 13,
                                  color: Color(0xffbcf2df),
                                  fontWeight: FontWeight.w600,
                                  letterSpacing: 1.3,
                                ),
                              ),
                              const SizedBox(height: 12),
                              const Text(
                                '合同审查',
                                style: TextStyle(
                                  color: Colors.white,
                                  fontSize: 32,
                                  fontWeight: FontWeight.w800,
                                  letterSpacing: 1.6,
                                ),
                              ),
                              const SizedBox(height: 7),
                              const Text(
                                'DOCX  ·  最大 20 MB',
                                style: TextStyle(
                                  color: Color(0xffd2efe8),
                                  fontSize: 13,
                                ),
                              ),
                              const SizedBox(height: 25),
                              GlassButton(
                                onDark: true,
                                label: '导入 DOCX 合同',
                                icon: Icons.add_rounded,
                                onPressed: busy ? null : upload,
                                busy: busy && rows.isEmpty,
                              ),
                            ],
                          ),
                        ),
                      ],
                    ),
                  ),
                  const SizedBox(height: 12),
                  InkWell(
                    onTap: busy
                        ? null
                        : widget.account != null && notice != null
                        ? refresh
                        : connect,
                    borderRadius: BorderRadius.circular(12),
                    child: Padding(
                      padding: const EdgeInsets.symmetric(
                        vertical: 10,
                        horizontal: 4,
                      ),
                      child: Row(
                        children: [
                          Icon(
                            api == null
                                ? Icons.link_rounded
                                : Icons.verified_user_outlined,
                            size: 18,
                            color: green,
                          ),
                          const SizedBox(width: 7),
                          Expanded(
                            child: Text(
                              api == null
                                  ? '连接审查服务'
                                  : notice == null
                                  ? '已连接 · 上传后由服务端脱敏'
                                  : '检查服务连接',
                              style: const TextStyle(
                                color: green,
                                fontSize: 13,
                              ),
                            ),
                          ),
                          const Icon(
                            Icons.chevron_right,
                            size: 18,
                            color: green,
                          ),
                        ],
                      ),
                    ),
                  ),
                  if (notice != null)
                    Container(
                      padding: const EdgeInsets.all(14),
                      decoration: BoxDecoration(
                        color: const Color(0xffffeed9),
                        borderRadius: BorderRadius.circular(15),
                      ),
                      child: Text(
                        notice!,
                        style: const TextStyle(color: Color(0xff884323)),
                      ),
                    ),
                  const SizedBox(height: 13),
                  Row(
                    children: [
                      const Expanded(
                        child: Text(
                          '最近审查',
                          style: TextStyle(
                            fontSize: 21,
                            fontWeight: FontWeight.w800,
                          ),
                        ),
                      ),
                      if (api != null)
                        IconButton(
                          tooltip: '刷新任务',
                          icon: const Icon(Icons.refresh_rounded, color: green),
                          onPressed: busy ? null : refresh,
                        ),
                    ],
                  ),
                  if (rows.isNotEmpty)
                    SingleChildScrollView(
                      scrollDirection: Axis.horizontal,
                      child: Row(
                        children: [
                          for (final name in [
                            '全部',
                            '待复核',
                            '已确认',
                            '审查中',
                            '审查失败',
                            '排队中',
                          ])
                            if (name == '全部' ||
                                name == filter ||
                                rows.any((e) => status(e) == name))
                              Padding(
                                padding: const EdgeInsets.only(right: 8),
                                child: ChoiceChip(
                                  label: Text(name),
                                  showCheckmark: false,
                                  selected: filter == name,
                                  onSelected: (_) =>
                                      setState(() => filter = name),
                                ),
                              ),
                        ],
                      ),
                    ),
                  const SizedBox(height: 10),
                  if (items.isEmpty)
                    Container(
                      padding: const EdgeInsets.symmetric(
                        vertical: 30,
                        horizontal: 14,
                      ),
                      decoration: BoxDecoration(
                        color: Colors.white,
                        borderRadius: BorderRadius.circular(22),
                      ),
                      child: Column(
                        children: [
                          const Icon(
                            Icons.folder_copy_outlined,
                            size: 37,
                            color: green,
                          ),
                          const SizedBox(height: 12),
                          Text(
                            api == null
                                ? '尚未连接服务'
                                : rows.isEmpty
                                ? '还没有审查记录'
                                : '当前筛选没有记录',
                            style: const TextStyle(
                              fontWeight: FontWeight.w700,
                              fontSize: 16,
                            ),
                          ),
                          const SizedBox(height: 5),
                          Text(
                            api == null ? '连接后可继续上次的复核' : '上传的合同会显示在这里',
                            style: const TextStyle(color: muted),
                          ),
                          if (api == null) ...[
                            const SizedBox(height: 18),
                            GlassButton(
                              primary: false,
                              label: '设置连接',
                              icon: Icons.settings_outlined,
                              onPressed: connect,
                            ),
                          ],
                        ],
                      ),
                    ),
                  for (final row in items)
                    Card(
                      margin: const EdgeInsets.only(bottom: 10),
                      shape: RoundedRectangleBorder(
                        borderRadius: BorderRadius.circular(18),
                      ),
                      clipBehavior: Clip.antiAlias,
                      child: ListTile(
                        contentPadding: const EdgeInsets.fromLTRB(15, 9, 4, 9),
                        leading: Container(
                          width: 42,
                          height: 48,
                          decoration: BoxDecoration(
                            color: bg,
                            borderRadius: BorderRadius.circular(12),
                          ),
                          child: const Icon(
                            Icons.description_outlined,
                            color: green,
                          ),
                        ),
                        title: Text(
                          row['title'] as String? ??
                              '${status(row)}  ·  ${shortId(row['id'])}',
                          maxLines: 2,
                          overflow: TextOverflow.ellipsis,
                          style: TextStyle(
                            fontSize: 15,
                            fontWeight: FontWeight.w700,
                            color: row['status'] == 'failed'
                                ? const Color(0xffb5483c)
                                : ink,
                          ),
                        ),
                        subtitle: Text(
                          [
                            if (row['title'] != null) status(row),
                            date(row),
                            if (row['mode'] == 'dual') '双路审查',
                            if (row['mode'] == 'rules') '规则审查',
                          ].join('  ·  '),
                          style: const TextStyle(color: muted),
                        ),
                        onTap: busy ? null : () => open(row['id']),
                        trailing: row['can_delete'] == false
                            ? null
                            : IconButton(
                                tooltip: '删除合同',
                                onPressed: busy
                                    ? null
                                    : () => remove(row['id']),
                                icon: const Icon(
                                  Icons.delete_outline_rounded,
                                  size: 21,
                                  color: muted,
                                ),
                              ),
                      ),
                    ),
                ],
              ),
            ),
          ),
        ),
      ),
      bottomNavigationBar: _navigationBar(),
    );
  }
}

class _Connection {
  const _Connection(this.api, this.url, this.tasks);
  final ReviewApi api;
  final String url;
  final List<Json> tasks;
}

class _Connect extends StatefulWidget {
  const _Connect(this.url);
  final String url;
  @override
  State<_Connect> createState() => _ConnectState();
}

class _ConnectState extends State<_Connect> {
  late final url = TextEditingController(text: widget.url);
  final token = TextEditingController();
  bool busy = false;
  String? error;
  @override
  void dispose() {
    url.dispose();
    token.dispose();
    super.dispose();
  }

  Future<void> submit() async {
    if (busy) return;
    setState(() {
      busy = true;
      error = null;
    });
    LexApi? api;
    try {
      final address = url.text.trim();
      final local = Uri.tryParse(address);
      final cert =
          local != null &&
              ['localhost', '127.0.0.1'].contains(local.host) &&
              local.port == 8443
          ? (await rootBundle.load('assets/dev-cert.pem')).buffer.asUint8List()
          : null;
      api = LexApi(address, token.text.trim(), localCertificate: cert);
      final rows = await api.tasks();
      if (!mounted) {
        api.close();
        return;
      }
      Navigator.pop(context, _Connection(api, address, rows));
    } catch (e) {
      api?.close();
      if (mounted) {
        setState(() {
          busy = false;
          error = e is ApiError ? e.message : '连接失败，请检查地址和证书';
        });
      }
    }
  }

  @override
  Widget build(BuildContext context) => SingleChildScrollView(
    padding: EdgeInsets.fromLTRB(
      22,
      24,
      22,
      MediaQuery.viewInsetsOf(context).bottom + 28,
    ),
    child: Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        const Text(
          '连接审查服务',
          style: TextStyle(fontWeight: FontWeight.w800, fontSize: 24),
        ),
        const SizedBox(height: 8),
        const Text(
          '本机调试请先通过 USB 转发 8443 端口。访问令牌只在本次运行中使用。',
          style: TextStyle(color: muted),
        ),
        const SizedBox(height: 20),
        TextField(
          controller: url,
          enabled: !busy,
          keyboardType: TextInputType.url,
          decoration: const InputDecoration(labelText: 'HTTPS 服务地址'),
        ),
        const SizedBox(height: 12),
        TextField(
          controller: token,
          enabled: !busy,
          obscureText: true,
          enableSuggestions: false,
          autocorrect: false,
          decoration: const InputDecoration(
            labelText: '契盾访问令牌',
            helperText: '请勿填写模型 API Key',
          ),
          onSubmitted: (_) => submit(),
        ),
        if (error != null)
          Padding(
            padding: const EdgeInsets.only(top: 12),
            child: Text(
              error!,
              style: const TextStyle(color: Color(0xffb5483c)),
            ),
          ),
        const SizedBox(height: 18),
        GlassButton(
          label: '连接并同步任务',
          onPressed: busy ? null : submit,
          busy: busy,
        ),
      ],
    ),
  );
}

class _PaperArt extends CustomPainter {
  const _PaperArt();
  @override
  void paint(Canvas c, Size s) {
    final p = Paint()
      ..style = PaintingStyle.stroke
      ..strokeWidth = 1.15;
    for (var i = 0; i < 6; i++) {
      c.drawOval(
        Rect.fromCenter(
          center: const Offset(115, 85),
          width: 140.0 + i * 15,
          height: 126.0 + i * 15,
        ),
        p..color = const Color(0x226ee6c9),
      );
    }
    for (var i = 0; i < 5; i++) {
      c.drawPath(
        Path()
          ..moveTo(-230, 139.0 + i * 8)
          ..cubicTo(
            -85,
            100.0 + i * 5,
            -40,
            230.0 - i * 2,
            160,
            128.0 + i * 10,
          ),
        p..color = const Color(0x246ee6c9),
      );
    }
    c.save();
    c.translate(78, 77);
    c.rotate(.16);
    final rect = RRect.fromRectAndRadius(
      const Rect.fromLTWH(-38, -48, 76, 96),
      const Radius.circular(10),
    );
    c.drawRRect(
      rect.shift(const Offset(8, 5)),
      Paint()..color = const Color(0x4084e8ce),
    );
    c.drawRRect(
      rect,
      Paint()
        ..shader = const LinearGradient(
          colors: [Color(0xffeefffa), Color(0xff7ecdbd)],
          begin: Alignment.topLeft,
          end: Alignment.bottomRight,
        ).createShader(rect.outerRect),
    );
    c.drawRRect(rect, p..color = Colors.white70);
    p.strokeWidth = 3;
    p.strokeCap = StrokeCap.round;
    p.color = green;
    c.drawLine(const Offset(-25, -30), const Offset(-3, -30), p);
    for (var i = 0; i < 4; i++) {
      c.drawLine(
        Offset(-25, -16.0 + 10 * i),
        Offset(i == 3 ? 0 : 21, -16.0 + 10 * i),
        p..color = const Color(0x73306767),
      );
    }
    c.restore();
    c.drawCircle(
      const Offset(98, 111),
      23,
      Paint()..color = const Color(0xff00554e),
    );
    c.drawCircle(
      const Offset(98, 111),
      22,
      p
        ..strokeWidth = 1.5
        ..color = const Color(0xff96ead7),
    );
    c.drawPath(
      Path()
        ..moveTo(88, 111)
        ..lineTo(95, 118)
        ..lineTo(108, 104),
      p
        ..strokeWidth = 3
        ..color = Colors.white,
    );
  }

  @override
  bool shouldRepaint(_PaperArt oldDelegate) => false;
}

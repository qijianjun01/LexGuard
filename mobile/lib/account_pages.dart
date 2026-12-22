import 'dart:async';

import 'package:flutter/material.dart';

import 'account_client.dart';
import 'api.dart';
import 'glass.dart';

const _ink = Color(0xff102f32);
const _green = Color(0xff006a60);
const _muted = Color(0xff536d69);
const _bg = Color(0xffeff6f3);
const _line = Color(0xffd7e5df);
const _avatars = <String, IconData>{
  'shield': Icons.shield_outlined,
  'book': Icons.menu_book_outlined,
  'leaf': Icons.eco_outlined,
  'star': Icons.star_outline_rounded,
  'work': Icons.work_outline_rounded,
  'home': Icons.home_outlined,
};

class AccountLogin extends StatefulWidget {
  const AccountLogin({
    super.key,
    required this.client,
    required this.onLogin,
    this.onDebug,
  });

  final AccountClient client;
  final VoidCallback onLogin;
  final VoidCallback? onDebug;

  @override
  State<AccountLogin> createState() => _AccountLoginState();
}

class _AccountLoginState extends State<AccountLogin> {
  final _email = TextEditingController();
  final _password = TextEditingController();
  final _nickname = TextEditingController();
  final _code = TextEditingController();
  final _confirm = TextEditingController();
  String _mode = 'login';
  String? _error;
  String? _devCode;
  Timer? _timer;
  int _seconds = 0;
  bool _busy = false;
  bool _remember = true;
  bool _showPassword = false;

  @override
  void dispose() {
    _timer?.cancel();
    _email.dispose();
    _password.dispose();
    _nickname.dispose();
    _code.dispose();
    _confirm.dispose();
    super.dispose();
  }

  void _switch(String mode) {
    setState(() {
      _mode = mode;
      _showPassword = false;
      _error = null;
      _devCode = null;
      _password.clear();
      _confirm.clear();
      _code.clear();
    });
  }

  Future<void> _sendCode() async {
    final email = _email.text.trim();
    if (!email.contains('@') || email.length > 254) {
      setState(() => _error = '请先填写有效邮箱');
      return;
    }
    setState(() {
      _busy = true;
      _error = null;
      _devCode = null;
    });
    try {
      final result = await widget.client.sendCode(
        email,
        _mode == 'register' ? 'register' : 'reset',
      );
      if (!mounted) return;
      final code = result['dev_code']?.toString();
      setState(() {
        _busy = false;
        if (code != null && RegExp(r'^\d{6}$').hasMatch(code)) {
          _devCode = code;
          _code.text = code;
        }
        _seconds = 60;
      });
      _timer?.cancel();
      _timer = Timer.periodic(const Duration(seconds: 1), (timer) {
        if (!mounted) {
          timer.cancel();
          return;
        }
        if (_seconds <= 1) {
          timer.cancel();
          setState(() => _seconds = 0);
        } else {
          setState(() => _seconds--);
        }
      });
    } catch (error) {
      _fail(error);
    }
  }

  Future<void> _submit() async {
    if (_busy) return;
    final email = _email.text.trim();
    final password = _password.text;
    if (!email.contains('@') || email.length > 254) {
      setState(() => _error = '请填写有效邮箱');
      return;
    }
    if (_mode != 'login' && !RegExp(r'^\d{6}$').hasMatch(_code.text.trim())) {
      setState(() => _error = '请输入 6 位邮箱验证码');
      return;
    }
    if (_mode != 'login' && (password.length < 10 || password.length > 128)) {
      setState(() => _error = '密码长度为 10 至 128 位');
      return;
    }
    if (_mode == 'register' && _nickname.text.trim().isEmpty) {
      setState(() => _error = '请输入昵称');
      return;
    }
    if (_mode == 'register' && password != _confirm.text) {
      setState(() => _error = '两次输入的密码不一致');
      return;
    }
    if (_mode == 'reset' && password != _confirm.text) {
      setState(() => _error = '两次输入的新密码不一致');
      return;
    }
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      if (_mode == 'login') {
        await widget.client.login(email, password, remember: _remember);
      } else if (_mode == 'register') {
        await widget.client.register(
          email,
          password,
          _nickname.text.trim(),
          _code.text.trim(),
          remember: _remember,
        );
      } else {
        await widget.client.resetPassword(email, _code.text.trim(), password);
        if (!mounted) return;
        _password.clear();
        _confirm.clear();
        _code.clear();
        setState(() {
          _busy = false;
          _mode = 'login';
          _error = '密码已重置，请使用新密码登录';
          _devCode = null;
        });
        return;
      }
      if (!mounted) return;
      widget.onLogin();
    } catch (error) {
      _fail(error);
    }
  }

  void _fail(Object error) {
    if (mounted) {
      setState(() {
        _busy = false;
        if (_mode == 'login' && error is ApiError && error.status == 401) {
          _password.clear();
          _showPassword = false;
        }
        _error = error is ApiError ? error.message : '操作失败，请检查网络后重试';
      });
    }
  }

  String get _title => switch (_mode) {
    'register' => '创建你的契盾账号',
    'reset' => '重设登录密码',
    _ => '欢迎回来',
  };
  String get _action => switch (_mode) {
    'register' => '创建账号',
    'reset' => '重置密码',
    _ => '安全登录',
  };

  @override
  Widget build(BuildContext context) => Scaffold(
    backgroundColor: _bg,
    body: SafeArea(
      child: Center(
        child: ConstrainedBox(
          constraints: const BoxConstraints(maxWidth: 480),
          child: SingleChildScrollView(
            padding: EdgeInsets.fromLTRB(
              24,
              30,
              24,
              MediaQuery.viewInsetsOf(context).bottom + 30,
            ),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                Align(alignment: Alignment.centerLeft, child: _ShieldMark()),
                const SizedBox(height: 28),
                Text(
                  _title,
                  style: const TextStyle(
                    color: _ink,
                    fontSize: 27,
                    height: 1.2,
                    fontWeight: FontWeight.w800,
                  ),
                ),
                const SizedBox(height: 8),
                Text(
                  _mode == 'login'
                      ? '审查有据，决定有迹。继续回到你的工作台。'
                      : _mode == 'register'
                      ? '创建个人空间，开始整理合同与协作。'
                      : '通过邮箱验证码设置一个新的登录密码。',
                  style: const TextStyle(color: _muted, height: 1.55),
                ),
                const SizedBox(height: 25),
                if (_mode != 'reset')
                  _Segmented(mode: _mode, onSelect: _busy ? null : _switch),
                if (_mode != 'reset') const SizedBox(height: 21),
                if (_mode == 'register') ...[
                  _field(
                    _nickname,
                    '显示昵称',
                    Icons.person_outline_rounded,
                    maxLength: 32,
                  ),
                  const SizedBox(height: 12),
                ],
                _field(
                  _email,
                  '邮箱地址',
                  Icons.alternate_email_rounded,
                  keyboard: TextInputType.emailAddress,
                ),
                if (_mode != 'login') ...[
                  const SizedBox(height: 12),
                  Row(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Expanded(
                        child: _field(
                          _code,
                          '6 位邮箱验证码',
                          Icons.mark_email_read_outlined,
                          keyboard: TextInputType.number,
                          maxLength: 6,
                        ),
                      ),
                      const SizedBox(width: 9),
                      Padding(
                        padding: const EdgeInsets.only(top: 2),
                        child: OutlinedButton(
                          onPressed: _busy || _seconds > 0 ? null : _sendCode,
                          style: OutlinedButton.styleFrom(
                            minimumSize: const Size(92, 52),
                            foregroundColor: _green,
                            side: const BorderSide(color: _line),
                            shape: RoundedRectangleBorder(
                              borderRadius: BorderRadius.circular(14),
                            ),
                          ),
                          child: _busy
                              ? const SizedBox.square(
                                  dimension: 18,
                                  child: CircularProgressIndicator(
                                    strokeWidth: 2,
                                  ),
                                )
                              : Text(
                                  _seconds > 0 ? '重发 ${_seconds}s' : '获取验证码',
                                ),
                        ),
                      ),
                    ],
                  ),
                  if (_devCode != null && widget.onDebug != null)
                    Padding(
                      padding: const EdgeInsets.only(top: 6),
                      child: Text(
                        '仅本机调试，验证码已填入',
                        style: TextStyle(color: _muted, fontSize: 12),
                      ),
                    ),
                ],
                const SizedBox(height: 12),
                _field(
                  _password,
                  _mode == 'reset' ? '新密码（10–128 位）' : '登录密码',
                  Icons.lock_outline_rounded,
                  secret: true,
                ),
                if (_mode != 'login') ...[
                  const SizedBox(height: 12),
                  _field(
                    _confirm,
                    '再次输入密码',
                    Icons.lock_reset_outlined,
                    secret: true,
                  ),
                ],
                if (_mode != 'reset')
                  Row(
                    children: [
                      Checkbox(
                        value: _remember,
                        onChanged: _busy
                            ? null
                            : (value) =>
                                  setState(() => _remember = value ?? false),
                        activeColor: _green,
                        visualDensity: VisualDensity.compact,
                      ),
                      const Text('保持登录', style: TextStyle(color: _muted)),
                      if (_mode == 'login') ...[
                        const Spacer(),
                        TextButton(
                          onPressed: _busy ? null : () => _switch('reset'),
                          child: const Text('忘记密码？'),
                        ),
                      ],
                    ],
                  ),
                if (_mode == 'register' && widget.onDebug != null)
                  const Padding(
                    padding: EdgeInsets.only(top: 4, bottom: 10),
                    child: Text(
                      '本地调试可使用 name@example.test，验证码由调试接口提供。',
                      style: TextStyle(color: _muted, fontSize: 12),
                    ),
                  ),
                if (_error != null)
                  Padding(
                    padding: const EdgeInsets.only(bottom: 12),
                    child: Container(
                      padding: const EdgeInsets.all(12),
                      decoration: BoxDecoration(
                        color: const Color(0xffffeeeb),
                        borderRadius: BorderRadius.circular(12),
                      ),
                      child: Text(
                        _error!,
                        style: const TextStyle(
                          color: Color(0xff9a3c31),
                          height: 1.4,
                        ),
                      ),
                    ),
                  ),
                GlassButton(
                  label: _action,
                  icon: _mode == 'login'
                      ? Icons.login_rounded
                      : Icons.arrow_forward_rounded,
                  busy: _busy,
                  onPressed: _submit,
                ),
                if (_mode == 'reset')
                  TextButton(
                    onPressed: _busy ? null : () => _switch('login'),
                    child: const Text('返回登录'),
                  ),
                if (_mode == 'login')
                  Padding(
                    padding: const EdgeInsets.only(top: 13),
                    child: Center(
                      child: Wrap(
                        alignment: WrapAlignment.center,
                        crossAxisAlignment: WrapCrossAlignment.center,
                        children: [
                          const Text('还没有账号？', style: TextStyle(color: _muted)),
                          TextButton(
                            onPressed: _busy ? null : () => _switch('register'),
                            child: const Text('立即注册'),
                          ),
                        ],
                      ),
                    ),
                  ),
                if (_mode == 'register')
                  Padding(
                    padding: const EdgeInsets.only(top: 8),
                    child: Center(
                      child: TextButton(
                        onPressed: _busy ? null : () => _switch('login'),
                        child: const Text('已有账号，返回登录'),
                      ),
                    ),
                  ),
                if (widget.onDebug != null)
                  Padding(
                    padding: const EdgeInsets.only(top: 10),
                    child: TextButton(
                      onPressed: _busy ? null : widget.onDebug,
                      child: const Text('本地调试入口'),
                    ),
                  ),
                const SizedBox(height: 18),
                const Text(
                  '登录信息通过加密连接发送，密码不会保存在本机。',
                  textAlign: TextAlign.center,
                  style: TextStyle(color: _muted, fontSize: 12, height: 1.5),
                ),
              ],
            ),
          ),
        ),
      ),
    ),
  );

  Widget _field(
    TextEditingController controller,
    String label,
    IconData icon, {
    bool secret = false,
    TextInputType? keyboard,
    int? maxLength,
  }) => TextField(
    controller: controller,
    enabled: !_busy,
    obscureText: secret && !_showPassword,
    keyboardType: keyboard,
    maxLength: maxLength,
    autocorrect: !secret,
    enableSuggestions: !secret,
    decoration: InputDecoration(
      labelText: label,
      prefixIcon: Icon(icon),
      counterText: '',
      suffixIcon: secret
          ? IconButton(
              tooltip: _showPassword ? '隐藏密码' : '显示密码',
              onPressed: () => setState(() => _showPassword = !_showPassword),
              icon: Icon(
                _showPassword
                    ? Icons.visibility_off_outlined
                    : Icons.visibility_outlined,
              ),
            )
          : null,
    ),
  );
}

class AccountCenter extends StatefulWidget {
  const AccountCenter({
    super.key,
    required this.client,
    required this.onLogout,
  });
  final AccountClient client;
  final VoidCallback onLogout;
  @override
  State<AccountCenter> createState() => _AccountCenterState();
}

class _AccountCenterState extends State<AccountCenter> {
  Json? _me;
  bool _busy = false;
  String? _error;

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    try {
      final me = await widget.client.get('/auth/me');
      if (mounted) {
        setState(() {
          _me = me;
          _error = null;
        });
      }
    } catch (error) {
      if (mounted) setState(() => _error = _message(error));
    }
  }

  Future<void> _open(Widget page) async {
    await Navigator.of(context)
        .push(MaterialPageRoute<void>(builder: (_) => page));
    if (mounted) _load();
  }

  @override
  Widget build(BuildContext context) {
    final me = _me;
    final nickname = me?['nickname']?.toString() ?? '契盾用户';
    final email = me?['email']?.toString() ?? '';
    final avatar = me?['avatar']?.toString() ?? 'shield';
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        const Text(
          '我的账号',
          style: TextStyle(
            color: _ink,
            fontWeight: FontWeight.w800,
            fontSize: 19,
          ),
        ),
        const SizedBox(height: 12),
        _AccountCard(
          child: Row(
            children: [
              CircleAvatar(
                radius: 25,
                backgroundColor: const Color(0xffdff1ea),
                child: Icon(
                  _avatars[avatar] ?? _avatars['shield'],
                  color: _green,
                  size: 25,
                ),
              ),
              const SizedBox(width: 13),
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(
                      nickname,
                      style: const TextStyle(
                        color: _ink,
                        fontSize: 16,
                        fontWeight: FontWeight.w700,
                      ),
                    ),
                    const SizedBox(height: 2),
                    Text(
                      email.isEmpty ? '正在读取账号' : email,
                      style: const TextStyle(color: _muted, fontSize: 13),
                    ),
                    const SizedBox(height: 2),
                    const Text(
                      '邮箱已验证',
                      style: TextStyle(
                        color: _green,
                        fontSize: 11,
                        fontWeight: FontWeight.w600,
                      ),
                    ),
                  ],
                ),
              ),
              IconButton(
                tooltip: '编辑个人资料',
                onPressed: _me == null
                    ? null
                    : () => _open(
                        _ProfilePage(client: widget.client, initial: me!),
                      ),
                icon: const Icon(Icons.edit_outlined, color: _green),
              ),
            ],
          ),
        ),
        if (_error != null) _errorBox(_error!),
        const SizedBox(height: 13),
        _AccountCard(
          child: Column(
            children: [
              _ActionRow(
                icon: Icons.groups_2_outlined,
                title: '我的团队与邀请',
                subtitle: '管理团队、邀请和成员',
                onTap: () => _open(_TeamsPage(client: widget.client)),
              ),
              const Divider(height: 1, color: _line),
              _ActionRow(
                icon: Icons.devices_outlined,
                title: '登录设备',
                subtitle: '查看会话并退出其他设备',
                onTap: () => _open(_SessionsPage(client: widget.client)),
              ),
              const Divider(height: 1, color: _line),
              _ActionRow(
                icon: Icons.password_outlined,
                title: '修改密码',
                subtitle: '更新账号登录密码',
                onTap: () => _open(
                  _PasswordPage(
                    client: widget.client,
                    onLogout: widget.onLogout,
                  ),
                ),
              ),
            ],
          ),
        ),
        const SizedBox(height: 13),
        TextButton.icon(
          onPressed: _busy ? null : _logout,
          icon: const Icon(Icons.logout_rounded),
          label: const Text('退出当前设备'),
        ),
        TextButton.icon(
          onPressed: _busy ? null : _deleteAccount,
          icon: const Icon(
            Icons.person_remove_outlined,
            color: Color(0xff9a3c31),
          ),
          label: const Text('注销账号', style: TextStyle(color: Color(0xff9a3c31))),
        ),
      ],
    );
  }

  Future<void> _logout() async {
    if (!await _confirm(
      context,
      '退出当前设备',
      '退出后需要重新登录。其他设备上的登录状态不受影响。',
      '退出登录',
    )) {
      return;
    }
    setState(() => _busy = true);
    try {
      await widget.client.logout();
      widget.onLogout();
    } catch (error) {
      if (mounted) {
        setState(() {
          _busy = false;
          _error = _message(error);
        });
      }
    }
  }

  Future<void> _deleteAccount() async {
    final password = TextEditingController();
    final ok = await showDialog<bool>(
      context: context,
      builder: (context) => AlertDialog(
        scrollable: true,
        title: const Text('注销账号'),
        content: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            const Text(
              '此操作会删除你拥有的合同及其文件、审查记录和履约事项，解散你创建的团队，并撤销所有登录会话和待处理邀请。你在他人合同中的协作记录会保留。请先导出需要保留的文件。',
            ),
            const SizedBox(height: 14),
            TextField(
              controller: password,
              obscureText: true,
              decoration: const InputDecoration(labelText: '输入当前密码确认'),
            ),
            const SizedBox(height: 8),
            const Text(
              '提交文字确认：注销账号',
              style: TextStyle(color: _muted, fontSize: 13),
            ),
          ],
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(context, false),
            child: const Text('取消'),
          ),
          FilledButton(
            onPressed: () => Navigator.pop(context, true),
            style: FilledButton.styleFrom(
              backgroundColor: const Color(0xffa33e34),
            ),
            child: const Text('继续注销'),
          ),
        ],
      ),
    );
    if (ok != true || !mounted) {
      password.dispose();
      return;
    }
    final confirm = TextEditingController();
    final typed = await showDialog<bool>(
      context: context,
      builder: (context) => AlertDialog(
        scrollable: true,
        title: const Text('最后确认'),
        content: TextField(
          controller: confirm,
          decoration: const InputDecoration(labelText: '请输入“注销账号”'),
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(context, false),
            child: const Text('返回'),
          ),
          FilledButton(
            onPressed: () => Navigator.pop(context, confirm.text == '注销账号'),
            style: FilledButton.styleFrom(
              backgroundColor: const Color(0xffa33e34),
            ),
            child: const Text('确认注销'),
          ),
        ],
      ),
    );
    if (typed != true || !mounted) {
      password.dispose();
      confirm.dispose();
      return;
    }
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      await widget.client.post('/auth/delete', {
        'password': password.text,
        'confirm': confirm.text,
      });
      widget.onLogout();
    } catch (error) {
      if (mounted) {
        setState(() {
          _busy = false;
          _error = _message(error);
        });
      }
    } finally {
      password.dispose();
      confirm.dispose();
    }
  }
}

class _ProfilePage extends StatefulWidget {
  const _ProfilePage({required this.client, required this.initial});
  final AccountClient client;
  final Json initial;
  @override
  State<_ProfilePage> createState() => _ProfilePageState();
}

class _ProfilePageState extends State<_ProfilePage> {
  late final _nickname = TextEditingController(
    text: widget.initial['nickname']?.toString(),
  );
  late String _avatar = widget.initial['avatar']?.toString() ?? 'shield';
  bool _busy = false;
  String? _error;
  @override
  void dispose() {
    _nickname.dispose();
    super.dispose();
  }

  Future<void> _save() async {
    if (_nickname.text.trim().isEmpty || _nickname.text.trim().length > 32) {
      setState(() => _error = '昵称长度为 1 至 32 位');
      return;
    }
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      await widget.client.post('/auth/profile', {
        'nickname': _nickname.text.trim(),
        'avatar': _avatar,
      });
      if (mounted) Navigator.pop(context);
    } catch (error) {
      if (mounted) {
        setState(() {
          _busy = false;
          _error = _message(error);
        });
      }
    }
  }

  @override
  Widget build(BuildContext context) => _SettingsPage(
    title: '个人资料',
    children: [
      const _SectionIntro(
        title: '让团队成员容易认出你',
        subtitle: '邮箱为已验证账号邮箱。合同身份按任务权限单独控制。',
      ),
      _AccountCard(
        child: TextField(
          controller: _nickname,
          maxLength: 32,
          decoration: const InputDecoration(
            labelText: '昵称',
            prefixIcon: Icon(Icons.person_outline_rounded),
            counterText: '',
          ),
        ),
      ),
      const SizedBox(height: 13),
      _AccountCard(
        child: Row(
          children: [
            const Icon(Icons.verified_user_outlined, color: _green),
            const SizedBox(width: 11),
            Expanded(
              child: Text(
                widget.initial['email']?.toString() ?? '',
                style: const TextStyle(color: _ink),
              ),
            ),
            const Text('已验证', style: TextStyle(color: _green, fontSize: 12)),
          ],
        ),
      ),
      const SizedBox(height: 20),
      const Text(
        '选择头像',
        style: TextStyle(color: _ink, fontWeight: FontWeight.w700),
      ),
      const SizedBox(height: 10),
      Wrap(
        spacing: 10,
        runSpacing: 10,
        children: _avatars.entries
            .map(
              (entry) => Semantics(
                label: '头像 ${entry.key}',
                selected: entry.key == _avatar,
                button: true,
                child: InkWell(
                  onTap: () => setState(() => _avatar = entry.key),
                  borderRadius: BorderRadius.circular(18),
                  child: AnimatedContainer(
                    duration: const Duration(milliseconds: 180),
                    width: 54,
                    height: 54,
                    decoration: BoxDecoration(
                      color: entry.key == _avatar
                          ? const Color(0xffcce8dd)
                          : Colors.white,
                      borderRadius: BorderRadius.circular(18),
                      border: Border.all(
                        color: entry.key == _avatar ? _green : _line,
                      ),
                    ),
                    child: Icon(entry.value, color: _green),
                  ),
                ),
              ),
            )
            .toList(),
      ),
      if (_error != null) _errorBox(_error!),
      const SizedBox(height: 19),
      GlassButton(
        label: '保存个人资料',
        busy: _busy,
        icon: Icons.check_rounded,
        onPressed: _save,
      ),
    ],
  );
}

class _PasswordPage extends StatefulWidget {
  const _PasswordPage({required this.client, required this.onLogout});
  final AccountClient client;
  final VoidCallback onLogout;
  @override
  State<_PasswordPage> createState() => _PasswordPageState();
}

class _PasswordPageState extends State<_PasswordPage> {
  final _old = TextEditingController();
  final _next = TextEditingController();
  final _confirm = TextEditingController();
  bool _busy = false, _show = false;
  String? _error;
  @override
  void dispose() {
    _old.dispose();
    _next.dispose();
    _confirm.dispose();
    super.dispose();
  }

  Future<void> _save() async {
    if (_next.text.length < 10 || _next.text.length > 128) {
      setState(() => _error = '新密码长度为 10 至 128 位');
      return;
    }
    if (_next.text != _confirm.text) {
      setState(() => _error = '两次输入的新密码不一致');
      return;
    }
    if (_next.text == _old.text) {
      setState(() => _error = '新密码请使用不同于当前密码的内容');
      return;
    }
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      await widget.client.post('/auth/password', {
        'password': _old.text,
        'new_password': _next.text,
      });
      await widget.client.logout();
      if (mounted) widget.onLogout();
    } catch (error) {
      if (mounted) {
        setState(() {
          _busy = false;
          _error = _message(error);
        });
      }
    }
  }

  @override
  Widget build(BuildContext context) => _SettingsPage(
    title: '修改密码',
    children: [
      const _SectionIntro(
        title: '保护你的合同空间',
        subtitle: '密码修改后，其他设备将失效，请使用新密码重新登录。',
      ),
      _secret(_old, '当前密码'),
      const SizedBox(height: 12),
      _secret(_next, '新密码（10–128 位）'),
      const SizedBox(height: 12),
      _secret(_confirm, '再次输入新密码'),
      if (_error != null) _errorBox(_error!),
      const SizedBox(height: 18),
      GlassButton(
        label: '验证身份并修改',
        busy: _busy,
        icon: Icons.lock_reset_rounded,
        onPressed: _save,
      ),
    ],
  );
  Widget _secret(TextEditingController controller, String label) => TextField(
    controller: controller,
    obscureText: !_show,
    decoration: InputDecoration(
      labelText: label,
      prefixIcon: const Icon(Icons.lock_outline_rounded),
      suffixIcon: IconButton(
        tooltip: _show ? '隐藏密码' : '显示密码',
        onPressed: () => setState(() => _show = !_show),
        icon: Icon(
          _show ? Icons.visibility_off_outlined : Icons.visibility_outlined,
        ),
      ),
    ),
  );
}

class _SessionsPage extends StatefulWidget {
  const _SessionsPage({required this.client});
  final AccountClient client;
  @override
  State<_SessionsPage> createState() => _SessionsPageState();
}

class _SessionsPageState extends State<_SessionsPage> {
  List<Json> _sessions = const [];
  bool _loading = true;
  String? _error;
  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    try {
      final data = await widget.client.get('/auth/sessions');
      if (mounted) {
        setState(() {
          _sessions = (data['sessions'] as List? ?? [])
              .whereType<Json>()
              .toList();
          _loading = false;
          _error = null;
        });
      }
    } catch (error) {
      if (mounted) {
        setState(() {
          _loading = false;
          _error = _message(error);
        });
      }
    }
  }

  Future<void> _revoke(Json row) async {
    if (row['current'] == true) return;
    if (!await _confirm(context, '退出该设备', '该设备下次访问时需要重新登录。', '退出设备')) return;
    try {
      await widget.client.delete(
        '/auth/sessions/${Uri.encodeComponent(row['id'].toString())}',
      );
      await _load();
    } catch (error) {
      if (mounted) setState(() => _error = _message(error));
    }
  }

  @override
  Widget build(BuildContext context) => _SettingsPage(
    title: '登录设备',
    children: [
      const _SectionIntro(
        title: '账号登录状态',
        subtitle: '你可以查看设备并远程退出其他设备。当前设备无法从这里注销。',
      ),
      if (_loading)
        const Center(
          child: Padding(
            padding: EdgeInsets.all(24),
            child: CircularProgressIndicator(),
          ),
        ),
      if (_error != null) _errorBox(_error!),
      ..._sessions.map(
        (row) => Padding(
          padding: const EdgeInsets.only(bottom: 10),
          child: _AccountCard(
            child: Row(
              children: [
                Icon(
                  row['current'] == true
                      ? Icons.phone_android_rounded
                      : Icons.devices_outlined,
                  color: _green,
                ),
                const SizedBox(width: 12),
                Expanded(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text(
                        row['device']?.toString() ?? '已登录设备',
                        style: const TextStyle(
                          color: _ink,
                          fontWeight: FontWeight.w700,
                        ),
                      ),
                      const SizedBox(height: 4),
                      Text(
                        '${row['current'] == true ? '当前设备' : '其他设备'} · 最近活跃 ${_date(row['last_seen_at'])}',
                        style: const TextStyle(color: _muted, fontSize: 12),
                      ),
                    ],
                  ),
                ),
                if (row['current'] == true)
                  const Chip(
                    label: Text('当前设备'),
                    visualDensity: VisualDensity.compact,
                  )
                else
                  IconButton(
                    tooltip: '退出设备',
                    onPressed: () => _revoke(row),
                    icon: const Icon(
                      Icons.logout_rounded,
                      color: Color(0xffa34d41),
                    ),
                  ),
              ],
            ),
          ),
        ),
      ),
      if (!_loading && _sessions.isEmpty && _error == null)
        const Center(
          child: Padding(
            padding: EdgeInsets.all(22),
            child: Text('暂无登录设备', style: TextStyle(color: _muted)),
          ),
        ),
    ],
  );
}

class _TeamsPage extends StatefulWidget {
  const _TeamsPage({required this.client});
  final AccountClient client;
  @override
  State<_TeamsPage> createState() => _TeamsPageState();
}

class _TeamsPageState extends State<_TeamsPage> {
  List<Json> _teams = const [];
  List<Json> _invitations = const [];
  bool _loading = true;
  String? _error;
  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    try {
      final results = await Future.wait([
        widget.client.get('/teams'),
        widget.client.get('/invitations'),
      ]);
      if (mounted) {
        setState(() {
          _teams = (results[0]['teams'] as List? ?? [])
              .whereType<Json>()
              .toList();
          _invitations = (results[1]['invitations'] as List? ?? [])
              .whereType<Json>()
              .toList();
          _loading = false;
          _error = null;
        });
      }
    } catch (error) {
      if (mounted) {
        setState(() {
          _loading = false;
          _error = _message(error);
        });
      }
    }
  }

  Future<void> _create() async {
    final name = TextEditingController();
    final ok = await showDialog<bool>(
      context: context,
      builder: (context) => AlertDialog(
        scrollable: true,
        title: const Text('创建团队'),
        content: TextField(
          controller: name,
          maxLength: 64,
          decoration: const InputDecoration(labelText: '团队名称'),
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(context, false),
            child: const Text('取消'),
          ),
          FilledButton(
            onPressed: () =>
                Navigator.pop(context, name.text.trim().isNotEmpty),
            child: const Text('创建'),
          ),
        ],
      ),
    );
    if (ok != true || !mounted) {
      name.dispose();
      return;
    }
    try {
      await widget.client.post('/teams', {'name': name.text.trim()});
      await _load();
    } catch (error) {
      if (mounted) setState(() => _error = _message(error));
    } finally {
      name.dispose();
    }
  }

  Future<void> _deleteTeam(Json team) async {
    if (!await _confirm(
      context,
      '解散团队',
      '团队成员将失去团队空间的访问权。历史合同所有权仍按原合同权限处理。',
      '解散团队',
    )) {
      return;
    }
    try {
      await widget.client.delete(
        '/teams/${Uri.encodeComponent(team['id'].toString())}',
      );
      await _load();
    } catch (error) {
      if (mounted) setState(() => _error = _message(error));
    }
  }

  @override
  Widget build(BuildContext context) => _SettingsPage(
    title: '我的团队',
    actions: [
      IconButton(
        tooltip: '收到的邀请',
        onPressed: () => Navigator.push(
          context,
          MaterialPageRoute<void>(
            builder: (_) => _InvitationsPage(client: widget.client),
          ),
        ).then((_) => _load()),
        icon: Badge(
          isLabelVisible: _invitations.isNotEmpty,
          label: Text('${_invitations.length}'),
          child: const Icon(Icons.mail_outline_rounded),
        ),
      ),
    ],
    children: [
      const _SectionIntro(
        title: '一起完成审查',
        subtitle: '团队成员受邀请管理。共享团队不会自动开放合同，合同仍需所有者逐份授权。',
      ),
      GlassButton(
        label: '创建团队',
        icon: Icons.group_add_outlined,
        primary: false,
        onPressed: _create,
      ),
      const SizedBox(height: 16),
      if (_error != null) _errorBox(_error!),
      if (_loading)
        const Center(
          child: Padding(
            padding: EdgeInsets.all(24),
            child: CircularProgressIndicator(),
          ),
        ),
      ..._teams.map(
        (team) => Padding(
          padding: const EdgeInsets.only(bottom: 12),
          child: _TeamCard(
            client: widget.client,
            team: team,
            onChanged: _load,
            onDelete: () => _deleteTeam(team),
          ),
        ),
      ),
      if (!_loading && _teams.isEmpty && _error == null)
        const _EmptyPanel(
          title: '还没有团队',
          subtitle: '创建一个团队，然后邀请需要协作的同事。',
          icon: Icons.groups_2_outlined,
        ),
      if (_invitations.isNotEmpty) ...[
        const SizedBox(height: 6),
        _ActionRow(
          icon: Icons.mark_email_unread_outlined,
          title: '收到的邀请',
          subtitle: '${_invitations.length} 份待处理邀请',
          onTap: () => Navigator.push(
            context,
            MaterialPageRoute<void>(
              builder: (_) => _InvitationsPage(client: widget.client),
            ),
          ).then((_) => _load()),
        ),
      ],
    ],
  );
}

class _TeamCard extends StatefulWidget {
  const _TeamCard({
    required this.client,
    required this.team,
    required this.onChanged,
    required this.onDelete,
  });
  final AccountClient client;
  final Json team;
  final VoidCallback onChanged, onDelete;
  @override
  State<_TeamCard> createState() => _TeamCardState();
}

class _TeamCardState extends State<_TeamCard> {
  String? _error;
  bool _busy = false;
  bool get _isOwner => widget.team['role'] == 'owner';
  List<Json> get _members =>
      (widget.team['members'] as List? ?? []).whereType<Json>().toList();
  List<Json> get _pendingInvitations =>
      (widget.team['pending_invitations'] as List? ?? [])
          .whereType<Json>()
          .where((invitation) {
            if (invitation['status'] != 'pending') {
              return false;
            }
            final expires = DateTime.tryParse(
              invitation['expires_at']?.toString() ?? '',
            );
            return expires != null && expires.isAfter(DateTime.now());
          })
          .toList();
  Future<void> _invite() async {
    if (_busy) return;
    final email = TextEditingController();
    String role = 'reviewer';
    final ok = await showDialog<bool>(
      context: context,
      builder: (context) => StatefulBuilder(
        builder: (context, update) => AlertDialog(
          scrollable: true,
          title: const Text('邀请团队成员'),
          content: Column(
            mainAxisSize: MainAxisSize.min,
            children: [
              TextField(
                controller: email,
                keyboardType: TextInputType.emailAddress,
                decoration: const InputDecoration(labelText: '成员邮箱'),
              ),
              const SizedBox(height: 12),
              DropdownButtonFormField<String>(
                initialValue: role,
                decoration: const InputDecoration(labelText: '团队角色'),
                items: const [
                  DropdownMenuItem(value: 'reviewer', child: Text('复核人')),
                  DropdownMenuItem(value: 'approver', child: Text('审批人')),
                ],
                onChanged: (value) => update(() => role = value ?? 'reviewer'),
              ),
            ],
          ),
          actions: [
            TextButton(
              onPressed: () => Navigator.pop(context, false),
              child: const Text('取消'),
            ),
            FilledButton(
              onPressed: () => Navigator.pop(context, true),
              child: const Text('发送邀请'),
            ),
          ],
        ),
      ),
    );
    if (ok != true || !mounted) {
      email.dispose();
      return;
    }
    try {
      setState(() => _busy = true);
      await widget.client.post(
        '/teams/${Uri.encodeComponent(widget.team['id'].toString())}/members',
        {'email': email.text.trim(), 'role': role},
      );
      widget.onChanged();
    } catch (error) {
      if (mounted) setState(() => _error = _message(error));
    } finally {
      if (mounted) setState(() => _busy = false);
      email.dispose();
    }
  }

  Future<void> _remove(Json member) async {
    if (_busy) return;
    if (!await _confirm(
      context,
      '移除团队成员',
      '该成员将不能再打开团队空间。已单独授权的合同权限由合同所有者管理。',
      '移除成员',
    )) {
      return;
    }
    if (mounted) setState(() => _busy = true);
    try {
      await widget.client.delete(
        '/teams/${Uri.encodeComponent(widget.team['id'].toString())}/members/${Uri.encodeComponent(member['id'].toString())}',
      );
      widget.onChanged();
    } catch (error) {
      if (mounted) setState(() => _error = _message(error));
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _cancelInvitation(String id) async {
    if (_busy ||
        !await _confirm(context, '撤销团队邀请', '撤销后，对方将无法接受这份邀请。', '撤销邀请')) {
      return;
    }
    if (mounted) setState(() => _busy = true);
    try {
      await widget.client.delete(
        '/teams/${Uri.encodeComponent(widget.team['id'].toString())}/invitations/${Uri.encodeComponent(id)}',
      );
      widget.onChanged();
    } catch (error) {
      if (mounted) setState(() => _error = _message(error));
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) => _AccountCard(
    child: Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Row(
          children: [
            const Icon(Icons.groups_outlined, color: _green),
            const SizedBox(width: 10),
            Expanded(
              child: Text(
                widget.team['name']?.toString() ?? '团队',
                style: const TextStyle(
                  color: _ink,
                  fontSize: 16,
                  fontWeight: FontWeight.w700,
                ),
              ),
            ),
            if (_isOwner) ...[
              IconButton(
                tooltip: '邀请成员',
                onPressed: _busy ? null : _invite,
                icon: const Icon(
                  Icons.person_add_alt_1_outlined,
                  color: _green,
                ),
              ),
              PopupMenuButton<String>(
                tooltip: '团队设置',
                onSelected: (value) {
                  if (value == 'delete') widget.onDelete();
                },
                itemBuilder: (_) => const [
                  PopupMenuItem(value: 'delete', child: Text('解散团队')),
                ],
              ),
            ],
          ],
        ),
        for (final member in _members)
          Material(
            color: Colors.white,
            child: ListTile(
              contentPadding: EdgeInsets.zero,
              dense: true,
              leading: CircleAvatar(
                radius: 17,
                backgroundColor: const Color(0xffe4f2ed),
                child: Text(
                  _memberInitial(member),
                  style: const TextStyle(color: _green, fontSize: 13),
                ),
              ),
              title: Text(
                member['nickname']?.toString() ??
                    member['email']?.toString() ??
                    '',
                overflow: TextOverflow.ellipsis,
                style: const TextStyle(fontSize: 13, color: _ink),
              ),
              subtitle: Text(
                member['role'] == 'owner'
                    ? '所有者'
                    : member['role'] == 'approver'
                    ? '审批人'
                    : '复核人',
                style: const TextStyle(fontSize: 11, color: _muted),
              ),
              trailing: !_isOwner || member['role'] == 'owner'
                  ? null
                  : IconButton(
                      tooltip: '移除成员',
                      onPressed: _busy ? null : () => _remove(member),
                      icon: const Icon(
                        Icons.person_remove_alt_1_outlined,
                        size: 19,
                        color: _muted,
                      ),
                    ),
            ),
          ),
        if (_isOwner && _pendingInvitations.isNotEmpty) ...[
          const Divider(height: 8, color: _line),
          const Align(
            alignment: Alignment.centerLeft,
            child: Text(
              '待处理邀请',
              style: TextStyle(
                color: _ink,
                fontWeight: FontWeight.w700,
                fontSize: 13,
              ),
            ),
          ),
          for (final invitation in _pendingInvitations)
            Material(
              color: Colors.white,
              child: ListTile(
                contentPadding: EdgeInsets.zero,
                dense: true,
                leading: const Icon(
                  Icons.mark_email_unread_outlined,
                  color: _green,
                ),
                title: Text(
                  invitation['email']?.toString() ?? '',
                  overflow: TextOverflow.ellipsis,
                  style: const TextStyle(fontSize: 13, color: _ink),
                ),
                subtitle: Text(
                  invitation['role'] == 'approver' ? '审批人' : '复核人',
                  style: const TextStyle(fontSize: 11, color: _muted),
                ),
                trailing: IconButton(
                  tooltip: '撤销邀请',
                  onPressed: _busy
                      ? null
                      : () => _cancelInvitation(invitation['id'].toString()),
                  icon: const Icon(Icons.cancel_outlined, color: _muted),
                ),
              ),
            ),
        ],
        if (_error != null) _errorBox(_error!),
        const Divider(height: 8, color: _line),
        const Text(
          '团队成员不会自动获得合同访问权。',
          style: TextStyle(color: _muted, fontSize: 12),
        ),
      ],
    ),
  );
}

class _InvitationsPage extends StatefulWidget {
  const _InvitationsPage({required this.client});
  final AccountClient client;
  @override
  State<_InvitationsPage> createState() => _InvitationsPageState();
}

class _InvitationsPageState extends State<_InvitationsPage> {
  List<Json> _rows = const [];
  bool _loading = true;
  String? _error;
  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    try {
      final data = await widget.client.get('/invitations');
      if (mounted) {
        setState(() {
          _rows = (data['invitations'] as List? ?? [])
              .whereType<Json>()
              .toList();
          _loading = false;
          _error = null;
        });
      }
    } catch (error) {
      if (mounted) {
        setState(() {
          _loading = false;
          _error = _message(error);
        });
      }
    }
  }

  Future<void> _respond(Json row, String action) async {
    try {
      await widget.client.post(
        '/invitations/${Uri.encodeComponent(row['id'].toString())}/$action',
        const {},
      );
      await _load();
    } catch (error) {
      if (mounted) setState(() => _error = _message(error));
    }
  }

  @override
  Widget build(BuildContext context) => _SettingsPage(
    title: '收到的邀请',
    children: [
      const _SectionIntro(title: '团队邀请', subtitle: '加入团队后，仍需合同所有者逐份邀请你参与合同协作。'),
      if (_error != null) _errorBox(_error!),
      if (_loading)
        const Center(
          child: Padding(
            padding: EdgeInsets.all(24),
            child: CircularProgressIndicator(),
          ),
        ),
      ..._rows.map(
        (row) => Padding(
          padding: const EdgeInsets.only(bottom: 11),
          child: _AccountCard(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                Text(
                  row['team_name']?.toString() ?? '团队邀请',
                  style: const TextStyle(
                    color: _ink,
                    fontSize: 16,
                    fontWeight: FontWeight.w700,
                  ),
                ),
                const SizedBox(height: 5),
                Text(
                  '邀请人 ${row['inviter_nickname'] ?? row['inviter_id'] ?? '团队所有者'} · ${row['role'] == 'approver' ? '审批人' : '复核人'}',
                  style: const TextStyle(color: _muted, fontSize: 12),
                ),
                const SizedBox(height: 4),
                Text(
                  '邀请发送至 ${row['email'] ?? ''}',
                  style: const TextStyle(color: _muted, fontSize: 12),
                ),
                const SizedBox(height: 13),
                Row(
                  children: [
                    Expanded(
                      child: GlassButton(
                        label: '接受邀请',
                        icon: Icons.group_add_outlined,
                        onPressed: () => _respond(row, 'accept'),
                      ),
                    ),
                    const SizedBox(width: 9),
                    Expanded(
                      child: GlassButton(
                        label: '拒绝',
                        primary: false,
                        onPressed: () => _respond(row, 'reject'),
                      ),
                    ),
                  ],
                ),
              ],
            ),
          ),
        ),
      ),
      if (!_loading && _rows.isEmpty && _error == null)
        const _EmptyPanel(
          title: '没有待处理邀请',
          subtitle: '收到邀请后会显示在这里。',
          icon: Icons.mark_email_read_outlined,
        ),
    ],
  );
}

class _SettingsPage extends StatelessWidget {
  const _SettingsPage({
    required this.title,
    required this.children,
    this.actions,
  });
  final String title;
  final List<Widget> children;
  final List<Widget>? actions;
  @override
  Widget build(BuildContext context) => Scaffold(
    backgroundColor: _bg,
    appBar: AppBar(
      title: Text(title, style: const TextStyle(fontWeight: FontWeight.w700)),
      actions: actions,
    ),
    body: SafeArea(
      child: SingleChildScrollView(
        padding: EdgeInsets.fromLTRB(
          20,
          12,
          20,
          MediaQuery.viewInsetsOf(context).bottom + 30,
        ),
        child: Center(
          child: ConstrainedBox(
            constraints: const BoxConstraints(maxWidth: 560),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: children,
            ),
          ),
        ),
      ),
    ),
  );
}

class _SectionIntro extends StatelessWidget {
  const _SectionIntro({required this.title, required this.subtitle});
  final String title, subtitle;
  @override
  Widget build(BuildContext context) => Padding(
    padding: const EdgeInsets.only(bottom: 18),
    child: Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Text(
          title,
          style: const TextStyle(
            color: _ink,
            fontWeight: FontWeight.w800,
            fontSize: 21,
          ),
        ),
        const SizedBox(height: 6),
        Text(subtitle, style: const TextStyle(color: _muted, height: 1.5)),
      ],
    ),
  );
}

class _AccountCard extends StatelessWidget {
  const _AccountCard({required this.child});
  final Widget child;
  @override
  Widget build(BuildContext context) => Material(
    color: Colors.white,
    borderRadius: BorderRadius.circular(18),
    child: Ink(
      padding: const EdgeInsets.all(15),
      decoration: BoxDecoration(
        borderRadius: BorderRadius.circular(18),
        border: Border.all(color: _line),
        boxShadow: const [
          BoxShadow(
            color: Color(0x08002b26),
            blurRadius: 18,
            offset: Offset(0, 5),
          ),
        ],
      ),
      child: child,
    ),
  );
}

class _ActionRow extends StatelessWidget {
  const _ActionRow({
    required this.icon,
    required this.title,
    required this.subtitle,
    required this.onTap,
  });
  final IconData icon;
  final String title, subtitle;
  final VoidCallback onTap;
  @override
  Widget build(BuildContext context) => ListTile(
    contentPadding: EdgeInsets.zero,
    leading: Icon(icon, color: _green),
    title: Text(
      title,
      style: const TextStyle(
        color: _ink,
        fontSize: 14,
        fontWeight: FontWeight.w700,
      ),
    ),
    subtitle: Text(
      subtitle,
      style: const TextStyle(color: _muted, fontSize: 12),
    ),
    trailing: const Icon(Icons.chevron_right_rounded, color: _muted),
    onTap: onTap,
  );
}

class _ShieldMark extends StatelessWidget {
  @override
  Widget build(BuildContext context) => Container(
    width: 58,
    height: 58,
    decoration: BoxDecoration(
      gradient: const LinearGradient(
        colors: [Color(0xffd7eee4), Color(0xffb6ddd0)],
      ),
      borderRadius: BorderRadius.circular(19),
      border: Border.all(color: Colors.white, width: 1.3),
      boxShadow: const [
        BoxShadow(
          color: Color(0x22003d37),
          blurRadius: 15,
          offset: Offset(0, 5),
        ),
      ],
    ),
    child: const Icon(Icons.shield_moon_outlined, size: 30, color: _green),
  );
}

class _Segmented extends StatelessWidget {
  const _Segmented({required this.mode, required this.onSelect});
  final String mode;
  final ValueChanged<String>? onSelect;
  @override
  Widget build(BuildContext context) => Container(
    padding: const EdgeInsets.all(4),
    decoration: BoxDecoration(
      color: const Color(0xffe0ece7),
      borderRadius: BorderRadius.circular(15),
    ),
    child: Row(
      children: [
        for (final item in const [('login', '登录'), ('register', '注册')])
          Expanded(
            child: InkWell(
              onTap: mode == item.$1 || onSelect == null
                  ? null
                  : () => onSelect!(item.$1),
              borderRadius: BorderRadius.circular(12),
              child: AnimatedContainer(
                duration: const Duration(milliseconds: 160),
                padding: const EdgeInsets.symmetric(vertical: 10),
                decoration: BoxDecoration(
                  color: mode == item.$1 ? Colors.white : Colors.transparent,
                  borderRadius: BorderRadius.circular(12),
                  boxShadow: mode == item.$1
                      ? const [
                          BoxShadow(color: Color(0x0c003d37), blurRadius: 8),
                        ]
                      : null,
                ),
                child: Text(
                  item.$2,
                  textAlign: TextAlign.center,
                  style: TextStyle(
                    color: mode == item.$1 ? _green : _muted,
                    fontWeight: FontWeight.w700,
                  ),
                ),
              ),
            ),
          ),
      ],
    ),
  );
}

class _EmptyPanel extends StatelessWidget {
  const _EmptyPanel({
    required this.title,
    required this.subtitle,
    required this.icon,
  });
  final String title, subtitle;
  final IconData icon;
  @override
  Widget build(BuildContext context) => Padding(
    padding: const EdgeInsets.symmetric(vertical: 30),
    child: Column(
      children: [
        Icon(icon, color: _green, size: 38),
        const SizedBox(height: 10),
        Text(
          title,
          style: const TextStyle(color: _ink, fontWeight: FontWeight.w700),
        ),
        const SizedBox(height: 5),
        Text(
          subtitle,
          textAlign: TextAlign.center,
          style: const TextStyle(color: _muted, fontSize: 13),
        ),
      ],
    ),
  );
}

Widget _errorBox(String message) => Padding(
  padding: const EdgeInsets.only(top: 10),
  child: DecoratedBox(
    decoration: BoxDecoration(
      color: const Color(0xffffeeeb),
      borderRadius: BorderRadius.circular(12),
    ),
    child: Padding(
      padding: const EdgeInsets.all(11),
      child: Text(message, style: const TextStyle(color: Color(0xff9a3c31))),
    ),
  ),
);

String _message(Object error) => error is ApiError ? error.message : '请求失败，请重试';
String _memberInitial(Json member) {
  final nickname = member['nickname']?.toString().trim() ?? '';
  final email = member['email']?.toString().trim() ?? '';
  final value = nickname.isNotEmpty ? nickname : email;
  return value.isEmpty ? '?' : String.fromCharCode(value.runes.first);
}

String _date(dynamic value) {
  final date = DateTime.tryParse(value?.toString() ?? '')?.toLocal();
  return date == null
      ? '未知'
      : '${date.year}-${date.month.toString().padLeft(2, '0')}-${date.day.toString().padLeft(2, '0')} '
            '${date.hour.toString().padLeft(2, '0')}:${date.minute.toString().padLeft(2, '0')}';
}

Future<bool> _confirm(
  BuildContext context,
  String title,
  String message,
  String action,
) async =>
    await showDialog<bool>(
      context: context,
      builder: (context) => AlertDialog(
        scrollable: true,
        title: Text(title),
        content: Text(message),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(context, false),
            child: const Text('取消'),
          ),
          FilledButton(
            onPressed: () => Navigator.pop(context, true),
            child: Text(action),
          ),
        ],
      ),
    ) ??
    false;

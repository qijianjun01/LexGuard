import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:lexguard/account_client.dart';
import 'package:lexguard/account_pages.dart';
import 'package:lexguard/api.dart';

class _Client extends Fake implements AccountClient {
  int loginCalls = 0;
  int registerCalls = 0;
  bool remember = true;
  Completer<void>? loginResult;
  String teamRole = 'owner';

  @override
  Future<void> login(String email, String password, {bool remember = true}) {
    loginCalls++;
    this.remember = remember;
    return loginResult?.future ?? Future<void>.value();
  }

  @override
  Future<Json> sendCode(String email, String purpose) async => {
    'dev_code': '123456',
  };

  @override
  Future<Json> get(String path) async {
    if (path == '/auth/me') {
      return {'nickname': '测试用户', 'email': 'user@example.test'};
    }
    if (path == '/teams') {
      return {
        'teams': [
          {
            'id': 'team-1',
            'name': '测试团队',
            'role': teamRole,
            'members': [
              {'id': 'u1', 'nickname': 'Owner', 'role': 'owner'},
              {'id': 'u2', 'nickname': 'Member', 'role': 'reviewer'},
            ],
            'pending_invitations': [
              {
                'id': 'i1',
                'email': 'pending@example.test',
                'role': 'reviewer',
                'status': 'pending',
                'expires_at': DateTime.now()
                    .add(const Duration(days: 1))
                    .toIso8601String(),
              },
              {
                'id': 'i2',
                'email': 'expired@example.test',
                'role': 'reviewer',
                'status': 'pending',
                'expires_at': DateTime.now()
                    .subtract(const Duration(days: 1))
                    .toIso8601String(),
              },
              {
                'id': 'i3',
                'email': 'resolved@example.test',
                'role': 'reviewer',
                'status': 'accepted',
                'expires_at': DateTime.now()
                    .add(const Duration(days: 1))
                    .toIso8601String(),
              },
            ],
          },
        ],
      };
    }
    if (path == '/invitations') return {'invitations': []};
    return const {};
  }

  @override
  Future<void> register(
    String email,
    String password,
    String nickname,
    String code, {
    bool remember = true,
  }) async {
    registerCalls++;
    this.remember = remember;
  }
}

Widget _app(AccountClient client, {VoidCallback? onDebug}) => MaterialApp(
  home: AccountLogin(client: client, onLogin: () {}, onDebug: onDebug),
);

void main() {
  testWidgets(
    'failed credentials preserve email but clear password, reset has one return action',
    (t) async {
      final client = _Client()..loginResult = Completer<void>();
      await t.pumpWidget(_app(client));
      await t.enterText(
        find.widgetWithText(TextField, '邮箱地址'),
        'member@example.test',
      );
      await t.enterText(find.widgetWithText(TextField, '登录密码'), 'bad-password');
      await t.tap(find.text('安全登录'));
      client.loginResult!.completeError(const ApiError(401, '邮箱或密码错误'));
      await t.pumpAndSettle();
      expect(find.text('member@example.test'), findsOneWidget);
      expect(
        t
            .widget<TextField>(find.widgetWithText(TextField, '登录密码'))
            .controller!
            .text,
        isEmpty,
      );
      await t.tap(find.text('忘记密码？'));
      await t.pumpAndSettle();
      expect(find.textContaining('返回登录'), findsOneWidget);
    },
  );
  testWidgets('login rejects invalid email and password before calling API', (
    tester,
  ) async {
    final client = _Client();
    await tester.pumpWidget(_app(client));
    await tester.tap(find.text('安全登录'));
    await tester.pump();
    expect(find.text('请填写有效邮箱'), findsOneWidget);
    expect(client.loginCalls, 0);
  });

  testWidgets('remember choice is sent to login', (tester) async {
    final client = _Client();
    await tester.pumpWidget(_app(client));
    await tester.enterText(
      find.widgetWithText(TextField, '邮箱地址'),
      'user@example.test',
    );
    await tester.enterText(
      find.widgetWithText(TextField, '登录密码'),
      'password-1234',
    );
    await tester.tap(find.byType(Checkbox));
    await tester.tap(find.text('安全登录'));
    await tester.pump();
    expect(client.loginCalls, 1);
    expect(client.remember, isFalse);
  });

  testWidgets('in flight login disables mode switching and debug entry', (
    tester,
  ) async {
    final client = _Client()..loginResult = Completer<void>();
    await tester.pumpWidget(_app(client, onDebug: () {}));
    await tester.enterText(
      find.widgetWithText(TextField, '邮箱地址'),
      'user@example.test',
    );
    await tester.enterText(
      find.widgetWithText(TextField, '登录密码'),
      'password-1234',
    );
    await tester.tap(find.text('安全登录'));
    await tester.pump();
    final registerTab = tester.widget<InkWell>(
      find.ancestor(of: find.text('注册'), matching: find.byType(InkWell)),
    );
    expect(registerTab.onTap, isNull);
    expect(
      tester
          .widget<TextButton>(find.widgetWithText(TextButton, '本地调试入口'))
          .onPressed,
      isNull,
    );
    client.loginResult!.complete();
    await tester.pump();
  });

  testWidgets('test email guidance is shown only for local debug entry', (
    tester,
  ) async {
    await tester.pumpWidget(_app(_Client()));
    await tester.tap(find.text('立即注册'));
    await tester.pumpAndSettle();
    expect(find.textContaining('本地调试可使用'), findsNothing);
    await tester.pumpWidget(const SizedBox.shrink());
    await tester.pumpWidget(_app(_Client(), onDebug: () {}));
    await tester.tap(find.text('立即注册'));
    await tester.pumpAndSettle();
    expect(find.textContaining('name@example.test'), findsOneWidget);
    expect(find.text('保持登录'), findsOneWidget);
  });

  testWidgets(
    'only team owners see invitation and member management controls',
    (tester) async {
      final owner = _Client();
      await tester.pumpWidget(
        MaterialApp(
          home: Scaffold(
            body: AccountCenter(client: owner, onLogout: () {}),
          ),
        ),
      );
      await tester.pumpAndSettle();
      await tester.tap(find.text('我的团队与邀请'));
      await tester.pumpAndSettle();
      expect(find.byTooltip('邀请成员'), findsOneWidget);
      expect(find.byTooltip('团队设置'), findsOneWidget);
      expect(find.text('pending@example.test'), findsOneWidget);
      expect(find.text('expired@example.test'), findsNothing);
      expect(find.text('resolved@example.test'), findsNothing);

      final reviewer = _Client()..teamRole = 'reviewer';
      await tester.pumpWidget(const SizedBox.shrink());
      await tester.pumpWidget(
        MaterialApp(
          home: Scaffold(
            body: AccountCenter(client: reviewer, onLogout: () {}),
          ),
        ),
      );
      await tester.pumpAndSettle();
      await tester.tap(find.text('我的团队与邀请'));
      await tester.pumpAndSettle();
      expect(find.byTooltip('邀请成员'), findsNothing);
      expect(find.byTooltip('团队设置'), findsNothing);
      expect(find.byTooltip('移除成员'), findsNothing);
      expect(find.byTooltip('撤销邀请'), findsNothing);
    },
  );
}

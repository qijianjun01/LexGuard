# 契盾 LexGuard Android 客户端

这是 LexGuard 首期的 Flutter Android 客户端。页面采用浅薄荷背景、深青色合同封面和液态玻璃按钮，覆盖以下流程

- 通过 Android 系统文件选择器导入 DOCX，单文件上限 20 MB
- 选择双路模型审查或仅规则审查
- 核对自动识别的合同类型和身份，软件合同按开发方审查，住宅租赁可选承租人或出租人
- 按月查看租金、押金、到期和续租事项，每期可独立确认日期和履约状态
- 查看任务状态、风险类别、风险等级、警告和缺失附件
- 定位关联条款、查看原文证据、法源引文和版本信息
- 逐条采纳、编辑、跳过，复制沟通话术
- 断线后查询最新状态，按任务版本提交决定，避免覆盖其他操作
- 生成并通过系统保存窗口导出 DOCX 修订对照稿
- 删除合同及其服务端关联数据

## Windows 构建

项目使用 Flutter 3.47.7、Dart 3.13.5、Android SDK 36 和 JDK 17。仓库内的 `.local/flutter` 是本机隔离的 SDK 副本，其他机器可使用自己的 Flutter 3.47 或更高版本。

```powershell
Set-Location F:\2027\LexGuard\mobile
flutter pub get
flutter analyze
flutter test
flutter build apk --debug
```

构建产物为 `build/app/outputs/flutter-apk/app-debug.apk`。普通用户直接使用邮箱账号。调试版保留“本地调试入口”，供尚未迁移的旧账号使用。旧访问令牌只在本次运行中保存在内存。正式版要求在构建时通过 `--dart-define=LEXGUARD_API_URL=https://你的服务域名` 指定 HTTPS 地址，并配置[发布签名](../deploy/README.md)。

## 本机服务连接

服务端默认地址为 `https://127.0.0.1:8443`。Android 真机或模拟器通过 USB 调试时，先在开发机执行

```powershell
adb reverse tcp:8443 tcp:8443
```

启动项目根目录的 `.\start.ps1` 后，在手机上选择“注册”。无 SMTP 的本机调试可以使用 `name@example.test` 等测试邮箱，点击“获取验证码”后自动填入。调试邮箱仅用于合成数据。真实邮箱、历史合同迁移和团队权限详见[项目说明](../README.md)。调试版仅对 `localhost:8443` 或 `127.0.0.1:8443` 使用开发公钥 `assets/dev-cert.pem`，其他 HTTPS 地址使用系统信任库。开发证书轮换后，需要更新公钥并重新构建。应用拒绝明文 HTTP、重定向和不受信任的本机证书。

勾选“保持登录”时，Android Keystore 保护的 AES-GCM 密钥加密刷新凭据，并绑定当前服务地址。密码和访问凭据不写入本机存储。无法联网时可重试恢复，或清除本机登录凭据后重新登录。撤销远端设备后，目标设备会在下次请求或恢复到前台时验证会话。详见[离线页面交互稿](../design/lexguard-account.html)。

浏览器访问本机 API 时会看到自签名证书提示。选择“高级”，再选择继续访问 `127.0.0.1`，只用于本机开发。当前配置没有把开发证书安装到 Windows 根证书库。

首次导入前会要求确认文件处理权限。双路模型审查会调用后端配置的兼容 OpenAI API 模型，可能产生费用。免费演示或离线规则验证可选择仅规则审查，它只使用服务端规则和只读法源核验。

## 文件访问与安全边界

客户端通过 `ACTION_OPEN_DOCUMENT` 和 `ACTION_CREATE_DOCUMENT` 访问文件，不申请存储权限。DOCX 在 Android 原生通道中后台分块读取和写入，文件名经过清理。原始文件经 HTTPS 发往受控后端，识别时不创建任务，用户确认后再次上传并保存任务。后端在请求模型前进行脱敏。客户端不持久化访问令牌，也不会把模型密钥写入 APK、日志或源码。

## 验证范围

- Flutter widget、API、文件通道和页面回归测试在 `mobile/test` 中
- 在 mobile 目录执行 `dart run tool/smoke.dart`，通过本机 HTTPS 以规则模式验证 standard.docx、missing.docx 和模拟住宅租赁合同.docx。脚本检查类型、租房风险与租金期次、重复确认和重复导出，结束时删除本次创建的任务
- 已在隔离的 Android 15 模拟器上安装 debug APK，验证系统文件选择器、导入确认、任务详情、逐条复核、编辑入口和断线提示

本轮租赁功能通过 Flutter 测试和本机 HTTPS 联调。正式发布前仍需在目标手机上检查系统文件提供商、键盘、字体、屏幕缩放和生产证书。履约日历仅在应用内展示，未接 Android 系统通知。


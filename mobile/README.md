# 契盾 LexGuard Android 客户端

这是 LexGuard 首期的 Flutter Android 客户端。页面采用浅薄荷背景、深青色合同封面和液态玻璃按钮，覆盖以下流程

- 通过 Android 系统文件选择器导入 DOCX，单文件上限 20 MB
- 选择双路模型审查或仅规则审查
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

构建产物为 `build/app/outputs/flutter-apk/app-debug.apk`。客户端没有提交模型 API Key。服务连接抽屉里的访问令牌只在应用进程内存中使用，输入的是根目录 `.env` 中 `LEXGUARD_TOKENS` 冒号后的契盾访问令牌。

## 本机服务连接

服务端默认地址为 `https://127.0.0.1:8443`。Android 真机或模拟器通过 USB 调试时，先在开发机执行

```powershell
adb reverse tcp:8443 tcp:8443
```

然后在应用中填写本机地址和契盾访问令牌。客户端只对 `localhost` 或 `127.0.0.1:8443` 使用随应用打包的开发公钥 `assets/dev-cert.pem`，其他 HTTPS 地址使用系统信任库。开发证书轮换后，需要把新的公钥复制到 `mobile/assets/dev-cert.pem` 并重新构建。应用拒绝明文 HTTP、重定向和不受信任的本机证书。

浏览器访问本机 API 时会看到自签名证书提示。选择“高级”，再选择继续访问 `127.0.0.1`，只用于本机开发。当前配置没有把开发证书安装到 Windows 根证书库。

首次导入前会要求确认文件处理权限。双路模型审查会调用后端配置的兼容 OpenAI API 模型，可能产生费用。免费演示或离线规则验证可选择仅规则审查，它只使用服务端规则和只读法源核验。

## 文件访问与安全边界

客户端通过 `ACTION_OPEN_DOCUMENT` 和 `ACTION_CREATE_DOCUMENT` 访问文件，不申请存储权限。DOCX 在 Android 原生通道中后台分块读取和写入，文件名经过清理。原文上传前由后端完成脱敏，客户端不保存访问令牌，也不会把模型密钥写入 APK、日志或源码。

## 验证范围

- Flutter widget、API、文件通道和页面回归测试在 `mobile/test` 中
- 真实 HTTPS 联调工具为 `mobile/tool/smoke.dart`，仅使用 `docs/samples/standard.docx` 和 `missing.docx` 的规则模式，并在结束时删除临时任务
- 已在隔离的 Android 15 模拟器上安装 debug APK，验证系统文件选择器、导入确认、任务详情、逐条复核、编辑入口和断线提示

当前没有连接真实 Android 手机，模拟器运行使用无窗口模式。正式发布前仍需在目标手机上检查系统文件提供商、键盘、字体、屏幕缩放和生产证书。


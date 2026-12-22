import 'package:flutter/foundation.dart';
import 'package:flutter/services.dart';

import 'account_client.dart';
import 'api.dart';

class AndroidSessionStore implements SessionStore {
  const AndroidSessionStore(this.url);
  final String url;
  static const _channel = MethodChannel('cn.lexguard.lexguard/session');

  Future<T?> _call<T>(String method, [String? token]) async {
    try {
      return await _channel.invokeMethod<T>(method, {
        'url': url,
        'token': ?token,
      });
    } on PlatformException {
      throw const ApiError(0, '设备安全存储不可用，请重试');
    }
  }

  Future<String> device() async => await _call<String>('device') ?? 'Android';
  @override
  Future<String?> read() => _call<String>('read');
  @override
  Future<void> write(String token) => _call<void>('write', token);
  @override
  Future<void> clear() => _call<void>('clear');
}

Future<AccountClient> openAccount(void Function() onExpired) async {
  const address = String.fromEnvironment(
    'LEXGUARD_API_URL',
    defaultValue: kDebugMode ? 'https://127.0.0.1:8443' : '',
  );
  final uri = Uri.tryParse(address);
  if (uri == null ||
      uri.scheme != 'https' ||
      uri.host.isEmpty ||
      (!kDebugMode &&
          (!uri.host.contains('.') ||
              RegExp(r'^[0-9.]+$').hasMatch(uri.host) ||
              uri.host.endsWith('.localhost')))) {
    throw const ApiError(0, '未配置有效的 HTTPS 服务域名，请联系管理员');
  }
  final local =
      kDebugMode &&
      ['localhost', '127.0.0.1'].contains(uri.host) &&
      uri.port == 8443;
  final certificate = local
      ? (await rootBundle.load('assets/dev-cert.pem')).buffer.asUint8List()
      : null;
  const store = AndroidSessionStore(address);
  return AccountClient(
    address,
    store,
    device: await store.device(),
    onExpired: onExpired,
    certificate: certificate,
    allowTestCodes: local,
  );
}

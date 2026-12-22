import 'dart:typed_data';

import 'package:http/http.dart' as http;

import 'api.dart';

abstract interface class SessionStore {
  Future<String?> read();
  Future<void> write(String token);
  Future<void> clear();
}

class AccountClient {
  AccountClient(
    this.url,
    this.store, {
    required this.device,
    required this.onExpired,
    Uint8List? certificate,
    http.Client? transport,
    this.allowTestCodes = false,
  }) {
    api = LexApi(
      url,
      '',
      localCertificate: certificate,
      client: transport,
      session: _accessToken,
      expired: _expired,
    );
  }

  final String url;
  final SessionStore store;
  final String device;
  final bool allowTestCodes;
  final void Function() onExpired;
  late final LexApi api;
  String? _access, _refresh;
  DateTime? _renewAt;
  bool _remember = false;
  Future<String>? _refreshing;
  int _generation = 0;

  Future<Json> _public(String path, Json body) =>
      api.accountRequest('POST', path, body: body, authenticated: false);

  Future<Json> sendCode(String email, String purpose) async {
    final response = await _public('/auth/code', {
      'email': email,
      'purpose': purpose,
    });
    if (!allowTestCodes || !email.trim().toLowerCase().endsWith('.test')) {
      response.remove('dev_code');
    }
    return response;
  }

  Future<void> login(
    String email,
    String password, {
    bool remember = true,
  }) async {
    final generation = ++_generation;
    final data = await _public('/auth/login', {
      'email': email,
      'password': password,
      'device': device,
    });
    await _save(data, remember, generation);
  }

  Future<void> register(
    String email,
    String password,
    String nickname,
    String code, {
    bool remember = true,
  }) async {
    final generation = ++_generation;
    final data = await _public('/auth/register', {
      'email': email,
      'password': password,
      'nickname': nickname,
      'code': code,
      'device': device,
    });
    await _save(data, remember, generation);
  }

  Future<void> resetPassword(
    String email,
    String code,
    String newPassword,
  ) async {
    await _public('/auth/reset', {
      'email': email,
      'code': code,
      'new_password': newPassword,
    });
    await forget();
  }

  Future<bool> restore() async {
    final saved = await store.read();
    if (saved == null) return false;
    _refresh = saved;
    _remember = true;
    try {
      await _accessToken();
      return true;
    } on ApiError catch (e) {
      if (e.status == 401 || e.status == 422) return false;
      rethrow;
    }
  }

  Future<String> _save(Json data, bool remember, int generation) async {
    final access = data['access_token'],
        refresh = data['refresh_token'],
        seconds = data['expires_in'];
    final valid = RegExp(r'^[A-Za-z0-9_-]{32,128}$');
    if (access is! String ||
        refresh is! String ||
        seconds is! int ||
        seconds <= 0 ||
        seconds > 86400 ||
        !valid.hasMatch(access) ||
        !valid.hasMatch(refresh)) {
      throw const ApiError(0, '登录凭据格式异常，请重新登录');
    }
    if (generation != _generation) throw _invalid;
    if (remember) {
      await store.write(refresh);
    } else {
      await store.clear();
    }
    if (generation != _generation) throw _invalid;
    _remember = remember;
    _refresh = refresh;
    _renewAt = DateTime.now().add(Duration(seconds: seconds - 60));
    return _access = access;
  }

  static const _invalid = ApiError(401, '登录已失效，请重新登录');

  Future<String> _accessToken() async {
    if (_access != null && DateTime.now().isBefore(_renewAt!)) return _access!;
    if (_refresh == null) throw _invalid;
    // Every request waits on the same single-use refresh before sending its body.
    return _refreshing ??= _renew(_generation)
        .whenComplete(() => _refreshing = null);
  }

  Future<String> _renew(int generation) async {
    try {
      final result = await _public('/auth/refresh', {
        'refresh_token': _refresh,
      });
      return await _save(result, _remember, generation);
    } on ApiError catch (e) {
      if (generation == _generation && (e.status == 401 || e.status == 422)) {
        final wasSignedIn = _access != null;
        await forget();
        if (wasSignedIn) onExpired();
      }
      rethrow;
    }
  }

  Future<void> _expired(String token) async {
    if (token != _access) return;
    await forget();
    onExpired();
  }

  Future<Json> get(String path) => api.accountRequest('GET', path);
  Future<Json> delete(String path, {Json? body}) =>
      api.accountRequest('DELETE', path, body: body);
  Future<Json> post(String path, Json body) async {
    final result = await api.accountRequest('POST', path, body: body);
    if (path == '/auth/password' || path == '/auth/delete') await forget();
    return result;
  }

  Future<void> forget() async {
    _generation++;
    _access = _refresh = null;
    _renewAt = null;
    _remember = false;
    await store.clear();
  }

  Future<void> logout() async {
    if (_refresh == null) return;
    await post('/auth/logout', {});
    await forget();
  }

  void close() {
    _generation++;
    _access = _refresh = null;
    api.close();
  }
}

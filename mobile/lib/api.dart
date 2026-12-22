import 'dart:async';
import 'dart:convert';
import 'dart:io';
import 'dart:typed_data';

import 'package:http/http.dart' as http;
import 'package:http/io_client.dart';

typedef Json = Map<String, dynamic>;

abstract interface class ReviewApi {
  Future<List<Json>> tasks();
  Future<Json> detectContract(Uint8List bytes, {String? mode});
  Future<Json> upload(
    Uint8List bytes, {
    String? mode,
    String? contractType,
    String? perspective,
  });
  Future<Json> task(String id);
  Future<List<Json>> versions(String id);
  Future<Json> uploadVersion(Json task, Uint8List bytes);
  Future<Json> compareVersions(String id, String fromVersion, String toVersion);
  Future<Uint8List> exportVersionComparison(
    String id,
    String fromVersion,
    String toVersion,
  );
  Future<List<Json>> comments(String id);
  Future<Json> addComment(
    Json task,
    String text, {
    String? findingId,
    String? parentId,
  });
  Future<Json> collaboration(String id);
  Future<List<Json>> audit(String id);
  Future<Json> addMember(Json task, String member, String role);
  Future<void> removeMember(Json task, String member);
  Future<Json> updateAssignment(
    Json task,
    String findingId,
    String assignee,
    String status,
  );
  Future<Json> updateApproval(Json task, String status, {String note = ''});
  Future<List<Json>> obligations(String id);
  Future<Json> updateObligation(
    Json task,
    String obligationId, {
    String status = 'confirmed',
    String? dueDate,
    int reminderDays = 0,
  });
  Future<Json> decide(
    Json task,
    String findingId,
    String action, {
    String text = '',
    bool confirmed = false,
  });
  Future<Json> confirm(Json task);
  Future<Json> retry(Json task);
  Future<Json> restore(String id);
  Future<Uint8List> export(Json task);
  Future<void> delete(String id);
  void close();
}

class ApiError implements Exception {
  final int status;
  final String message;
  const ApiError(this.status, this.message);
  @override
  String toString() => message;
}

class LexApi implements ReviewApi {
  static const maxUpload = 20 * 1024 * 1024;
  static const _docx =
      'application/vnd.openxmlformats-officedocument.wordprocessingml.document';
  static const _timeout = Duration(seconds: 45);
  final Uri _base;
  final String _token;
  final http.Client _client;
  final Future<String> Function()? _session;
  final Future<void> Function(String)? _expired;

  factory LexApi(
    String url,
    String token, {
    Uint8List? localCertificate,
    http.Client? client,
    Future<String> Function()? session,
    Future<void> Function(String)? expired,
  }) {
    final uri = Uri.tryParse(url);
    if (uri == null ||
        uri.scheme != 'https' ||
        uri.host.isEmpty ||
        uri.userInfo.isNotEmpty ||
        uri.hasQuery ||
        uri.hasFragment) {
      throw const ApiError(0, '请输入有效的 HTTPS 服务地址');
    }
    if (session == null &&
        (token.isEmpty || !RegExp(r'^[\x21-\x7e]+$').hasMatch(token))) {
      throw const ApiError(0, '请输入有效的访问令牌');
    }
    if (localCertificate != null &&
        (uri.port != 8443 ||
            (uri.host != '127.0.0.1' && uri.host != 'localhost'))) {
      throw const ApiError(0, '开发证书仅可用于本机 8443 地址');
    }
    if (client != null && localCertificate != null) {
      throw const ApiError(0, '测试客户端不能配置开发证书');
    }
    if (client == null) {
      try {
        final context = localCertificate == null
            ? SecurityContext.defaultContext
            : (SecurityContext(withTrustedRoots: false)
                ..setTrustedCertificatesBytes(localCertificate));
        final httpClient = HttpClient(context: context)
          ..connectionTimeout = _timeout;
        client = IOClient(httpClient);
      } on Exception {
        throw const ApiError(0, '开发证书无效');
      }
    }
    return LexApi._(uri, token, client, session, expired);
  }

  LexApi._(this._base, this._token, this._client, this._session, this._expired);

  Uri _uri(List<String> parts, [Map<String, String>? query]) => _base.replace(
    pathSegments: [
      ..._base.pathSegments.where((s) => s.isNotEmpty),
      'tasks',
      ...parts,
    ],
    queryParameters: query,
  );

  Future<Json> accountRequest(
    String method,
    String path, {
    Json? body,
    bool authenticated = true,
  }) async {
    if (!RegExp(r'^/(auth|teams|invitations)(/[a-zA-Z0-9_-]+)*$')
        .hasMatch(path)) {
      throw const ApiError(0, '无效的账号请求');
    }
    final uri = _base.replace(
      pathSegments: [
        ..._base.pathSegments.where((s) => s.isNotEmpty),
        ...path.substring(1).split('/'),
      ],
    );
    final result = await _send(
      _request(method, uri, body),
      authenticated: authenticated,
      accountPath: path,
    );
    return result.isEmpty ? <String, dynamic>{} : _object(result);
  }

  Map<String, dynamic> _version(Json task) => {
    'version': task['version'],
    'decision_version': task['decision_version'],
  };

  Future<Uint8List> _send(
    http.BaseRequest request, {
    bool binary = false,
    bool authenticated = true,
    String? accountPath,
  }) async {
    request.followRedirects = false;
    final token = !authenticated
        ? null
        : _session == null
        ? _token
        : await _session();
    if (token != null) request.headers['Authorization'] = 'Bearer $token';
    try {
      return await (() async {
        http.StreamedResponse response;
        try {
          response = await _client.send(request);
        } on http.ClientException {
          // A connection may close between reads. Do not replay writes or HTTP errors.
          if (request.method != 'GET') rethrow;
          final retry = http.Request('GET', request.url)
            ..followRedirects = false
            ..persistentConnection = false
            ..headers.addAll(request.headers);
          response = await _client.send(retry);
        }
        if (response.statusCode < 200 || response.statusCode >= 300) {
          final status = response.statusCode;
          await response.stream.drain<void>();
          if (status == 401 && token != null) await _expired?.call(token);
          if (accountPath != null) {
            final message = switch (status) {
              400 when accountPath == '/auth/password' => '当前密码不正确，或新密码与原密码相同',
              400 when accountPath == '/auth/delete' => '当前密码不正确',
              400 => '验证码无效或已过期，请重新获取',
              401 when accountPath == '/auth/login' => '邮箱或密码错误',
              401 => '登录已失效，请重新登录',
              403 => '没有操作权限',
              404 => '记录不存在或已被移除',
              409 when accountPath == '/auth/register' => '账号已注册，请登录',
              409 when accountPath == '/auth/delete' => '合同正在审查，请稍后重试',
              409 when accountPath.endsWith('/members') => '已是团队成员或已有待处理邀请',
              409 => '状态已变化，请刷新后再试',
              410 => '邀请已过期',
              422 => '请检查邮箱、密码长度和填写内容',
              429 => '请求过于频繁，请稍后重试',
              503 when accountPath == '/auth/code' => '邮件服务不可用，请稍后重试或联系管理员',
              _ => '账号服务请求失败（$status）',
            };
            throw ApiError(status, message);
          }
          // Avoid displaying arbitrary server responses or credentials.
          final message = switch (status) {
            401 => '访问令牌无效，请重新登录',
            403 => '没有访问权限',
            422 when request.url.path.endsWith('/members') =>
              '请先邀请对方加入同一团队，再按邮箱添加',
            404 => '任务或审查项不存在，或已到期',
            409 => '任务状态或版本已变化，请重新查询',
            413 => '文件超过大小限制',
            422 => '请求参数或 DOCX 文件无效',
            >= 300 && < 400 => '服务地址发生重定向，请检查地址',
            _ => '服务请求失败（$status）',
          };
          throw ApiError(status, message);
        }
        if (binary &&
            response.headers['content-type']
                    ?.split(';')
                    .first
                    .trim()
                    .toLowerCase() !=
                _docx) {
          throw const ApiError(0, '服务返回的文件类型无效');
        }
        final bytes = BytesBuilder(copy: false);
        await for (final chunk in response.stream) {
          bytes.add(chunk);
          if (bytes.length > 64 * 1024 * 1024) {
            throw const ApiError(0, '服务响应过大');
          }
        }
        return bytes.takeBytes();
      })().timeout(_timeout);
    } on ApiError {
      rethrow;
    } on TimeoutException {
      throw ApiError(
        0,
        accountPath == null ? '请求超时，请重新查询任务状态' : '请求超时，请检查网络后重试',
      );
    } on Exception {
      throw const ApiError(0, '网络或 TLS 连接失败，请检查服务地址与证书');
    }
  }

  dynamic _decode(Uint8List bytes) {
    try {
      return jsonDecode(utf8.decode(bytes));
    } on FormatException {
      throw const ApiError(0, '服务返回的数据格式无效');
    }
  }

  Json _object(Uint8List bytes) {
    final value = _decode(bytes);
    if (value is! Json) throw const ApiError(0, '服务返回的数据格式无效');
    return value;
  }

  http.Request _request(String method, Uri uri, [Json? body]) {
    final req = http.Request(method, uri);
    if (body != null) {
      req.headers['Content-Type'] = 'application/json; charset=utf-8';
      req.body = jsonEncode(body);
    }
    return req;
  }

  Future<Json> _post(String id, String operation, Json body) async =>
      _object(await _send(_request('POST', _uri([id, operation]), body)));

  @override
  Future<List<Json>> tasks() async {
    final value = _decode(await _send(_request('GET', _uri([]))));
    if (value is! List || value.any((e) => e is! Json)) {
      throw const ApiError(0, '服务返回的任务列表无效');
    }
    return value.cast<Json>();
  }

  @override
  Future<Json> detectContract(Uint8List bytes, {String? mode}) async {
    if (bytes.isEmpty || bytes.length > maxUpload) {
      throw const ApiError(413, '请选择不超过 20 MB 的 DOCX 文件');
    }
    if (mode != null && !['rules', 'dual'].contains(mode)) {
      throw const ApiError(422, '无效的识别模式');
    }
    final req = http.MultipartRequest(
      'POST',
      _base.replace(
        pathSegments: [
          ..._base.pathSegments.where((s) => s.isNotEmpty),
          'contracts',
          'detect',
        ],
        queryParameters: mode == null ? null : {'mode': mode},
      ),
    );
    req.files.add(
      http.MultipartFile.fromBytes('file', bytes, filename: 'contract.docx'),
    );
    return _object(await _send(req));
  }

  @override
  Future<Json> upload(
    Uint8List bytes, {
    String? mode,
    String? contractType,
    String? perspective,
  }) async {
    if (bytes.isEmpty || bytes.length > maxUpload) {
      throw const ApiError(413, '请选择不超过 20 MB 的 DOCX 文件');
    }
    if (mode != null && !['rules', 'single', 'dual', 'full'].contains(mode)) {
      throw const ApiError(422, '无效的审查模式');
    }
    final req = http.MultipartRequest(
      'POST',
      _uri([], {
        ...?(mode == null ? null : {'mode': mode}),
        ...?(contractType == null ? null : {'contract_type': contractType}),
        ...?(perspective == null ? null : {'perspective': perspective}),
      }),
    );
    req.files.add(
      http.MultipartFile.fromBytes('file', bytes, filename: 'contract.docx'),
    );
    return _object(await _send(req));
  }

  @override
  Future<Json> task(String id) async =>
      _object(await _send(_request('GET', _uri([id]))));

  @override
  Future<List<Json>> versions(String id) async {
    final value = _decode(await _send(_request('GET', _uri([id, 'versions']))));
    if (value is! List || value.any((e) => e is! Json)) {
      throw const ApiError(0, '服务返回的版本列表无效');
    }
    return value.cast<Json>();
  }

  @override
  Future<Json> uploadVersion(Json task, Uint8List bytes) async {
    if (bytes.isEmpty || bytes.length > maxUpload) {
      throw const ApiError(413, '请选择不超过 20 MB 的 DOCX 文件');
    }
    final query = {'base_version': task['version'].toString()};
    final req = http.MultipartRequest(
      'POST',
      _uri([task['id'] as String, 'versions'], query),
    );
    req.files.add(
      http.MultipartFile.fromBytes('file', bytes, filename: 'contract.docx'),
    );
    return _object(await _send(req));
  }

  @override
  Future<Json> compareVersions(
    String id,
    String fromVersion,
    String toVersion,
  ) async => _object(
    await _send(
      _request(
        'GET',
        _uri(
          [id, 'versions', 'compare'],
          {'from_version': fromVersion, 'to_version': toVersion},
        ),
      ),
    ),
  );

  @override
  Future<Uint8List> exportVersionComparison(
    String id,
    String fromVersion,
    String toVersion,
  ) => _send(
    _request(
      'POST',
      _uri(
        [id, 'versions', 'compare', 'export'],
        {'from_version': fromVersion, 'to_version': toVersion},
      ),
    ),
    binary: true,
  );

  @override
  Future<List<Json>> comments(String id) async {
    final value = _decode(await _send(_request('GET', _uri([id, 'comments']))));
    if (value is! List || value.any((e) => e is! Json)) {
      throw const ApiError(0, '服务返回的备注列表无效');
    }
    return value.cast<Json>();
  }

  @override
  Future<Json> addComment(
    Json task,
    String text, {
    String? findingId,
    String? parentId,
  }) => _post(task['id'] as String, 'comments', {
    ..._version(task),
    'text': text,
    if (findingId != null) ...{'finding_id': findingId},
    if (parentId != null) ...{'parent_id': parentId},
  });

  @override
  Future<Json> collaboration(String id) async {
    final value = _object(
      await _send(_request('GET', _uri([id, 'collaboration']))),
    );
    if (value['members'] is! List || value['assignments'] is! List) {
      throw const ApiError(0, '服务返回的协作信息无效');
    }
    return value;
  }

  @override
  Future<List<Json>> audit(String id) async {
    final value = _decode(await _send(_request('GET', _uri([id, 'audit']))));
    if (value is! List || value.any((e) => e is! Json)) {
      throw const ApiError(0, '服务返回的审计记录无效');
    }
    return value.cast<Json>();
  }

  @override
  Future<Json> addMember(Json task, String member, String role) => _post(
    task['id'] as String,
    'members',
    {..._version(task), 'member': member, 'role': role},
  );

  @override
  Future<void> removeMember(Json task, String member) async {
    await _send(
      _request(
        'DELETE',
        _uri([task['id'] as String, 'members', member]),
        _version(task),
      ),
    );
  }

  @override
  Future<Json> updateAssignment(
    Json task,
    String findingId,
    String assignee,
    String status,
  ) async => _object(
    await _send(
      _request('PUT', _uri([task['id'] as String, 'assignments', findingId]), {
        ..._version(task),
        'assignee': assignee,
        'status': status,
      }),
    ),
  );

  @override
  Future<Json> updateApproval(
    Json task,
    String status, {
    String note = '',
  }) async => _object(
    await _send(
      _request('PUT', _uri([task['id'] as String, 'approval']), {
        ..._version(task),
        'status': status,
        'note': note,
      }),
    ),
  );

  @override
  Future<List<Json>> obligations(String id) async {
    final value = _decode(
      await _send(_request('GET', _uri([id, 'obligations']))),
    );
    if (value is! List || value.any((e) => e is! Json)) {
      throw const ApiError(0, '服务返回的履约事项无效');
    }
    return value.cast<Json>();
  }

  @override
  Future<Json> updateObligation(
    Json task,
    String obligationId, {
    String status = 'confirmed',
    String? dueDate,
    int reminderDays = 3,
  }) async => _object(
    await _send(
      _request(
        'PUT',
        _uri([task['id'] as String, 'obligations', obligationId]),
        {
          ..._version(task),
          'status': status,
          'due_date': dueDate,
          'reminder_days': reminderDays,
        },
      ),
    ),
  );

  @override
  Future<Json> decide(
    Json task,
    String findingId,
    String action, {
    String text = '',
    bool confirmed = false,
  }) async => _object(
    await _send(
      _request('PUT', _uri([task['id'] as String, 'decisions', findingId]), {
        ..._version(task),
        'action': action,
        'text': text,
        'applicability_confirmed': confirmed,
      }),
    ),
  );

  @override
  Future<Json> confirm(Json task) =>
      _post(task['id'] as String, 'confirm', _version(task));
  @override
  Future<Json> retry(Json task) =>
      _post(task['id'] as String, 'retry', _version(task));
  @override
  Future<Json> restore(String id) async =>
      _post(id, 'restore', _version(await task(id)));
  @override
  Future<Uint8List> export(Json task) => _send(
    _request('POST', _uri([task['id'] as String, 'export']), _version(task)),
    binary: true,
  );
  @override
  Future<void> delete(String id) async {
    await _send(_request('DELETE', _uri([id])));
  }

  @override
  void close() => _client.close();
}

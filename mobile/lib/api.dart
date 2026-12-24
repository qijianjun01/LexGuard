import 'dart:async';
import 'dart:convert';
import 'dart:io';
import 'dart:typed_data';

import 'package:http/http.dart' as http;
import 'package:http/io_client.dart';

typedef Json = Map<String, dynamic>;

abstract interface class ContractLibraryApi {
  Future<Json> getContracts(Json filters);
  Future<List<Json>> contractFolders();
  Future<List<Json>> contractAssignees();
  Future<void> createContractFolder(String name);
  Future<void> renameContractFolder(String id, String name);
  Future<void> deleteContractFolder(String id);
  Future<void> renameContract(String id, String version, String title);
  Future<Json> batchContracts(
    List<Json> items,
    String action, {
    String? folderId,
  });
}

abstract interface class ExportApi {
  Future<Uint8List> riskReport(Json task);
  Future<Json> revisionPreview(Json task);
  Future<Uint8List> trackedDocx(Json task, String previewId);
  Future<Uint8List> calendarExport(Json filters, String format);
}

abstract interface class CalendarApi {
  Future<Json> calendarList(Json filters);
  Future<Json> calendarCreate(Json data);
  Future<Json> calendarUpdate(String id, Json data);
  Future<void> calendarDelete(String id, int revision);
  Future<Json> calendarHistory(String id);
  Future<Json> calendarMigrate(String id, int revision);
}

abstract interface class KnowledgeApi {
  Future<Json> knowledgeList(Json filters);
  Future<Json> knowledgeSave(Json data, {String? id});
  Future<void> knowledgeDelete(String id, int version);
  Future<void> knowledgeFavorite(String id, bool favorite);
  Future<Json> knowledgeFromDecision(Json data);
  Future<Json> knowledgePreview(Json data);
  Future<List<Json>> knowledgeVersions(String id);
  Future<Uint8List> knowledgeDocx(String id);
  Future<List<Json>> knowledgeTeams();
  Future<Json> lawList(Json filters);
}

abstract interface class ReviewApi {
  Future<List<Json>> tasks();
  Future<List<Json>> todos({int offset = 0});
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

class LexApi
    implements
        ReviewApi,
        CalendarApi,
        KnowledgeApi,
        ContractLibraryApi,
        ExportApi {
  static const maxUpload = 20 * 1024 * 1024;
  static const _docx =
      'application/vnd.openxmlformats-officedocument.wordprocessingml.document';
  static const _xlsx =
      'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet';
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
    final localServer =
        uri.port == 8443 &&
        (uri.host == '127.0.0.1' || uri.host == 'localhost');
    if (localCertificate != null && !localServer) {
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
        // Release idle ADB tunnels before the local Uvicorn server closes them at 5s.
        if (localServer) {
          httpClient.idleTimeout = const Duration(seconds: 3);
        }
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
    String expectedMime = _docx,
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
            409 when request.url.path.contains('/tracked') =>
              '修订内容或复核状态已变化，请刷新并重新预览',
            409
                when request.url.path.endsWith('/contract-folders') ||
                    request.url.path.contains('/contract-folders/') =>
              '文件夹已存在或已更新，请刷新后重试',
            422 when request.url.path.contains('/tracked') =>
              '原合同包含不支持的结构，请使用修订对照稿',
            422
                when request.url.pathSegments.contains('contracts') ||
                    request.url.pathSegments.contains('contract-folders') =>
              '请检查名称、筛选条件和所选合同',
            409 => '记录已变化，请刷新后重试',
            413 => '文件超过大小限制',
            422 when request.url.pathSegments.contains('calendar') =>
              '请核对日期、金额和分期设置',
            422 when request.url.pathSegments.contains('knowledge') =>
              '请核对条款内容、类型和保存范围',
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
                expectedMime) {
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
  Future<List<Json>> todos({int offset = 0}) async {
    final url = _uri(['todos'], {'offset': offset.toString()});
    final data = _decode(await _send(_request('GET', url)));
    if (data is! List ||
        data.any(
          (item) =>
              item is! Json ||
              item['id'] is! String ||
              (item['id'] as String).isEmpty ||
              item['kind'] is! String ||
              (item['kind'] == 'assignment' && item['finding_id'] is! String),
        )) {
      throw const ApiError(0, '服务返回的待办列表无效');
    }
    return data.cast<Json>();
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
    String? teamId,
    String? filename,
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
        'team_id': ?teamId,
      }),
    );
    req.files.add(
      http.MultipartFile.fromBytes(
        'file',
        bytes,
        filename: filename ?? 'contract.docx',
      ),
    );
    return _object(await _send(req));
  }

  Uri _resource(List<String> path, [Json query = const {}]) => _base.replace(
    pathSegments: [..._base.pathSegments.where((s) => s.isNotEmpty), ...path],
    queryParameters: {
      for (final e in query.entries)
        if (e.value != null && e.value != '') e.key: e.value.toString(),
    },
  );

  Future<Json> _page(List<String> path, Json filters) async {
    final result = _object(
      await _send(_request('GET', _resource(path, filters))),
    );
    final items = result['items'];
    final next = result['next_offset'];
    if (items is! List ||
        items.any((entry) => entry is! Json) ||
        (next != null && (next is! int || next <= (filters['offset'] ?? 0)))) {
      throw const ApiError(0, '列表数据无效，请刷新重试');
    }
    return result;
  }

  @override
  Future<Json> getContracts(Json filters) => _page(['contracts'], filters);

  @override
  Future<List<Json>> contractFolders() async =>
      (await _page(['contract-folders'], {}))['items'].cast<Json>();

  @override
  Future<List<Json>> contractAssignees() async =>
      (await _page(['contract-assignees'], {}))['items'].cast<Json>();

  @override
  Future<void> createContractFolder(String name) async {
    await _send(
      _request('POST', _resource(['contract-folders']), {'name': name}),
    );
  }

  @override
  Future<void> renameContractFolder(String id, String name) async {
    await _send(
      _request('PATCH', _resource(['contract-folders', id]), {'name': name}),
    );
  }

  @override
  Future<void> deleteContractFolder(String id) async {
    await _send(_request('DELETE', _resource(['contract-folders', id])));
  }

  @override
  Future<void> renameContract(String id, String version, String title) async {
    await _send(
      _request('PATCH', _resource(['contracts', id]), {
        'version': version,
        'title': title,
      }),
    );
  }

  @override
  Future<Json> batchContracts(
    List<Json> items,
    String action, {
    String? folderId,
  }) async => _object(
    await _send(
      _request('POST', _resource(['contracts', 'batch']), {
        'items': items,
        'action': action,
        'folder_id': ?folderId,
      }),
    ),
  );

  @override
  Future<Uint8List> riskReport(Json task) => _send(
    _request(
      'POST',
      _uri([task['id'] as String, 'report', 'export']),
      _version(task),
    ),
    binary: true,
  );

  @override
  Future<Json> revisionPreview(Json task) async => _object(
    await _send(
      _request(
        'POST',
        _uri([task['id'] as String, 'tracked', 'preview']),
        _version(task),
      ),
    ),
  );

  @override
  Future<Uint8List> trackedDocx(Json task, String previewId) => _send(
    _request('POST', _uri([task['id'] as String, 'tracked', 'export']), {
      ..._version(task),
      'preview_id': previewId,
    }),
    binary: true,
  );

  @override
  Future<Uint8List> calendarExport(Json filters, String format) => _send(
    _request('POST', _resource(['calendar', 'export']), {
      ...filters,
      'format': format,
    }),
    binary: true,
    expectedMime: format == 'xlsx' ? _xlsx : _docx,
  );

  @override
  Future<Json> calendarList(Json filters) =>
      _page(['calendar', 'obligations'], filters);

  @override
  Future<Json> calendarCreate(Json data) async {
    final body = Json.of(data);
    final key = body.remove('request_key') as String?;
    final request = _request(
      'POST',
      _resource(['calendar', 'obligations']),
      body,
    );
    if (key != null) request.headers['Idempotency-Key'] = key;
    return _object(await _send(request));
  }

  @override
  Future<Json> calendarUpdate(String id, Json data) async => _object(
    await _send(
      _request('PATCH', _resource(['calendar', 'obligations', id]), data),
    ),
  );

  @override
  Future<void> calendarDelete(String id, int revision) async {
    await _send(
      _request(
        'DELETE',
        _resource(['calendar', 'obligations', id], {'revision': revision}),
      ),
    );
  }

  @override
  Future<Json> calendarHistory(String id) =>
      _page(['calendar', 'obligations', id, 'history'], {});

  @override
  Future<Json> calendarMigrate(String id, int revision) async => _object(
    await _send(
      _request('POST', _resource(['calendar', 'obligations', id, 'migrate']), {
        'revision': revision,
      }),
    ),
  );

  @override
  Future<Json> knowledgeList(Json filters) => _page(['knowledge'], filters);

  @override
  Future<Json> knowledgeSave(Json data, {String? id}) async => _object(
    await _send(
      _request(
        id == null ? 'POST' : 'PUT',
        _resource(['knowledge', ?id]),
        data,
      ),
    ),
  );

  @override
  Future<void> knowledgeDelete(String id, int version) async {
    await _send(
      _request('DELETE', _resource(['knowledge', id], {'version': version})),
    );
  }

  @override
  Future<void> knowledgeFavorite(String id, bool favorite) async {
    await _send(
      _request('PUT', _resource(['knowledge', id, 'favorite']), {
        'favorite': favorite,
      }),
    );
  }

  @override
  Future<Json> knowledgeFromDecision(Json data) async => _object(
    await _send(
      _request('POST', _resource(['knowledge', 'from-decision']), data),
    ),
  );

  @override
  Future<Json> knowledgePreview(Json data) async => _object(
    await _send(
      _request(
        'POST',
        _resource(['knowledge', 'from-decision', 'preview']),
        data,
      ),
    ),
  );

  @override
  Future<List<Json>> knowledgeVersions(String id) async {
    final result = _decode(
      await _send(_request('GET', _resource(['knowledge', id, 'versions']))),
    );
    final list = result is Json ? result['items'] : result;
    if (list is! List || list.any((row) => row is! Json)) {
      throw const ApiError(0, '版本列表无效');
    }
    return list.cast<Json>();
  }

  @override
  Future<Uint8List> knowledgeDocx(String id) => _send(
    _request('GET', _resource(['knowledge', id, 'docx'])),
    binary: true,
  );

  @override
  Future<List<Json>> knowledgeTeams() async {
    if (_session == null) return [];
    final list = (await accountRequest('GET', '/teams'))['teams'];
    if (list is! List || list.any((row) => row is! Json)) {
      throw const ApiError(0, '团队列表无效');
    }
    return list.cast<Json>();
  }

  @override
  Future<Json> lawList(Json filters) => _page(['laws'], filters);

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

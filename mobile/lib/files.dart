import 'package:flutter/services.dart';

const _files = MethodChannel('cn.lexguard.lexguard/files');

/// Opens Android's document picker and reads a DOCX without storage access.
/// Returns null when the user cancels the picker.
Future<Uint8List?> pickDocx() async => (await pickNamedDocx())?.bytes;

Future<({Uint8List bytes, String? name})?> pickNamedDocx() async {
  try {
    final result = await _files.invokeMethod<Object>('pickDocx');
    if (result == null) return null;
    if (result is Uint8List) return (bytes: result, name: null);
    if (result is Map &&
        result['bytes'] is Uint8List &&
        result['name'] is String) {
      final name = (result['name'] as String)
          .split(RegExp(r'[/\\]'))
          .last
          .replaceAll(RegExp(r'[\x00-\x1f\x7f"]'), '');
      return (
        bytes: result['bytes'] as Uint8List,
        name: name.toLowerCase().endsWith('.docx') ? name : null,
      );
    }
    throw const FilesException('文件读取结果无效');
  } on PlatformException catch (error) {
    throw FilesException(_message(error));
  } on MissingPluginException {
    throw const FilesException('当前平台不支持选择文件');
  }
}

/// Saves a DOCX through Android's system document picker.
/// Returns false when the user cancels the save dialog.
Future<bool> saveDocx(Uint8List bytes, String name) => saveExport(bytes, name);

Future<bool> saveExport(Uint8List bytes, String name) async {
  try {
    return await _files.invokeMethod<bool>(
          name.toLowerCase().endsWith('.xlsx') ? 'saveXlsx' : 'saveDocx',
          <String, Object>{'bytes': bytes, 'name': name},
        ) ??
        false;
  } on PlatformException catch (error) {
    throw FilesException(_message(error));
  } on MissingPluginException {
    throw const FilesException('当前平台不支持保存文件');
  }
}

String _message(PlatformException error) {
  switch (error.code) {
    case 'too_large':
      return '文件超过 20 MB 限制';
    case 'invalid_file':
      return '请选择有效的 DOCX 文件';
    case 'read_failed':
      return '读取文件失败，请检查文件是否可访问';
    case 'write_failed':
      return '保存文件失败，请选择其他位置';
    default:
      return error.message ?? '文件操作失败，请重试';
  }
}

class FilesException implements Exception {
  const FilesException(this.message);
  final String message;

  @override
  String toString() => message;
}

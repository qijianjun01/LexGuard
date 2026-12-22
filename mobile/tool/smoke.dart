import 'dart:async';
import 'dart:convert';
import 'dart:io';
import 'dart:typed_data';

import 'package:lexguard/api.dart';

Future<String> _token() async {
  var value = Platform.environment['LEXGUARD_TOKENS'];
  if (value == null || value.isEmpty) {
    final envFile = File('../.env');
    if (await envFile.exists()) {
      for (final line in await envFile.readAsLines()) {
        final match = RegExp(r'^\s*LEXGUARD_TOKENS\s*=\s*(.*?)\s*$')
            .firstMatch(line);
        if (match != null) {
          value = match.group(1)!.replaceAll(RegExp(r'''^['"]|['"]$'''), '');
          break;
        }
      }
    }
  }
  if (value == null || value.isEmpty) {
    throw StateError('LEXGUARD_TOKENS is not configured');
  }
  final first = value.split(',').first.trim();
  final colon = first.indexOf(':');
  final token = colon < 0 ? first : first.substring(colon + 1);
  if (token.isEmpty) throw StateError('No token found in LEXGUARD_TOKENS');
  return token;
}

Future<Json> _awaitReview(LexApi api, String id) async {
  final until = DateTime.now().add(const Duration(minutes: 4));
  while (DateTime.now().isBefore(until)) {
    final value = await api.task(id);
    final status = value['status'];
    if (status == 'review') return value;
    if (status == 'failed') throw StateError('Task processing failed');
    await Future<void>.delayed(const Duration(seconds: 2));
  }
  throw TimeoutException('Task did not reach review state');
}

Future<void> _runSample(LexApi api, String filename) async {
  String? id;
  try {
    final bytes = await File('../docs/samples/$filename').readAsBytes();
    final doc = Uint8List.fromList(bytes);
    final detected = await api.detectContract(doc, mode: 'rules');
    final lease = filename == '模拟住宅租赁合同.docx';
    final expectedType = lease ? 'lease' : 'software';
    if (detected['contract_type'] != expectedType) {
      throw StateError('Unexpected contract type');
    }
    final created = await api.upload(
      doc,
      mode: 'rules',
      contractType: expectedType,
      perspective: lease ? 'tenant' : 'developer',
    );
    id = created['id'] as String;
    stdout.writeln('$filename: uploaded');

    var current = await _awaitReview(api, id);
    stdout.writeln('$filename: reached review');
    final findings = current['findings'];
    if (findings is! List) throw StateError('Review findings missing');
    if (lease) {
      final rent = (await api.obligations(id))
          .where((x) => x['domain'] == 'rent');
      if (rent.length != 12 ||
          findings.length != 2 ||
          !findings.every(
            (f) => f['domain'] == 'lease_liability' && f['verified'] == true,
          ) ||
          !findings.any((f) => f['reason'].toString().contains('6,400'))) {
        throw StateError('Unexpected lease review or rent schedule');
      }
      stdout.writeln(
        'Tenant perspective, 2 verified findings and 12 installments passed',
      );
    }
    for (final finding in findings) {
      if (finding is! Map || finding['id'] is! String) {
        throw StateError('Review finding has no ID');
      }
      current = await api.decide(current, finding['id'] as String, 'skip');
    }
    final confirmed = await api.confirm(current);
    final repeated = await api.confirm(confirmed);
    if (repeated['status'] != 'confirmed') {
      throw StateError('Repeated confirmation was not stable');
    }
    stdout.writeln('$filename: decisions and repeated confirmation passed');

    final exported = await api.export(confirmed);
    final exportedAgain = await api.export(confirmed);
    if (exported.isEmpty ||
        base64Encode(exported) != base64Encode(exportedAgain)) {
      throw StateError('Repeated export was empty or changed');
    }
    stdout.writeln(
      '$filename: repeated export passed (${exported.length} bytes)',
    );
  } finally {
    if (id != null) {
      await api.delete(id);
      stdout.writeln('$filename: task deleted');
    }
  }
}

Future<void> main() async {
  final certificate = await File('assets/dev-cert.pem').readAsBytes();
  final api = LexApi(
    'https://127.0.0.1:8443',
    await _token(),
    localCertificate: certificate,
  );
  try {
    await _runSample(api, 'standard.docx');
    await _runSample(api, 'missing.docx');
    await _runSample(api, '模拟住宅租赁合同.docx');
    stdout.writeln('HTTPS smoke check passed');
  } finally {
    api.close();
  }
}

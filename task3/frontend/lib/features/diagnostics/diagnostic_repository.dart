import 'dart:convert';

import 'package:dio/dio.dart';
import 'package:ema_frontend/features/diagnostics/diagnostic_messages.dart';

/// Esito di una singola verifica di connettività.
class CheckOutcome {
  const CheckOutcome.success(this.summary, {this.details = const []})
      : ok = true;

  const CheckOutcome.failure(this.summary, {this.details = const []})
      : ok = false;

  final bool ok;
  final String summary;
  final List<String> details;
}

/// Le due verifiche della Fase E0. Interfaccia: i test usano una versione finta.
abstract interface class DiagnosticRepository {
  Future<CheckOutcome> checkHealth();
  Future<CheckOutcome> checkJobs();
}

/// Realizzazione con HTTP. Usa solo rotte pubbliche: non invia mai credenziali.
class HttpDiagnosticRepository implements DiagnosticRepository {
  HttpDiagnosticRepository(this._dio);

  final Dio _dio;

  static const int _previewLimit = 5;
  static const int _previewLines = 3;

  @override
  Future<CheckOutcome> checkHealth() async {
    try {
      final response = await _dio.get<String>('/health');
      final body = jsonDecode(response.data ?? '');
      if (body is Map<String, dynamic> && body['status'] == 'ok') {
        return const CheckOutcome.success('Il backend risponde: status = ok.');
      }
      return const CheckOutcome.failure('Risposta inattesa da /api/health.');
    } on DioException catch (error) {
      return CheckOutcome.failure(describeCheckError(error));
    } on FormatException {
      return const CheckOutcome.failure(
        'La risposta di /api/health non è JSON leggibile.',
      );
    }
  }

  @override
  Future<CheckOutcome> checkJobs() async {
    try {
      final response = await _dio.get<String>(
        '/jobs',
        queryParameters: {'limit': _previewLimit},
      );
      final body = jsonDecode(response.data ?? '');
      if (body is! List<dynamic>) {
        return const CheckOutcome.failure(
          'Risposta inattesa da /api/jobs: non è una lista.',
        );
      }
      final lines = <String>[];
      for (final item in body) {
        if (item is! Map<String, dynamic> ||
            item['title'] is! String ||
            item['company_name'] is! String) {
          return const CheckOutcome.failure(
            'Un annuncio ha un formato inatteso (mancano titolo o azienda).',
          );
        }
        if (lines.length < _previewLines) {
          lines.add('${item['title']} · ${item['company_name']}');
        }
      }
      if (body.isEmpty) {
        return const CheckOutcome.success(
          'Connessione riuscita: nessun annuncio presente (bacheca vuota).',
        );
      }
      return CheckOutcome.success(
        '${body.length} annunci ricevuti (richiesti al massimo $_previewLimit).',
        details: lines,
      );
    } on DioException catch (error) {
      return CheckOutcome.failure(describeCheckError(error));
    } on FormatException {
      return const CheckOutcome.failure(
        'La risposta di /api/jobs non è JSON leggibile.',
      );
    }
  }
}

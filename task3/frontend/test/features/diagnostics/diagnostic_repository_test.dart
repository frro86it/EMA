import 'package:dio/dio.dart';
import 'package:ema_frontend/core/config/app_config.dart';
import 'package:ema_frontend/core/network/api_client.dart';
import 'package:ema_frontend/features/diagnostics/diagnostic_repository.dart';
import 'package:flutter_test/flutter_test.dart';

import '../../support/fake_http_adapter.dart';

const AppConfig _config = AppConfig(origin: 'http://192.0.2.10:8000');

HttpDiagnosticRepository _repositoryWith(FakeHttpAdapter adapter) {
  return HttpDiagnosticRepository(createDio(_config, adapter: adapter));
}

void main() {
  group('checkHealth', () {
    test('status ok: esito positivo, rotta pubblica senza credenziali', () async {
      final adapter = FakeHttpAdapter(
        (options) async => jsonResponse('{"status":"ok"}'),
      );

      final outcome = await _repositoryWith(adapter).checkHealth();

      expect(outcome.ok, isTrue);
      expect(adapter.requests, hasLength(1));
      final request = adapter.requests.single;
      expect(request.method, 'GET');
      expect(request.uri.toString(), 'http://192.0.2.10:8000/api/health');
      expect(request.headers.containsKey('Authorization'), isFalse);
    });

    test('risposta diversa da status ok: fallimento', () async {
      final adapter = FakeHttpAdapter(
        (options) async => jsonResponse('{"status":"degraded"}'),
      );

      final outcome = await _repositoryWith(adapter).checkHealth();

      expect(outcome.ok, isFalse);
      expect(outcome.summary, contains('inattesa'));
    });

    test('risposta che non è JSON: fallimento leggibile', () async {
      final adapter = FakeHttpAdapter(
        (options) async => jsonResponse('<html>errore</html>'),
      );

      final outcome = await _repositoryWith(adapter).checkHealth();

      expect(outcome.ok, isFalse);
      expect(outcome.summary, contains('JSON'));
    });

    test('stato 500: il messaggio riporta il numero', () async {
      final adapter = FakeHttpAdapter(
        (options) async => jsonResponse('{"detail":"Errore interno"}', status: 500),
      );

      final outcome = await _repositoryWith(adapter).checkHealth();

      expect(outcome.ok, isFalse);
      expect(outcome.summary, contains('500'));
    });

    test('connessione impossibile: elenca i controlli da fare', () async {
      final adapter = FakeHttpAdapter(
        (options) => networkFailure(options, DioExceptionType.connectionError),
      );

      final outcome = await _repositoryWith(adapter).checkHealth();

      expect(outcome.ok, isFalse);
      expect(outcome.summary, contains('0.0.0.0'));
      expect(outcome.summary, contains('Rete locale'));
    });

    test('timeout: spiega che l\'IP potrebbe essere cambiato', () async {
      final adapter = FakeHttpAdapter(
        (options) => networkFailure(options, DioExceptionType.connectionTimeout),
      );

      final outcome = await _repositoryWith(adapter).checkHealth();

      expect(outcome.ok, isFalse);
      expect(outcome.summary, contains('non risponde in tempo'));
    });
  });

  group('checkJobs', () {
    test('lista di annunci: conteggio e prime righe, richiesta con limit', () async {
      final adapter = FakeHttpAdapter(
        (options) async => jsonResponse('''
[
 {"id":"1","title":"Sviluppatore Flutter","description":"d","company_name":"NovaLab","created_at":"2026-12-19T18:00:00Z"},
 {"id":"2","title":"Tecnico","description":"d","company_name":"Orizzonte IT","created_at":"2026-12-18T18:00:00Z"}
]'''),
      );

      final outcome = await _repositoryWith(adapter).checkJobs();

      expect(outcome.ok, isTrue);
      expect(outcome.summary, startsWith('2 annunci'));
      expect(outcome.details, [
        'Sviluppatore Flutter · NovaLab',
        'Tecnico · Orizzonte IT',
      ]);
      final request = adapter.requests.single;
      expect(
        request.uri.toString(),
        'http://192.0.2.10:8000/api/jobs?limit=5',
      );
      expect(request.headers.containsKey('Authorization'), isFalse);
    });

    test('mostra al massimo tre righe', () async {
      final items = List.generate(
        5,
        (i) => '{"title":"T$i","company_name":"A$i"}',
      ).join(',');
      final adapter = FakeHttpAdapter(
        (options) async => jsonResponse('[$items]'),
      );

      final outcome = await _repositoryWith(adapter).checkJobs();

      expect(outcome.summary, startsWith('5 annunci'));
      expect(outcome.details, hasLength(3));
    });

    test('lista vuota: la connessione funziona, bacheca vuota', () async {
      final adapter = FakeHttpAdapter((options) async => jsonResponse('[]'));

      final outcome = await _repositoryWith(adapter).checkJobs();

      expect(outcome.ok, isTrue);
      expect(outcome.summary, contains('bacheca vuota'));
      expect(outcome.details, isEmpty);
    });

    test('non è una lista: fallimento', () async {
      final adapter = FakeHttpAdapter(
        (options) async => jsonResponse('{"status":"ok"}'),
      );

      final outcome = await _repositoryWith(adapter).checkJobs();

      expect(outcome.ok, isFalse);
      expect(outcome.summary, contains('non è una lista'));
    });

    test('annuncio senza titolo o azienda: fallimento', () async {
      final adapter = FakeHttpAdapter(
        (options) async => jsonResponse('[{"title":"Solo titolo"}]'),
      );

      final outcome = await _repositoryWith(adapter).checkJobs();

      expect(outcome.ok, isFalse);
      expect(outcome.summary, contains('formato inatteso'));
    });

    test('rete assente: fallimento con i controlli da fare', () async {
      final adapter = FakeHttpAdapter(
        (options) => networkFailure(options, DioExceptionType.connectionError),
      );

      final outcome = await _repositoryWith(adapter).checkJobs();

      expect(outcome.ok, isFalse);
      expect(outcome.summary, contains('Impossibile collegarsi'));
    });
  });
}

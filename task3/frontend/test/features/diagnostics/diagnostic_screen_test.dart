import 'dart:async';

import 'package:ema_frontend/app.dart';
import 'package:ema_frontend/core/config/app_config.dart';
import 'package:ema_frontend/core/providers.dart';
import 'package:ema_frontend/features/diagnostics/diagnostic_controller.dart';
import 'package:ema_frontend/features/diagnostics/diagnostic_repository.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';

/// Repository finto: ogni verifica restituisce quanto deciso dal test.
class _FakeRepository implements DiagnosticRepository {
  _FakeRepository({required this.health, required this.jobs});

  final Future<CheckOutcome> Function() health;
  final Future<CheckOutcome> Function() jobs;
  int healthCalls = 0;

  @override
  Future<CheckOutcome> checkHealth() {
    healthCalls++;
    return health();
  }

  @override
  Future<CheckOutcome> checkJobs() => jobs();
}

Widget _app({
  required ConfigState config,
  DiagnosticRepository? repository,
}) {
  return ProviderScope(
    overrides: [
      appConfigProvider.overrideWithValue(config),
      if (repository != null)
        diagnosticRepositoryProvider.overrideWithValue(repository),
    ],
    child: const EmaApp(),
  );
}

const ConfigState _validConfig =
    ConfigOk(AppConfig(origin: 'http://192.0.2.10:8000'));

void main() {
  testWidgets('senza API_BASE_URL mostra la spiegazione, non la diagnostica',
      (tester) async {
    await tester.pumpWidget(
      _app(config: const ConfigInvalid('API_BASE_URL non impostato.')),
    );

    expect(find.byKey(const Key('config-error-message')), findsOneWidget);
    expect(find.text('API_BASE_URL non impostato.'), findsOneWidget);
    expect(find.byKey(const Key('run-diagnostics')), findsNothing);
  });

  testWidgets('stato iniziale: indirizzo visibile, nulla ancora eseguito',
      (tester) async {
    await tester.pumpWidget(_app(config: _validConfig));

    expect(
      find.text('Backend: http://192.0.2.10:8000/api'),
      findsOneWidget,
    );
    expect(find.textContaining('Non ancora eseguito'), findsNWidgets(2));
    expect(find.text('Esegui verifica'), findsOneWidget);
  });

  testWidgets('verifica riuscita: due esiti OK con i dettagli',
      (tester) async {
    final repository = _FakeRepository(
      health: () async => const CheckOutcome.success('Il backend risponde.'),
      jobs: () async => const CheckOutcome.success(
        '2 annunci ricevuti.',
        details: ['Sviluppatore Flutter · NovaLab'],
      ),
    );
    await tester.pumpWidget(_app(config: _validConfig, repository: repository));

    await tester.tap(find.byKey(const Key('run-diagnostics')));
    await tester.pumpAndSettle();

    expect(find.textContaining('GET /api/health · OK'), findsOneWidget);
    expect(find.textContaining('GET /api/jobs · OK'), findsOneWidget);
    expect(find.text('• Sviluppatore Flutter · NovaLab'), findsOneWidget);
  });

  testWidgets('un esito in errore è dichiarato a parole, non solo a colore',
      (tester) async {
    final repository = _FakeRepository(
      health: () async => const CheckOutcome.failure('Impossibile collegarsi.'),
      jobs: () async => const CheckOutcome.success('Bacheca vuota.'),
    );
    await tester.pumpWidget(_app(config: _validConfig, repository: repository));

    await tester.tap(find.byKey(const Key('run-diagnostics')));
    await tester.pumpAndSettle();

    expect(find.textContaining('GET /api/health · ERRORE'), findsOneWidget);
    expect(find.text('Impossibile collegarsi.'), findsOneWidget);
    expect(find.textContaining('GET /api/jobs · OK'), findsOneWidget);
  });

  testWidgets('durante la verifica il pulsante è disattivato (nessun doppio tocco)',
      (tester) async {
    final healthCompleter = Completer<CheckOutcome>();
    final repository = _FakeRepository(
      health: () => healthCompleter.future,
      jobs: () async => const CheckOutcome.success('Ok.'),
    );
    await tester.pumpWidget(_app(config: _validConfig, repository: repository));

    await tester.tap(find.byKey(const Key('run-diagnostics')));
    await tester.pump();

    expect(find.text('Verifica in corso…'), findsOneWidget);
    final button = tester.widget<FilledButton>(
      find.byKey(const Key('run-diagnostics')),
    );
    expect(button.onPressed, isNull);
    expect(find.textContaining('In corso'), findsNWidgets(2));

    healthCompleter.complete(const CheckOutcome.success('Ok.'));
    await tester.pumpAndSettle();

    expect(repository.healthCalls, 1);
    expect(find.text('Esegui verifica'), findsOneWidget);
  });

  testWidgets('un errore imprevisto non lascia la schermata bloccata',
      (tester) async {
    final repository = _FakeRepository(
      health: () async => throw StateError('guasto interno'),
      jobs: () async => const CheckOutcome.success('Ok.'),
    );
    await tester.pumpWidget(_app(config: _validConfig, repository: repository));

    await tester.tap(find.byKey(const Key('run-diagnostics')));
    await tester.pumpAndSettle();

    expect(find.textContaining('GET /api/health · ERRORE'), findsOneWidget);
    // Il testo originale dell'errore non viene mostrato.
    expect(find.textContaining('guasto interno'), findsNothing);
    expect(find.text('Esegui verifica'), findsOneWidget);
  });
}

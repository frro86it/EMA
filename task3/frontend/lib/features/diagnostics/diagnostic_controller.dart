import 'package:ema_frontend/core/providers.dart';
import 'package:ema_frontend/features/diagnostics/diagnostic_messages.dart';
import 'package:ema_frontend/features/diagnostics/diagnostic_repository.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

/// Il repository vero si costruisce dal client HTTP condiviso.
/// I test lo sostituiscono con una versione finta.
final diagnosticRepositoryProvider = Provider<DiagnosticRepository>(
  (ref) => HttpDiagnosticRepository(ref.watch(dioProvider)),
);

/// Stato della schermata: nessun risultato finché la verifica non è eseguita.
class DiagnosticState {
  const DiagnosticState({this.running = false, this.health, this.jobs});

  final bool running;
  final CheckOutcome? health;
  final CheckOutcome? jobs;
}

class DiagnosticController extends Notifier<DiagnosticState> {
  @override
  DiagnosticState build() => const DiagnosticState();

  /// Esegue le due verifiche. Ignora un secondo tocco mentre sono in corso.
  Future<void> run() async {
    if (state.running) {
      return;
    }
    state = const DiagnosticState(running: true);
    final repository = ref.read(diagnosticRepositoryProvider);
    final results = await Future.wait([
      _guard(repository.checkHealth),
      _guard(repository.checkJobs),
    ]);
    state = DiagnosticState(health: results[0], jobs: results[1]);
  }

  /// Trasforma un errore imprevisto in un esito di fallimento, così lo stato
  /// non resta mai bloccato su "in corso".
  Future<CheckOutcome> _guard(Future<CheckOutcome> Function() check) async {
    try {
      return await check();
    } catch (error) {
      return CheckOutcome.failure(describeCheckError(error));
    }
  }
}

final diagnosticControllerProvider =
    NotifierProvider<DiagnosticController, DiagnosticState>(
  DiagnosticController.new,
);

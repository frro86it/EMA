import 'package:ema_frontend/core/config/app_config.dart';
import 'package:ema_frontend/core/providers.dart';
import 'package:ema_frontend/features/diagnostics/diagnostic_controller.dart';
import 'package:ema_frontend/features/diagnostics/diagnostic_repository.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

/// SCHERMATA TEMPORANEA della Fase E0: verifica che l'iPhone raggiunga il
/// backend. Non fa parte dell'interfaccia definitiva e verrà eliminata
/// (cartella lib/features/diagnostics e una riga in lib/app.dart).
class DiagnosticScreen extends ConsumerWidget {
  const DiagnosticScreen({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final state = ref.watch(diagnosticControllerProvider);
    final config = ref.watch(appConfigProvider);
    final baseUrl =
        config is ConfigOk ? config.config.apiBaseUrl : 'non configurato';

    return Scaffold(
      appBar: AppBar(title: const Text('Diagnostica E0 (temporanea)')),
      body: SafeArea(
        child: ListView(
          padding: const EdgeInsets.all(16),
          children: [
            const Text(
              'Schermata di prova: verifica il collegamento con il backend. '
              'Sarà rimossa prima dell\'interfaccia definitiva.',
            ),
            const SizedBox(height: 12),
            Text('Backend: $baseUrl', key: const Key('base-url')),
            const SizedBox(height: 16),
            _CheckCard(
              key: const Key('check-health'),
              title: 'GET /api/health',
              outcome: state.health,
              running: state.running,
            ),
            const SizedBox(height: 12),
            _CheckCard(
              key: const Key('check-jobs'),
              title: 'GET /api/jobs',
              outcome: state.jobs,
              running: state.running,
            ),
            const SizedBox(height: 24),
            FilledButton(
              key: const Key('run-diagnostics'),
              onPressed: state.running
                  ? null
                  : () => ref.read(diagnosticControllerProvider.notifier).run(),
              child: Text(
                state.running ? 'Verifica in corso…' : 'Esegui verifica',
              ),
            ),
          ],
        ),
      ),
    );
  }
}

/// Una riga di risultato. Lo stato è espresso con icona E parola (non solo colore).
class _CheckCard extends StatelessWidget {
  const _CheckCard({
    required this.title,
    required this.outcome,
    required this.running,
    super.key,
  });

  final String title;
  final CheckOutcome? outcome;
  final bool running;

  @override
  Widget build(BuildContext context) {
    final result = outcome;
    final Widget icon;
    final String label;
    if (running) {
      icon = const SizedBox(
        width: 20,
        height: 20,
        child: CircularProgressIndicator(strokeWidth: 2),
      );
      label = 'In corso';
    } else if (result == null) {
      icon = const Icon(Icons.radio_button_unchecked);
      label = 'Non ancora eseguito';
    } else if (result.ok) {
      icon = const Icon(Icons.check_circle);
      label = 'OK';
    } else {
      icon = const Icon(Icons.error);
      label = 'ERRORE';
    }

    return Card(
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              children: [
                icon,
                const SizedBox(width: 12),
                Expanded(
                  child: Text(
                    '$title · $label',
                    style: Theme.of(context).textTheme.titleMedium,
                  ),
                ),
              ],
            ),
            if (!running && result != null) ...[
              const SizedBox(height: 8),
              Text(result.summary),
              for (final line in result.details) Text('• $line'),
            ],
          ],
        ),
      ),
    );
  }
}

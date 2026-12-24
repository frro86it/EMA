import 'package:ema_frontend/core/config/app_config.dart';
import 'package:ema_frontend/core/config/config_error_screen.dart';
import 'package:ema_frontend/core/providers.dart';
import 'package:ema_frontend/features/diagnostics/diagnostic_screen.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

/// Radice dell'app. In E0 mostra solo la schermata diagnostica temporanea
/// (o la spiegazione se API_BASE_URL manca). Tema e navigazione definitivi
/// arrivano nei blocchi successivi.
class EmaApp extends ConsumerWidget {
  const EmaApp({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final config = ref.watch(appConfigProvider);
    return MaterialApp(
      title: 'EMA',
      debugShowCheckedModeBanner: false,
      theme: ThemeData(useMaterial3: true),
      home: config is ConfigInvalid
          ? ConfigErrorScreen(message: config.message)
          : const DiagnosticScreen(),
    );
  }
}

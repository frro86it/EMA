import 'package:dio/dio.dart';
import 'package:ema_frontend/core/config/app_config.dart';
import 'package:ema_frontend/core/network/api_client.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

/// Configurazione dell'app (da --dart-define). Non lancia mai eccezioni:
/// se non è valida lo stato lo dice e l'app mostra la schermata di errore.
final appConfigProvider = Provider<ConfigState>(
  (ref) => ConfigState.fromEnvironment(),
);

/// Client HTTP condiviso. Si crea solo con una configurazione valida.
final dioProvider = Provider<Dio>((ref) {
  final state = ref.watch(appConfigProvider);
  if (state is! ConfigOk) {
    throw StateError('Configurazione non valida: client HTTP non creato.');
  }
  final dio = createDio(state.config);
  ref.onDispose(dio.close);
  return dio;
});

import 'package:dio/dio.dart';
import 'package:ema_frontend/core/config/app_config.dart';

/// Crea il client HTTP verso il backend.
///
/// `adapter` serve solo ai test: permette di sostituire la rete con una finta.
/// Le risposte si leggono come testo (ResponseType.plain) e si decodificano
/// dove servono: in questo modo non dipendiamo dalle intestazioni del server
/// per interpretare il JSON.
Dio createDio(AppConfig config, {HttpClientAdapter? adapter}) {
  final dio = Dio(
    BaseOptions(
      baseUrl: config.apiBaseUrl,
      connectTimeout: const Duration(seconds: 8),
      receiveTimeout: const Duration(seconds: 10),
      responseType: ResponseType.plain,
      headers: const {'Accept': 'application/json'},
    ),
  );
  if (adapter != null) {
    dio.httpClientAdapter = adapter;
  }
  return dio;
}

import 'package:dio/dio.dart';

/// Traduce un errore in un messaggio italiano con i controlli da fare.
///
/// Non include mai il testo originale dell'errore: potrebbe contenere
/// indirizzi o dati che non vogliamo mostrare né registrare.
String describeCheckError(Object error) {
  if (error is DioException) {
    switch (error.type) {
      case DioExceptionType.connectionTimeout:
      case DioExceptionType.sendTimeout:
      case DioExceptionType.receiveTimeout:
        return "Il server non risponde in tempo. Controlla che il backend sia "
            "acceso e che l'IP in API_BASE_URL sia quello attuale del Mac "
            "(cambia a ogni rete).";
      case DioExceptionType.connectionError:
        return 'Impossibile collegarsi al server. Controlla: backend avviato '
            'con --host 0.0.0.0; Mac e iPhone sulla stessa rete (hotspot); '
            'IP corretto in API_BASE_URL; permesso «Rete locale» concesso a '
            'EMA nelle Impostazioni di iOS.';
      case DioExceptionType.badResponse:
        final status = error.response?.statusCode;
        return 'Il server ha risposto con stato ${status ?? 'sconosciuto'}.';
      default:
        return 'Errore di rete imprevisto (${error.type.name}).';
    }
  }
  return 'Errore imprevisto (${error.runtimeType}).';
}

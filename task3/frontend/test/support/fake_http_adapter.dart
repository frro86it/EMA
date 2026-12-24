import 'dart:typed_data';

import 'package:dio/dio.dart';

/// Funzione che decide cosa risponde la rete finta a una richiesta.
typedef FakeHandler = Future<ResponseBody> Function(RequestOptions options);

/// Sostituisce la rete nei test: registra le richieste e risponde come
/// stabilito dal test. Nessuna connessione reale.
class FakeHttpAdapter implements HttpClientAdapter {
  FakeHttpAdapter(this._handler);

  final FakeHandler _handler;

  /// Tutte le richieste ricevute, nell'ordine.
  final List<RequestOptions> requests = <RequestOptions>[];

  @override
  Future<ResponseBody> fetch(
    RequestOptions options,
    Stream<Uint8List>? requestStream,
    Future<void>? cancelFuture,
  ) {
    requests.add(options);
    return _handler(options);
  }

  @override
  void close({bool force = false}) {}
}

/// Risposta JSON finta.
ResponseBody jsonResponse(String body, {int status = 200}) {
  return ResponseBody.fromString(
    body,
    status,
    headers: {
      Headers.contentTypeHeader: [Headers.jsonContentType],
    },
  );
}

/// Simula un errore di rete del tipo indicato (nessuna risposta dal server).
Future<ResponseBody> networkFailure(
  RequestOptions options,
  DioExceptionType type,
) {
  throw DioException(requestOptions: options, type: type);
}

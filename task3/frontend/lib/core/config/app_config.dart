// Configurazione dell'app, letta a tempo di compilazione con --dart-define.
//
// L'indirizzo del backend NON è scritto nel codice: cambia a ogni rete
// (hotspot dell'iPhone, Wi-Fi di casa) e si passa all'avvio, per esempio:
//   flutter run --dart-define=API_BASE_URL=http://192.0.2.10:8000
//
// API_BASE_URL contiene solo l'origine del server (schema, indirizzo, porta).
// Il prefisso /api lo aggiunge l'app: così c'è un solo punto che lo conosce.

const String _apiBaseUrlFromEnvironment = String.fromEnvironment('API_BASE_URL');

/// Configurazione valida dell'app.
class AppConfig {
  const AppConfig({required this.origin});

  /// Prefisso comune di tutte le API del backend.
  static const String apiPrefix = '/api';

  /// Origine del server senza prefisso, per esempio http://192.0.2.10:8000
  final String origin;

  /// Indirizzo base delle API, per esempio http://192.0.2.10:8000/api
  String get apiBaseUrl => '$origin$apiPrefix';
}

/// Esito della lettura della configurazione: valida oppure non valida.
///
/// Non si lancia un'eccezione, così l'app può mostrare una schermata che
/// spiega cosa correggere invece di chiudersi.
sealed class ConfigState {
  const ConfigState();

  /// Legge API_BASE_URL dalla compilazione (--dart-define).
  factory ConfigState.fromEnvironment() =>
      ConfigState.parse(_apiBaseUrlFromEnvironment);

  /// Valida un testo e lo normalizza (senza barra finale).
  factory ConfigState.parse(String raw) {
    const esempio = 'http://192.0.2.10:8000';
    final text = raw.trim();

    if (text.isEmpty) {
      return const ConfigInvalid(
        "API_BASE_URL non impostato. Avvia l'app con "
        '--dart-define=API_BASE_URL=$esempio',
      );
    }

    final uri = Uri.tryParse(text);
    if (uri == null || !uri.hasScheme || uri.host.isEmpty) {
      return ConfigInvalid(
        'API_BASE_URL non valido: «$text». '
        'Usa il formato $esempio (schema, indirizzo e porta).',
      );
    }
    if (uri.scheme != 'http' && uri.scheme != 'https') {
      return const ConfigInvalid(
        'API_BASE_URL deve iniziare con http:// o https://, '
        'per esempio $esempio.',
      );
    }
    if (uri.userInfo.isNotEmpty) {
      return const ConfigInvalid(
        'API_BASE_URL non deve contenere nome utente o password.',
      );
    }
    if (uri.hasQuery || uri.hasFragment) {
      return const ConfigInvalid(
        'API_BASE_URL non deve contenere parametri (?) o frammenti (#).',
      );
    }
    if (uri.path.isNotEmpty && uri.path != '/') {
      return const ConfigInvalid(
        'API_BASE_URL deve contenere solo l\'origine, senza percorso '
        '(niente /api: lo aggiunge l\'app). Esempio: $esempio',
      );
    }

    final origin = Uri(
      scheme: uri.scheme,
      host: uri.host,
      port: uri.hasPort ? uri.port : null,
    ).toString();
    return ConfigOk(AppConfig(origin: origin));
  }
}

/// Configurazione valida.
final class ConfigOk extends ConfigState {
  const ConfigOk(this.config);

  final AppConfig config;
}

/// Configurazione non valida, con il motivo da mostrare all'utente.
final class ConfigInvalid extends ConfigState {
  const ConfigInvalid(this.message);

  final String message;
}

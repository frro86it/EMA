import 'package:ema_frontend/core/config/app_config.dart';
import 'package:flutter_test/flutter_test.dart';

Matcher invalidWith(String fragment) => isA<ConfigInvalid>().having(
      (state) => state.message,
      'message',
      contains(fragment),
    );

String baseUrlOf(ConfigState state) => (state as ConfigOk).config.apiBaseUrl;

void main() {
  group('ConfigState.parse: indirizzi accettati', () {
    test('IP e porta con http', () {
      final state = ConfigState.parse('http://192.0.2.10:8000');
      expect(state, isA<ConfigOk>());
      expect(baseUrlOf(state), 'http://192.0.2.10:8000/api');
    });

    test('toglie la barra finale e gli spazi ai bordi', () {
      final state = ConfigState.parse('  http://192.0.2.10:8000/  ');
      expect(baseUrlOf(state), 'http://192.0.2.10:8000/api');
    });

    test('https senza porta', () {
      final state = ConfigState.parse('https://ema.example.com');
      expect(baseUrlOf(state), 'https://ema.example.com/api');
    });

    test('nome .local con porta', () {
      final state = ConfigState.parse('http://MacBook-Pro.local:8000');
      expect(baseUrlOf(state), 'http://macbook-pro.local:8000/api');
    });
  });

  group('ConfigState.parse: indirizzi rifiutati', () {
    test('vuoto: spiega come impostarlo', () {
      expect(ConfigState.parse(''), invalidWith('--dart-define'));
      expect(ConfigState.parse('   '), invalidWith('API_BASE_URL non impostato'));
    });

    test('senza schema', () {
      expect(ConfigState.parse('192.0.2.10:8000'), invalidWith('API_BASE_URL'));
      expect(ConfigState.parse('localhost:8000'), invalidWith('API_BASE_URL'));
    });

    test('schema diverso da http e https', () {
      expect(
        ConfigState.parse('ftp://192.0.2.10:8000'),
        invalidWith('http://'),
      );
    });

    test('con il prefisso /api: si spiega che lo aggiunge l\'app', () {
      expect(
        ConfigState.parse('http://192.0.2.10:8000/api'),
        invalidWith('senza percorso'),
      );
    });

    test('con un percorso qualsiasi', () {
      expect(
        ConfigState.parse('http://192.0.2.10:8000/altro'),
        invalidWith('senza percorso'),
      );
    });

    test('con nome utente e password: la password non viene mostrata', () {
      final state = ConfigState.parse('http://utente:segreta@192.0.2.10:8000');
      expect(state, invalidWith('nome utente o password'));
      expect((state as ConfigInvalid).message, isNot(contains('segreta')));
    });

    test('con parametri o frammenti', () {
      expect(
        ConfigState.parse('http://192.0.2.10:8000?x=1'),
        invalidWith('parametri'),
      );
      expect(
        ConfigState.parse('http://192.0.2.10:8000#a'),
        invalidWith('frammenti'),
      );
    });

    test('senza indirizzo', () {
      expect(ConfigState.parse('http://'), invalidWith('API_BASE_URL'));
    });
  });
}

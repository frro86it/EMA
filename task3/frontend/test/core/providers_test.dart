import 'package:ema_frontend/core/config/app_config.dart';
import 'package:ema_frontend/core/providers.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';

void main() {
  test('il client HTTP usa origine + /api e i timeout previsti', () {
    final container = ProviderContainer(
      overrides: [
        appConfigProvider.overrideWithValue(
          const ConfigOk(AppConfig(origin: 'http://192.0.2.10:8000')),
        ),
      ],
    );
    addTearDown(container.dispose);

    final dio = container.read(dioProvider);

    expect(dio.options.baseUrl, 'http://192.0.2.10:8000/api');
    expect(dio.options.connectTimeout, const Duration(seconds: 8));
    expect(dio.options.receiveTimeout, const Duration(seconds: 10));
  });

  test('senza configurazione valida il client HTTP non viene creato', () {
    final container = ProviderContainer(
      overrides: [
        appConfigProvider.overrideWithValue(const ConfigInvalid('manca')),
      ],
    );
    addTearDown(container.dispose);

    expect(() => container.read(dioProvider), throwsA(anything));
  });
}

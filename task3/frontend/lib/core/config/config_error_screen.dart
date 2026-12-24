import 'package:flutter/material.dart';

/// Schermata mostrata quando API_BASE_URL manca o non è valido.
class ConfigErrorScreen extends StatelessWidget {
  const ConfigErrorScreen({required this.message, super.key});

  final String message;

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: const Text('Configurazione mancante')),
      body: SafeArea(
        child: Padding(
          padding: const EdgeInsets.all(24),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              const Icon(Icons.settings_suggest_outlined, size: 48),
              const SizedBox(height: 16),
              Text(message, key: const Key('config-error-message')),
            ],
          ),
        ),
      ),
    );
  }
}

import 'dart:io' show Platform;

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:share_plus/share_plus.dart';
import 'package:supabase_flutter/supabase_flutter.dart';

final supabase = Supabase.instance.client;

const verde = Color(0xFF1E6B57);
const grigioChiaro = Color(0xFFEDEFEE);

void showSnack(BuildContext context, String msg) {
  ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(msg)));
}

/// Conferma di successo: barra verde con spunta.
/// Con [azione] e [onAzione] mostra anche un pulsante a destra (es. CONDIVIDI).
void showSuccess(BuildContext context, String msg,
    {String? azione, VoidCallback? onAzione}) {
  ScaffoldMessenger.of(context).hideCurrentSnackBar();
  ScaffoldMessenger.of(context).showSnackBar(SnackBar(
    backgroundColor: verde,
    duration: Duration(seconds: azione == null ? 4 : 8),
    action: azione == null
        ? null
        : SnackBarAction(
            label: azione, textColor: Colors.white, onPressed: onAzione ?? () {}),
    behavior: SnackBarBehavior.floating,
    shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(12)),
    content: Row(
      children: [
        const Icon(Icons.check_circle, color: Colors.white),
        const SizedBox(width: 12),
        Expanded(
          child: Text(msg,
              style: const TextStyle(
                  color: Colors.white, fontWeight: FontWeight.w600)),
        ),
      ],
    ),
  ));
}

String testo(dynamic v) => (v ?? '').toString();

/// Data per il CSV, es. "2026-12-11 13:04" (ordinabile in Excel).
String dataCsv(dynamic iso) {
  final d = DateTime.tryParse(testo(iso))?.toLocal();
  if (d == null) return '';
  String due(int n) => n.toString().padLeft(2, '0');
  return '${d.year}-${due(d.month)}-${due(d.day)} ${due(d.hour)}:${due(d.minute)}';
}

/// Data e ora leggibili, es. "11 dic, 13:04", da una data ISO di Supabase.
String dataOra(dynamic iso) {
  final d = DateTime.tryParse(testo(iso))?.toLocal();
  if (d == null) return '';
  const mesi = ['gen', 'feb', 'mar', 'apr', 'mag', 'giu',
    'lug', 'ago', 'set', 'ott', 'nov', 'dic'];
  String two(int n) => n.toString().padLeft(2, '0');
  return '${d.day} ${mesi[d.month - 1]}, ${two(d.hour)}:${two(d.minute)}';
}

/// "1 valutazione" / "3 valutazioni"
String plurale(int n, String singolare, String plurale) =>
    '$n ${n == 1 ? singolare : plurale}';

/// "Autore · Epoca" senza separatori vuoti.
String autoreEpoca(Map<String, dynamic> opera) =>
    [testo(opera['autore']), testo(opera['epoca'])]
        .where((s) => s.trim().isNotEmpty)
        .join(' · ');

/// Percentuale "a su tot", oppure un trattino se non ci sono dati.
String percentuale(int a, int tot) =>
    tot == 0 ? '—' : '${(a * 100 / tot).round()}%';

/// Immagine dell'opera da URL, con segnaposto grigio se manca.
class OperaImage extends StatelessWidget {
  final String? url;
  final double? width;
  final double height;
  final double radius;
  const OperaImage({
    super.key,
    required this.url,
    this.width,
    required this.height,
    this.radius = 8,
  });

  @override
  Widget build(BuildContext context) {
    final placeholder = Container(
      width: width ?? double.infinity,
      height: height,
      color: grigioChiaro,
      child: Icon(Icons.image_outlined,
          color: Colors.grey, size: height > 100 ? 48 : 24),
    );
    final u = url ?? '';
    return ClipRRect(
      borderRadius: BorderRadius.circular(radius),
      child: u.isEmpty
          ? placeholder
          : Image.network(
              u,
              width: width ?? double.infinity,
              height: height,
              fit: BoxFit.cover,
              errorBuilder: (_, _, _) => placeholder,
            ),
    );
  }
}

/// Coppia di pulsanti "Utile / Non utile" (R11, R12).
class VotoButtons extends StatelessWidget {
  final bool? valore;
  final ValueChanged<bool> onVoto;
  const VotoButtons({super.key, required this.valore, required this.onVoto});

  @override
  Widget build(BuildContext context) {
    // selezionato: verde pieno, testo bianco e spunta, per capire subito
    // che il voto e' stato registrato
    Widget chip(String label, bool v) {
      final scelto = valore == v;
      return ChoiceChip(
        label: Text(label),
        selected: scelto,
        showCheckmark: true,
        checkmarkColor: Colors.white,
        selectedColor: verde,
        side: BorderSide(color: scelto ? verde : Colors.grey.shade400),
        labelStyle: TextStyle(
          color: scelto ? Colors.white : null,
          fontWeight: scelto ? FontWeight.w600 : null,
        ),
        onSelected: (_) => onVoto(v),
      );
    }
    return Wrap(spacing: 8, children: [
      chip('Utile', true),
      chip('Non utile', false),
    ]);
  }
}

/// Titolo di sezione in grassetto.
class Sezione extends StatelessWidget {
  final String titolo;
  final Widget? trailing;
  const Sezione(this.titolo, {super.key, this.trailing});

  @override
  Widget build(BuildContext context) {
    return Padding(
      padding: const EdgeInsets.only(top: 20, bottom: 8),
      child: Row(
        children: [
          Expanded(
            child: Text(titolo,
                style: Theme.of(context)
                    .textTheme
                    .titleMedium
                    ?.copyWith(fontWeight: FontWeight.bold)),
          ),
          ?trailing,
        ],
      ),
    );
  }
}

/// Vero se l'app gira su Android.
bool get suAndroid => Platform.isAndroid;

/// Solo Android: salva il file nella cartella Download del telefono
/// (codice nativo in MainActivity.kt). Su iOS si usa il menu di condivisione.
Future<bool> salvaFileAndroid(Uint8List bytes, String nomeFile) async {
  const canale = MethodChannel('it.ema/salva');
  final mime = nomeFile.endsWith('.png') ? 'image/png' : 'text/csv';
  await canale.invokeMethod('salvaInDownload',
      {'nome': nomeFile, 'mime': mime, 'bytes': bytes});
  return true;
}

/// Marca temporale per i nomi dei file, es. "20261211_1833".
String marcaTempo() {
  final d = DateTime.now();
  String due(int n) => n.toString().padLeft(2, '0');
  return '${d.year}${due(d.month)}${due(d.day)}_${due(d.hour)}${due(d.minute)}';
}

/// Android: apre il menu di condivisione per un file gia' salvato.
Future<void> condividiFile(Uint8List bytes, String nomeFile, String mime) async {
  await SharePlus.instance.share(ShareParams(
    files: [XFile.fromData(bytes, mimeType: mime)],
    fileNameOverrides: [nomeFile],
  ));
}

import 'package:flutter/material.dart';
import 'package:mobile_scanner/mobile_scanner.dart';

import 'common.dart';
import 'groq.dart';

// Il visitatore non fa login: legge e scrive con la chiave pubblica dell'app.

final _uuid = RegExp(
    r'^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$',
    caseSensitive: false);

// =====================================================================
// V1 - Scansione QR (R8)
// =====================================================================

class ScansionePage extends StatefulWidget {
  const ScansionePage({super.key});

  @override
  State<ScansionePage> createState() => _ScansionePageState();
}

class _ScansionePageState extends State<ScansionePage> {
  final _controller = MobileScannerController(formats: [BarcodeFormat.qrCode]);
  bool _occupato = false;
  String? _ultimoId;
  DateTime _ignoraFinoA = DateTime(2000);

  @override
  void dispose() {
    _controller.dispose();
    super.dispose();
  }

  void _onDetect(BarcodeCapture capture) {
    final valore = capture.barcodes.isEmpty
        ? null
        : capture.barcodes.first.rawValue?.trim();
    if (valore == null || _occupato) return;
    // appena tornati indietro, non riaprire subito lo stesso QR ancora inquadrato
    if (valore == _ultimoId && DateTime.now().isBefore(_ignoraFinoA)) return;
    _apri(valore);
  }

  Future<void> _apri(String id) async {
    if (!_uuid.hasMatch(id)) {
      _ultimoId = id;
      _ignoraFinoA = DateTime.now().add(const Duration(seconds: 3));
      showSnack(context, 'QR non riconosciuto: non è un QR della guida');
      return;
    }
    _occupato = true;
    try {
      final opera =
          await supabase.from('opere').select().eq('id', id).maybeSingle();
      if (!mounted) return;
      if (opera == null) {
        showSnack(context, 'Opera non trovata');
      } else {
        await _controller.stop();
        if (!mounted) return;
        await Navigator.push(
          context,
          MaterialPageRoute(
              builder: (_) => SchedaVisitatorePage(opera: opera)),
        );
        if (mounted) await _controller.start();
      }
    } catch (e) {
      if (mounted) showSnack(context, 'Errore: $e');
    } finally {
      _occupato = false;
      _ultimoId = id;
      _ignoraFinoA = DateTime.now().add(const Duration(seconds: 3));
    }
  }

  /// Per la demo (es. simulatore iOS senza fotocamera): sceglie un'opera
  /// dall'elenco ed esegue lo stesso percorso della scansione.
  Future<void> _simula() async {
    try {
      final opere = await supabase
          .from('opere')
          .select('id, titolo, autore')
          .order('titolo');
      if (!mounted) return;
      final id = await showModalBottomSheet<String>(
        context: context,
        showDragHandle: true,
        builder: (ctx) => SafeArea(
          child: opere.isEmpty
              ? const Padding(
                  padding: EdgeInsets.all(24),
                  child: Text('Nessuna opera disponibile.'))
              : ListView(
                  shrinkWrap: true,
                  children: [
                    const Padding(
                      padding: EdgeInsets.fromLTRB(16, 0, 16, 8),
                      child: Text('Simula la scansione del QR di:'),
                    ),
                    for (final o in opere)
                      ListTile(
                        leading: const Icon(Icons.qr_code_2),
                        title: Text(testo(o['titolo'])),
                        subtitle: Text(testo(o['autore'])),
                        onTap: () => Navigator.pop(ctx, testo(o['id'])),
                      ),
                  ],
                ),
        ),
      );
      if (id != null && mounted) _apri(id);
    } catch (e) {
      if (mounted) showSnack(context, 'Errore: $e');
    }
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: const Text('Guida museale')),
      body: SafeArea(
        child: Padding(
          padding: const EdgeInsets.all(16),
          child: Column(
            children: [
              Expanded(
                child: ClipRRect(
                  borderRadius: BorderRadius.circular(12),
                  child: Stack(
                    fit: StackFit.expand,
                    children: [
                      Container(color: Colors.black87),
                      MobileScanner(
                        controller: _controller,
                        onDetect: _onDetect,
                      ),
                      // cornice di mira
                      Center(
                        child: Container(
                          width: 220,
                          height: 220,
                          decoration: BoxDecoration(
                            border: Border.all(color: Colors.white, width: 3),
                            borderRadius: BorderRadius.circular(16),
                          ),
                        ),
                      ),
                    ],
                  ),
                ),
              ),
              const SizedBox(height: 20),
              Text('Inquadra il QR accanto all\'opera',
                  style: Theme.of(context)
                      .textTheme
                      .titleLarge
                      ?.copyWith(fontWeight: FontWeight.bold)),
              const SizedBox(height: 4),
              const Text('Non serve nessun account.'),
              const SizedBox(height: 20),
              FilledButton(
                  onPressed: _simula, child: const Text('Simula la scansione')),
            ],
          ),
        ),
      ),
    );
  }
}

// =====================================================================
// V2 - Scheda opera per il visitatore (R9, R12)
// =====================================================================

class SchedaVisitatorePage extends StatefulWidget {
  final Map<String, dynamic> opera;
  const SchedaVisitatorePage({super.key, required this.opera});

  @override
  State<SchedaVisitatorePage> createState() => _SchedaVisitatorePageState();
}

class _SchedaVisitatorePageState extends State<SchedaVisitatorePage> {
  bool? _voto;
  String? _votoId; // per poter cambiare il voto senza contarlo due volte

  Future<void> _vota(bool utile) async {
    final prima = _voto;
    setState(() => _voto = utile);
    try {
      if (_votoId == null) {
        final row = await supabase
            .from('valutazioni_scheda')
            .insert({'opera_id': widget.opera['id'], 'utile': utile})
            .select('id')
            .single();
        _votoId = testo(row['id']);
      } else {
        await supabase
            .from('valutazioni_scheda')
            .update({'utile': utile}).eq('id', _votoId!);
      }
      if (mounted) showSuccess(context, 'Grazie per la valutazione!');
    } catch (e) {
      if (mounted) {
        setState(() => _voto = prima);
        showSnack(context, 'Errore: $e');
      }
    }
  }

  @override
  Widget build(BuildContext context) {
    final o = widget.opera;
    final t = Theme.of(context).textTheme;
    Widget blocco(String titolo, String contenuto) => contenuto.trim().isEmpty
        ? const SizedBox.shrink()
        : Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Sezione(titolo),
              Text(contenuto, style: t.bodyLarge),
            ],
          );

    return Scaffold(
      appBar: AppBar(title: const Text('Scheda opera')),
      body: ListView(
        padding: const EdgeInsets.all(16),
        children: [
          OperaImage(url: o['image_url'], height: 240),
          const SizedBox(height: 16),
          Text(testo(o['titolo']),
              style: t.headlineSmall?.copyWith(fontWeight: FontWeight.bold)),
          Text(autoreEpoca(o)),
          blocco('Descrizione', testo(o['descrizione'])),
          blocco('Contesto storico', testo(o['contesto'])),
          const SizedBox(height: 24),
          const Text('Questa scheda ti è stata utile?'),
          const SizedBox(height: 8),
          VotoButtons(valore: _voto, onVoto: _vota),
        ],
      ),
      bottomNavigationBar: SafeArea(
        child: Padding(
          padding: const EdgeInsets.fromLTRB(16, 8, 16, 12),
          child: FilledButton(
            onPressed: () => Navigator.push(
              context,
              MaterialPageRoute(builder: (_) => ChatbotPage(opera: o)),
            ),
            child: const Text('Chiedi al chatbot'),
          ),
        ),
      ),
    );
  }
}

// =====================================================================
// V3 - Chatbot (R10, R11)
// =====================================================================

class _Messaggio {
  final bool daUtente;
  final String testo;
  final bool presente;
  String? domandaId; // id della riga in "domande", per salvare il voto
  bool? utile;
  _Messaggio.utente(this.testo)
      : daUtente = true,
        presente = true;
  _Messaggio.bot(this.testo, {this.presente = true})
      : daUtente = false;
}

class ChatbotPage extends StatefulWidget {
  final Map<String, dynamic> opera;
  const ChatbotPage({super.key, required this.opera});

  @override
  State<ChatbotPage> createState() => _ChatbotPageState();
}

class _ChatbotPageState extends State<ChatbotPage> {
  static const _suggerite = [
    'Chi è l\'autore?',
    'Qual è il contesto storico?',
    'In che periodo è stata realizzata?',
  ];

  final _input = TextEditingController();
  final _scroll = ScrollController();
  final List<_Messaggio> _messaggi = [
    _Messaggio.bot(
        'Ciao! Chiedimi qualcosa su quest\'opera. '
        'Rispondo solo con i contenuti verificati dal museo.',
        presente: false),
  ];
  bool _attesa = false;

  @override
  void dispose() {
    _input.dispose();
    _scroll.dispose();
    super.dispose();
  }

  void _scrollGiu() {
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (_scroll.hasClients) {
        _scroll.animateTo(_scroll.position.maxScrollExtent,
            duration: const Duration(milliseconds: 250),
            curve: Curves.easeOut);
      }
    });
  }

  Future<void> _invia([String? suggerita]) async {
    final domanda = (suggerita ?? _input.text).trim();
    if (domanda.isEmpty || _attesa) return;
    _input.clear();
    setState(() {
      _messaggi.add(_Messaggio.utente(domanda));
      _attesa = true;
    });
    _scrollGiu();

    try {
      final r = await chiediAlChatbot(widget.opera, domanda);
      final msg = _Messaggio.bot(r.testo, presente: r.presente);
      // registra domanda + risposta per il curatore (R14)
      try {
        final row = await supabase
            .from('domande')
            .insert({
              'opera_id': widget.opera['id'],
              'domanda': domanda,
              'risposta': r.testo,
              'presente': r.presente,
            })
            .select('id')
            .single();
        msg.domandaId = testo(row['id']);
      } catch (e) {
        if (mounted) showSnack(context, 'Domanda non salvata: $e');
      }
      if (mounted) setState(() => _messaggi.add(msg));
    } catch (e) {
      if (mounted) {
        setState(() => _messaggi.add(_Messaggio.bot(
            'Non riesco a rispondere in questo momento. Riprova.',
            presente: false)));
        showSnack(context, 'Errore chatbot: $e');
      }
    } finally {
      if (mounted) setState(() => _attesa = false);
      _scrollGiu();
    }
  }

  Future<void> _vota(_Messaggio m, bool utile) async {
    if (m.domandaId == null) return;
    final prima = m.utile;
    setState(() => m.utile = utile);
    try {
      await supabase
          .from('domande')
          .update({'utile': utile}).eq('id', m.domandaId!);
    } catch (e) {
      if (mounted) {
        setState(() => m.utile = prima);
        showSnack(context, 'Errore: $e');
      }
    }
  }

  Widget _bolla(_Messaggio m) {
    final maxW = MediaQuery.of(context).size.width * 0.78;
    if (m.daUtente) {
      return Align(
        alignment: Alignment.centerRight,
        child: Container(
          constraints: BoxConstraints(maxWidth: maxW),
          margin: const EdgeInsets.symmetric(vertical: 6),
          padding: const EdgeInsets.all(12),
          decoration: BoxDecoration(
            color: verde,
            borderRadius: BorderRadius.circular(12),
          ),
          child: Text(m.testo, style: const TextStyle(color: Colors.white)),
        ),
      );
    }
    return Align(
      alignment: Alignment.centerLeft,
      child: Container(
        constraints: BoxConstraints(maxWidth: maxW),
        margin: const EdgeInsets.symmetric(vertical: 6),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Container(
              padding: const EdgeInsets.all(12),
              decoration: BoxDecoration(
                color: grigioChiaro,
                borderRadius: BorderRadius.circular(12),
              ),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(m.testo),
                  if (m.domandaId != null && m.presente) ...[
                    const SizedBox(height: 6),
                    Text('Fonte: scheda dell\'opera',
                        style: Theme.of(context).textTheme.bodySmall),
                  ],
                ],
              ),
            ),
            if (m.domandaId != null) ...[
              const SizedBox(height: 4),
              VotoButtons(valore: m.utile, onVoto: (v) => _vota(m, v)),
            ],
          ],
        ),
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(
          title: Text('Chiedi su: ${testo(widget.opera['titolo'])}',
              overflow: TextOverflow.ellipsis)),
      body: Column(
        children: [
          Expanded(
            child: ListView(
              controller: _scroll,
              padding: const EdgeInsets.all(16),
              children: [
                for (final m in _messaggi) _bolla(m),
                if (_attesa)
                  const Align(
                    alignment: Alignment.centerLeft,
                    child: Padding(
                      padding: EdgeInsets.all(12),
                      child: SizedBox(
                          width: 20,
                          height: 20,
                          child: CircularProgressIndicator(strokeWidth: 2)),
                    ),
                  ),
              ],
            ),
          ),
          SafeArea(
            top: false,
            child: Padding(
              padding: const EdgeInsets.fromLTRB(12, 4, 12, 8),
              child: Column(
                children: [
                  SingleChildScrollView(
                    scrollDirection: Axis.horizontal,
                    child: Row(
                      children: [
                        for (final s in _suggerite)
                          Padding(
                            padding: const EdgeInsets.only(right: 8),
                            child: ActionChip(
                              label: Text(s),
                              onPressed: _attesa ? null : () => _invia(s),
                            ),
                          ),
                      ],
                    ),
                  ),
                  const SizedBox(height: 6),
                  // campo "a pillola" con il pulsante di invio dentro,
                  // come nelle app di chat
                  // ricostruisce il campo a ogni lettera, per mostrare o
                  // nascondere la freccia
                  ValueListenableBuilder<TextEditingValue>(
                    valueListenable: _input,
                    builder: (context, valore, _) => TextField(
                    controller: _input,
                    textInputAction: TextInputAction.send,
                    onSubmitted: (_) => _invia(),
                    decoration: InputDecoration(
                      hintText: 'Scrivi una domanda',
                      filled: true,
                      fillColor: grigioChiaro,
                      contentPadding:
                          const EdgeInsets.fromLTRB(20, 14, 8, 14),
                      border: OutlineInputBorder(
                        borderRadius: BorderRadius.circular(28),
                        borderSide: BorderSide(color: Colors.grey.shade300),
                      ),
                      enabledBorder: OutlineInputBorder(
                        borderRadius: BorderRadius.circular(28),
                        borderSide: BorderSide(color: Colors.grey.shade300),
                      ),
                      focusedBorder: OutlineInputBorder(
                        borderRadius: BorderRadius.circular(28),
                        borderSide: const BorderSide(color: verde, width: 1.5),
                      ),
                      // la freccia compare solo se c'e' qualcosa da inviare
                      suffixIcon: valore.text.trim().isEmpty
                          ? null
                          : Padding(
                              padding: const EdgeInsets.only(right: 6),
                              child: IconButton.filled(
                                tooltip: 'Invia',
                                style: IconButton.styleFrom(
                                    backgroundColor: verde),
                                onPressed: _attesa ? null : () => _invia(),
                                icon: const Icon(Icons.arrow_upward,
                                    color: Colors.white),
                              ),
                            ),
                    ),
                  ),
                  ),
                ],
              ),
            ),
          ),
        ],
      ),
    );
  }
}

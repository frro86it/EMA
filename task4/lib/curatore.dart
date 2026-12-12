import 'dart:convert';
import 'dart:typed_data';
import 'dart:ui' as ui;

import 'package:flutter/material.dart';
import 'package:flutter/rendering.dart';
import 'package:image_picker/image_picker.dart';
import 'package:pdf/widgets.dart' as pw;
import 'package:printing/printing.dart';
import 'package:qr_flutter/qr_flutter.dart';
import 'package:share_plus/share_plus.dart';
import 'package:supabase_flutter/supabase_flutter.dart';

import 'common.dart';
import 'config.dart';
import 'groq.dart';
import 'visitatore.dart';

// =====================================================================
// C1 - Accesso (R2)
// =====================================================================

class LoginPage extends StatefulWidget {
  const LoginPage({super.key});

  @override
  State<LoginPage> createState() => _LoginPageState();
}

class _LoginPageState extends State<LoginPage> {
  final _email = TextEditingController();
  final _password = TextEditingController();
  bool _loading = false;

  @override
  void dispose() {
    _email.dispose();
    _password.dispose();
    super.dispose();
  }

  Future<void> _accedi() async {
    final email = _email.text.trim();
    if (email.isEmpty || _password.text.isEmpty) {
      showSnack(context, 'Inserisci email e password');
      return;
    }
    setState(() => _loading = true);
    try {
      await supabase.auth
          .signInWithPassword(email: email, password: _password.text);
      // AuthGate apre da solo il catalogo
    } on AuthException catch (e) {
      if (mounted) showSnack(context, e.message);
    } catch (e) {
      if (mounted) showSnack(context, 'Errore: $e');
    } finally {
      if (mounted) setState(() => _loading = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final t = Theme.of(context).textTheme;
    return Scaffold(
      body: SafeArea(
        child: ListView(
          padding: const EdgeInsets.all(24),
          children: [
            const SizedBox(height: 24),
            Align(
              alignment: Alignment.centerLeft,
              child: Container(
                width: 64,
                height: 64,
                decoration: BoxDecoration(
                  color: grigioChiaro,
                  borderRadius: BorderRadius.circular(12),
                ),
                child: const Icon(Icons.museum_outlined, color: verde, size: 36),
              ),
            ),
            const SizedBox(height: 24),
            Text('Accedi come curatore',
                style: t.headlineSmall?.copyWith(fontWeight: FontWeight.bold)),
            const SizedBox(height: 8),
            const Text(
                'Gestisci le schede e le domande dei visitatori del tuo museo.'),
            const SizedBox(height: 24),
            TextField(
              controller: _email,
              keyboardType: TextInputType.emailAddress,
              autocorrect: false,
              decoration: const InputDecoration(
                  labelText: 'Email', hintText: 'nome@museo.it'),
            ),
            const SizedBox(height: 12),
            TextField(
              controller: _password,
              obscureText: true,
              decoration: const InputDecoration(labelText: 'Password'),
              onSubmitted: (_) => _accedi(),
            ),
            const SizedBox(height: 20),
            FilledButton(
              onPressed: _loading ? null : _accedi,
              child: _loading
                  ? const SizedBox(
                      width: 20,
                      height: 20,
                      child: CircularProgressIndicator(strokeWidth: 2))
                  : const Text('Accedi'),
            ),
            TextButton(
              onPressed: () => Navigator.push(
                context,
                MaterialPageRoute(builder: (_) => const RegistrazionePage()),
              ),
              child: const Text('Non hai un account? Registra il museo'),
            ),
            const SizedBox(height: 48),
            const Text('Sei un visitatore?', textAlign: TextAlign.center),
            TextButton(
              onPressed: () => Navigator.push(
                context,
                MaterialPageRoute(builder: (_) => const ScansionePage()),
              ),
              child: const Text('Apri la guida e scansiona un QR'),
            ),
          ],
        ),
      ),
    );
  }
}

// =====================================================================
// C2 - Registrazione del museo (R1)
// =====================================================================

class RegistrazionePage extends StatefulWidget {
  const RegistrazionePage({super.key});

  @override
  State<RegistrazionePage> createState() => _RegistrazionePageState();
}

class _RegistrazionePageState extends State<RegistrazionePage> {
  final _museo = TextEditingController();
  final _citta = TextEditingController();
  final _email = TextEditingController();
  final _password = TextEditingController();
  final _conferma = TextEditingController();
  bool _loading = false;

  @override
  void dispose() {
    for (final c in [_museo, _citta, _email, _password, _conferma]) {
      c.dispose();
    }
    super.dispose();
  }

  Future<void> _crea() async {
    final email = _email.text.trim();
    if (_museo.text.trim().isEmpty || email.isEmpty) {
      showSnack(context, 'Inserisci nome del museo ed email');
      return;
    }
    if (_password.text.length < 6) {
      showSnack(context, 'La password deve avere almeno 6 caratteri');
      return;
    }
    if (_password.text != _conferma.text) {
      showSnack(context, 'Le password non coincidono');
      return;
    }
    setState(() => _loading = true);
    try {
      // Nome e citta' del museo vengono salvati nei metadati dell'utente.
      final res = await supabase.auth.signUp(
        email: email,
        password: _password.text,
        data: {'museo': _museo.text.trim(), 'citta': _citta.text.trim()},
      );
      // Come da scenario S1: dopo la registrazione si torna a C1 e si accede.
      if (res.session != null) await supabase.auth.signOut();
      if (!mounted) return;
      showSuccess(
          context,
          res.session != null
              ? 'Museo registrato. Ora accedi con email e password.'
              : 'Registrazione riuscita: conferma l\'email, poi accedi.');
      Navigator.pop(context);
    } on AuthException catch (e) {
      if (mounted) showSnack(context, e.message);
    } catch (e) {
      if (mounted) showSnack(context, 'Errore: $e');
    } finally {
      if (mounted) setState(() => _loading = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    Widget campo(String label, TextEditingController c,
            {bool password = false, TextInputType? tipo, String? hint}) =>
        Padding(
          padding: const EdgeInsets.only(bottom: 12),
          child: TextField(
            controller: c,
            obscureText: password,
            keyboardType: tipo,
            autocorrect: !password && tipo == null,
            decoration: InputDecoration(labelText: label, hintText: hint),
          ),
        );

    return Scaffold(
      appBar: AppBar(title: const Text('Registra il museo')),
      body: ListView(
        padding: const EdgeInsets.all(24),
        children: [
          campo('Nome del museo', _museo),
          campo('Città', _citta),
          campo('Email', _email,
              tipo: TextInputType.emailAddress, hint: 'nome@museo.it'),
          campo('Password', _password, password: true),
          campo('Conferma password', _conferma, password: true),
          const SizedBox(height: 8),
          FilledButton(
            onPressed: _loading ? null : _crea,
            child: _loading
                ? const SizedBox(
                    width: 20,
                    height: 20,
                    child: CircularProgressIndicator(strokeWidth: 2))
                : const Text('Crea account'),
          ),
          const SizedBox(height: 12),
          const Text('Dopo la registrazione accedi con email e password.',
              textAlign: TextAlign.center),
        ],
      ),
    );
  }
}

// =====================================================================
// C3 - Catalogo opere (R6, R3)
// =====================================================================

class CatalogoPage extends StatefulWidget {
  const CatalogoPage({super.key});

  @override
  State<CatalogoPage> createState() => _CatalogoPageState();
}

class _CatalogoPageState extends State<CatalogoPage> {
  final _search = TextEditingController();
  late Future<List<Map<String, dynamic>>> _future;

  @override
  void initState() {
    super.initState();
    _future = _load();
  }

  @override
  void dispose() {
    _search.dispose();
    super.dispose();
  }

  Future<List<Map<String, dynamic>>> _load() async {
    final uid = supabase.auth.currentUser?.id;
    if (uid == null) return [];
    // domande(count) = numero di domande ricevute da ogni opera
    var q = supabase
        .from('opere')
        .select('*, domande(count)')
        .eq('curatore_id', uid);
    final s = _search.text.trim().replaceAll(',', ' ');
    if (s.isNotEmpty) {
      q = q.or('titolo.ilike.%$s%,autore.ilike.%$s%');
    }
    return await q.order('created_at', ascending: false);
  }

  void _reload() => setState(() => _future = _load());

  int _numDomande(Map<String, dynamic> o) {
    final d = o['domande'];
    if (d is List && d.isNotEmpty) return (d.first['count'] as num?)?.toInt() ?? 0;
    return 0;
  }

  Future<void> _nuova() async {
    final salvata = await Navigator.push<bool>(
      context,
      MaterialPageRoute(builder: (_) => const SchedaOperaPage()),
    );
    if (salvata == true) _reload();
  }

  Future<void> _apri(Map<String, dynamic> opera) async {
    await Navigator.push(
      context,
      MaterialPageRoute(builder: (_) => AnalisiOperaPage(opera: opera)),
    );
    _reload(); // la scheda potrebbe essere stata modificata
  }

  @override
  Widget build(BuildContext context) {
    final museo = testo(supabase.auth.currentUser?.userMetadata?['museo']);
    return Scaffold(
      appBar: AppBar(
        title: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            const Text('Catalogo opere'),
            if (museo.isNotEmpty)
              Text(museo, style: Theme.of(context).textTheme.bodySmall),
          ],
        ),
        actions: [
          TextButton(
            onPressed: () => supabase.auth.signOut(), // AuthGate torna a C1
            child: const Text('Esci'),
          ),
        ],
      ),
      body: Column(
        children: [
          Padding(
            padding: const EdgeInsets.fromLTRB(16, 8, 16, 4),
            child: TextField(
              controller: _search,
              textInputAction: TextInputAction.search,
              onSubmitted: (_) => _reload(),
              decoration: InputDecoration(
                hintText: 'Cerca per titolo o autore',
                prefixIcon: const Icon(Icons.search),
                suffixIcon: IconButton(
                  icon: const Icon(Icons.clear),
                  onPressed: () {
                    _search.clear();
                    _reload();
                  },
                ),
              ),
            ),
          ),
          Expanded(
            child: FutureBuilder<List<Map<String, dynamic>>>(
              future: _future,
              builder: (context, snap) {
                if (snap.connectionState != ConnectionState.done) {
                  return const Center(child: CircularProgressIndicator());
                }
                if (snap.hasError) {
                  return Center(
                    child: Column(
                      mainAxisSize: MainAxisSize.min,
                      children: [
                        Padding(
                          padding: const EdgeInsets.all(16),
                          child: Text('Errore: ${snap.error}'),
                        ),
                        TextButton(
                            onPressed: _reload, child: const Text('Riprova')),
                      ],
                    ),
                  );
                }
                final opere = snap.data!;
                return RefreshIndicator(
                  onRefresh: () async {
                    final f = _load();
                    setState(() => _future = f);
                    await f;
                  },
                  child: ListView(
                    padding: const EdgeInsets.fromLTRB(16, 4, 16, 16),
                    children: [
                      Text(
                          opere.length == 1
                              ? '1 opera digitalizzata'
                              : '${opere.length} opere digitalizzate',
                          style: Theme.of(context).textTheme.bodySmall),
                      const SizedBox(height: 8),
                      if (opere.isEmpty)
                        const Padding(
                          padding: EdgeInsets.only(top: 80),
                          child: Center(
                              child: Text(
                                  'Nessuna opera. Aggiungi la prima con "+ Nuova opera".')),
                        ),
                      for (final o in opere)
                        Card(
                          elevation: 0,
                          shape: RoundedRectangleBorder(
                            side: BorderSide(color: Colors.grey.shade300),
                            borderRadius: BorderRadius.circular(8),
                          ),
                          child: ListTile(
                            leading: OperaImage(
                                url: o['image_url'], width: 48, height: 48),
                            title: Text(testo(o['titolo'])),
                            subtitle: Text(
                                '${testo(o['autore'])} · ${_numDomande(o)} domande'),
                            trailing: const Icon(Icons.chevron_right),
                            onTap: () => _apri(o),
                          ),
                        ),
                    ],
                  ),
                );
              },
            ),
          ),
        ],
      ),
      bottomNavigationBar: SafeArea(
        child: Padding(
          padding: const EdgeInsets.fromLTRB(16, 8, 16, 12),
          child: FilledButton(
              onPressed: _nuova, child: const Text('+ Nuova opera')),
        ),
      ),
    );
  }
}

// =====================================================================
// C4 - Analisi opera (R13, R14)
// =====================================================================

class AnalisiOperaPage extends StatefulWidget {
  final Map<String, dynamic> opera;
  const AnalisiOperaPage({super.key, required this.opera});

  @override
  State<AnalisiOperaPage> createState() => _AnalisiOperaPageState();
}

class _AnalisiOperaPageState extends State<AnalisiOperaPage> {
  late Map<String, dynamic> _opera = widget.opera;
  List<Map<String, dynamic>> _domande = [];
  List<Map<String, dynamic>> _valutazioni = [];
  bool _loading = true;

  AnalisiDomande? _analisi;
  bool _analisiLoading = false;
  String? _analisiErrore;

  // ----- Storico: paginazione, ordinamento, filtro -----
  static const _perPagina = 20;
  int _mostrate = _perPagina;
  bool _recentiPrima = true;
  String _filtro = 'tutte'; // tutte | mancanti | non_utili | non_valutate

  /// Storico filtrato e ordinato (tutte le righe, non solo quelle mostrate).
  List<Map<String, dynamic>> get _storico {
    final lista = _domande.where((d) => switch (_filtro) {
          'mancanti' => d['presente'] == false,
          'non_utili' => d['utile'] == false,
          'non_valutate' => d['utile'] == null,
          _ => true,
        });
    // _domande arriva gia' dalla piu' recente alla meno recente
    return _recentiPrima ? lista.toList() : lista.toList().reversed.toList();
  }

  void _cambiaFiltro(String f) => setState(() {
        _filtro = f;
        _mostrate = _perPagina;
      });

  /// Esporta in CSV lo storico con filtro e ordinamento correnti.
  /// Separatore ";" e BOM UTF-8: si apre bene in Excel italiano e Numbers.
  Future<void> _esportaCsv(BuildContext bottone) async {
    final box = bottone.findRenderObject() as RenderBox?;
    final origine =
        box == null ? null : box.localToGlobal(Offset.zero) & box.size;
    String campo(Object? v) => '"${testo(v).replaceAll('"', '""')}"';
    final righe = <String>[
      'Data;Domanda;Risposta;Informazione nella scheda;Valutazione visitatore',
      for (final d in _storico)
        [
          campo(dataCsv(d['created_at'])),
          campo(d['domanda']),
          campo(d['risposta']),
          campo(d['presente'] == false ? 'No' : 'Si'),
          campo(switch (d['utile']) {
            true => 'Utile',
            false => 'Non utile',
            _ => 'Non valutata',
          }),
        ].join(';'),
    ];
    final csv = '\uFEFF${righe.join('\r\n')}';
    final nome = 'domande_${testo(_opera['titolo']).toLowerCase().replaceAll(RegExp(r'[^a-z0-9]+'), '_')}_${marcaTempo()}';
    try {
      final dati = Uint8List.fromList(utf8.encode(csv));
      // Android: salvataggio diretto sul dispositivo (finestra "Salva")
      if (suAndroid) {
        if (await salvaFileAndroid(dati, '$nome.csv') && mounted) {
          showSuccess(context, 'Salvato in Download',
              azione: 'CONDIVIDI',
              onAzione: () => condividiFile(dati, '$nome.csv', 'text/csv'));
        }
        return;
      }
      // iOS: menu di condivisione (Salva in File, Mail, ...)
      final esito = await SharePlus.instance.share(ShareParams(
        files: [XFile.fromData(dati, mimeType: 'text/csv')],
        fileNameOverrides: ['$nome.csv'],
        sharePositionOrigin: origine,
      ));
      if (mounted && esito.status == ShareResultStatus.success) {
        showSuccess(context, 'Storico esportato');
      }
    } catch (e) {
      if (mounted) showSnack(context, 'Esportazione non riuscita: $e');
    }
  }

  String get _id => testo(widget.opera['id']);

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    try {
      final opera =
          await supabase.from('opere').select().eq('id', _id).single();
      final domande = await supabase
          .from('domande')
          .select()
          .eq('opera_id', _id)
          .order('created_at', ascending: false);
      final valutazioni = await supabase
          .from('valutazioni_scheda')
          .select('utile')
          .eq('opera_id', _id);
      if (!mounted) return;
      setState(() {
        _opera = opera;
        _domande = domande;
        _valutazioni = valutazioni;
        _loading = false;
      });
      if (_domande.isNotEmpty && _analisi == null) _analizza();
    } catch (e) {
      if (!mounted) return;
      setState(() => _loading = false);
      showSnack(context, 'Errore nel caricamento: $e');
    }
  }

  /// Chiede a Groq domande frequenti + riassunto (sulle ultime 100 domande).
  Future<void> _analizza() async {
    if (_domande.isEmpty) return;
    setState(() {
      _analisiLoading = true;
      _analisiErrore = null;
    });
    try {
      final testi =
          _domande.take(100).map((d) => testo(d['domanda'])).toList();
      final a = await analizzaDomande(testi);
      if (mounted) setState(() => _analisi = a);
    } catch (e) {
      if (mounted) setState(() => _analisiErrore = '$e');
    } finally {
      if (mounted) setState(() => _analisiLoading = false);
    }
  }

  Future<void> _modifica() async {
    final salvata = await Navigator.push<bool>(
      context,
      MaterialPageRoute(builder: (_) => SchedaOperaPage(opera: _opera)),
    );
    if (salvata == true) _load();
  }

  Widget _statCard(String valore, String label, String dettaglio) {
    return Expanded(
      child: Container(
        padding: const EdgeInsets.all(12),
        decoration: BoxDecoration(
          border: Border.all(color: Colors.grey.shade300),
          borderRadius: BorderRadius.circular(8),
        ),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(valore,
                style: const TextStyle(
                    fontSize: 24, fontWeight: FontWeight.bold)),
            Text(label),
            Text(dettaglio,
                style: Theme.of(context).textTheme.bodySmall),
          ],
        ),
      ),
    );
  }

  Widget _badge(bool? utile) {
    final (label, colore) = switch (utile) {
      true => ('Utile', verde),
      false => ('Non utile', Colors.red.shade700),
      null => ('Non valutata', Colors.grey.shade600),
    };
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 4),
      decoration: BoxDecoration(
        border: Border.all(color: colore),
        borderRadius: BorderRadius.circular(20),
      ),
      child: Text(label, style: TextStyle(color: colore, fontSize: 12)),
    );
  }

  @override
  Widget build(BuildContext context) {
    final schedaUtili = _valutazioni.where((v) => v['utile'] == true).length;
    final valutate = _domande.where((d) => d['utile'] != null).toList();
    final risposteUtili = valutate.where((d) => d['utile'] == true).length;
    final storico = _storico;
    final visibili = storico.take(_mostrate).toList();

    return Scaffold(
      appBar: AppBar(title: const Text('Analisi opera')),
      body: _loading
          ? const Center(child: CircularProgressIndicator())
          : RefreshIndicator(
              onRefresh: _load,
              child: ListView(
                padding: const EdgeInsets.all(16),
                children: [
                  Row(
                    children: [
                      OperaImage(
                          url: _opera['image_url'], width: 56, height: 56),
                      const SizedBox(width: 12),
                      Expanded(
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: [
                            Text(testo(_opera['titolo']),
                                style: Theme.of(context)
                                    .textTheme
                                    .titleLarge
                                    ?.copyWith(fontWeight: FontWeight.bold)),
                            Text(autoreEpoca(_opera)),
                          ],
                        ),
                      ),
                    ],
                  ),
                  const SizedBox(height: 16),
                  Row(
                    children: [
                      Expanded(
                        child: OutlinedButton(
                            onPressed: _modifica,
                            child: const Text('Modifica scheda')),
                      ),
                      const SizedBox(width: 12),
                      Expanded(
                        child: OutlinedButton(
                          onPressed: () => Navigator.push(
                            context,
                            MaterialPageRoute(
                                builder: (_) => QrPage(opera: _opera)),
                          ),
                          child: const Text('QR code'),
                        ),
                      ),
                    ],
                  ),
                  const SizedBox(height: 16),
                  Row(
                    children: [
                      _statCard(
                          percentuale(schedaUtili, _valutazioni.length),
                          'Scheda utile',
                          plurale(_valutazioni.length, 'valutazione', 'valutazioni')),
                      const SizedBox(width: 12),
                      _statCard(
                          percentuale(risposteUtili, valutate.length),
                          'Risposte utili',
                          '${valutate.length} valutate su ${_domande.length}'),
                    ],
                  ),

                  // ----- Domande frequenti + riassunto (R13) -----
                  Sezione(
                    'Domande frequenti',
                    trailing: IconButton(
                      tooltip: 'Aggiorna analisi',
                      icon: const Icon(Icons.refresh),
                      onPressed: _analisiLoading ? null : _analizza,
                    ),
                  ),
                  if (_domande.isEmpty)
                    const Text('Ancora nessuna domanda dai visitatori.')
                  else if (_analisiLoading)
                    const Padding(
                      padding: EdgeInsets.all(16),
                      child: Center(child: CircularProgressIndicator()),
                    )
                  else if (_analisiErrore != null)
                    Text('Analisi non disponibile: $_analisiErrore')
                  else if (_analisi != null) ...[
                    Container(
                      width: double.infinity,
                      padding: const EdgeInsets.all(12),
                      decoration: BoxDecoration(
                        color: grigioChiaro,
                        borderRadius: BorderRadius.circular(8),
                      ),
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Text('Riassunto',
                              style: Theme.of(context).textTheme.labelMedium),
                          const SizedBox(height: 4),
                          Text(_analisi!.riassunto),
                        ],
                      ),
                    ),
                    for (var i = 0; i < _analisi!.frequenti.length; i++)
                      ListTile(
                        contentPadding: EdgeInsets.zero,
                        title: Text(
                            '${i + 1}. ${_analisi!.frequenti[i].domanda}'),
                        trailing: Text(plurale(
                            _analisi!.frequenti[i].volte, 'volta', 'volte')),
                      ),
                  ],

                  // ----- Storico domande (R14) -----
                  Sezione(
                    'Storico domande',
                    trailing: Builder(
                      builder: (bottone) => TextButton.icon(
                        onPressed: storico.isEmpty
                            ? null
                            : () => _esportaCsv(bottone),
                        icon: const Icon(Icons.file_download_outlined),
                        label: const Text('CSV'),
                      ),
                    ),
                  ),
                  if (_domande.isNotEmpty) ...[
                    SingleChildScrollView(
                      scrollDirection: Axis.horizontal,
                      child: Row(
                        children: [
                          for (final (valore, etichetta) in const [
                            ('tutte', 'Tutte'),
                            ('mancanti', 'Info mancante'),
                            ('non_utili', 'Non utili'),
                            ('non_valutate', 'Non valutate'),
                          ])
                            Padding(
                              padding: const EdgeInsets.only(right: 8),
                              child: ChoiceChip(
                                label: Text(etichetta),
                                selected: _filtro == valore,
                                onSelected: (_) => _cambiaFiltro(valore),
                              ),
                            ),
                        ],
                      ),
                    ),
                    Row(
                      children: [
                        Expanded(
                          child: Text(
                            storico.isEmpty
                                ? 'Nessuna domanda con questo filtro'
                                : 'Mostrate ${visibili.length} di ${storico.length}',
                            style: Theme.of(context).textTheme.bodySmall,
                          ),
                        ),
                        TextButton.icon(
                          onPressed: () => setState(() {
                            _recentiPrima = !_recentiPrima;
                            _mostrate = _perPagina;
                          }),
                          icon: Icon(_recentiPrima
                              ? Icons.arrow_downward
                              : Icons.arrow_upward),
                          label: Text(_recentiPrima
                              ? 'Più recenti'
                              : 'Meno recenti'),
                        ),
                      ],
                    ),
                  ],
                  if (_domande.isEmpty)
                    const Text('Nessuna domanda.')
                  else
                    for (final d in visibili)
                      Container(
                        padding: const EdgeInsets.symmetric(vertical: 10),
                        decoration: BoxDecoration(
                          border: Border(
                              bottom:
                                  BorderSide(color: Colors.grey.shade300)),
                        ),
                        child: Row(
                          children: [
                            Expanded(
                              child: Column(
                                crossAxisAlignment: CrossAxisAlignment.start,
                                children: [
                                  Text(testo(d['domanda'])),
                                  const SizedBox(height: 2),
                                  Text(
                                    dataOra(d['created_at']),
                                    style: Theme.of(context)
                                        .textTheme
                                        .bodySmall
                                        ?.copyWith(color: Colors.grey.shade600),
                                  ),
                                  if (d['presente'] == false) ...[
                                    const SizedBox(height: 4),
                                    Row(
                                      crossAxisAlignment:
                                          CrossAxisAlignment.start,
                                      children: [
                                        Icon(Icons.warning_amber_rounded,
                                            size: 16,
                                            color: Colors.orange.shade800),
                                        const SizedBox(width: 4),
                                        Expanded(
                                          child: Text(
                                            'Informazione mancante: valuta di aggiungerla alla scheda',
                                            style: Theme.of(context)
                                                .textTheme
                                                .bodySmall
                                                ?.copyWith(
                                                    color:
                                                        Colors.orange.shade800),
                                          ),
                                        ),
                                      ],
                                    ),
                                  ],
                                ],
                              ),
                            ),
                            const SizedBox(width: 8),
                            _badge(d['utile'] as bool?),
                          ],
                        ),
                      ),
                  if (visibili.length < storico.length)
                    Padding(
                      padding: const EdgeInsets.only(top: 12),
                      child: OutlinedButton(
                        onPressed: () =>
                            setState(() => _mostrate += _perPagina),
                        child: Text(
                            'Mostra altre ${(storico.length - visibili.length).clamp(0, _perPagina)}'),
                      ),
                    ),
                ],
              ),
            ),
    );
  }
}

// =====================================================================
// C5 - Scheda opera: creazione e modifica (R4, R5)
// =====================================================================

class SchedaOperaPage extends StatefulWidget {
  final Map<String, dynamic>? opera; // null = nuova opera
  const SchedaOperaPage({super.key, this.opera});

  @override
  State<SchedaOperaPage> createState() => _SchedaOperaPageState();
}

class _SchedaOperaPageState extends State<SchedaOperaPage> {
  late final _titolo = TextEditingController(text: testo(widget.opera?['titolo']));
  late final _autore = TextEditingController(text: testo(widget.opera?['autore']));
  late final _epoca = TextEditingController(text: testo(widget.opera?['epoca']));
  late final _descrizione =
      TextEditingController(text: testo(widget.opera?['descrizione']));
  late final _contesto =
      TextEditingController(text: testo(widget.opera?['contesto']));
  Uint8List? _bytes;
  String _ext = 'jpg';
  bool _saving = false;

  @override
  void dispose() {
    for (final c in [_titolo, _autore, _epoca, _descrizione, _contesto]) {
      c.dispose();
    }
    super.dispose();
  }

  Future<void> _scegliImmagine() async {
    final file = await ImagePicker().pickImage(
      source: ImageSource.gallery,
      maxWidth: 1600,
      imageQuality: 85,
    );
    if (file == null) return;
    final bytes = await file.readAsBytes();
    final ext = file.name.split('.').last.toLowerCase();
    setState(() {
      _bytes = bytes;
      _ext = ['jpg', 'jpeg', 'png', 'webp'].contains(ext) ? ext : 'jpg';
    });
  }

  Future<void> _salva() async {
    if (_titolo.text.trim().isEmpty) {
      showSnack(context, 'Il titolo è obbligatorio');
      return;
    }
    setState(() => _saving = true);
    try {
      String? url = widget.opera?['image_url'] as String?;
      if (_bytes != null) {
        final uid = supabase.auth.currentUser!.id;
        final path = '$uid/${DateTime.now().millisecondsSinceEpoch}.$_ext';
        await supabase.storage.from(bucketImmagini).uploadBinary(
              path,
              _bytes!,
              fileOptions: FileOptions(
                  contentType: 'image/${_ext == 'jpg' ? 'jpeg' : _ext}'),
            );
        url = supabase.storage.from(bucketImmagini).getPublicUrl(path);
      }
      final dati = {
        'titolo': _titolo.text.trim(),
        'autore': _autore.text.trim(),
        'epoca': _epoca.text.trim(),
        'descrizione': _descrizione.text.trim(),
        'contesto': _contesto.text.trim(),
        'image_url': url,
        'updated_at': DateTime.now().toUtc().toIso8601String(),
      };
      if (widget.opera == null) {
        await supabase.from('opere').insert(dati);
      } else {
        // R5: si sovrascrive la scheda; il chatbot legge sempre questa versione
        await supabase.from('opere').update(dati).eq('id', widget.opera!['id']);
      }
      if (mounted) Navigator.pop(context, true);
    } catch (e) {
      if (mounted) showSnack(context, 'Errore: $e');
    } finally {
      if (mounted) setState(() => _saving = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final urlEsistente = testo(widget.opera?['image_url']);
    Widget etichetta(String s) => Padding(
          padding: const EdgeInsets.only(top: 12, bottom: 6),
          child: Text(s, style: Theme.of(context).textTheme.labelLarge),
        );

    return Scaffold(
      appBar: AppBar(title: const Text('Scheda opera')),
      body: ListView(
        padding: const EdgeInsets.all(16),
        children: [
          etichetta('Titolo'),
          TextField(
              controller: _titolo,
              decoration: const InputDecoration(hintText: 'Titolo dell\'opera')),
          Row(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    etichetta('Autore'),
                    TextField(
                        controller: _autore,
                        decoration: const InputDecoration(hintText: 'Autore')),
                  ],
                ),
              ),
              const SizedBox(width: 12),
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    etichetta('Anno o epoca'),
                    TextField(
                        controller: _epoca,
                        decoration:
                            const InputDecoration(hintText: 'Anno o epoca')),
                  ],
                ),
              ),
            ],
          ),
          etichetta('Descrizione'),
          TextField(
            controller: _descrizione,
            minLines: 3,
            maxLines: 8,
            decoration: const InputDecoration(
                hintText: 'Descrizione verificata dell\'opera'),
          ),
          etichetta('Contesto storico'),
          TextField(
            controller: _contesto,
            minLines: 3,
            maxLines: 8,
            decoration: const InputDecoration(
                hintText: 'Contesto storico e artistico'),
          ),
          etichetta('Immagine'),
          InkWell(
            onTap: _scegliImmagine,
            borderRadius: BorderRadius.circular(8),
            child: _bytes != null
                ? ClipRRect(
                    borderRadius: BorderRadius.circular(8),
                    child: Image.memory(_bytes!,
                        height: 180, width: double.infinity, fit: BoxFit.cover),
                  )
                : urlEsistente.isNotEmpty
                    ? OperaImage(url: urlEsistente, height: 180)
                    : Container(
                        height: 72,
                        alignment: Alignment.center,
                        decoration: BoxDecoration(
                          color: grigioChiaro,
                          borderRadius: BorderRadius.circular(8),
                        ),
                        child: const Text('Carica un\'immagine'),
                      ),
          ),
          const SizedBox(height: 16),
          Container(
            padding: const EdgeInsets.all(12),
            decoration: BoxDecoration(
              color: grigioChiaro,
              borderRadius: BorderRadius.circular(8),
            ),
            child: const Text(
                'Il chatbot risponde solo con i contenuti di questa scheda.'),
          ),
          const SizedBox(height: 16),
          FilledButton(
            onPressed: _saving ? null : _salva,
            child: _saving
                ? const SizedBox(
                    width: 20,
                    height: 20,
                    child: CircularProgressIndicator(strokeWidth: 2))
                : const Text('Salva scheda'),
          ),
        ],
      ),
    );
  }
}

// =====================================================================
// C6 - QR code (R7). Il QR contiene semplicemente l'id dell'opera.
// =====================================================================

class QrPage extends StatefulWidget {
  final Map<String, dynamic> opera;
  const QrPage({super.key, required this.opera});

  @override
  State<QrPage> createState() => _QrPageState();
}

class _QrPageState extends State<QrPage> {
  final _qrKey = GlobalKey();

  String get _id => testo(widget.opera['id']);
  String get _titolo => testo(widget.opera['titolo']);
  String get _autore => testo(widget.opera['autore']);
  String get _nomeFile =>
      'qr_${_titolo.toLowerCase().replaceAll(RegExp(r'[^a-z0-9]+'), '_')}';

  /// "Scarica PNG": fotografa il QR a schermo e apre il menu di condivisione
  /// (da li' si puo' salvare in Foto/File, inviare per email, ecc.).
  Future<void> _scaricaPng(BuildContext bottone) async {
    // iOS vuole sapere da dove si apre il menu di condivisione
    final box = bottone.findRenderObject() as RenderBox?;
    final origine =
        box == null ? null : box.localToGlobal(Offset.zero) & box.size;
    try {
      final boundary =
          _qrKey.currentContext!.findRenderObject() as RenderRepaintBoundary;
      final image = await boundary.toImage(pixelRatio: 4);
      final bytes = await image.toByteData(format: ui.ImageByteFormat.png);
      if (bytes == null) throw Exception('immagine vuota');
      final png = bytes.buffer.asUint8List();
      // Android: salvataggio diretto sul dispositivo (finestra "Salva")
      if (suAndroid) {
        final nomePng = '${_nomeFile}_${marcaTempo()}.png';
        if (await salvaFileAndroid(png, nomePng) && mounted) {
          showSuccess(context, 'Salvato in Download',
              azione: 'CONDIVIDI',
              onAzione: () => condividiFile(png, nomePng, 'image/png'));
        }
        return;
      }
      // iOS: menu di condivisione (Salva immagine / Salva in File)
      final esito = await SharePlus.instance.share(ShareParams(
        files: [XFile.fromData(png, mimeType: 'image/png')],
        fileNameOverrides: ['${_nomeFile}_${marcaTempo()}.png'],
        text: 'QR code: $_titolo',
        sharePositionOrigin: origine,
      ));
      if (mounted && esito.status == ShareResultStatus.success) {
        showSuccess(context, 'QR code salvato');
      }
    } catch (e) {
      if (mounted) showSnack(context, 'Errore: $e');
    }
  }

  /// "Stampa PDF": pagina con QR, titolo e autore; dalla finestra di sistema
  /// si puo' stampare o salvare come PDF.
  Future<void> _stampaPdf() async {
    try {
      await Printing.layoutPdf(
        name: _nomeFile,
        onLayout: (format) async {
          final doc = pw.Document();
          doc.addPage(pw.Page(
            pageFormat: format,
            build: (_) => pw.Center(
              child: pw.Column(
                mainAxisSize: pw.MainAxisSize.min,
                children: [
                  pw.BarcodeWidget(
                    barcode: pw.Barcode.qrCode(),
                    data: _id,
                    width: 240,
                    height: 240,
                  ),
                  pw.SizedBox(height: 20),
                  pw.Text(_titolo,
                      style: pw.TextStyle(
                          fontSize: 24, fontWeight: pw.FontWeight.bold)),
                  pw.SizedBox(height: 4),
                  pw.Text(_autore, style: const pw.TextStyle(fontSize: 16)),
                  pw.SizedBox(height: 16),
                  pw.Text('Inquadra il QR con l\'app Guida museale',
                      style: const pw.TextStyle(fontSize: 12)),
                ],
              ),
            ),
          ));
          return doc.save();
        },
      );
    } catch (e) {
      if (mounted) showSnack(context, 'Errore: $e');
    }
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: const Text('QR code')),
      body: ListView(
        padding: const EdgeInsets.all(24),
        children: [
          Center(
            child: RepaintBoundary(
              key: _qrKey,
              child: Container(
                color: Colors.white,
                padding: const EdgeInsets.all(16),
                child: QrImageView(
                  data: _id,
                  size: 220,
                  backgroundColor: Colors.white,
                ),
              ),
            ),
          ),
          const SizedBox(height: 16),
          Text(_titolo,
              textAlign: TextAlign.center,
              style: Theme.of(context)
                  .textTheme
                  .titleLarge
                  ?.copyWith(fontWeight: FontWeight.bold)),
          Text(_autore, textAlign: TextAlign.center),
          const SizedBox(height: 12),
          const Text(
            'Il QR apre direttamente questa opera nell\'app. '
            'Stampalo e collocalo accanto all\'opera.',
            textAlign: TextAlign.center,
          ),
          const SizedBox(height: 24),
          Row(
            children: [
              Expanded(
                child: Builder(
                  builder: (bottone) => OutlinedButton(
                      onPressed: () => _scaricaPng(bottone),
                      child: const Text('Scarica PNG')),
                ),
              ),
              const SizedBox(width: 12),
              Expanded(
                child: OutlinedButton(
                    onPressed: _stampaPdf, child: const Text('Stampa PDF')),
              ),
            ],
          ),
        ],
      ),
    );
  }
}

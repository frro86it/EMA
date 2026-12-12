import 'dart:convert';

import 'package:http/http.dart' as http;

import 'common.dart';
import 'config.dart';

/// Frase fissa che il chatbot usa quando la scheda non contiene la risposta.
const messaggioNonPresente =
    'Questa informazione non è presente nella scheda del museo, '
    'quindi non posso risponderti.';

class RispostaChatbot {
  final String testo;
  final bool presente; // false = informazione non presente nella scheda
  const RispostaChatbot(this.testo, this.presente);
}

class DomandaFrequente {
  final String domanda;
  final int volte;
  const DomandaFrequente(this.domanda, this.volte);
}

class AnalisiDomande {
  final String riassunto;
  final List<DomandaFrequente> frequenti;
  const AnalisiDomande(this.riassunto, this.frequenti);
}

/// Chiamata base a Groq (API compatibile OpenAI), come nel progetto del prof.
Future<String> _chiamaGroq(List<Map<String, String>> messages) async {
  final res = await http
      .post(
        Uri.parse('https://api.groq.com/openai/v1/chat/completions'),
        headers: {
          'Authorization': 'Bearer ${groqApiKey.trim()}',
          'Content-Type': 'application/json',
        },
        body: json.encode({
          'model': groqModel,
          'temperature': 0.2,
          'reasoning_effort': 'low',
          'messages': messages,
        }),
      )
      .timeout(const Duration(seconds: 30));

  if (res.statusCode != 200) {
    throw Exception('Groq HTTP ${res.statusCode}: ${res.body}');
  }
  // utf8 esplicito, altrimenti le lettere accentate arrivano rovinate
  final data = json.decode(utf8.decode(res.bodyBytes));
  final content =
      testo(data['choices']?[0]?['message']?['content']).trim();
  if (content.isEmpty) throw Exception('Groq: risposta vuota');
  return content;
}

/// La scheda dell'opera come testo da mettere nel prompt.
String schedaComeTesto(Map<String, dynamic> opera) => '''
Titolo: ${testo(opera['titolo'])}
Autore: ${testo(opera['autore'])}
Anno o epoca: ${testo(opera['epoca'])}
Descrizione: ${testo(opera['descrizione'])}
Contesto storico: ${testo(opera['contesto'])}''';

/// R10: risposta basata SOLO sulla scheda verificata dal curatore.
Future<RispostaChatbot> chiediAlChatbot(
    Map<String, dynamic> opera, String domanda) async {
  final system = '''
Sei la guida digitale di un museo. Rispondi alle domande dei visitatori sull'opera
usando ESCLUSIVAMENTE le informazioni della SCHEDA qui sotto, scritta dal curatore.
Regole:
- Non usare conoscenze esterne e non inventare nulla, nemmeno se conosci l'opera.
- Rispondi in modo chiaro e breve (massimo 4 frasi), nella lingua della domanda.
- Se la risposta non si trova nella scheda, rispondi esattamente con questa frase
  e nient'altro: "$messaggioNonPresente"

SCHEDA:
${schedaComeTesto(opera)}''';

  final risposta = await _chiamaGroq([
    {'role': 'system', 'content': system},
    {'role': 'user', 'content': domanda},
  ]);
  final presente =
      !risposta.toLowerCase().contains('non è presente nella scheda');
  return RispostaChatbot(risposta, presente);
}

/// R13: domande piu' frequenti (raggruppate per significato) + riassunto.
Future<AnalisiDomande> analizzaDomande(List<String> domande) async {
  const system = '''
Analizzi le domande che i visitatori di un museo hanno fatto al chatbot su un'opera.
Raggruppa le domande che chiedono la stessa cosa anche se scritte in modo diverso.
Rispondi SOLO con un JSON valido, senza altro testo, in questo formato:
{"riassunto": "2-3 frasi in italiano su cosa vogliono sapere i visitatori",
 "frequenti": [{"domanda": "domanda rappresentativa", "volte": 3}]}
Metti in "frequenti" al massimo 3 domande, dalla piu' frequente.''';

  final elenco = [
    for (var i = 0; i < domande.length; i++) '${i + 1}. ${domande[i]}'
  ].join('\n');

  final risposta = await _chiamaGroq([
    {'role': 'system', 'content': system},
    {'role': 'user', 'content': elenco},
  ]);

  final inizio = risposta.indexOf('{');
  final fine = risposta.lastIndexOf('}');
  if (inizio < 0 || fine <= inizio) {
    throw Exception('Groq: JSON non trovato');
  }
  final j = json.decode(risposta.substring(inizio, fine + 1));
  final frequenti = <DomandaFrequente>[
    for (final f in (j['frequenti'] as List? ?? []))
      DomandaFrequente(
        testo(f['domanda']),
        int.tryParse(testo(f['volte'])) ?? 1,
      ),
  ];
  return AnalisiDomande(testo(j['riassunto']), frequenti);
}

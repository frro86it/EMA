import 'package:flutter/material.dart';
import '../models/task.dart';

class AddTaskScreen extends StatefulWidget {
  const AddTaskScreen({super.key});

  @override
  State<AddTaskScreen> createState() => _AddTaskScreenState();
}

class _AddTaskScreenState extends State<AddTaskScreen> {
  final _titleController = TextEditingController();
  bool _important = false;
  String? _error; // null = nessun errore da mostrare

  @override
  void dispose() {
    _titleController.dispose();
    super.dispose();
  }

  void _confirm() {
    final title = _titleController.text.trim();
    if (title.isEmpty) {
      setState(() => _error = 'Il titolo è obbligatorio');
      return; // niente pop: l'attività non viene creata
    }
    Navigator.pop(context, Task(title: title, important: _important));
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: const Text('Nuova attività')),
      body: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(
          children: [
            TextField(
              controller: _titleController,
              autofocus: true,
              decoration: InputDecoration(
                labelText: 'Titolo',
                border: const OutlineInputBorder(),
                errorText: _error,
              ),
              onChanged: (v) {
                // l'errore scompare quando il titolo viene corretto
                if (_error != null && v.trim().isNotEmpty) {
                  setState(() => _error = null);
                }
              },
              onSubmitted: (_) => _confirm(),
            ),
            const SizedBox(height: 16),
            SwitchListTile(
              title: const Text('Importante'),
              value: _important,
              onChanged: (v) => setState(() => _important = v),
            ),
            const SizedBox(height: 16),
            SizedBox(
              width: double.infinity,
              child: ElevatedButton(
                onPressed: _confirm,
                child: const Text('Conferma'),
              ),
            ),
          ],
        ),
      ),
    );
  }
}
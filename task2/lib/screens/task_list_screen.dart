import 'package:flutter/material.dart';
import '../models/task.dart';
import 'add_task_screen.dart';

class TaskListScreen extends StatefulWidget {
  const TaskListScreen({super.key});

  @override
  State<TaskListScreen> createState() => _TaskListScreenState();
}

class _TaskListScreenState extends State<TaskListScreen> {
  final List<Task> _tasks = [];

  int get _completed => _tasks.where((t) => t.done).length;

  // S1: apre la schermata di creazione e attende il risultato
  Future<void> _openAddTask() async {
    final newTask = await Navigator.push<Task>(
      context,
      MaterialPageRoute(builder: (_) => const AddTaskScreen()),
    );
    if (newTask == null) return; // rinuncia: nessun cambiamento, nessun messaggio
    setState(() => _tasks.add(newTask));
    if (!mounted) return;
    ScaffoldMessenger.of(context).showSnackBar(
      const SnackBar(content: Text('Attività aggiunta')),
    );
  }

  // S3: segna completata / riporta a "da fare"
  void _toggle(Task task, bool? value) {
    setState(() => task.done = value ?? false);
  }

  // S4: chiede conferma, elimina solo se l'utente risponde "Elimina"
  Future<void> _confirmDelete(Task task) async {
    final ok = await showDialog<bool>(
      context: context,
      builder: (dialogContext) => AlertDialog(
        title: const Text('Eliminare l’attività?'),
        content: Text('“${task.title}” verrà rimossa.'),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(dialogContext, false),
            child: const Text('Annulla'),
          ),
          TextButton(
            onPressed: () => Navigator.pop(dialogContext, true),
            child: const Text('Elimina'),
          ),
        ],
      ),
    );
    if (ok == true) {
      setState(() => _tasks.remove(task));
    }
  }

  Widget _buildTile(Task task) {
    return Card(
      child: CheckboxListTile(
        value: task.done,
        onChanged: (v) => _toggle(task, v),
        controlAffinity: ListTileControlAffinity.leading,
        title: Text(
          task.title,
          style: TextStyle(
            fontWeight: task.important ? FontWeight.bold : FontWeight.normal,
            decoration: task.done ? TextDecoration.lineThrough : null,
          ),
        ),
        subtitle: Text(task.done ? 'Completata' : 'Da fare'),
        secondary: Row(
          mainAxisSize: MainAxisSize.min,
          children: [
            if (task.important)
              const Icon(Icons.star, color: Colors.orange),
            IconButton(
              icon: const Icon(Icons.delete_outline),
              tooltip: 'Elimina',
              onPressed: () => _confirmDelete(task),
            ),
          ],
        ),
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: const Text('Le mie attività')),
      body: Column(
        children: [
          Padding(
            padding: const EdgeInsets.all(16),
            child: Text(
              'Completate: $_completed/${_tasks.length}',
              style: const TextStyle(fontSize: 18, fontWeight: FontWeight.w600),
            ),
          ),
          Expanded(
            child: _tasks.isEmpty
                ? const Center(
              child: Padding(
                padding: EdgeInsets.all(24),
                child: Text(
                  'Nessuna attività.\nPremi + per aggiungerne una.',
                  textAlign: TextAlign.center,
                ),
              ),
            )
                : ListView.builder(
              itemCount: _tasks.length,
              itemBuilder: (context, i) => _buildTile(_tasks[i]),
            ),
          ),
        ],
      ),
      floatingActionButton: FloatingActionButton(
        onPressed: _openAddTask,
        tooltip: 'Nuova attività',
        child: const Icon(Icons.add),
      ),
    );
  }
}
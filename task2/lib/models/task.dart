class Task {
  final String title;
  final bool important;
  bool done;

  Task({
    required this.title,
    this.important = false,
    this.done = false,
  });
}
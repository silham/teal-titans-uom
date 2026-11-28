import 'package:flutter/material.dart';

import '../tokens.dart';
import 'section_card.dart';

/// A number with a label (the web's `.stat`). With [horizontal], it lays out as a row for large text.
class StatCard extends StatelessWidget {
  const StatCard({super.key, required this.icon, required this.value, required this.label, this.onTap,
      this.horizontal = false});
  final IconData icon;

  /// Null while it is not known (still loading, or offline).
  final int? value;
  final String label;
  final VoidCallback? onTap;
  final bool horizontal;

  @override
  Widget build(BuildContext context) {
    final text = Theme.of(context).textTheme;
    final number = Text(value?.toString() ?? '—', style: text.headlineLarge);
    final caption = Text(label, style: text.bodySmall);
    return Card(
      margin: EdgeInsets.zero,
      child: Semantics(
        button: onTap != null,
        label: '$label: ${value ?? '—'}',
        excludeSemantics: true,
        onTap: onTap,
        child: InkWell(
          onTap: onTap,
          child: Padding(
            padding: const EdgeInsets.all(Space.md),
            child: horizontal
                ? Row(children: [
                    IconTile(icon),
                    const SizedBox(width: Space.md),
                    Expanded(child: caption),
                    const SizedBox(width: Space.md),
                    number,
                  ])
                : Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                    IconTile(icon, size: 32),
                    const SizedBox(height: Space.sm),
                    number,
                    caption,
                  ]),
          ),
        ),
      ),
    );
  }
}

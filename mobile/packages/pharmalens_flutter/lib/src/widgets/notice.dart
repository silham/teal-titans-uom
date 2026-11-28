import 'package:flutter/material.dart';

import '../tokens.dart';

/// A short note in a coloured box (the web's `.notice`).
class Notice extends StatelessWidget {
  const Notice(this.text, {super.key, this.error = false, this.warning = false, this.icon});
  final String text;
  final bool error, warning;
  final IconData? icon;

  @override
  Widget build(BuildContext context) {
    final c = context.colors;
    final (foreground, background) = error
        ? (c.contra, c.contraSoft)
        : warning
            ? (c.warn, c.warnSoft)
            : (c.onBrandSoft, c.brandSoft);
    return Semantics(
      liveRegion: error || warning,
      child: Container(
        padding: const EdgeInsets.all(Space.md),
        decoration: BoxDecoration(color: background, borderRadius: BorderRadius.circular(Radii.small)),
        child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Icon(icon ?? (error ? Icons.error_outline : warning ? Icons.warning_amber : Icons.info_outline),
              size: 20, color: foreground),
          const SizedBox(width: Space.sm),
          Expanded(child: Text(text, style: Theme.of(context).textTheme.bodyMedium?.copyWith(color: foreground))),
        ]),
      ),
    );
  }
}

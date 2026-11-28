import 'package:flutter/material.dart';

import '../tokens.dart';

enum StatusTone { neutral, brand, ok, warn, review, danger }

/// A small labelled pill. Status is always an icon and a word, never colour alone.
class StatusChip extends StatelessWidget {
  const StatusChip(this.label, {super.key, this.icon, this.tone = StatusTone.neutral});
  final String label;
  final IconData? icon;
  final StatusTone tone;

  @override
  Widget build(BuildContext context) {
    final c = context.colors;
    final (foreground, background) = switch (tone) {
      StatusTone.neutral => (c.muted, c.surface2),
      StatusTone.brand => (c.onBrandSoft, c.brandSoft),
      StatusTone.ok => (c.ok, c.okSoft),
      StatusTone.warn => (c.warn, c.warnSoft),
      StatusTone.review => (c.review, c.reviewSoft),
      StatusTone.danger => (c.contra, c.contraSoft),
    };
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 10, vertical: Space.xs),
      decoration: BoxDecoration(color: background, borderRadius: BorderRadius.circular(Radii.pill)),
      child: Row(mainAxisSize: MainAxisSize.min, children: [
        if (icon != null) ...[Icon(icon, size: 15, color: foreground), const SizedBox(width: Space.xs)],
        Flexible(child: Text(label, style: Theme.of(context).textTheme.labelMedium?.copyWith(color: foreground))),
      ]),
    );
  }
}

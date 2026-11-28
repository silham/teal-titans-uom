import 'package:flutter/material.dart';

import '../tokens.dart';

/// Shown where a list has nothing in it: an icon, what that means, and optionally what to do.
class EmptyState extends StatelessWidget {
  const EmptyState({super.key, required this.icon, required this.title, this.body, this.action});
  final IconData icon;
  final String title;
  final String? body;
  final Widget? action;

  @override
  Widget build(BuildContext context) {
    final text = Theme.of(context).textTheme;
    final c = context.colors;
    return Padding(
      padding: const EdgeInsets.symmetric(horizontal: Space.xl, vertical: Space.xl),
      child: Column(mainAxisSize: MainAxisSize.min, children: [
        ExcludeSemantics(
          child: Container(
            width: 64, height: 64,
            decoration: BoxDecoration(color: c.brandSoft, shape: BoxShape.circle),
            child: Icon(icon, size: 30, color: c.onBrandSoft),
          ),
        ),
        const SizedBox(height: Space.md),
        Text(title, style: text.titleMedium, textAlign: TextAlign.center),
        if (body != null) ...[
          const SizedBox(height: Space.xs),
          Text(body!, style: text.bodyMedium?.copyWith(color: c.muted), textAlign: TextAlign.center),
        ],
        if (action != null) ...[const SizedBox(height: Space.lg), action!],
      ]),
    );
  }
}

/// A load that failed: what went wrong and a way to try again. It scrolls, so pull-to-refresh works.
class ErrorView extends StatelessWidget {
  const ErrorView({super.key, required this.message, required this.retryLabel, required this.onRetry,
      this.offline = false});
  final String message, retryLabel;
  final VoidCallback onRetry;
  final bool offline;

  @override
  Widget build(BuildContext context) => LayoutBuilder(
        builder: (context, box) => SingleChildScrollView(
          physics: const AlwaysScrollableScrollPhysics(),
          child: ConstrainedBox(
            constraints: BoxConstraints(minHeight: box.maxHeight),
            child: Center(
              child: EmptyState(
                icon: offline ? Icons.cloud_off : Icons.error_outline,
                title: message,
                action: OutlinedButton.icon(
                    onPressed: onRetry, icon: const Icon(Icons.refresh), label: Text(retryLabel)),
              ),
            ),
          ),
        ),
      );
}

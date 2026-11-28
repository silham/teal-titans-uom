import 'package:flutter/material.dart';

import '../tokens.dart';

/// An icon on a soft brand tile.
class IconTile extends StatelessWidget {
  const IconTile(this.icon, {super.key, this.size = 36});
  final IconData icon;
  final double size;

  @override
  Widget build(BuildContext context) => ExcludeSemantics(
        child: Container(
          width: size, height: size,
          decoration: BoxDecoration(color: context.colors.brandSoft, borderRadius: BorderRadius.circular(size / 3.4)),
          child: Icon(icon, size: size * 0.56, color: context.colors.onBrandSoft),
        ),
      );
}

/// A card with an icon, a title and its content.
class SectionCard extends StatelessWidget {
  const SectionCard({super.key, required this.icon, required this.title, required this.children});
  final IconData icon;
  final String title;
  final List<Widget> children;

  @override
  Widget build(BuildContext context) => Card(
        child: Padding(
          padding: const EdgeInsets.symmetric(vertical: Space.md),
          child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            Padding(
              padding: const EdgeInsets.fromLTRB(Space.lg, 0, Space.lg, Space.xs),
              child: Row(children: [
                IconTile(icon),
                const SizedBox(width: Space.md),
                Expanded(
                    child: Semantics(header: true, child: Text(title, style: Theme.of(context).textTheme.titleMedium))),
              ]),
            ),
            ...children,
          ]),
        ),
      );
}

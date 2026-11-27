import 'package:flutter/material.dart';

/// The web app's colours (web/app/globals.css).
const brand = Color(0xFF0F766E);
const brandSoft = Color(0xFFE3F3F1);
const reviewColour = Color(0xFF3D4F66);
const reviewSoft = Color(0xFFE9EDF3);
const warnColour = Color(0xFF7A5A00);
const warnSoft = Color(0xFFFBF3D3);

ThemeData pharmaLensTheme() {
  final scheme = ColorScheme.fromSeed(seedColor: brand, primary: brand);
  return ThemeData(
    colorScheme: scheme,
    useMaterial3: true,
    scaffoldBackgroundColor: const Color(0xFFF4F6F7),
    appBarTheme: const AppBarTheme(backgroundColor: Colors.white, surfaceTintColor: Colors.white, centerTitle: false),
    cardTheme: const CardThemeData(
      color: Colors.white,
      surfaceTintColor: Colors.white,
      elevation: 0,
      margin: EdgeInsets.symmetric(horizontal: 16, vertical: 6),
      shape: RoundedRectangleBorder(
        borderRadius: BorderRadius.all(Radius.circular(12)),
        side: BorderSide(color: Color(0xFFDDE3E6)),
      ),
    ),
    inputDecorationTheme: const InputDecorationTheme(border: OutlineInputBorder()),
  );
}

/// A short note in a coloured box (the web's `.notice`).
class Notice extends StatelessWidget {
  const Notice(this.text, {super.key, this.error = false, this.icon});
  final String text;
  final bool error;
  final IconData? icon;

  @override
  Widget build(BuildContext context) {
    final colour = error ? Theme.of(context).colorScheme.error : brand;
    return Container(
      padding: const EdgeInsets.all(12),
      decoration: BoxDecoration(
        color: error ? Theme.of(context).colorScheme.errorContainer.withValues(alpha: 0.4) : brandSoft,
        borderRadius: BorderRadius.circular(8),
      ),
      child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
        Icon(icon ?? (error ? Icons.error_outline : Icons.info_outline), size: 20, color: colour),
        const SizedBox(width: 8),
        Expanded(child: Text(text, style: TextStyle(color: error ? colour : const Color(0xFF0B5A54)))),
      ]),
    );
  }
}

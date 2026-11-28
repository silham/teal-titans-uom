import 'package:flutter/foundation.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import 'tokens.dart';

const _package = 'packages/pharmalens_flutter';

/// Body text (web: `--font-sans`) and headings (web: `--font-display`).
const bodyFont = '$_package/Inter';
const displayFont = '$_package/Poppins';

/// Sinhala and Tamil are bundled so they look the same on every phone.
const scriptFallback = ['$_package/NotoSansSinhala', '$_package/NotoSansTamil'];

/// Shows the bundled fonts' licences on the "Licences" page. Call once at start-up.
void registerFontLicences() {
  LicenseRegistry.addLicense(() async* {
    for (final (font, file) in const [
      ('Inter', 'OFL-Inter.txt'),
      ('Poppins', 'OFL-Poppins.txt'),
      ('Noto Sans Sinhala', 'OFL-NotoSinhala.txt'),
      ('Noto Sans Tamil', 'OFL-NotoTamil.txt'),
    ]) {
      yield LicenseEntryWithLineBreaks([font], await rootBundle.loadString('$_package/licenses/$file'));
    }
  });
}

TextTheme _textTheme(PharmaColors c) {
  TextStyle body(double size, [FontWeight weight = FontWeight.w400, double height = 1.45]) => TextStyle(
      fontFamily: bodyFont, fontFamilyFallback: scriptFallback, fontSize: size, fontWeight: weight, height: height,
      color: c.text, letterSpacing: 0);
  TextStyle display(double size, [double height = 1.3]) =>
      body(size, FontWeight.w600, height).copyWith(fontFamily: displayFont);
  return TextTheme(
    displayLarge: display(44, 1.2), displayMedium: display(36, 1.2), displaySmall: display(30, 1.2),
    headlineLarge: display(28), headlineMedium: display(24), headlineSmall: display(21),
    titleLarge: display(19), titleMedium: body(16, FontWeight.w600), titleSmall: body(14, FontWeight.w600),
    bodyLarge: body(16), bodyMedium: body(14.5), bodySmall: body(13).copyWith(color: c.muted),
    labelLarge: body(14.5, FontWeight.w600), labelMedium: body(12.5, FontWeight.w600), labelSmall: body(11.5, FontWeight.w600),
  );
}

/// The shared look of both apps, matching the web app. Pass [Brightness.dark] for the dark theme.
ThemeData pharmaLensTheme({Brightness brightness = Brightness.light}) {
  final dark = brightness == Brightness.dark;
  final c = dark ? PharmaColors.dark : PharmaColors.light;
  final text = _textTheme(c);
  final scheme = ColorScheme.fromSeed(seedColor: PharmaColors.light.brand, brightness: brightness).copyWith(
    primary: c.brand, onPrimary: c.onBrand, primaryContainer: c.brandSoft, onPrimaryContainer: c.onBrandSoft,
    secondary: c.brand, onSecondary: c.onBrand, secondaryContainer: c.brandSoft, onSecondaryContainer: c.onBrandSoft,
    surface: c.surface, onSurface: c.text, onSurfaceVariant: c.muted, outline: c.lineStrong, outlineVariant: c.line,
    error: c.contra, onError: dark ? c.contraSoft : Colors.white, errorContainer: c.contraSoft,
    onErrorContainer: c.contra, surfaceContainerLowest: c.surface, surfaceContainerLow: c.surface,
    surfaceContainer: c.surface, surfaceContainerHigh: c.surface2, surfaceContainerHighest: c.surface2,
    surfaceTint: Colors.transparent,
  );

  const small = BorderRadius.all(Radius.circular(Radii.small));
  OutlineInputBorder input(Color colour, [double width = 1]) =>
      OutlineInputBorder(borderRadius: small, borderSide: BorderSide(color: colour, width: width));
  // A visible ring for keyboard and switch-access users.
  WidgetStateProperty<BorderSide?> ring(BorderSide? rest) => WidgetStateProperty.resolveWith(
      (states) => states.contains(WidgetState.focused) ? BorderSide(color: c.text, width: 2) : rest);
  const buttonSize = Size(64, 48);
  const buttonPadding = EdgeInsets.symmetric(horizontal: Space.xl, vertical: Space.md);

  return ThemeData(
    useMaterial3: true,
    brightness: brightness,
    colorScheme: scheme,
    extensions: [c],
    textTheme: text,
    fontFamily: bodyFont,
    fontFamilyFallback: scriptFallback,
    scaffoldBackgroundColor: c.bg,
    materialTapTargetSize: MaterialTapTargetSize.padded,
    appBarTheme: AppBarTheme(
      backgroundColor: c.surface, foregroundColor: c.text, surfaceTintColor: Colors.transparent,
      centerTitle: false, elevation: 0, scrolledUnderElevation: 0,
      shape: Border(bottom: BorderSide(color: c.line)), titleTextStyle: text.titleLarge,
    ),
    cardTheme: CardThemeData(
      color: c.surface, surfaceTintColor: Colors.transparent, elevation: 0,
      margin: const EdgeInsets.symmetric(horizontal: Space.lg, vertical: 6),
      clipBehavior: Clip.antiAlias,
      shape: RoundedRectangleBorder(
          borderRadius: const BorderRadius.all(Radius.circular(Radii.card)), side: BorderSide(color: c.line)),
    ),
    filledButtonTheme: FilledButtonThemeData(
      style: FilledButton.styleFrom(
              minimumSize: buttonSize, padding: buttonPadding, shape: const StadiumBorder(), textStyle: text.labelLarge)
          .copyWith(side: ring(null)),
    ),
    outlinedButtonTheme: OutlinedButtonThemeData(
      style: OutlinedButton.styleFrom(
              minimumSize: buttonSize, padding: buttonPadding, shape: const StadiumBorder(), textStyle: text.labelLarge,
              foregroundColor: c.text, backgroundColor: c.surface)
          .copyWith(side: ring(BorderSide(color: c.lineStrong))),
    ),
    textButtonTheme: TextButtonThemeData(
      style: TextButton.styleFrom(
              minimumSize: const Size(48, 48), shape: const StadiumBorder(), textStyle: text.labelLarge,
              foregroundColor: dark ? c.brand : c.onBrandSoft)
          .copyWith(side: ring(null)),
    ),
    floatingActionButtonTheme: FloatingActionButtonThemeData(
      backgroundColor: c.brand, foregroundColor: c.onBrand, shape: const StadiumBorder(),
      extendedTextStyle: text.labelLarge,
    ),
    inputDecorationTheme: InputDecorationTheme(
      filled: true, fillColor: c.surface,
      contentPadding: const EdgeInsets.symmetric(horizontal: Space.lg, vertical: 14),
      border: input(c.lineStrong), enabledBorder: input(c.lineStrong), focusedBorder: input(c.brand, 2),
      errorBorder: input(c.contra), focusedErrorBorder: input(c.contra, 2),
      errorMaxLines: 3, helperMaxLines: 3,
    ),
    chipTheme: ChipThemeData(
      backgroundColor: c.surface2, selectedColor: c.brandSoft, side: BorderSide(color: c.line),
      shape: const StadiumBorder(), labelStyle: text.labelMedium, checkmarkColor: c.onBrandSoft,
    ),
    navigationBarTheme: NavigationBarThemeData(
      backgroundColor: c.surface, surfaceTintColor: Colors.transparent, indicatorColor: c.brandSoft, elevation: 0,
      labelTextStyle: WidgetStateProperty.resolveWith((states) => text.labelSmall!.copyWith(
          overflow: TextOverflow.ellipsis,
          color: states.contains(WidgetState.selected) ? c.text : c.muted)),
      iconTheme: WidgetStateProperty.resolveWith(
          (states) => IconThemeData(color: states.contains(WidgetState.selected) ? c.onBrandSoft : c.muted)),
    ),
    dividerTheme: DividerThemeData(color: c.line, space: 1, thickness: 1),
    dialogTheme: DialogThemeData(
      backgroundColor: c.surface, surfaceTintColor: Colors.transparent, titleTextStyle: text.titleLarge,
      shape: const RoundedRectangleBorder(borderRadius: BorderRadius.all(Radius.circular(Radii.card))),
    ),
    bottomSheetTheme: BottomSheetThemeData(
      backgroundColor: c.surface, surfaceTintColor: Colors.transparent, showDragHandle: true,
      shape: const RoundedRectangleBorder(borderRadius: BorderRadius.vertical(top: Radius.circular(24))),
    ),
    snackBarTheme: const SnackBarThemeData(
      behavior: SnackBarBehavior.floating, shape: RoundedRectangleBorder(borderRadius: small),
    ),
    progressIndicatorTheme: ProgressIndicatorThemeData(color: c.brand, linearTrackColor: c.brandSoft),
  );
}

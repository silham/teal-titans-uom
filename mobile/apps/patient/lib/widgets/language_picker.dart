import 'package:flutter/material.dart';
import 'package:pharmalens_flutter/pharmalens_flutter.dart';

import '../app_state.dart';
import '../l10n.dart';

/// Each language is named in its own script, so it can be found whatever the app is showing.
const languageNames = {'en': 'English', 'si': 'සිංහල', 'ta': 'தமிழ்'};

/// Chooses the app's language, and says when the one shown is still a draft translation.
class LanguagePicker extends StatelessWidget {
  const LanguagePicker({super.key, this.centred = false});
  final bool centred;

  @override
  Widget build(BuildContext context) {
    final state = AppScope.of(context);
    final current = Localizations.localeOf(context).languageCode;
    return Column(
      crossAxisAlignment: centred ? CrossAxisAlignment.center : CrossAxisAlignment.start,
      children: [
        Wrap(spacing: Space.sm, alignment: centred ? WrapAlignment.center : WrapAlignment.start, children: [
          for (final MapEntry(key: code, value: name) in languageNames.entries)
            ChoiceChip(
              label: Text(name, locale: Locale(code)),
              selected: current == code,
              onSelected: (_) => state.chooseLanguage(code),
            ),
        ]),
        if (current != 'en') ...[
          const SizedBox(height: Space.sm),
          Notice(context.l10n.translationInReview, warning: true),
        ],
      ],
    );
  }
}

import 'package:flutter/material.dart';
import 'package:pharmalens_api/pharmalens_api.dart';
import 'package:pharmalens_flutter/pharmalens_flutter.dart';

import '../app_state.dart';
import '../l10n.dart';

/// What to tell the patient about [error], in their language. The API's own messages are passed on.
String errorText(BuildContext context, Object error) {
  final l = context.l10n;
  if (error is NotPatientException) return l.errorNotPatient;
  if (error is SignedOutException) return l.errorSessionEnded;
  return friendlyError(error, offline: l.errorOffline, generic: l.errorGeneric);
}

void showMessage(ScaffoldMessengerState messenger, String text) =>
    (messenger..hideCurrentSnackBar()).showSnackBar(SnackBar(content: Text(text)));

void showError(BuildContext context, Object error) =>
    showMessage(ScaffoldMessenger.of(context), errorText(context, error));

/// A button label that becomes a spinner and a word while its action runs.
class BusyLabel extends StatelessWidget {
  const BusyLabel({super.key, required this.busy, required this.label, required this.busyLabel});
  final bool busy;
  final String label, busyLabel;

  @override
  Widget build(BuildContext context) {
    if (!busy) return Text(label);
    return Row(mainAxisSize: MainAxisSize.min, children: [
      const SizedBox.square(dimension: 16, child: CircularProgressIndicator(strokeWidth: 2)),
      const SizedBox(width: Space.sm),
      Flexible(child: Text(busyLabel)),
    ]);
  }
}

/// True when the patient has large text: lay things out in a column instead of side by side.
bool largeText(BuildContext context) => MediaQuery.textScalerOf(context).scale(10) > 13;

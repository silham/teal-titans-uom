import 'package:flutter/material.dart';
import 'package:pharmalens_api/pharmalens_api.dart';
import 'package:pharmalens_flutter/pharmalens_flutter.dart';

import '../l10n.dart';
import '../labels.dart';

IconData _icon(String action) => switch (action) {
      'patient.read' => Icons.visibility_outlined,
      'patient.read_refused' || 'consent.code_rejected' => Icons.gpp_maybe_outlined,
      'patient.admin_opened' => Icons.admin_panel_settings_outlined,
      'consent.granted' => Icons.check_circle_outline,
      'consent.denied' || 'consent.revoked' || 'consent.cancelled' => Icons.block,
      'consent.requested' => Icons.help_outline,
      'dispense.recorded' => Icons.medication_outlined,
      _ when action.startsWith('erx.') => Icons.receipt_long_outlined,
      _ => Icons.edit_note,
    };

/// One line of the access history: what happened, who did it, and when.
class ActivityTile extends StatelessWidget {
  const ActivityTile(this.entry, {super.key, this.showDay = false});
  final AccessLogEntry entry;

  /// Include the date; leave it out under a day heading.
  final bool showDay;

  @override
  Widget build(BuildContext context) {
    final l = context.l10n;
    final c = context.colors;
    final refused = entry.action == 'patient.read_refused' || entry.action == 'consent.code_rejected';
    final who = [entry.organisationName ?? (entry.actorRole == 'admin' ? l.appTitle : null), entry.actorName]
        .whereType<String>()
        .join(' · ');
    return ListTile(
      leading: Icon(_icon(entry.action), color: refused ? c.warn : c.muted),
      title: Text(actionLabel(l, entry.action)),
      subtitle: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        if (who.isNotEmpty) Text(who),
        Text(showDay ? formatTime(l, entry.at) : formatClock(l, entry.at)),
        if (entry.action == 'patient.admin_opened' && entry.note != null) Text(l.adminReason(entry.note!)),
      ]),
    );
  }
}

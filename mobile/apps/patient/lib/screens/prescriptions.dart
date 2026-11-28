import 'package:flutter/material.dart';
import 'package:pharmalens_api/pharmalens_api.dart';
import 'package:pharmalens_flutter/pharmalens_flutter.dart';

import '../app_state.dart';
import '../l10n.dart';
import '../labels.dart';
import '../widgets/code_display.dart';
import '../widgets/loader.dart';

/// E-prescriptions doctors wrote for the patient. One that is ready to fill opens a one-time code to show at
/// any pharmacy that uses PharmaLens.
class PrescriptionsScreen extends StatelessWidget {
  const PrescriptionsScreen({super.key});

  @override
  Widget build(BuildContext context) {
    final state = AppScope.of(context);
    final l = context.l10n;
    return Scaffold(
      appBar: AppBar(title: Text(l.prescriptionsTitle)),
      body: Loader<List<PatientEPrescription>>(
        load: state.client.prescriptions,
        // Prescriptions are written, filled and cancelled elsewhere: look again each time the tab opens.
        reloadOn: (state.revision, state.opened(AppTab.prescriptions)),
        builder: (context, prescriptions, reload) => ListView(
          physics: const AlwaysScrollableScrollPhysics(),
          padding: const EdgeInsets.symmetric(vertical: Space.sm),
          children: [
            if (prescriptions.isEmpty)
              EmptyState(
                  icon: Icons.receipt_long_outlined, title: l.prescriptionsEmptyTitle, body: l.prescriptionsEmptyBody),
            for (final erx in prescriptions) _PrescriptionCard(erx: erx, onChanged: reload),
          ],
        ),
      ),
    );
  }
}

class _PrescriptionCard extends StatelessWidget {
  const _PrescriptionCard({required this.erx, required this.onChanged});
  final PatientEPrescription erx;
  final Future<void> Function() onChanged;

  String _status(AppLocalizations l) {
    switch (erx.state) {
      case EPrescriptionState.issued:
        return l.erxFillUntil(formatTime(l, erx.expiresAt));
      case EPrescriptionState.filled:
        final by = erx.filledByName, at = erx.filledAt;
        if (by != null && at != null) return l.erxFilledAtOn(by, formatTime(l, at));
        if (by != null) return l.erxFilledAt(by);
        return at != null ? l.erxFilledOn(formatTime(l, at)) : l.erxFilledPlain;
      case EPrescriptionState.cancelled:
        final reason = erx.cancelReason;
        return reason != null ? l.erxCancelledReason(reason) : l.erxCancelledByDoctor;
      case EPrescriptionState.expired:
        return l.erxExpiredAt(formatTime(l, erx.expiresAt));
    }
  }

  @override
  Widget build(BuildContext context) {
    final l = context.l10n;
    final text = Theme.of(context).textTheme;
    final ready = erx.state == EPrescriptionState.issued;
    final (label, icon, tone) = switch (erx.state) {
      EPrescriptionState.issued => (l.erxReady, Icons.check_circle_outline, StatusTone.ok),
      EPrescriptionState.filled => (l.erxFilled, Icons.done_all, StatusTone.brand),
      EPrescriptionState.cancelled => (l.erxCancelled, Icons.cancel_outlined, StatusTone.danger),
      EPrescriptionState.expired => (l.erxExpired, Icons.schedule, StatusTone.neutral),
    };
    return Card(
      child: Padding(
        padding: const EdgeInsets.all(Space.lg),
        child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          Text(erx.doctorName, style: text.titleMedium),
          Text(l.erxIssuedBy(erx.clinicName, formatTime(l, erx.issuedAt)), style: text.bodySmall),
          const SizedBox(height: Space.sm),
          Align(alignment: AlignmentDirectional.centerStart, child: StatusChip(label, icon: icon, tone: tone)),
          const SizedBox(height: Space.md),
          for (final line in erx.items)
            Padding(
              padding: const EdgeInsets.only(bottom: Space.sm),
              child: MergeSemantics(
                child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                  Text(line.title, style: text.titleSmall),
                  if (directions(l, line).isNotEmpty) Text(directions(l, line)),
                ]),
              ),
            ),
          if (erx.note != null) ...[
            Text(l.erxNote(erx.note!), style: text.bodySmall),
            const SizedBox(height: Space.sm),
          ],
          const Divider(),
          const SizedBox(height: Space.sm),
          Text(_status(l), style: text.bodySmall),
          if (ready) ...[
            const SizedBox(height: Space.md),
            FilledButton.icon(
              key: Key('show-${erx.id}'),
              icon: const Icon(Icons.qr_code_2),
              label: Text(l.erxShow),
              onPressed: () async {
                await Navigator.of(context)
                    .push(MaterialPageRoute<void>(builder: (_) => PrescriptionCodeScreen(erx: erx)));
                await onChanged();
              },
            ),
          ],
        ]),
      ),
    );
  }
}

/// The code for one prescription. It works once, for a few minutes. Using it lets the pharmacy fill the
/// prescription; the pharmacy asks separately to see the record, and that request appears in the app.
class PrescriptionCodeScreen extends StatelessWidget {
  const PrescriptionCodeScreen({super.key, required this.erx});
  final PatientEPrescription erx;

  @override
  Widget build(BuildContext context) {
    final l = context.l10n;
    return CodeDisplayScreen(
      title: l.erxShow,
      heading: l.codePrescriptionHeading(erx.doctorName),
      body: l.codePrescriptionBody,
      qrKey: const Key('erx-qr'),
      qrLabel: l.codePrescriptionQrLabel,
      create: (client) async {
        final code = await client.prescriptionCode(erx.id);
        return OneTimeCode(qr: code.qr, display: code.display, expiresAt: code.expiresAt);
      },
    );
  }
}

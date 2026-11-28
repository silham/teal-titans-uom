import 'package:flutter/material.dart';
import 'package:pharmalens_api/pharmalens_api.dart';
import 'package:pharmalens_flutter/pharmalens_flutter.dart';

import '../app_state.dart';
import '../l10n.dart';
import '../labels.dart';
import 'feedback.dart';

/// A pharmacy or clinic asking to see the record, waiting for the patient's answer.
class RequestCard extends StatefulWidget {
  const RequestCard({super.key, required this.request});
  final PendingRequest request;
  @override
  State<RequestCard> createState() => _RequestCardState();
}

class _RequestCardState extends State<RequestCard> {
  late final Set<String> _share = widget.request.scope.toSet();
  bool _busy = false;

  Future<void> _answer(bool allow) async {
    final state = AppScope.read(context);
    final messenger = ScaffoldMessenger.of(context);
    final l = context.l10n;
    final organisation = widget.request.organisationName;
    setState(() => _busy = true);
    try {
      if (allow) {
        // Share only what is ticked, in the order it was asked for.
        await state.client.approve(widget.request.requestId,
            scope: widget.request.scope.where(_share.contains).toList());
      } else {
        await state.client.deny(widget.request.requestId);
      }
      showMessage(messenger, allow ? l.requestAllowed(organisation) : l.requestDeclined(organisation));
      await state.refreshPending();
      state.changed();
    } on SignedOutException {
      state.signedOutByServer();
    } catch (e) {
      if (mounted) showError(context, e);
    }
    if (mounted) setState(() => _busy = false);
  }

  @override
  Widget build(BuildContext context) {
    final r = widget.request;
    final l = context.l10n;
    final c = context.colors;
    final text = Theme.of(context).textTheme;
    final allow = FilledButton(onPressed: _busy || _share.isEmpty ? null : () => _answer(true), child: Text(l.allow));
    final decline = OutlinedButton(onPressed: _busy ? null : () => _answer(false), child: Text(l.decline));
    return Card(
      shape: RoundedRectangleBorder(
          borderRadius: BorderRadius.circular(Radii.card), side: BorderSide(color: c.brand, width: 1.5)),
      child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        SizedBox(height: 5, child: _busy ? const LinearProgressIndicator(minHeight: 5) : ColoredBox(color: c.brand)),
        Padding(
          padding: const EdgeInsets.all(Space.lg),
          child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            Semantics(header: true, child: Text(l.requestTitle(r.organisationName), style: text.titleLarge)),
            const SizedBox(height: Space.xs),
            Text(l.requestDetail(r.requesterName, purposeText(l, r.purpose), hoursLabel(l, r.durationHours),
                formatTime(l, r.createdAt))),
            const SizedBox(height: Space.md),
            Text(l.requestWhatToShare, style: text.labelLarge),
            for (final scope in r.scope)
              CheckboxListTile(
                contentPadding: EdgeInsets.zero, controlAffinity: ListTileControlAffinity.leading,
                value: _share.contains(scope), title: Text(scopeLabel(l, scope)),
                onChanged: _busy ? null : (on) => setState(() => on == true ? _share.add(scope) : _share.remove(scope)),
              ),
            const SizedBox(height: Space.xs),
            Notice(l.requestWarning(r.organisationName), icon: Icons.verified_user_outlined),
            const SizedBox(height: Space.md),
            if (largeText(context)) ...[
              allow, const SizedBox(height: Space.sm), decline,
            ] else
              Row(children: [Expanded(child: allow), const SizedBox(width: Space.md), Expanded(child: decline)]),
          ]),
        ),
      ]),
    );
  }
}

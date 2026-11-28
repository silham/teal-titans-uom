import 'package:flutter/material.dart';
import 'package:pharmalens_api/pharmalens_api.dart';

import '../app_state.dart';
import '../labels.dart';
import 'package:pharmalens_flutter/pharmalens_flutter.dart';
import 'home.dart';
import 'share_code.dart';

/// Pharmacies and clinics asking to see the record, waiting for the patient's answer.
class RequestsScreen extends StatelessWidget {
  const RequestsScreen({super.key});

  @override
  Widget build(BuildContext context) {
    final state = AppScope.of(context);
    return Scaffold(
      appBar: AppBar(title: const Text('Requests')),
      body: RefreshIndicator(
        onRefresh: state.refreshPending,
        child: ListView(padding: const EdgeInsets.symmetric(vertical: 8), children: [
          Padding(
            padding: const EdgeInsets.fromLTRB(16, 4, 16, 4),
            child: OutlinedButton.icon(
              icon: const Icon(Icons.qr_code_2),
              onPressed: () => Navigator.of(context).push(MaterialPageRoute<void>(builder: (_) => const ShareCodeScreen())),
              label: const Text('Show my code at the pharmacy'),
            ),
          ),
          if (state.pending.isEmpty)
            const Padding(
              padding: EdgeInsets.all(24),
              child: Text('No requests. When a pharmacy or clinic asks to see your record, it appears here for you '
                  'to allow or decline. They can also ask you for the code sent to your email.'),
            ),
          for (final request in state.pending) _RequestCard(key: ValueKey(request.requestId), request: request),
        ]),
      ),
    );
  }
}

class _RequestCard extends StatefulWidget {
  const _RequestCard({super.key, required this.request});
  final PendingRequest request;
  @override
  State<_RequestCard> createState() => _RequestCardState();
}

class _RequestCardState extends State<_RequestCard> {
  late final Set<String> _share = widget.request.scope.toSet();
  bool _busy = false;

  Future<void> _answer(bool allow) async {
    final state = AppScope.read(context);
    setState(() => _busy = true);
    try {
      if (allow) {
        // Share only what is ticked, in the order it was asked for.
        await state.client.approve(widget.request.requestId,
            scope: widget.request.scope.where(_share.contains).toList());
      } else {
        await state.client.deny(widget.request.requestId);
      }
      if (!mounted) return;
      (ScaffoldMessenger.of(context)..hideCurrentSnackBar()).showSnackBar(SnackBar(
          content: Text(allow ? '${widget.request.organisationName} can now see what you chose. You can stop this under Access.'
              : 'Declined. ${widget.request.organisationName} cannot see your record.')));
      await state.refreshPending();
      state.changed();
    } on SignedOutException {
      state.signedOutByServer();
    } catch (e) {
      if (mounted) await showError(context, e);
    }
    if (mounted) setState(() => _busy = false);
  }

  @override
  Widget build(BuildContext context) {
    final r = widget.request;
    final text = Theme.of(context).textTheme;
    return Card(
      shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(12), side: BorderSide(color: context.colors.brand, width: 1.5)),
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Text('${r.organisationName} is asking to see your record', style: text.titleMedium?.copyWith(fontWeight: FontWeight.w700)),
          const SizedBox(height: 4),
          Text('${r.requesterName}, for ${purposeLabel(r.purpose)}, for ${hoursLabel(r.durationHours)}. '
              'Asked ${formatTime(r.createdAt)}.', style: text.bodyMedium),
          const SizedBox(height: 12),
          Text('What to share', style: text.labelLarge),
          for (final scope in r.scope)
            CheckboxListTile(
              dense: true, contentPadding: EdgeInsets.zero, controlAffinity: ListTileControlAffinity.leading,
              value: _share.contains(scope), title: Text(scopeLabel[scope] ?? scope),
              onChanged: _busy ? null : (on) => setState(() => on == true ? _share.add(scope) : _share.remove(scope)),
            ),
          const SizedBox(height: 4),
          Notice('Only allow this if you are at ${r.organisationName} now, or expect it.', icon: Icons.verified_user_outlined),
          const SizedBox(height: 12),
          Row(children: [
            Expanded(child: FilledButton(onPressed: _busy || _share.isEmpty ? null : () => _answer(true), child: const Text('Allow'))),
            const SizedBox(width: 12),
            Expanded(child: OutlinedButton(onPressed: _busy ? null : () => _answer(false), child: const Text('Decline'))),
          ]),
        ]),
      ),
    );
  }
}

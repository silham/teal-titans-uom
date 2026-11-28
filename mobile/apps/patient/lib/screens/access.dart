import 'package:flutter/material.dart';
import 'package:pharmalens_api/pharmalens_api.dart';
import 'package:pharmalens_flutter/pharmalens_flutter.dart';

import '../app_state.dart';
import '../l10n.dart';
import '../labels.dart';
import '../widgets/activity_tile.dart';
import '../widgets/feedback.dart';
import '../widgets/loader.dart';

/// Who can see the record (with a way to stop it) and everything that happened to it.
class AccessScreen extends StatelessWidget {
  const AccessScreen({super.key});

  @override
  Widget build(BuildContext context) {
    final state = AppScope.of(context);
    final l = context.l10n;
    return Scaffold(
      appBar: AppBar(title: Text(l.accessTitle)),
      body: Loader<(List<Grant>, List<AccessLogEntry>)>(
        reloadOn: (state.revision, state.opened(AppTab.access)),
        load: () async => (await state.client.grants(), await state.client.accessLog()),
        builder: (context, data, reload) {
          final (grants, log) = data;
          final live = grants.where((g) => g.live).toList();
          final ended = grants.where((g) => !g.live).toList();
          // The history under a heading for each day, in the order the API sends it.
          final days = <String, List<AccessLogEntry>>{};
          for (final e in log) {
            days.putIfAbsent(formatDay(l, e.at), () => []).add(e);
          }
          return ListView(
            physics: const AlwaysScrollableScrollPhysics(),
            padding: const EdgeInsets.only(bottom: Space.xl),
            children: [
              SectionHeading(l.accessWho),
              if (live.isEmpty)
                EmptyState(icon: Icons.shield_outlined, title: l.accessNobody, body: l.accessNobodyBody),
              for (final g in live) _GrantCard(key: ValueKey(g.grantId), grant: g),
              if (ended.isNotEmpty)
                Card(
                  child: ExpansionTile(
                    leading: const Icon(Icons.history),
                    title: Text(l.accessEnded(ended.length)),
                    shape: const Border(), collapsedShape: const Border(),
                    children: [
                      for (final g in ended)
                        ListTile(
                          title: Text(g.organisationName),
                          subtitle: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                            Text(g.scope.map((s) => scopeLabel(l, s)).join(', ')),
                            Text(g.revokedAt != null
                                ? l.accessStoppedAt(formatTime(l, g.revokedAt!))
                                : l.accessEndedAt(formatTime(l, g.expiresAt))),
                          ]),
                        ),
                    ],
                  ),
                ),
              SectionHeading(l.history),
              if (log.isEmpty) EmptyState(icon: Icons.history, title: l.nothingYet),
              for (final MapEntry(key: day, value: entries) in days.entries) ...[
                Padding(
                  padding: const EdgeInsets.fromLTRB(Space.xl, Space.sm, Space.lg, 0),
                  child: Text(day, style: Theme.of(context).textTheme.bodySmall),
                ),
                Card(child: Column(children: [for (final e in entries) ActivityTile(e)])),
              ],
            ],
          );
        },
      ),
    );
  }
}

class _GrantCard extends StatefulWidget {
  const _GrantCard({super.key, required this.grant});
  final Grant grant;
  @override
  State<_GrantCard> createState() => _GrantCardState();
}

class _GrantCardState extends State<_GrantCard> {
  bool _busy = false;

  Future<void> _stop() async {
    final l = context.l10n;
    final organisation = widget.grant.organisationName;
    final confirmed = await showDialog<bool>(
      context: context,
      builder: (context) => AlertDialog(
        scrollable: true,
        title: Text(l.stopTitle(organisation)),
        content: Text(l.stopBody),
        actions: [
          TextButton(onPressed: () => Navigator.pop(context, false), child: Text(l.cancel)),
          FilledButton(onPressed: () => Navigator.pop(context, true), child: Text(l.stopAccess)),
        ],
      ),
    );
    if (confirmed != true || !mounted) return;
    final state = AppScope.read(context);
    final messenger = ScaffoldMessenger.of(context);
    setState(() => _busy = true);
    try {
      await state.client.revokeGrant(widget.grant.grantId);
      showMessage(messenger, l.stopDone(organisation));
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
    final l = context.l10n;
    final c = context.colors;
    final text = Theme.of(context).textTheme;
    final grant = widget.grant;
    return Card(
      child: Padding(
        padding: const EdgeInsets.all(Space.lg),
        child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          Text(grant.organisationName, style: text.titleMedium),
          const SizedBox(height: Space.sm),
          Wrap(spacing: Space.sm, runSpacing: Space.sm, children: [
            StatusChip(purposeTitle(l, grant.purpose), icon: Icons.visibility_outlined, tone: StatusTone.brand),
            for (final s in grant.scope) StatusChip(scopeLabel(l, s)),
          ]),
          const SizedBox(height: Space.sm),
          Text(l.accessUntil(formatTime(l, grant.expiresAt)), style: text.bodySmall),
          const SizedBox(height: Space.md),
          OutlinedButton.icon(
            style: OutlinedButton.styleFrom(foregroundColor: c.contra),
            onPressed: _busy ? null : _stop,
            icon: const Icon(Icons.block, size: 18),
            label: BusyLabel(busy: _busy, label: l.stopAccess, busyLabel: l.stopping),
          ),
        ]),
      ),
    );
  }
}

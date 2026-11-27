import 'package:flutter/material.dart';
import 'package:pharmalens_api/pharmalens_api.dart';

import '../app_state.dart';
import '../labels.dart';
import 'home.dart';

/// Who can see the record (with a way to stop it) and everything that happened to it.
class AccessScreen extends StatelessWidget {
  const AccessScreen({super.key});

  @override
  Widget build(BuildContext context) {
    final state = AppScope.of(context);
    return Scaffold(
      appBar: AppBar(title: const Text('Access')),
      body: Loader<(List<Grant>, List<AccessLogEntry>)>(
        reloadOn: state.revision,
        load: () async => (await state.client.grants(), await state.client.accessLog()),
        builder: (context, data, reload) {
          final (grants, log) = data;
          final live = grants.where((g) => g.live).toList();
          final ended = grants.where((g) => !g.live).toList();
          final text = Theme.of(context).textTheme;
          return ListView(padding: const EdgeInsets.only(bottom: 24), children: [
            Padding(padding: const EdgeInsets.fromLTRB(16, 12, 16, 4), child: Text('Who can see your record', style: text.titleMedium)),
            if (live.isEmpty) const Padding(padding: EdgeInsets.fromLTRB(16, 4, 16, 8), child: Text('Nobody at the moment.')),
            for (final g in live) _GrantCard(grant: g),
            if (ended.isNotEmpty)
              Card(
                child: ExpansionTile(
                  title: Text('Ended access (${ended.length})'),
                  shape: const Border(), collapsedShape: const Border(),
                  children: [
                    for (final g in ended)
                      ListTile(
                        title: Text(g.organisationName),
                        subtitle: Text('${g.scope.map((s) => scopeLabel[s] ?? s).join(', ')} · '
                            '${g.revokedAt != null ? 'stopped ${formatTime(g.revokedAt!)}' : 'ended ${formatTime(g.expiresAt)}'}'),
                      ),
                  ],
                ),
              ),
            Padding(padding: const EdgeInsets.fromLTRB(16, 16, 16, 4), child: Text('History', style: text.titleMedium)),
            if (log.isEmpty) const Padding(padding: EdgeInsets.fromLTRB(16, 4, 16, 8), child: Text('Nothing yet.')),
            Card(
              child: Column(children: [
                for (final e in log)
                  ListTile(
                    dense: true,
                    title: Text(actionLabel[e.action] ?? e.action),
                    subtitle: Text([
                      e.organisationName ?? (e.actorRole == 'admin' ? 'PharmaLens' : null),
                      e.actorName,
                      formatTime(e.at),
                      if (e.action == 'patient.admin_opened' && e.note != null) 'Reason: ${e.note}',
                    ].whereType<String>().join(' · ')),
                  ),
              ]),
            ),
          ]);
        },
      ),
    );
  }
}

class _GrantCard extends StatelessWidget {
  const _GrantCard({required this.grant});
  final Grant grant;

  Future<void> _stop(BuildContext context) async {
    final confirmed = await showDialog<bool>(
      context: context,
      builder: (context) => AlertDialog(
        title: Text('Stop ${grant.organisationName} seeing your record?'),
        content: const Text('They will not be able to open it again unless you give consent again. What they already '
            'used for a prescription stays with that prescription.'),
        actions: [
          TextButton(onPressed: () => Navigator.pop(context, false), child: const Text('Cancel')),
          FilledButton(onPressed: () => Navigator.pop(context, true), child: const Text('Stop access')),
        ],
      ),
    );
    if (confirmed != true || !context.mounted) return;
    final state = AppScope.read(context);
    try {
      await state.client.revokeGrant(grant.grantId);
      state.changed();
    } catch (e) {
      if (context.mounted) await showError(context, e);
    }
  }

  @override
  Widget build(BuildContext context) {
    return Card(
      child: ListTile(
        contentPadding: const EdgeInsets.fromLTRB(16, 8, 8, 8),
        title: Text(grant.organisationName, style: const TextStyle(fontWeight: FontWeight.w600)),
        subtitle: Text('${grant.purpose == 'dispense' ? 'Dispensing' : 'Consultation'}: '
            '${grant.scope.map((s) => scopeLabel[s] ?? s).join(', ')}\nUntil ${formatTime(grant.expiresAt)}'),
        isThreeLine: true,
        trailing: OutlinedButton(onPressed: () => _stop(context), child: const Text('Stop')),
      ),
    );
  }
}

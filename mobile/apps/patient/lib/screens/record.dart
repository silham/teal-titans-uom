import 'package:flutter/material.dart';
import 'package:pharmalens_api/pharmalens_api.dart';
import 'package:pharmalens_flutter/pharmalens_flutter.dart';

import '../app_state.dart';
import '../l10n.dart';
import '../labels.dart';
import '../widgets/loader.dart';
import 'record_sheets.dart';

/// The patient's record: each entry with who added it, and what they can do about it.
class RecordScreen extends StatelessWidget {
  const RecordScreen({super.key});

  @override
  Widget build(BuildContext context) {
    final state = AppScope.of(context);
    final l = context.l10n;
    return Scaffold(
      appBar: AppBar(title: Text(l.recordTitle)),
      floatingActionButton: FloatingActionButton.extended(
        onPressed: () => showAddEntry(context),
        icon: const Icon(Icons.add),
        label: Text(l.add),
      ),
      body: Loader<Profile>(
        reloadOn: state.revision,
        load: state.client.profile,
        builder: (context, profile, reload) => _RecordView(profile: profile),
      ),
    );
  }
}

class _Section {
  const _Section(this.icon, this.title, this.kind, this.none, this.listed);
  final IconData icon;
  final String Function(AppLocalizations) title;
  final EntryKind kind;
  final EntryKind? none;

  /// The part of the record this section shows: null is "not known", empty is "none recorded".
  final List<Object>? Function(PatientContext) listed;
}

final _sections = [
  _Section(Icons.warning_amber, (l) => l.sectionAllergies, EntryKind.allergy, EntryKind.noKnownAllergies,
      (p) => p.allergies),
  _Section(Icons.medication_outlined, (l) => l.sectionMedicines, EntryKind.medication, EntryKind.noCurrentMedications,
      (p) => p.activeMedications),
  _Section(Icons.monitor_heart_outlined, (l) => l.sectionConditions, EntryKind.condition, null, (p) => p.conditions),
  _Section(Icons.straighten, (l) => l.sectionMeasurements, EntryKind.vital, null, (p) => null),
];

class _RecordView extends StatelessWidget {
  const _RecordView({required this.profile});
  final Profile profile;

  @override
  Widget build(BuildContext context) {
    final l = context.l10n;
    final text = Theme.of(context).textTheme;
    final record = profile.record;
    final current = profile.entries.where((e) => e.current).toList();
    final past = profile.entries.where((e) => !e.current).toList();
    final sex = sexLabel(l, record?.sex);
    return ListView(
      physics: const AlwaysScrollableScrollPhysics(),
      padding: const EdgeInsets.only(top: Space.sm, bottom: 96),
      children: [
        Card(
          child: Padding(
            padding: const EdgeInsets.all(Space.lg),
            child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
              Text(record?.name ?? profile.account.displayName, style: text.headlineSmall),
              if (record?.age != null || sex != null) ...[
                const SizedBox(height: Space.sm),
                Wrap(spacing: Space.sm, runSpacing: Space.sm, children: [
                  if (record?.age != null)
                    StatusChip(l.age(record!.age!), icon: Icons.cake_outlined, tone: StatusTone.brand),
                  if (sex != null) StatusChip(sex, icon: Icons.person_outline, tone: StatusTone.brand),
                ]),
              ],
              const SizedBox(height: Space.md),
              Text(l.recordHelp, style: text.bodySmall),
            ]),
          ),
        ),
        for (final section in _sections) _sectionCard(context, section, record, current),
        if (past.isNotEmpty)
          Card(
            child: ExpansionTile(
              leading: const Icon(Icons.history),
              title: Text(l.earlierEntries(past.length)),
              shape: const Border(), collapsedShape: const Border(),
              children: [for (final e in past) _EntryTile(entry: e, past: true)],
            ),
          ),
        if (profile.dispensed.isNotEmpty)
          SectionCard(icon: Icons.local_pharmacy_outlined, title: l.dispensedTitle, children: [
            for (final (i, d) in profile.dispensed.indexed) ...[
              if (i > 0) const Divider(indent: Space.lg, endIndent: Space.lg),
              ListTile(
                title: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                  for (final item in d.items)
                    Text([
                      item.name, item.strength, item.dose, item.frequency,
                      if (item.duration != null) l.directionDuration(item.duration!),
                    ].whereType<String>().join(' ')),
                ]),
                subtitle: Text('${d.organisationName} · ${formatTime(l, d.createdAt)}'),
              ),
            ],
          ]),
      ],
    );
  }

  Widget _sectionCard(BuildContext context, _Section section, PatientContext? record, List<OwnEntry> current) {
    final l = context.l10n;
    final c = context.colors;
    var items = current.where((e) => e.kind == section.kind).toList();
    if (section.kind == EntryKind.vital) {
      // The latest measurement of each kind counts.
      final latest = <String, OwnEntry>{};
      for (final e in [...items]..sort((a, b) => a.createdAt.compareTo(b.createdAt))) {
        latest['${e.body['measure']}'] = e;
      }
      items = latest.values.toList();
    }
    final none = section.none == null ? null : current.where((e) => e.kind == section.none).firstOrNull;
    final listed = record == null ? null : section.listed(record);
    Widget empty() {
      if (listed != null) return Text(l.noneRecorded);
      // "Not known" is its own state, in its own colour: it must never read as "none".
      final optional = section.kind == EntryKind.vital || section.kind == EntryKind.condition;
      return Container(
        padding: const EdgeInsets.all(Space.md),
        decoration: BoxDecoration(color: c.reviewSoft, borderRadius: BorderRadius.circular(Radii.small)),
        child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Icon(Icons.help_outline, size: 20, color: c.review),
          const SizedBox(width: Space.sm),
          Expanded(
            child: Text(optional ? l.nothingRecordedYet : l.notRecordedAsk,
                style: Theme.of(context).textTheme.titleSmall?.copyWith(color: c.review)),
          ),
        ]),
      );
    }

    return SectionCard(icon: section.icon, title: section.title(l), children: [
      if (items.isNotEmpty)
        for (final e in items) _EntryTile(entry: e)
      else if (none != null)
        _EntryTile(entry: none)
      else
        Padding(padding: const EdgeInsets.fromLTRB(Space.lg, Space.sm, Space.lg, Space.xs), child: empty()),
    ]);
  }
}

class _EntryTile extends StatelessWidget {
  const _EntryTile({required this.entry, this.past = false});
  final OwnEntry entry;
  final bool past;

  @override
  Widget build(BuildContext context) {
    final l = context.l10n;
    final c = context.colors;
    return ListTile(
      title: Text(entryText(l, entry),
          style: past ? TextStyle(decoration: TextDecoration.lineThrough, color: c.muted) : null),
      subtitle: Padding(
        padding: const EdgeInsets.only(top: Space.xs),
        child: Wrap(spacing: 6, runSpacing: 6, children: [
          // Struck through is not enough on its own: say it is past, and why.
          if (past) StatusChip(l.entryPast, icon: Icons.history),
          if (past) StatusChip(pastReason(l, entry)),
          if (entry.disputed) StatusChip(l.disputed, icon: Icons.flag_outlined, tone: StatusTone.warn),
          StatusChip(provenance(l, entry)),
          StatusChip(formatTime(l, entry.createdAt), icon: Icons.schedule),
          if (!past && entry.validUntil != null) StatusChip(l.entryCurrentUntil(formatTime(l, entry.validUntil!))),
          if (past && entry.endReason != null) StatusChip(entry.endReason!, icon: Icons.notes),
        ]),
      ),
      trailing: past ? null : const Icon(Icons.chevron_right),
      onTap: past ? null : () => showEntryActions(context, entry),
    );
  }
}

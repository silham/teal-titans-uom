import 'package:flutter/material.dart';
import 'package:pharmalens_api/pharmalens_api.dart';

import '../app_state.dart';
import '../labels.dart';
import 'package:pharmalens_flutter/pharmalens_flutter.dart';
import 'home.dart';

/// The patient's record: each entry with who added it, and what they can do about it.
class RecordScreen extends StatelessWidget {
  const RecordScreen({super.key});

  @override
  Widget build(BuildContext context) {
    final state = AppScope.of(context);
    return Scaffold(
      appBar: AppBar(title: const Text('My record')),
      floatingActionButton: FloatingActionButton.extended(
        onPressed: () => _addEntry(context),
        icon: const Icon(Icons.add), label: const Text('Add'),
      ),
      body: Loader<Profile>(
        reloadOn: state.revision,
        load: state.client.profile,
        builder: (context, profile, reload) => _RecordView(profile: profile),
      ),
    );
  }

  Future<void> _addEntry(BuildContext context) async {
    final added = await showModalBottomSheet<bool>(
      context: context, isScrollControlled: true, useSafeArea: true, builder: (_) => const AddEntrySheet(),
    );
    if (added == true && context.mounted) AppScope.read(context).changed();
  }
}

class _Section {
  const _Section(this.title, this.kind, this.none, this.listed);
  final String title;
  final EntryKind kind;
  final EntryKind? none;
  final List<Object>? Function(PatientContext) listed;
}

final _sections = [
  _Section('Allergies', EntryKind.allergy, EntryKind.noKnownAllergies, (p) => p.allergies),
  _Section('Current medicines', EntryKind.medication, EntryKind.noCurrentMedications, (p) => p.activeMedications),
  _Section('Conditions', EntryKind.condition, null, (p) => p.conditions),
  _Section('Measurements', EntryKind.vital, null, (p) => null),
];

class _RecordView extends StatelessWidget {
  const _RecordView({required this.profile});
  final Profile profile;

  @override
  Widget build(BuildContext context) {
    final record = profile.record;
    final current = profile.entries.where((e) => e.current).toList();
    final past = profile.entries.where((e) => !e.current).toList();
    final text = Theme.of(context).textTheme;
    return ListView(padding: const EdgeInsets.only(bottom: 96), children: [
      Padding(
        padding: const EdgeInsets.fromLTRB(16, 12, 16, 4),
        child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Text(record?.name ?? profile.account.displayName, style: text.titleLarge?.copyWith(fontWeight: FontWeight.w700)),
          Text([if (record?.age != null) '${record!.age} years', if (record?.sex != null) record!.sex!].join(' · '),
              style: text.bodyMedium),
          const SizedBox(height: 8),
          Text('Each entry shows who added it. Tap one to stop a medicine you no longer take, remove what you added, '
              'or dispute something a pharmacy or doctor added.', style: text.bodySmall),
        ]),
      ),
      for (final section in _sections) _sectionCard(context, section, record, current),
      if (past.isNotEmpty)
        Card(
          child: ExpansionTile(
            title: Text('Earlier entries (${past.length})'),
            shape: const Border(), collapsedShape: const Border(),
            children: [for (final e in past) _EntryTile(entry: e, past: true)],
          ),
        ),
      if (profile.dispensed.isNotEmpty)
        Card(
          child: Padding(
            padding: const EdgeInsets.symmetric(vertical: 8),
            child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
              Padding(padding: const EdgeInsets.fromLTRB(16, 4, 16, 4), child: Text('Medicines dispensed to you', style: text.titleMedium)),
              for (final d in profile.dispensed)
                ListTile(
                  title: Text(d.items.map((i) => [i.name, i.strength, i.dose, i.frequency, if (i.duration != null) 'for ${i.duration}']
                      .whereType<String>().join(' ')).join('; ')),
                  subtitle: Text('${d.organisationName} · ${formatTime(d.createdAt)}'),
                ),
            ]),
          ),
        ),
    ]);
  }

  Widget _sectionCard(BuildContext context, _Section section, PatientContext? record, List<OwnEntry> current) {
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
    Widget empty;
    if (listed == null) {
      empty = Container(
        width: double.infinity, padding: const EdgeInsets.all(10),
        decoration: BoxDecoration(color: context.colors.reviewSoft, borderRadius: BorderRadius.circular(8)),
        child: Text(section.kind == EntryKind.vital || section.kind == EntryKind.condition ? 'Nothing recorded yet'
            : 'Not recorded yet. A pharmacy will ask you at the counter.', style: TextStyle(color: context.colors.review, fontWeight: FontWeight.w600)),
      );
    } else {
      empty = const Text('None recorded');
    }
    return Card(
      child: Padding(
        padding: const EdgeInsets.symmetric(vertical: 8),
        child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Padding(
            padding: const EdgeInsets.fromLTRB(16, 4, 16, 4),
            child: Text(section.title, style: Theme.of(context).textTheme.titleMedium?.copyWith(fontWeight: FontWeight.w700)),
          ),
          if (items.isNotEmpty)
            for (final e in items) _EntryTile(entry: e)
          else if (none != null)
            _EntryTile(entry: none)
          else
            Padding(padding: const EdgeInsets.fromLTRB(16, 4, 16, 8), child: empty),
        ]),
      ),
    );
  }
}

class _EntryTile extends StatelessWidget {
  const _EntryTile({required this.entry, this.past = false});
  final OwnEntry entry;
  final bool past;

  @override
  Widget build(BuildContext context) {
    final sub = <String>[provenance(entry), formatTime(entry.createdAt)];
    if (!past && entry.validUntil != null) sub.add('current until ${formatTime(entry.validUntil!)}');
    if (past) {
      sub.add(entry.status == 'entered_in_error' ? 'marked as entered in error'
          : entry.status == 'ended' ? 'ended${entry.endedByRole == null ? '' : ' by ${entry.endedByRole == 'patient' ? 'you' : 'a ${entry.endedByRole}'}'}'
          : 'course finished');
      if (entry.endReason != null) sub.add(entry.endReason!);
    }
    return ListTile(
      title: Text(entryText(entry), style: past ? const TextStyle(decoration: TextDecoration.lineThrough, color: Colors.black54) : null),
      subtitle: Text(sub.join(' · ')),
      trailing: entry.disputed ? const Chip(label: Text('Disputed'), visualDensity: VisualDensity.compact) : null,
      onTap: past ? null : () => showModalBottomSheet<void>(context: context, useSafeArea: true, builder: (_) => _EntryActions(entry: entry)),
    );
  }
}

/// What the patient can do with one entry: end it (their own, or any medicine) or dispute it.
class _EntryActions extends StatefulWidget {
  const _EntryActions({required this.entry});
  final OwnEntry entry;
  @override
  State<_EntryActions> createState() => _EntryActionsState();
}

class _EntryActionsState extends State<_EntryActions> {
  final _note = TextEditingController();
  bool _busy = false;
  String? _error;

  bool get _canEnd => widget.entry.own || widget.entry.kind == EntryKind.medication;

  Future<void> _run(Future<void> Function(PharmaLensClient client) action, String done) async {
    final state = AppScope.read(context);
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      await action(state.client);
      if (!mounted) return;
      Navigator.of(context).pop();
      (ScaffoldMessenger.of(context)..hideCurrentSnackBar()).showSnackBar(SnackBar(content: Text(done)));
      state.changed();
    } on ApiException catch (e) {
      setState(() => _error = e.message);
    }
    if (mounted) setState(() => _busy = false);
  }

  @override
  Widget build(BuildContext context) {
    final e = widget.entry;
    final text = Theme.of(context).textTheme;
    return Padding(
      padding: EdgeInsets.fromLTRB(20, 20, 20, 20 + MediaQuery.of(context).viewInsets.bottom),
      child: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        Text(entryText(e), style: text.titleLarge),
        const SizedBox(height: 4),
        Text('${provenance(e)} · ${formatTime(e.createdAt)}'),
        if (e.disputed) ...[const SizedBox(height: 8), Notice('You disputed this: “${e.disputeNote ?? ''}”. '
            'It still counts in safety checks until a doctor removes it.')],
        if (_error != null) ...[const SizedBox(height: 8), Notice(_error!, error: true)],
        const SizedBox(height: 16),
        TextField(
          controller: _note, maxLength: 300,
          decoration: InputDecoration(labelText: _canEnd ? 'Note (optional)' : 'What is wrong with it?'),
        ),
        if (_canEnd) ...[
          FilledButton(
            onPressed: _busy ? null : () => _run((c) => c.endEntry(e.entryId, reason: _note.text.trim()), 'Removed from your current record.'),
            child: Text(e.kind == EntryKind.medication ? 'No longer taking' : 'Remove'),
          ),
          if (e.own)
            TextButton(
              onPressed: _busy ? null : () => _run((c) => c.endEntry(e.entryId, reason: _note.text.trim(), enteredInError: true),
                  'Marked as entered by mistake.'),
              child: const Text('I added this by mistake'),
            ),
        ] else if (!e.disputed) ...[
          Text('Someone else added this, so you cannot remove it. Dispute it: the pharmacy or doctor will see your note, '
              'and a doctor can remove the entry.', style: text.bodySmall),
          const SizedBox(height: 8),
          FilledButton(
            onPressed: _busy ? null : () {
              if (_note.text.trim().length < 5) {
                setState(() => _error = 'Say what is wrong with this entry.');
                return;
              }
              _run((c) => c.disputeEntry(e.entryId, _note.text.trim()), 'Disputed. Pharmacies and doctors will see your note.');
            },
            child: const Text('Dispute'),
          ),
        ],
      ]),
    );
  }
}

/// Add an allergy, medicine, condition, measurement or a "none" statement.
class AddEntrySheet extends StatefulWidget {
  const AddEntrySheet({super.key});
  @override
  State<AddEntrySheet> createState() => _AddEntrySheetState();
}

class _AddEntrySheetState extends State<AddEntrySheet> {
  EntryKind _kind = EntryKind.allergy;
  final _a = TextEditingController();
  final _b = TextEditingController();
  final _c = TextEditingController();
  final _d = TextEditingController();
  String _measure = 'weight_kg';
  String? _bloodType;
  String? _error;
  bool _busy = false;

  static const _kindLabel = {
    EntryKind.allergy: 'Allergy', EntryKind.medication: 'Medicine I take', EntryKind.condition: 'Condition',
    EntryKind.vital: 'Measurement', EntryKind.noKnownAllergies: 'I have no known allergies',
    EntryKind.noCurrentMedications: 'I take no medicines',
  };

  Json _body() {
    String? t(TextEditingController c) => c.text.trim().isEmpty ? null : c.text.trim();
    switch (_kind) {
      case EntryKind.allergy:
        return {'substance': t(_a), if (t(_b) != null) 'reaction': t(_b)};
      case EntryKind.medication:
        return {'name': t(_a), if (t(_b) != null) 'strength': t(_b), if (t(_c) != null) 'dose': t(_c), if (t(_d) != null) 'frequency': t(_d)};
      case EntryKind.condition:
        return {'name': t(_a), if (t(_b) != null) 'note': t(_b)};
      case EntryKind.vital:
        return {'measure': _measure, 'value': _measure == 'blood_type' ? _bloodType : double.tryParse(_a.text.trim())};
      default:
        return {};
    }
  }

  Future<void> _submit() async {
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      await AppScope.read(context).client.addEntry(_kind, _body());
      if (mounted) Navigator.of(context).pop(true);
    } on ApiException catch (e) {
      setState(() => _error = e.message);
    }
    if (mounted) setState(() => _busy = false);
  }

  Widget _field(TextEditingController c, String label, {String? hint, TextInputType? type}) => Padding(
        padding: const EdgeInsets.only(top: 12),
        child: TextField(controller: c, keyboardType: type, decoration: InputDecoration(labelText: label, hintText: hint)),
      );

  @override
  Widget build(BuildContext context) {
    return Padding(
      padding: EdgeInsets.fromLTRB(20, 20, 20, 20 + MediaQuery.of(context).viewInsets.bottom),
      child: SingleChildScrollView(
        child: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          Text('Add to my record', style: Theme.of(context).textTheme.titleLarge),
          const SizedBox(height: 4),
          const Text('Pharmacies and clinics you give consent to will see this, marked as added by you.'),
          const SizedBox(height: 12),
          DropdownButtonFormField<EntryKind>(
            initialValue: _kind, decoration: const InputDecoration(labelText: 'What'),
            items: [for (final k in _kindLabel.keys) DropdownMenuItem(value: k, child: Text(_kindLabel[k]!))],
            onChanged: (k) => setState(() => _kind = k ?? _kind),
          ),
          if (_kind == EntryKind.allergy) ...[_field(_a, 'Substance', hint: 'Penicillin'), _field(_b, 'Reaction', hint: 'rash')],
          if (_kind == EntryKind.medication) ...[
            _field(_a, 'Medicine', hint: 'Metformin'), _field(_b, 'Strength', hint: '500 mg'),
            _field(_c, 'Dose', hint: '1 tablet'), _field(_d, 'How often', hint: 'twice a day'),
          ],
          if (_kind == EntryKind.condition) ...[_field(_a, 'Condition', hint: 'Asthma'), _field(_b, 'Note', hint: 'since childhood')],
          if (_kind == EntryKind.vital) ...[
            const SizedBox(height: 12),
            SegmentedButton<String>(
              segments: const [
                ButtonSegment(value: 'weight_kg', label: Text('Weight')),
                ButtonSegment(value: 'height_cm', label: Text('Height')),
                ButtonSegment(value: 'blood_type', label: Text('Blood type')),
              ],
              selected: {_measure},
              onSelectionChanged: (s) => setState(() => _measure = s.first),
            ),
            if (_measure == 'blood_type')
              Padding(
                padding: const EdgeInsets.only(top: 12),
                child: DropdownButtonFormField<String>(
                  initialValue: _bloodType, decoration: const InputDecoration(labelText: 'Blood type'),
                  items: [for (final b in ['A+', 'A-', 'B+', 'B-', 'AB+', 'AB-', 'O+', 'O-']) DropdownMenuItem(value: b, child: Text(b))],
                  onChanged: (b) => setState(() => _bloodType = b),
                ),
              )
            else
              _field(_a, _measure == 'weight_kg' ? 'Weight (kg)' : 'Height (cm)', type: const TextInputType.numberWithOptions(decimal: true)),
          ],
          if (_error != null) ...[const SizedBox(height: 12), Notice(_error!, error: true)],
          const SizedBox(height: 16),
          FilledButton(onPressed: _busy ? null : _submit, child: Text(_busy ? 'Adding…' : 'Add')),
        ]),
      ),
    );
  }
}

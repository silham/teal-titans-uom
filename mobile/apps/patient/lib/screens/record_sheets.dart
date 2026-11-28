import 'package:flutter/material.dart';
import 'package:pharmalens_api/pharmalens_api.dart';
import 'package:pharmalens_flutter/pharmalens_flutter.dart';

import '../app_state.dart';
import '../l10n.dart';
import '../labels.dart';
import '../validators.dart';
import '../widgets/feedback.dart';

Future<void> showAddEntry(BuildContext context) => showModalBottomSheet<void>(
    context: context, isScrollControlled: true, useSafeArea: true, builder: (_) => const AddEntrySheet());

Future<void> showEntryActions(BuildContext context, OwnEntry entry) => showModalBottomSheet<void>(
    context: context, isScrollControlled: true, useSafeArea: true, builder: (_) => _EntryActions(entry: entry));

/// Close the sheet, unless the patient has already swiped it away: popping then would take the screen
/// under it.
void _close(BuildContext context) {
  if (ModalRoute.of(context)?.isCurrent ?? false) Navigator.of(context).pop();
}

/// The sheet's scrolling body, kept above the keyboard.
class _SheetBody extends StatelessWidget {
  const _SheetBody({required this.children});
  final List<Widget> children;

  @override
  Widget build(BuildContext context) => SingleChildScrollView(
        padding: EdgeInsets.fromLTRB(Space.xl, 0, Space.xl, Space.xl + MediaQuery.viewInsetsOf(context).bottom),
        child: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.stretch,
            children: children),
      );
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
  bool _noteMissing = false;
  Object? _error;

  bool get _canEnd => widget.entry.own || widget.entry.kind == EntryKind.medication;

  @override
  void dispose() {
    _note.dispose();
    super.dispose();
  }

  Future<void> _run(Future<void> Function(PharmaLensClient client) action, String done) async {
    final state = AppScope.read(context);
    final messenger = ScaffoldMessenger.of(context);
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      await action(state.client);
      state.changed(); // even if the sheet was closed meanwhile
      showMessage(messenger, done);
      if (mounted) _close(context);
      return;
    } on SignedOutException {
      state.signedOutByServer();
    } catch (e) {
      if (mounted) setState(() => _error = e);
    }
    if (mounted) setState(() => _busy = false);
  }

  @override
  Widget build(BuildContext context) {
    final e = widget.entry;
    final l = context.l10n;
    final text = Theme.of(context).textTheme;
    return _SheetBody(children: [
      Text(entryText(l, e), style: text.titleLarge),
      const SizedBox(height: Space.xs),
      Text('${provenance(l, e)} · ${formatTime(l, e.createdAt)}', style: text.bodySmall),
      if (e.disputed) ...[const SizedBox(height: Space.sm), Notice(l.disputedNotice(e.disputeNote ?? ''), warning: true)],
      if (_error != null) ...[const SizedBox(height: Space.sm), Notice(errorText(context, _error!), error: true)],
      const SizedBox(height: Space.lg),
      if (_canEnd || !e.disputed) ...[
        TextField(
          controller: _note, maxLength: 300,
          onChanged: (_) {
            if (_noteMissing) setState(() => _noteMissing = false);
          },
          decoration: InputDecoration(
              labelText: _canEnd ? l.noteOptional : l.whatIsWrong,
              errorText: _noteMissing ? l.disputeNeedNote : null),
        ),
        const SizedBox(height: Space.sm),
      ],
      if (_canEnd) ...[
        FilledButton(
          onPressed: _busy ? null : () => _run((c) => c.endEntry(e.entryId, reason: _note.text.trim()), l.removedDone),
          child: Text(e.kind == EntryKind.medication ? l.noLongerTaking : l.remove),
        ),
        if (e.own)
          TextButton(
            onPressed: _busy ? null : () => _run(
                (c) => c.endEntry(e.entryId, reason: _note.text.trim(), enteredInError: true), l.mistakeDone),
            child: Text(l.addedByMistake),
          ),
      ] else if (!e.disputed) ...[
        Text(l.cannotRemove, style: text.bodySmall),
        const SizedBox(height: Space.sm),
        FilledButton(
          onPressed: _busy ? null : () {
            if (_note.text.trim().length < 5) {
              setState(() => _noteMissing = true);
              return;
            }
            _run((c) => c.disputeEntry(e.entryId, _note.text.trim()), l.disputedDone);
          },
          child: Text(l.dispute),
        ),
      ],
    ]);
  }
}

/// Add an allergy, medicine, condition, measurement or a "none" statement.
class AddEntrySheet extends StatefulWidget {
  const AddEntrySheet({super.key});
  @override
  State<AddEntrySheet> createState() => _AddEntrySheetState();
}

const _bloodTypes = ['A+', 'A-', 'B+', 'B-', 'AB+', 'AB-', 'O+', 'O-'];

class _AddEntrySheetState extends State<AddEntrySheet> {
  final _form = GlobalKey<FormState>();
  EntryKind _kind = EntryKind.allergy;
  final _a = TextEditingController();
  final _b = TextEditingController();
  final _c = TextEditingController();
  final _d = TextEditingController();
  String _measure = 'weight_kg';
  String? _bloodType;
  Object? _error;
  bool _busy = false;
  bool _tried = false;

  @override
  void dispose() {
    for (final c in [_a, _b, _c, _d]) {
      c.dispose();
    }
    super.dispose();
  }

  String _kindLabel(AppLocalizations l, EntryKind kind) => switch (kind) {
        EntryKind.allergy => l.kindAllergy,
        EntryKind.medication => l.kindMedication,
        EntryKind.condition => l.kindCondition,
        EntryKind.vital => l.kindVital,
        EntryKind.noKnownAllergies => l.kindNoAllergies,
        EntryKind.noCurrentMedications => l.kindNoMedicines,
      };

  /// What was typed belongs to one kind of entry: clear it when the kind changes.
  void _clear() {
    for (final c in [_a, _b, _c, _d]) {
      c.clear();
    }
    _tried = false;
    _error = null;
  }

  Json _body() {
    String? t(TextEditingController c) => c.text.trim().isEmpty ? null : c.text.trim();
    switch (_kind) {
      case EntryKind.allergy:
        return {'substance': t(_a), if (t(_b) != null) 'reaction': t(_b)};
      case EntryKind.medication:
        return {
          'name': t(_a), if (t(_b) != null) 'strength': t(_b), if (t(_c) != null) 'dose': t(_c),
          if (t(_d) != null) 'frequency': t(_d),
        };
      case EntryKind.condition:
        return {'name': t(_a), if (t(_b) != null) 'note': t(_b)};
      case EntryKind.vital:
        return {
          'measure': _measure,
          'value': switch (_measure) {
            'blood_type' => _bloodType,
            'weight_kg' => weightKg(_a.text),
            _ => heightCm(_a.text),
          },
        };
      default:
        return {};
    }
  }

  Future<void> _submit() async {
    if (!_form.currentState!.validate()) {
      setState(() => _tried = true);
      return;
    }
    final state = AppScope.read(context);
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      await state.client.addEntry(_kind, _body());
      state.changed(); // even if the sheet was closed meanwhile
      if (mounted) _close(context);
      return;
    } on SignedOutException {
      state.signedOutByServer();
    } catch (e) {
      if (mounted) setState(() => _error = e);
    }
    if (mounted) setState(() => _busy = false);
  }

  Widget _field(TextEditingController c, String label,
          {String? hint, TextInputType? type, String? Function(String)? check}) =>
      Padding(
        padding: const EdgeInsets.only(top: Space.md),
        child: TextFormField(
          key: ValueKey('$_kind-$_measure-$label'),
          controller: c, keyboardType: type, textInputAction: TextInputAction.next,
          decoration: InputDecoration(labelText: label, hintText: hint),
          validator: check == null ? null : (v) => check(v ?? ''),
        ),
      );

  @override
  Widget build(BuildContext context) {
    final l = context.l10n;
    String? Function(String) required(String message) => (v) => v.trim().isEmpty ? message : null;
    return Form(
      key: _form,
      autovalidateMode: _tried ? AutovalidateMode.onUserInteraction : AutovalidateMode.disabled,
      child: _SheetBody(children: [
        Text(l.addTitle, style: Theme.of(context).textTheme.titleLarge),
        const SizedBox(height: Space.xs),
        Text(l.addVisibility),
        const SizedBox(height: Space.md),
        DropdownButtonFormField<EntryKind>(
          initialValue: _kind, isExpanded: true, itemHeight: null,
          decoration: InputDecoration(labelText: l.addWhat),
          items: [for (final k in EntryKind.values) DropdownMenuItem(value: k, child: Text(_kindLabel(l, k)))],
          onChanged: _busy ? null : (k) => setState(() {
            _kind = k ?? _kind;
            _clear();
          }),
        ),
        if (_kind == EntryKind.allergy) ...[
          _field(_a, l.fieldSubstance, hint: l.hintSubstance, check: required(l.requiredSubstance)),
          _field(_b, l.fieldReaction, hint: l.hintReaction),
        ],
        if (_kind == EntryKind.medication) ...[
          _field(_a, l.fieldMedicine, hint: l.hintMedicine, check: required(l.requiredMedicine)),
          _field(_b, l.fieldStrength, hint: l.hintStrength),
          _field(_c, l.fieldDose, hint: l.hintDose),
          _field(_d, l.fieldFrequency, hint: l.hintFrequency),
        ],
        if (_kind == EntryKind.condition) ...[
          _field(_a, l.fieldCondition, hint: l.hintCondition, check: required(l.requiredCondition)),
          _field(_b, l.fieldNote, hint: l.hintNote),
        ],
        if (_kind == EntryKind.vital) ...[
          const SizedBox(height: Space.md),
          Wrap(spacing: Space.sm, children: [
            for (final (value, label) in [
              ('weight_kg', l.measureWeight), ('height_cm', l.measureHeight), ('blood_type', l.measureBloodType),
            ])
              ChoiceChip(
                label: Text(label), selected: _measure == value,
                onSelected: _busy ? null : (_) => setState(() {
                  _measure = value;
                  _clear();
                }),
              ),
          ]),
          if (_measure == 'blood_type')
            Padding(
              padding: const EdgeInsets.only(top: Space.md),
              child: DropdownButtonFormField<String>(
                initialValue: _bloodType, isExpanded: true,
                decoration: InputDecoration(labelText: l.measureBloodType),
                items: [for (final b in _bloodTypes) DropdownMenuItem(value: b, child: Text(b))],
                onChanged: (b) => setState(() => _bloodType = b),
                validator: (b) => b == null ? l.requiredBloodType : null,
              ),
            )
          else
            _field(_a, _measure == 'weight_kg' ? l.fieldWeightKg : l.fieldHeightCm,
                type: const TextInputType.numberWithOptions(decimal: true),
                check: _measure == 'weight_kg'
                    ? (v) => weightKg(v) == null ? l.invalidWeight : null
                    : (v) => heightCm(v) == null ? l.invalidHeight : null),
        ],
        if (_error != null) ...[const SizedBox(height: Space.md), Notice(errorText(context, _error!), error: true)],
        const SizedBox(height: Space.lg),
        FilledButton(
          onPressed: _busy ? null : _submit,
          child: BusyLabel(busy: _busy, label: l.add, busyLabel: l.adding),
        ),
      ]),
    );
  }
}

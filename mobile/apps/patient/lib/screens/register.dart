import 'package:flutter/material.dart';
import 'package:intl/intl.dart';
import 'package:pharmalens_flutter/pharmalens_flutter.dart';

import '../app_state.dart';
import '../l10n.dart';
import '../validators.dart';
import '../widgets/auth.dart';
import '../widgets/feedback.dart';
import 'verify_email.dart';

class RegisterScreen extends StatefulWidget {
  const RegisterScreen({super.key});
  @override
  State<RegisterScreen> createState() => _RegisterScreenState();
}

class _RegisterScreenState extends State<RegisterScreen> {
  final _form = GlobalKey<FormState>();
  final _name = TextEditingController();
  final _email = TextEditingController();
  final _password = TextEditingController();
  final _confirm = TextEditingController();
  final _nic = TextEditingController();
  final _birthday = TextEditingController();
  DateTime? _born;
  String? _sex;
  Object? _error;
  bool _busy = false;

  @override
  void dispose() {
    for (final c in [_name, _email, _password, _confirm, _nic, _birthday]) {
      c.dispose();
    }
    super.dispose();
  }

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    // The date is shown in the current language.
    if (_born != null) _birthday.text = DateFormat.yMMMd(context.l10n.localeName).format(_born!);
  }

  Future<void> _pickBirthday() async {
    final now = DateTime.now();
    final l = context.l10n;
    final picked = await showDatePicker(
      context: context, firstDate: DateTime(now.year - 120), lastDate: now,
      initialDate: _born ?? DateTime(now.year - 30), helpText: l.dob,
    );
    if (picked == null || !mounted) return;
    setState(() {
      _born = picked;
      _birthday.text = DateFormat.yMMMd(l.localeName).format(picked);
    });
  }

  Future<void> _submit() async {
    if (_busy || !validateAndShow(_form.currentState!)) return;
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      // The reply is the same whether or not this email or NIC is already registered.
      await AppScope.read(context).client.register(
          email: _email.text.trim(), password: _password.text, displayName: _name.text.trim(),
          nic: _nic.text.trim(), dateOfBirth: _born!, sex: _sex);
      if (!mounted) return;
      await Navigator.of(context).pushReplacement(MaterialPageRoute<void>(
          builder: (_) => VerifyEmailScreen(email: _email.text.trim(), password: _password.text)));
    } catch (e) {
      if (mounted) setState(() => _error = e);
    }
    if (mounted) setState(() => _busy = false);
  }

  @override
  Widget build(BuildContext context) {
    final l = context.l10n;
    final text = Theme.of(context).textTheme;
    const gap = SizedBox(height: Space.md);
    return Scaffold(
      appBar: AppBar(title: Text(l.createAccount)),
      body: SingleChildScrollView(
        padding: const EdgeInsets.all(Space.xl),
        child: SafeArea(
          top: false,
          child: Form(
            key: _form,
            child: AutofillGroup(
              child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
                TextFormField(
                  key: const Key('name'), controller: _name, decoration: InputDecoration(labelText: l.fullName),
                  textCapitalization: TextCapitalization.words, textInputAction: TextInputAction.next,
                  autofillHints: const [AutofillHints.name],
                  validator: (v) => (v ?? '').trim().length < 2 ? l.enterName : null,
                ),
                gap,
                TextFormField(
                  key: const Key('register-email'), controller: _email, keyboardType: TextInputType.emailAddress,
                  autocorrect: false, textInputAction: TextInputAction.next,
                  autofillHints: const [AutofillHints.newUsername, AutofillHints.email],
                  decoration: InputDecoration(labelText: l.emailLabel),
                  validator: (v) => isEmail(v ?? '') ? null : l.invalidEmail,
                ),
                gap,
                PasswordField(
                  key: const Key('new-password'), controller: _password, label: l.passwordLabel,
                  helper: l.passwordHelper, textInputAction: TextInputAction.next,
                  autofillHints: const [AutofillHints.newPassword],
                  validator: (v) => (v ?? '').length < 10 ? l.passwordShort : null,
                ),
                gap,
                PasswordField(
                  key: const Key('confirm-password'), controller: _confirm, label: l.confirmPassword,
                  textInputAction: TextInputAction.next, autofillHints: const [AutofillHints.newPassword],
                  validator: (v) => v != _password.text ? l.passwordMismatch : null,
                ),
                gap,
                TextFormField(
                  key: const Key('nic'), controller: _nic, textCapitalization: TextCapitalization.characters,
                  autocorrect: false, textInputAction: TextInputAction.done,
                  decoration: InputDecoration(labelText: l.nicLabel, helperText: l.nicHelper),
                  validator: (v) => isNic(v ?? '') ? null : l.nicInvalid,
                ),
                gap,
                TextFormField(
                  key: const Key('dob'), controller: _birthday, readOnly: true, onTap: _pickBirthday,
                  decoration: InputDecoration(
                    labelText: l.dob,
                    suffixIcon: IconButton(
                        tooltip: l.dob, icon: const Icon(Icons.calendar_today_outlined), onPressed: _pickBirthday),
                  ),
                  validator: (_) => _born == null ? l.dobRequired : null,
                ),
                gap,
                Text(l.sexOptional, style: text.labelLarge),
                const SizedBox(height: Space.xs),
                Wrap(spacing: Space.sm, children: [
                  for (final (value, label) in [('F', l.sexFemale), ('M', l.sexMale), ('X', l.sexOther)])
                    ChoiceChip(
                      label: Text(label), selected: _sex == value,
                      onSelected: (on) => setState(() => _sex = on ? value : null),
                    ),
                ]),
                const SizedBox(height: Space.xl),
                Notice(l.nicExplain, icon: Icons.lock_outline),
                const SizedBox(height: Space.lg),
                if (_error != null) ...[Notice(errorText(context, _error!), error: true), gap],
                FilledButton(
                  onPressed: _busy ? null : _submit,
                  child: BusyLabel(busy: _busy, label: l.createButton, busyLabel: l.creating),
                ),
              ]),
            ),
          ),
        ),
      ),
    );
  }
}

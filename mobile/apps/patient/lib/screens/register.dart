import 'package:flutter/material.dart';
import 'package:pharmalens_api/pharmalens_api.dart';

import '../app_state.dart';
import 'package:pharmalens_flutter/pharmalens_flutter.dart';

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
  final _nic = TextEditingController();
  DateTime? _born;
  String? _sex;
  String? _error;
  bool _busy = false;

  Future<void> _pickBirthday() async {
    final now = DateTime.now();
    final picked = await showDatePicker(
      context: context, firstDate: DateTime(now.year - 120), lastDate: now,
      initialDate: _born ?? DateTime(now.year - 30), helpText: 'Date of birth',
    );
    if (picked != null) setState(() => _born = picked);
  }

  Future<void> _submit() async {
    if (!_form.currentState!.validate()) return;
    if (_born == null) {
      setState(() => _error = 'Choose your date of birth.');
      return;
    }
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
    } on ApiException catch (e) {
      setState(() => _error = e.message);
    } catch (_) {
      setState(() => _error = 'Could not reach PharmaLens. Check your connection and try again.');
    }
    if (mounted) setState(() => _busy = false);
  }

  @override
  Widget build(BuildContext context) {
    final born = _born;
    return Scaffold(
      appBar: AppBar(title: const Text('Create an account')),
      body: Form(
        key: _form,
        child: ListView(padding: const EdgeInsets.all(20), children: [
          if (_error != null) ...[Notice(_error!, error: true), const SizedBox(height: 16)],
          TextFormField(
            controller: _name, decoration: const InputDecoration(labelText: 'Full name'),
            textCapitalization: TextCapitalization.words,
            validator: (v) => (v ?? '').trim().length < 2 ? 'Enter your name.' : null,
          ),
          const SizedBox(height: 12),
          TextFormField(
            controller: _email, keyboardType: TextInputType.emailAddress, decoration: const InputDecoration(labelText: 'Email'),
            validator: (v) => (v ?? '').contains('@') ? null : 'Enter your email address.',
          ),
          const SizedBox(height: 12),
          TextFormField(
            controller: _password, obscureText: true,
            decoration: const InputDecoration(labelText: 'Password', helperText: 'At least 10 characters'),
            validator: (v) => (v ?? '').length < 10 ? 'Use at least 10 characters.' : null,
          ),
          const SizedBox(height: 12),
          TextFormField(
            controller: _nic, textCapitalization: TextCapitalization.characters,
            decoration: const InputDecoration(labelText: 'NIC number', helperText: '12 digits, or 9 digits and V or X'),
            validator: (v) => (v ?? '').trim().length < 10 ? 'Enter your NIC number.' : null,
          ),
          const SizedBox(height: 12),
          OutlinedButton.icon(
            onPressed: _pickBirthday, icon: const Icon(Icons.cake_outlined),
            label: Text(born == null ? 'Date of birth' : 'Born ${born.day}/${born.month}/${born.year}'),
          ),
          const SizedBox(height: 12),
          Text('Sex (optional)', style: Theme.of(context).textTheme.labelLarge),
          const SizedBox(height: 6),
          SegmentedButton<String>(
            emptySelectionAllowed: true,
            segments: const [
              ButtonSegment(value: 'F', label: Text('Female')),
              ButtonSegment(value: 'M', label: Text('Male')),
              ButtonSegment(value: 'X', label: Text('Other')),
            ],
            selected: {?_sex},
            onSelectionChanged: (s) => setState(() => _sex = s.isEmpty ? null : s.first),
          ),
          const SizedBox(height: 20),
          Text('Your NIC lets a pharmacy ask for your consent. It is stored encrypted, and nobody can look you up '
              'without you approving.', style: Theme.of(context).textTheme.bodySmall),
          const SizedBox(height: 16),
          FilledButton(onPressed: _busy ? null : _submit, child: Text(_busy ? 'Creating…' : 'Create account')),
        ]),
      ),
    );
  }
}

/// Enter the code emailed at registration; then sign in with the password just chosen.
class VerifyEmailScreen extends StatefulWidget {
  const VerifyEmailScreen({super.key, required this.email, required this.password, this.resendFirst = false});
  final String email, password;
  final bool resendFirst;
  @override
  State<VerifyEmailScreen> createState() => _VerifyEmailScreenState();
}

class _VerifyEmailScreenState extends State<VerifyEmailScreen> {
  final _code = TextEditingController();
  String? _error;
  String? _info;
  bool _busy = false;

  @override
  void initState() {
    super.initState();
    if (widget.resendFirst) _resend();
  }

  Future<void> _resend() async {
    try {
      await AppScope.read(context).client.resendVerification(widget.email);
      if (mounted) setState(() => _info = 'We sent a new code to ${widget.email}.');
    } catch (_) {
      if (mounted) setState(() => _error = 'Could not send a new code. Try again.');
    }
  }

  Future<void> _submit() async {
    setState(() {
      _busy = true;
      _error = null;
    });
    final state = AppScope.read(context);
    try {
      await state.client.verifyEmail(widget.email, _code.text.trim());
      await state.signIn(widget.email, widget.password);
      if (mounted) Navigator.of(context).popUntil((route) => route.isFirst);
    } on ApiException catch (e) {
      setState(() => _error = e.message);
    } catch (_) {
      setState(() => _error = 'Could not reach PharmaLens. Check your connection and try again.');
    }
    if (mounted) setState(() => _busy = false);
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: const Text('Check your email')),
      body: ListView(padding: const EdgeInsets.all(20), children: [
        Text('If ${widget.email} can be registered, we have sent it a 6-digit code. Enter it to finish.',
            style: Theme.of(context).textTheme.bodyLarge),
        const SizedBox(height: 16),
        if (_error != null) ...[Notice(_error!, error: true), const SizedBox(height: 12)],
        if (_info != null) ...[Notice(_info!), const SizedBox(height: 12)],
        TextField(
          key: const Key('code'), controller: _code, keyboardType: TextInputType.number, maxLength: 6,
          style: const TextStyle(fontSize: 24, letterSpacing: 8), decoration: const InputDecoration(labelText: 'Code'),
          onSubmitted: (_) => _submit(),
        ),
        FilledButton(onPressed: _busy ? null : _submit, child: Text(_busy ? 'Checking…' : 'Confirm')),
        TextButton(onPressed: _resend, child: const Text('Send a new code')),
      ]),
    );
  }
}

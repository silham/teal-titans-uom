import 'package:flutter/material.dart';
import 'package:pharmalens_api/pharmalens_api.dart';

import '../app_state.dart';
import 'package:pharmalens_flutter/pharmalens_flutter.dart';
import 'register.dart';

class SignInScreen extends StatefulWidget {
  const SignInScreen({super.key});
  @override
  State<SignInScreen> createState() => _SignInScreenState();
}

class _SignInScreenState extends State<SignInScreen> {
  final _email = TextEditingController();
  final _password = TextEditingController();
  String? _error;
  bool _busy = false;

  Future<void> _submit() async {
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      await AppScope.read(context).signIn(_email.text.trim(), _password.text);
    } on ApiException catch (e) {
      if (e.code == 'email_unverified' && mounted) {
        await Navigator.of(context).push(MaterialPageRoute<void>(
            builder: (_) => VerifyEmailScreen(email: _email.text.trim(), password: _password.text, resendFirst: true)));
      } else {
        setState(() => _error = e.message);
      }
    } catch (_) {
      setState(() => _error = 'Could not reach PharmaLens. Check your connection and try again.');
    }
    if (mounted) setState(() => _busy = false);
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      body: SafeArea(
        child: ListView(padding: const EdgeInsets.all(24), children: [
          const SizedBox(height: 24),
          Row(children: [
            Container(
              width: 40, height: 40,
              decoration: BoxDecoration(color: context.colors.brand, borderRadius: BorderRadius.circular(10)),
              child: const Icon(Icons.search, color: Colors.white),
            ),
            const SizedBox(width: 12),
            Text('PharmaLens', style: Theme.of(context).textTheme.headlineSmall?.copyWith(fontWeight: FontWeight.w700)),
          ]),
          const SizedBox(height: 16),
          Text('Your health record, and who can see it. You decide which pharmacies and clinics see it, '
              'and for how long.', style: Theme.of(context).textTheme.bodyLarge),
          const SizedBox(height: 28),
          if (_error != null) ...[Notice(_error!, error: true), const SizedBox(height: 16)],
          TextField(
            key: const Key('email'), controller: _email, keyboardType: TextInputType.emailAddress,
            autofillHints: const [AutofillHints.email], textInputAction: TextInputAction.next,
            decoration: const InputDecoration(labelText: 'Email'),
          ),
          const SizedBox(height: 12),
          TextField(
            key: const Key('password'), controller: _password, obscureText: true,
            autofillHints: const [AutofillHints.password], onSubmitted: (_) => _submit(),
            decoration: const InputDecoration(labelText: 'Password'),
          ),
          const SizedBox(height: 20),
          FilledButton(onPressed: _busy ? null : _submit, child: Text(_busy ? 'Signing in…' : 'Sign in')),
          const SizedBox(height: 12),
          OutlinedButton(
            onPressed: () => Navigator.of(context).push(MaterialPageRoute<void>(builder: (_) => const RegisterScreen())),
            child: const Text('Create an account'),
          ),
          const SizedBox(height: 32),
          Text('Prototype with synthetic data only. Not for clinical use.',
              textAlign: TextAlign.center, style: Theme.of(context).textTheme.bodySmall),
        ]),
      ),
    );
  }
}

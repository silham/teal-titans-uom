import 'package:flutter/material.dart';
import 'package:pharmalens_api/pharmalens_api.dart';
import 'package:pharmalens_flutter/pharmalens_flutter.dart';

import '../app_state.dart';
import '../l10n.dart';
import '../widgets/auth.dart';
import '../widgets/feedback.dart';
import 'register.dart';
import 'verify_email.dart';

class SignInScreen extends StatefulWidget {
  const SignInScreen({super.key});
  @override
  State<SignInScreen> createState() => _SignInScreenState();
}

class _SignInScreenState extends State<SignInScreen> {
  final _form = GlobalKey<FormState>();
  final _email = TextEditingController();
  final _password = TextEditingController();
  Object? _error;
  bool _busy = false;

  @override
  void dispose() {
    _email.dispose();
    _password.dispose();
    super.dispose();
  }

  Future<void> _submit() async {
    if (_busy || !validateAndShow(_form.currentState!)) return;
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
      } else if (mounted) {
        setState(() => _error = e);
      }
    } catch (e) {
      if (mounted) setState(() => _error = e);
    }
    if (mounted) setState(() => _busy = false);
  }

  @override
  Widget build(BuildContext context) {
    final l = context.l10n;
    return Scaffold(
      body: SingleChildScrollView(
        child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          const BrandPanel(),
          SafeArea(
            top: false,
            child: Padding(
              padding: const EdgeInsets.all(Space.xl),
              child: Form(
                key: _form,
                child: AutofillGroup(
                  child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
                    if (_error != null) ...[
                      Notice(errorText(context, _error!), error: true),
                      const SizedBox(height: Space.lg),
                    ],
                    TextFormField(
                      key: const Key('email'), controller: _email, keyboardType: TextInputType.emailAddress,
                      autocorrect: false, autofillHints: const [AutofillHints.username, AutofillHints.email],
                      textInputAction: TextInputAction.next,
                      decoration: InputDecoration(labelText: l.emailLabel),
                      validator: (v) => (v ?? '').trim().isEmpty ? l.enterEmail : null,
                    ),
                    const SizedBox(height: Space.md),
                    PasswordField(
                      key: const Key('password'), controller: _password, label: l.passwordLabel,
                      onSubmitted: (_) => _submit(),
                      validator: (v) => (v ?? '').isEmpty ? l.enterPassword : null,
                    ),
                    const SizedBox(height: Space.xl),
                    FilledButton(
                      onPressed: _busy ? null : _submit,
                      child: BusyLabel(busy: _busy, label: l.signIn, busyLabel: l.signingIn),
                    ),
                    const SizedBox(height: Space.md),
                    OutlinedButton(
                      onPressed: () => Navigator.of(context)
                          .push(MaterialPageRoute<void>(builder: (_) => const RegisterScreen())),
                      child: Text(l.createAccount),
                    ),
                    const SizedBox(height: Space.xl),
                    Text(l.disclaimer, textAlign: TextAlign.center, style: Theme.of(context).textTheme.bodySmall),
                  ]),
                ),
              ),
            ),
          ),
        ]),
      ),
    );
  }
}

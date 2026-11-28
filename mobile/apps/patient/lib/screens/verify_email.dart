import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:pharmalens_flutter/pharmalens_flutter.dart';

import '../app_state.dart';
import '../l10n.dart';
import '../widgets/feedback.dart';

/// How long before another code can be asked for.
const resendCooldown = 30;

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
  Object? _error;
  bool _incomplete = false;
  bool _resent = false;
  bool _resendFailed = false;
  bool _busy = false;
  int _wait = 0; // seconds until another code may be asked for
  Timer? _countdown;

  @override
  void initState() {
    super.initState();
    if (widget.resendFirst) _resend();
  }

  @override
  void dispose() {
    _countdown?.cancel();
    _code.dispose();
    super.dispose();
  }

  void _startCooldown() {
    _countdown?.cancel();
    _wait = resendCooldown;
    _countdown = Timer.periodic(const Duration(seconds: 1), (timer) {
      setState(() => _wait--);
      if (_wait <= 0) timer.cancel();
    });
  }

  Future<void> _resend() async {
    final client = AppScope.read(context).client;
    _startCooldown();
    _resendFailed = false;
    try {
      await client.resendVerification(widget.email);
      if (mounted) setState(() => _resent = true);
    } catch (_) {
      if (!mounted) return;
      setState(() {
        _countdown?.cancel();
        _wait = 0;
        _resent = false;
        _resendFailed = true;
      });
    }
  }

  Future<void> _submit() async {
    if (_busy) return;
    if (_code.text.length != 6) {
      setState(() => _incomplete = true);
      return;
    }
    setState(() {
      _busy = true;
      _error = null;
    });
    final state = AppScope.read(context);
    try {
      await state.client.verifyEmail(widget.email, _code.text);
      await state.signIn(widget.email, widget.password);
      if (mounted) Navigator.of(context).popUntil((route) => route.isFirst);
    } catch (e) {
      if (mounted) setState(() => _error = e);
    }
    if (mounted) setState(() => _busy = false);
  }

  @override
  Widget build(BuildContext context) {
    final l = context.l10n;
    final text = Theme.of(context).textTheme;
    return Scaffold(
      appBar: AppBar(title: Text(l.verifyTitle)),
      body: ListView(padding: const EdgeInsets.all(Space.xl), children: [
        const Center(child: IconTile(Icons.mark_email_unread_outlined, size: 64)),
        const SizedBox(height: Space.lg),
        Text(l.verifyBody(widget.email), style: text.bodyLarge, textAlign: TextAlign.center),
        const SizedBox(height: Space.lg),
        if (_error != null) ...[Notice(errorText(context, _error!), error: true), const SizedBox(height: Space.md)],
        if (_resendFailed) ...[Notice(l.resendFailed, error: true), const SizedBox(height: Space.md)],
        if (_resent) ...[Notice(l.resent(widget.email)), const SizedBox(height: Space.md)],
        TextField(
          key: const Key('code'), controller: _code, keyboardType: TextInputType.number,
          autofillHints: const [AutofillHints.oneTimeCode], textAlign: TextAlign.center,
          inputFormatters: [FilteringTextInputFormatter.digitsOnly, LengthLimitingTextInputFormatter(6)],
          style: text.headlineMedium?.copyWith(letterSpacing: 8),
          decoration: InputDecoration(labelText: l.codeLabel, errorText: _incomplete ? l.enterCode : null),
          onChanged: (_) {
            if (_incomplete) setState(() => _incomplete = false);
          },
          onSubmitted: (_) => _submit(),
        ),
        const SizedBox(height: Space.lg),
        FilledButton(
          onPressed: _busy ? null : _submit,
          child: BusyLabel(busy: _busy, label: l.confirm, busyLabel: l.checking),
        ),
        const SizedBox(height: Space.sm),
        TextButton(
          onPressed: _wait > 0 ? null : () => setState(() {
            _resend();
          }),
          child: Text(_wait > 0 ? l.resendWait(_wait) : l.resend),
        ),
      ]),
    );
  }
}

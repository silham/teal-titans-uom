import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:pharmalens_api/pharmalens_api.dart';
import 'package:pharmalens_flutter/pharmalens_flutter.dart';
import 'package:qr_flutter/qr_flutter.dart';

import '../app_state.dart';
import '../l10n.dart';
import '../screen_boost.dart';
import 'feedback.dart';

/// A one-time code: the QR to scan, optionally the same code to read out, and when it stops working.
class OneTimeCode {
  const OneTimeCode({required this.qr, required this.expiresAt, this.display});
  final String qr;
  final String? display;
  final DateTime expiresAt;
}

/// Shows a one-time code to a pharmacy. The screen stays bright and awake while it is open. It closes
/// when a new consent request arrives, so the patient can answer it.
class CodeDisplayScreen extends StatefulWidget {
  const CodeDisplayScreen({super.key, required this.title, required this.heading, required this.body,
      required this.qrKey, required this.qrLabel, required this.create});
  final String title, heading, body, qrLabel;
  final Key qrKey;
  final Future<OneTimeCode> Function(PharmaLensClient client) create;
  @override
  State<CodeDisplayScreen> createState() => _CodeDisplayScreenState();
}

class _CodeDisplayScreenState extends State<CodeDisplayScreen> {
  OneTimeCode? _code;
  Duration _lifetime = Duration.zero;
  Object? _error;
  bool _busy = false;
  bool _closing = false;
  Timer? _tick;
  late final Set<String> _pendingAtOpen;
  late final ScreenBoost _screen;
  late final Future<void> _boosted;

  @override
  void initState() {
    super.initState();
    final state = AppScope.read(context);
    _pendingAtOpen = {for (final r in state.pending) r.requestId};
    _screen = state.screen;
    _boosted = _screen.on();
    _newCode();
    _tick = Timer.periodic(const Duration(seconds: 1), (_) {
      if (mounted) setState(() {});
    });
  }

  @override
  void dispose() {
    _tick?.cancel();
    _boosted.then((_) => _screen.off());
    super.dispose();
  }

  Future<void> _newCode() async {
    final state = AppScope.read(context);
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      final code = await widget.create(state.client);
      if (mounted) {
        setState(() {
          _code = code;
          _lifetime = code.expiresAt.difference(DateTime.now());
        });
      }
    } on SignedOutException {
      state.signedOutByServer();
    } catch (e) {
      if (mounted) setState(() => _error = e);
    }
    if (mounted) setState(() => _busy = false);
  }

  @override
  Widget build(BuildContext context) {
    final state = AppScope.of(context);
    // The pharmacy used the code and is asking: close, so the request can be answered.
    if (!_closing && state.pending.any((r) => !_pendingAtOpen.contains(r.requestId))) {
      _closing = true;
      WidgetsBinding.instance.addPostFrameCallback((_) {
        if (mounted) Navigator.of(context).maybePop();
      });
    }
    final l = context.l10n;
    final text = Theme.of(context).textTheme;
    final code = _code;
    final left = code?.expiresAt.difference(DateTime.now());
    final expired = left != null && left.isNegative;
    return Scaffold(
      appBar: AppBar(title: Text(widget.title)),
      body: ListView(padding: const EdgeInsets.all(Space.xl), children: [
        Text(widget.heading, style: text.titleMedium),
        const SizedBox(height: Space.xs),
        Text(widget.body),
        const SizedBox(height: Space.xl),
        if (_error != null) ...[Notice(errorText(context, _error!), error: true), const SizedBox(height: Space.md)],
        if (code != null && !expired) ...[
          Center(
            child: LayoutBuilder(
              builder: (context, box) => Container(
                padding: const EdgeInsets.all(Space.md),
                // White in both themes: scanners need the contrast.
                decoration: BoxDecoration(
                    color: Colors.white, borderRadius: BorderRadius.circular(Radii.card),
                    border: Border.all(color: context.colors.line)),
                child: Semantics(
                  image: true,
                  label: widget.qrLabel,
                  child: ExcludeSemantics(
                    child: QrImageView(
                        key: widget.qrKey, data: code.qr, size: (box.maxWidth - 2 * Space.md - 2).clamp(0, 320),
                        padding: const EdgeInsets.all(Space.sm), backgroundColor: Colors.white,
                        errorCorrectionLevel: QrErrorCorrectLevel.M),
                  ),
                ),
              ),
            ),
          ),
          if (code.display != null) ...[
            const SizedBox(height: Space.lg),
            // Already large: cap further scaling so the code stays on one line.
            MediaQuery.withClampedTextScaling(
              maxScaleFactor: 1.4,
              child: SelectableText(code.display!, key: const Key('erx-code'), textAlign: TextAlign.center,
                  style: text.headlineMedium?.copyWith(
                      fontFamily: 'monospace', fontFamilyFallback: const ['Menlo', 'Courier'], letterSpacing: 2)),
            ),
            Center(
              child: TextButton.icon(
                icon: const Icon(Icons.copy, size: 18),
                label: Text(l.codeCopy),
                onPressed: () async {
                  final messenger = ScaffoldMessenger.of(context);
                  await Clipboard.setData(ClipboardData(text: code.display!));
                  showMessage(messenger, l.codeCopied);
                },
              ),
            ),
          ],
        ],
        if (code != null) ...[
          const SizedBox(height: Space.sm),
          if (expired)
            Notice(l.codeExpired, warning: true, icon: Icons.timer_off_outlined)
          else
            Row(mainAxisAlignment: MainAxisAlignment.center, children: [
              ExcludeSemantics(
                child: SizedBox.square(
                  dimension: 28,
                  child: CircularProgressIndicator(
                      strokeWidth: 4, backgroundColor: context.colors.brandSoft,
                      value: _lifetime.inSeconds <= 0 ? 0 : (left!.inSeconds / _lifetime.inSeconds).clamp(0, 1)),
                ),
              ),
              const SizedBox(width: Space.md),
              Flexible(
                child: Text(
                    l.codeExpiresIn('${left!.inMinutes}:${(left.inSeconds % 60).toString().padLeft(2, '0')}'),
                    style: text.bodyLarge),
              ),
            ]),
        ],
        if (code == null && _error == null) Center(child: CircularProgressIndicator(semanticsLabel: l.loading)),
        const SizedBox(height: Space.lg),
        OutlinedButton(onPressed: _busy ? null : _newCode, child: Text(l.codeNew)),
      ]),
    );
  }
}

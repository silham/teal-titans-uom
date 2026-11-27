import 'package:flutter/material.dart';
import 'package:pharmalens_api/pharmalens_api.dart';
import 'package:pharmalens_flutter/pharmalens_flutter.dart';

import '../codes.dart';
import '../state.dart';

/// Pair this phone to a member of a pharmacy, using the code shown on the PharmaLens web page.
class PairScreen extends StatefulWidget {
  const PairScreen({super.key});
  @override
  State<PairScreen> createState() => _PairScreenState();
}

class _PairScreenState extends State<PairScreen> {
  final _code = TextEditingController();
  String? _error;
  bool _busy = false;

  Future<void> _pair(String? code) async {
    if (code == null || code.trim().isEmpty) return;
    final kind = kindOf(code);
    if (kind != CodeKind.pairing && code.contains(':')) {
      setState(() => _error = 'That is not a pairing code. On the web, open Phones and choose "Show a pairing code".');
      return;
    }
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      await ScannerScope.read(context).pair(code);
    } on ApiException catch (e) {
      setState(() => _error = e.message);
    } catch (_) {
      setState(() => _error = 'Could not reach PharmaLens. Check the connection and try again.');
    }
    if (mounted) setState(() => _busy = false);
  }

  @override
  Widget build(BuildContext context) {
    final sources = ScannerScope.read(context).sources;
    final text = Theme.of(context).textTheme;
    return Scaffold(
      body: SafeArea(
        child: ListView(padding: const EdgeInsets.all(24), children: [
          const SizedBox(height: 16),
          Text('PharmaLens Scanner', style: text.headlineSmall?.copyWith(fontWeight: FontWeight.w700)),
          const SizedBox(height: 12),
          Text('Photograph prescriptions and scan patients\' codes at the counter. They appear on your screen on '
              'the PharmaLens web app.', style: text.bodyLarge),
          const SizedBox(height: 8),
          const Text('This phone can only send scans. It cannot open prescriptions or patient records.'),
          const SizedBox(height: 24),
          Text('Pair this phone', style: text.titleMedium),
          const SizedBox(height: 4),
          const Text('On the web, open Phones and choose "Show a pairing code". The phone is paired to you, at your pharmacy.'),
          const SizedBox(height: 16),
          if (_error != null) ...[Notice(_error!, error: true), const SizedBox(height: 12)],
          FilledButton.icon(
            icon: const Icon(Icons.qr_code_scanner),
            onPressed: _busy ? null : () async => _pair(await sources.scanCode(context, title: 'Scan the pairing code')),
            label: const Text('Scan the pairing code'),
          ),
          const SizedBox(height: 8),
          OutlinedButton.icon(
            icon: const Icon(Icons.photo_library_outlined),
            onPressed: _busy ? null : () async {
              final code = await sources.codeFromLibrary();
              if (code == null && mounted) setState(() => _error = 'No code found in that photo.');
              await _pair(code);
            },
            label: const Text('The code is in a photo'),
          ),
          const SizedBox(height: 20),
          TextField(
            key: const Key('pairing-code'), controller: _code, autocorrect: false,
            decoration: const InputDecoration(labelText: 'Or type the code shown under the QR code'),
            onSubmitted: _pair,
          ),
          const SizedBox(height: 8),
          OutlinedButton(onPressed: _busy ? null : () => _pair(_code.text), child: Text(_busy ? 'Pairing…' : 'Pair')),
          const SizedBox(height: 24),
          Text('Prototype with synthetic data only. Not for clinical use.', textAlign: TextAlign.center, style: text.bodySmall),
        ]),
      ),
    );
  }
}

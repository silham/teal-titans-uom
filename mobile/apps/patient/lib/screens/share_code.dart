import 'dart:async';

import 'package:flutter/material.dart';
import 'package:pharmalens_api/pharmalens_api.dart';
import 'package:pharmalens_flutter/pharmalens_flutter.dart';
import 'package:qr_flutter/qr_flutter.dart';

import '../app_state.dart';

/// A one-time code for the pharmacy to scan instead of typing the NIC. Scanning it only asks: the request
/// then appears in the app to allow or decline, and this screen closes so it can be answered.
class ShareCodeScreen extends StatefulWidget {
  const ShareCodeScreen({super.key});
  @override
  State<ShareCodeScreen> createState() => _ShareCodeScreenState();
}

class _ShareCodeScreenState extends State<ShareCodeScreen> {
  ShareCode? _code;
  String? _error;
  Timer? _tick;
  int _pendingAtOpen = 0;

  @override
  void initState() {
    super.initState();
    _pendingAtOpen = AppScope.read(context).pending.length;
    _newCode();
    _tick = Timer.periodic(const Duration(seconds: 1), (_) {
      if (mounted) setState(() {});
    });
  }

  @override
  void dispose() {
    _tick?.cancel();
    super.dispose();
  }

  Future<void> _newCode() async {
    setState(() => _error = null);
    try {
      final code = await AppScope.read(context).client.shareCode();
      if (mounted) setState(() => _code = code);
    } on ApiException catch (e) {
      if (mounted) setState(() => _error = e.message);
    } catch (_) {
      if (mounted) setState(() => _error = 'Could not reach PharmaLens. Check your connection and try again.');
    }
  }

  @override
  Widget build(BuildContext context) {
    final state = AppScope.of(context);
    // The pharmacy scanned it: close, so the request can be answered on the Requests tab.
    if (state.pending.length > _pendingAtOpen) {
      WidgetsBinding.instance.addPostFrameCallback((_) {
        if (mounted) Navigator.of(context).maybePop();
      });
    }
    final code = _code;
    final left = code?.expiresAt.difference(DateTime.now());
    final expired = left != null && left.isNegative;
    final text = Theme.of(context).textTheme;
    return Scaffold(
      appBar: AppBar(title: const Text('Show my code')),
      body: ListView(padding: const EdgeInsets.all(24), children: [
        Text('Show this to the pharmacy instead of saying your NIC.', style: text.titleMedium),
        const SizedBox(height: 4),
        const Text('Scanning it only asks you: you then choose here what to share, or decline. It works once.'),
        const SizedBox(height: 20),
        if (_error != null) Notice(_error!, error: true),
        if (code != null && !expired)
          Center(
            child: Container(
              padding: const EdgeInsets.all(12),
              decoration: BoxDecoration(color: Colors.white, borderRadius: BorderRadius.circular(16),
                  border: Border.all(color: const Color(0xFFDDE3E6))),
              child: QrImageView(key: const Key('share-qr'), data: code.qr, size: 260, backgroundColor: Colors.white,
                  errorCorrectionLevel: QrErrorCorrectLevel.M),
            ),
          ),
        if (code != null) ...[
          const SizedBox(height: 12),
          Text(expired ? 'This code has expired.' : 'Expires in ${left!.inMinutes}:${(left.inSeconds % 60).toString().padLeft(2, '0')}',
              textAlign: TextAlign.center, style: text.bodyLarge),
        ],
        if (code == null && _error == null) const Center(child: CircularProgressIndicator()),
        const SizedBox(height: 16),
        OutlinedButton(onPressed: _newCode, child: const Text('Make a new code')),
      ]),
    );
  }
}

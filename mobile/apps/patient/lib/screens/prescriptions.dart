import 'dart:async';

import 'package:flutter/material.dart';
import 'package:pharmalens_api/pharmalens_api.dart';
import 'package:pharmalens_flutter/pharmalens_flutter.dart';
import 'package:qr_flutter/qr_flutter.dart';

import '../app_state.dart';
import '../labels.dart';
import 'home.dart';

/// E-prescriptions doctors wrote for the patient. One that is ready to fill opens a one-time code to show at
/// any pharmacy that uses PharmaLens.
class PrescriptionsScreen extends StatelessWidget {
  const PrescriptionsScreen({super.key});

  @override
  Widget build(BuildContext context) {
    final state = AppScope.of(context);
    return Scaffold(
      appBar: AppBar(title: const Text('Prescriptions')),
      body: Loader<List<PatientEPrescription>>(
        load: state.client.prescriptions,
        reloadOn: state.revision,
        builder: (context, prescriptions, reload) => ListView(padding: const EdgeInsets.all(16), children: [
          if (prescriptions.isEmpty)
            const Padding(
              padding: EdgeInsets.symmetric(vertical: 32),
              child: Text('No prescriptions yet. When a doctor writes you one in PharmaLens, it appears here.',
                  textAlign: TextAlign.center),
            ),
          for (final erx in prescriptions) _PrescriptionCard(erx: erx, onChanged: reload),
        ]),
      ),
    );
  }
}

class _PrescriptionCard extends StatelessWidget {
  const _PrescriptionCard({required this.erx, required this.onChanged});
  final PatientEPrescription erx;
  final Future<void> Function() onChanged;

  @override
  Widget build(BuildContext context) {
    final text = Theme.of(context).textTheme;
    final ready = erx.state == EPrescriptionState.issued;
    final status = switch (erx.state) {
      EPrescriptionState.issued => 'Can be filled until ${formatTime(erx.expiresAt)}',
      EPrescriptionState.filled =>
        'Filled${erx.filledByName != null ? ' at ${erx.filledByName}' : ''}${erx.filledAt != null ? ', ${formatTime(erx.filledAt!)}' : ''}',
      EPrescriptionState.cancelled => 'Cancelled by the doctor${erx.cancelReason != null ? ': ${erx.cancelReason}' : ''}',
      EPrescriptionState.expired => 'Expired ${formatTime(erx.expiresAt)}',
    };
    return Card(
      margin: const EdgeInsets.only(bottom: 12),
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Row(children: [
            Expanded(child: Text(erx.doctorName, style: text.titleMedium)),
            Chip(label: Text(erx.state.label), visualDensity: VisualDensity.compact),
          ]),
          Text('${erx.clinicName} · ${formatTime(erx.issuedAt)}', style: text.bodySmall),
          const SizedBox(height: 8),
          for (final line in erx.items)
            Padding(
              padding: const EdgeInsets.only(bottom: 4),
              child: Text.rich(TextSpan(children: [
                TextSpan(text: line.title, style: const TextStyle(fontWeight: FontWeight.w600)),
                if (line.directions.isNotEmpty) TextSpan(text: ' — ${line.directions}'),
              ])),
            ),
          if (erx.note != null) Text('Note: ${erx.note}', style: text.bodySmall),
          const SizedBox(height: 6),
          Text(status, style: text.bodySmall),
          if (ready) ...[
            const SizedBox(height: 10),
            FilledButton.icon(
              key: Key('show-${erx.id}'),
              icon: const Icon(Icons.qr_code_2),
              label: const Text('Show at the pharmacy'),
              onPressed: () async {
                await Navigator.of(context)
                    .push(MaterialPageRoute<void>(builder: (_) => PrescriptionCodeScreen(erx: erx)));
                await onChanged();
              },
            ),
          ],
        ]),
      ),
    );
  }
}

/// The code for one prescription. It works once, for a few minutes. Using it lets the pharmacy fill the
/// prescription; the pharmacy asks separately to see the record, and that request appears in the app. This
/// screen closes when it does, so it can be answered.
class PrescriptionCodeScreen extends StatefulWidget {
  const PrescriptionCodeScreen({super.key, required this.erx});
  final PatientEPrescription erx;
  @override
  State<PrescriptionCodeScreen> createState() => _PrescriptionCodeScreenState();
}

class _PrescriptionCodeScreenState extends State<PrescriptionCodeScreen> {
  EPrescriptionCode? _code;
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
      final code = await AppScope.read(context).client.prescriptionCode(widget.erx.id);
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
      appBar: AppBar(title: const Text('Show at the pharmacy')),
      body: ListView(padding: const EdgeInsets.all(24), children: [
        Text('Prescription from ${widget.erx.doctorName}', style: text.titleMedium),
        const SizedBox(height: 4),
        const Text('Let the pharmacy scan this, or read them the code below. It works once. The pharmacy then asks '
            'to see your allergies and medicines; you choose in the app.'),
        const SizedBox(height: 20),
        if (_error != null) Notice(_error!, error: true),
        if (code != null && !expired) ...[
          Center(
            child: Container(
              padding: const EdgeInsets.all(12),
              decoration: BoxDecoration(color: Colors.white, borderRadius: BorderRadius.circular(16),
                  border: Border.all(color: const Color(0xFFDDE3E6))),
              child: QrImageView(key: const Key('erx-qr'), data: code.qr, size: 260, backgroundColor: Colors.white,
                  errorCorrectionLevel: QrErrorCorrectLevel.M),
            ),
          ),
          const SizedBox(height: 12),
          SelectableText(code.display, key: const Key('erx-code'), textAlign: TextAlign.center,
              style: text.headlineSmall?.copyWith(letterSpacing: 3, fontFeatures: const [FontFeature.tabularFigures()])),
        ],
        if (code != null) ...[
          const SizedBox(height: 8),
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

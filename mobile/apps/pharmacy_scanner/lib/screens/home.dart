import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:pharmalens_api/pharmalens_api.dart';
import 'package:pharmalens_flutter/pharmalens_flutter.dart';

import '../codes.dart';
import '../quality.dart';
import '../state.dart';
import 'review.dart';

class HomeScreen extends StatefulWidget {
  const HomeScreen({super.key});
  @override
  State<HomeScreen> createState() => _HomeScreenState();
}

class _HomeScreenState extends State<HomeScreen> {
  String? _result;
  bool _resultIsError = false;
  bool _busy = false;

  void _show(String message, {bool error = false}) => setState(() {
        _result = message;
        _resultIsError = error;
      });

  Future<void> _run(Future<void> Function(ScannerState state) action) async {
    final state = ScannerScope.read(context);
    setState(() {
      _busy = true;
      _result = null;
    });
    try {
      await action(state);
    } on SignedOutException {
      state.lost();
    } on ApiException catch (e) {
      _show(e.message, error: true);
    } catch (e) {
      _show('Could not send it. Check the connection and try again.', error: true);
    }
    if (mounted) setState(() => _busy = false);
  }

  Future<void> _photo({required bool fromLibrary}) => _run((state) async {
        Uint8List? bytes;
        try {
          bytes = await state.sources.takePhoto(fromLibrary: fromLibrary);
        } on PlatformException {
          _show('The camera is not available on this phone. Choose a photo instead.', error: true);
          return;
        }
        if (bytes == null || !mounted) return;
        final photo = bytes;
        final PhotoQuality quality;
        try {
          quality = await state.checkPhoto(photo);
        } on FormatException catch (e) {
          _show(e.message, error: true);
          return;
        }
        if (!mounted) return;
        final send = await Navigator.of(context).push<bool>(
            MaterialPageRoute(builder: (_) => ReviewScreen(photo: photo, quality: quality)));
        if (send != true) return;
        final png = photo.length > 3 && photo[0] == 0x89 && photo[1] == 0x50;
        final sent = await state.client.sendPhoto(photo, filename: png ? 'prescription.png' : 'prescription.jpg',
            mediaType: png ? 'image/png' : 'image/jpeg', sessionId: state.waitingFor('prescription_image')?.sessionId,
            quality: quality.toJson());
        _show(sent.message);
        await state.refreshWaiting(); // the page it filled is no longer waiting
      });

  Future<void> _code({required bool fromLibrary}) => _run((state) async {
        final raw = fromLibrary
            ? await state.sources.codeFromLibrary()
            : await state.sources.scanCode(context, title: 'Scan the code in the patient\'s app');
        if (raw == null) {
          if (fromLibrary) _show('No code found in that photo.', error: true);
          return;
        }
        switch (kindOf(raw)) {
          case CodeKind.patient:
            final sent = await state.client.sendPatientCode(raw, sessionId: state.waitingFor('patient_code')?.sessionId);
            _show(sent.message);
            await state.refreshWaiting();
          case CodeKind.ePrescription:
            final sent = await state.client.sendEPrescriptionCode(raw,
                sessionId: state.waitingFor('e_prescription')?.sessionId);
            _show(sent.message);
            await state.refreshWaiting();
          case CodeKind.pairing:
            _show('That is a pairing code. This phone is already paired.', error: true);
          case CodeKind.unknown:
            _show('That is not a PharmaLens code. Ask the patient to open "Show my code" in the PharmaLens app.', error: true);
        }
      });

  Future<void> _unpair() async {
    final confirmed = await showDialog<bool>(
      context: context,
      builder: (context) => AlertDialog(
        title: const Text('Unpair this phone?'),
        content: const Text('It stops sending scans at once. To use it again, pair it from the web.'),
        actions: [
          TextButton(onPressed: () => Navigator.pop(context, false), child: const Text('Cancel')),
          FilledButton(onPressed: () => Navigator.pop(context, true), child: const Text('Unpair')),
        ],
      ),
    );
    if (confirmed == true && mounted) await ScannerScope.read(context).unpair();
  }

  @override
  Widget build(BuildContext context) {
    final state = ScannerScope.of(context);
    final me = state.me;
    final text = Theme.of(context).textTheme;
    final photoWaiting = state.waitingFor('prescription_image');
    final codeWaiting = state.waitingFor('patient_code') ?? state.waitingFor('e_prescription');
    return Scaffold(
      appBar: AppBar(
        title: const Row(children: [
          BrandMark(size: 30),
          SizedBox(width: Space.sm),
          Flexible(child: Text('PharmaLens Scanner')),
        ]),
        actions: [IconButton(tooltip: 'Unpair this phone', icon: const Icon(Icons.link_off), onPressed: _unpair)],
      ),
      body: RefreshIndicator(
        onRefresh: state.refreshWaiting,
        child: ListView(padding: const EdgeInsets.symmetric(vertical: 8), children: [
          if (me != null)
            Padding(
              padding: const EdgeInsets.fromLTRB(16, 4, 16, 8),
              child: Text('Paired to ${me.memberName} at ${me.organisationName}', style: text.bodyMedium),
            ),
          Card(
            child: ListTile(
              leading: Icon(state.waiting.isEmpty ? Icons.desktop_windows_outlined : Icons.desktop_windows,
                  color: state.waiting.isEmpty ? null : context.colors.brand),
              title: Text(state.waiting.isEmpty ? 'Nothing waiting at the desk'
                  : photoWaiting != null ? 'Your screen is waiting for a prescription photo'
                  : codeWaiting?.purpose == 'e_prescription' ? 'Your screen is waiting for an e-prescription'
                  : 'Your screen is waiting for a patient\'s code'),
              subtitle: Text(state.waiting.isEmpty
                  ? 'What you send goes to the pharmacy\'s incoming scans on the web.'
                  : 'What you send goes straight to that screen.'),
            ),
          ),
          if (_result != null)
            Padding(padding: const EdgeInsets.fromLTRB(16, 8, 16, 0), child: Notice(_result!, error: _resultIsError)),
          Padding(
            padding: const EdgeInsets.fromLTRB(16, 16, 16, 0),
            child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
              FilledButton.icon(
                style: FilledButton.styleFrom(padding: const EdgeInsets.symmetric(vertical: 18),
                    backgroundColor: photoWaiting != null || codeWaiting == null
                        ? context.colors.brand : context.colors.brand.withValues(alpha: 0.8)),
                icon: const Icon(Icons.photo_camera_outlined),
                onPressed: _busy ? null : () => _photo(fromLibrary: false),
                label: const Text('Photograph a prescription'),
              ),
              TextButton(onPressed: _busy ? null : () => _photo(fromLibrary: true), child: const Text('Choose a photo instead')),
              const SizedBox(height: 12),
              FilledButton.tonalIcon(
                style: FilledButton.styleFrom(padding: const EdgeInsets.symmetric(vertical: 18)),
                icon: const Icon(Icons.qr_code_scanner),
                onPressed: _busy ? null : () => _code(fromLibrary: false),
                label: const Text('Scan a code from the patient\'s app'),
              ),
              TextButton(onPressed: _busy ? null : () => _code(fromLibrary: true), child: const Text('The code is in a photo')),
              if (_busy) const Padding(padding: EdgeInsets.all(16), child: Center(child: CircularProgressIndicator())),
            ]),
          ),
          Padding(
            padding: const EdgeInsets.all(16),
            child: Text('Patients show a code to share their record, or one for an e-prescription. Either way they '
                'still allow or decline access to their record in their app. This phone never sees their name, '
                'prescription or record.', style: text.bodySmall),
          ),
        ]),
      ),
    );
  }
}

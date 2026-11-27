import 'dart:typed_data';

import 'package:flutter/material.dart';
import 'package:image_picker/image_picker.dart';
import 'package:mobile_scanner/mobile_scanner.dart';

/// Where photos and codes come from: the camera, or the photo library when there is no camera (the iOS
/// simulator) or the code arrived as a picture. The on-device test replaces this with known inputs.
abstract class ScanSources {
  /// A photo, or null if the person cancelled.
  Future<Uint8List?> takePhoto({required bool fromLibrary});

  /// The text of a QR code read with the camera, or null if cancelled.
  Future<String?> scanCode(BuildContext context, {required String title});

  /// The text of a QR code in a photo from the library, or null if cancelled or none found.
  Future<String?> codeFromLibrary();
}

class DeviceSources implements ScanSources {
  final _picker = ImagePicker();

  @override
  Future<Uint8List?> takePhoto({required bool fromLibrary}) async {
    final picked = await _picker.pickImage(
        source: fromLibrary ? ImageSource.gallery : ImageSource.camera, maxWidth: 3000, imageQuality: 90);
    return picked?.readAsBytes();
  }

  @override
  Future<String?> scanCode(BuildContext context, {required String title}) =>
      Navigator.of(context).push<String>(MaterialPageRoute(builder: (_) => _CameraScanner(title: title)));

  @override
  Future<String?> codeFromLibrary() async {
    final picked = await _picker.pickImage(source: ImageSource.gallery);
    if (picked == null) return null;
    final controller = MobileScannerController(autoStart: false);
    try {
      final found = await controller.analyzeImage(picked.path, formats: const [BarcodeFormat.qrCode]);
      return found?.barcodes.map((b) => b.rawValue).whereType<String>().firstOrNull;
    } finally {
      await controller.dispose();
    }
  }
}

class _CameraScanner extends StatefulWidget {
  const _CameraScanner({required this.title});
  final String title;
  @override
  State<_CameraScanner> createState() => _CameraScannerState();
}

class _CameraScannerState extends State<_CameraScanner> {
  final _controller = MobileScannerController(formats: const [BarcodeFormat.qrCode]);
  bool _done = false;

  @override
  void dispose() {
    _controller.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: Text(widget.title)),
      body: MobileScanner(
        controller: _controller,
        onDetect: (capture) {
          final value = capture.barcodes.map((b) => b.rawValue).whereType<String>().firstOrNull;
          if (value != null && !_done) {
            _done = true;
            Navigator.of(context).pop(value);
          }
        },
        errorBuilder: (context, error) => const Center(
          child: Padding(
            padding: EdgeInsets.all(24),
            child: Text('The camera is not available. Go back and choose a photo of the code instead.',
                textAlign: TextAlign.center, style: TextStyle(color: Colors.white)),
          ),
        ),
      ),
    );
  }
}

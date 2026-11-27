import 'dart:typed_data';

import 'package:flutter/material.dart';
import 'package:pharmalens_flutter/pharmalens_flutter.dart';

import '../quality.dart';

/// The photo and what the checks found, before it is sent. Returns true to send.
class ReviewScreen extends StatelessWidget {
  const ReviewScreen({super.key, required this.photo, required this.quality});
  final Uint8List photo;
  final PhotoQuality quality;

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: const Text('Check the photo')),
      // Always in reach, however tall the photo.
      bottomNavigationBar: SafeArea(
        child: Padding(
          padding: const EdgeInsets.all(16),
          child: Row(children: [
            Expanded(child: OutlinedButton(onPressed: () => Navigator.of(context).pop(false), child: const Text('Retake'))),
            const SizedBox(width: 12),
            Expanded(child: FilledButton(onPressed: () => Navigator.of(context).pop(true), child: const Text('Send'))),
          ]),
        ),
      ),
      body: ListView(padding: const EdgeInsets.all(16), children: [
        // What the checks found comes first, so it is seen before the photo.
        if (quality.ok)
          const Notice('The photo looks sharp and evenly lit. Check every line is readable, then send it.')
        else
          Notice('${quality.warnings.join('; ')}. Retake it if you can: a clear photo is read more accurately. '
              'You can still send it, and the pharmacy will see this warning.', error: true),
        const SizedBox(height: 12),
        ClipRRect(borderRadius: BorderRadius.circular(8), child: Image.memory(photo, fit: BoxFit.contain)),
        const SizedBox(height: 16),
        Text('Use synthetic prescriptions only. The photo is read by an AI service on the PharmaLens server.',
            style: Theme.of(context).textTheme.bodySmall),
      ]),
    );
  }
}

import 'package:flutter/material.dart';

import '../l10n.dart';
import '../widgets/code_display.dart';

/// A one-time code for the pharmacy to scan instead of typing the NIC. Scanning it only asks: the request
/// then appears in the app to allow or decline, and this screen closes so it can be answered.
class ShareCodeScreen extends StatelessWidget {
  const ShareCodeScreen({super.key});

  @override
  Widget build(BuildContext context) {
    final l = context.l10n;
    return CodeDisplayScreen(
      title: l.codeShareTitle,
      heading: l.codeShareHeading,
      body: l.codeShareBody,
      qrKey: const Key('share-qr'),
      qrLabel: l.codeShareQrLabel,
      create: (client) async {
        final code = await client.shareCode();
        return OneTimeCode(qr: code.qr, expiresAt: code.expiresAt);
      },
    );
  }
}

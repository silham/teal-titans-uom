/// What a scanned QR code is. The phone never looks anything up itself: it sends patient codes to the API.
enum CodeKind { pairing, patient, ePrescription, unknown }

CodeKind kindOf(String raw) {
  final code = raw.trim();
  if (code.startsWith('pharmalens-pair:')) return CodeKind.pairing;
  if (code.startsWith('pharmalens:consent:')) return CodeKind.patient;
  if (code.startsWith('pharmalens:erx:')) return CodeKind.ePrescription;
  return CodeKind.unknown;
}

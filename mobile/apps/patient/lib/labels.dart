import 'package:pharmalens_api/pharmalens_api.dart';

/// Wording shared with the web patient page (web/app/me/page.tsx, web/components/RecordEntries.tsx).
const scopeLabel = {
  'allergies': 'Allergies',
  'active_medications': 'Current medicines',
  'vitals': 'Weight, height and blood type',
  'history': 'Medical history',
  'past_prescriptions': 'Past prescriptions',
};

const actionLabel = {
  'patient.read': 'Viewed your record',
  'patient.read_refused': 'Tried to view your record without consent (refused)',
  'patient.admin_opened': 'A PharmaLens administrator opened your record',
  'consent.requested': 'Asked for access',
  'consent.granted': 'Access given',
  'consent.denied': 'Access declined',
  'consent.revoked': 'Access stopped',
  'consent.code_rejected': 'A wrong code was entered',
  'consent.cancelled': 'Request withdrawn',
  'record.entry_added': 'Added to your record',
  'record.entry_ended': 'Removed an entry from your current record',
  'dispense.recorded': 'Recorded the medicines it gave you',
  'patient.allergies_recorded': 'Added allergies to your record',
  'patient.medications_recorded': 'Added current medicines to your record',
  'erx.issued': 'Wrote you a prescription',
  'erx.redeemed': 'Opened your prescription with its code',
  'erx.cancelled': 'Cancelled a prescription',
};

String purposeLabel(String purpose) => purpose == 'dispense' ? 'checking a prescription' : 'a consultation';

String hoursLabel(int hours) {
  if (hours % 24 == 0) {
    final days = hours ~/ 24;
    return days == 1 ? '1 day' : '$days days';
  }
  return hours == 1 ? '1 hour' : '$hours hours';
}

const _measure = {'weight_kg': ('Weight', ' kg'), 'height_cm': ('Height', ' cm'), 'blood_type': ('Blood type', '')};

String entryText(OwnEntry entry) {
  final b = entry.body;
  String? s(String key) => b[key] == null || '${b[key]}'.isEmpty ? null : '${b[key]}';
  switch (entry.kind) {
    case EntryKind.allergy:
      return [s('substance'), if (s('reaction') != null) '(${s('reaction')})'].whereType<String>().join(' ');
    case EntryKind.medication:
      return [s('name'), s('strength'), s('dose'), s('frequency')].whereType<String>().join(' ');
    case EntryKind.condition:
      return [s('name'), if (s('note') != null) '— ${s('note')}'].whereType<String>().join(' ');
    case EntryKind.vital:
      final (label, unit) = _measure[s('measure')] ?? (s('measure') ?? 'Measurement', '');
      return '$label: ${s('value')}$unit';
    case EntryKind.noKnownAllergies:
      return 'No known allergies';
    case EntryKind.noCurrentMedications:
      return 'Takes no medicines';
  }
}

/// Who added an entry, as its patient sees it.
String provenance(OwnEntry entry) {
  final org = entry.organisationName ?? 'a pharmacy or clinic';
  switch (entry.source) {
    case 'import':
      return 'From your earlier record';
    case 'patient':
      return 'Added by you';
    case 'doctor':
      return 'Added by ${entry.authorName ?? 'a doctor'} at $org';
    default:
      return entry.origin == 'dispensed' ? 'Dispensed by $org' : 'Added by $org from what you said there';
  }
}

const _months = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];

String formatTime(DateTime t) {
  final now = DateTime.now();
  final hour = t.hour % 12 == 0 ? 12 : t.hour % 12;
  final clock = '$hour:${t.minute.toString().padLeft(2, '0')} ${t.hour < 12 ? 'AM' : 'PM'}';
  final day = '${_months[t.month - 1]} ${t.day}${t.year == now.year ? '' : ', ${t.year}'}';
  if (t.year == now.year && t.month == now.month && t.day == now.day) return 'Today, $clock';
  return '$day, $clock';
}

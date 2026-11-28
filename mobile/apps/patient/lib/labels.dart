/// Wording for what the API sends, in the patient's language. The English follows the web patient page
/// (web/app/me/page.tsx, web/components/RecordEntries.tsx). Names, strengths and notes typed by people
/// are shown as written and never translated.
library;

import 'package:intl/intl.dart';
import 'package:pharmalens_api/pharmalens_api.dart';

import 'l10n.dart';

String scopeLabel(AppLocalizations l, String scope) => switch (scope) {
      'allergies' => l.scopeAllergies,
      'active_medications' => l.scopeActiveMedications,
      'vitals' => l.scopeVitals,
      'history' => l.scopeHistory,
      'past_prescriptions' => l.scopePastPrescriptions,
      _ => scope,
    };

String actionLabel(AppLocalizations l, String action) => switch (action) {
      'patient.read' => l.actionPatientRead,
      'patient.read_refused' => l.actionPatientReadRefused,
      'patient.admin_opened' => l.actionAdminOpened,
      'consent.requested' => l.actionConsentRequested,
      'consent.granted' => l.actionConsentGranted,
      'consent.denied' => l.actionConsentDenied,
      'consent.revoked' => l.actionConsentRevoked,
      'consent.code_rejected' => l.actionCodeRejected,
      'consent.cancelled' => l.actionConsentCancelled,
      'record.entry_added' => l.actionEntryAdded,
      'record.entry_ended' => l.actionEntryEnded,
      'dispense.recorded' => l.actionDispenseRecorded,
      'patient.allergies_recorded' => l.actionAllergiesRecorded,
      'patient.medications_recorded' => l.actionMedicationsRecorded,
      'erx.issued' => l.actionErxIssued,
      'erx.redeemed' => l.actionErxRedeemed,
      'erx.cancelled' => l.actionErxCancelled,
      _ => l.actionOther,
    };

String purposeText(AppLocalizations l, String purpose) =>
    purpose == 'dispense' ? l.purposeDispense : l.purposeConsult;

String purposeTitle(AppLocalizations l, String purpose) =>
    purpose == 'dispense' ? l.purposeDispenseTitle : l.purposeConsultTitle;

String hoursLabel(AppLocalizations l, int hours) => hours % 24 == 0 ? l.days(hours ~/ 24) : l.hours(hours);

/// "Female", "Male" or "Other"; null when the record does not say.
String? sexLabel(AppLocalizations l, String? sex) => switch (sex) {
      'F' => l.sexFemale,
      'M' => l.sexMale,
      'X' => l.sexOther,
      _ => null,
    };

String entryText(AppLocalizations l, OwnEntry entry) {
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
      final value = s('value') ?? '';
      return switch (s('measure')) {
        'weight_kg' => l.measureWeightValue(value),
        'height_cm' => l.measureHeightValue(value),
        'blood_type' => l.measureBloodValue(value),
        final other => l.measureOtherValue(other ?? l.measureOther, value),
      };
    case EntryKind.noKnownAllergies:
      return l.entryNoKnownAllergies;
    case EntryKind.noCurrentMedications:
      return l.entryNoMedicines;
  }
}

/// Who added an entry, as its patient sees it.
String provenance(AppLocalizations l, OwnEntry entry) {
  final org = entry.organisationName ?? l.provSomeOrganisation;
  switch (entry.source) {
    case 'import':
      return l.provImport;
    case 'patient':
      return l.provYou;
    case 'doctor':
      return l.provDoctor(entry.authorName ?? l.provSomeDoctor, org);
    default:
      return entry.origin == 'dispensed' ? l.provDispensed(org) : l.provStated(org);
  }
}

/// What became of an entry that is no longer current.
String pastReason(AppLocalizations l, OwnEntry entry) {
  if (entry.status == 'entered_in_error') return l.entryEnteredInError;
  if (entry.status != 'ended') return l.entryCourseFinished;
  return entry.endedByRole == null ? l.entryEnded : l.entryEndedBy(entry.endedByRole!);
}

/// "1, TDS, when needed, for 5 days".
String directions(AppLocalizations l, EPrescriptionLine line) => [
      ?line.dose,
      ?line.frequency,
      if (line.asNeeded) l.directionAsNeeded,
      if (line.duration != null) l.directionDuration(line.duration!),
    ].join(', ');

bool _sameDay(DateTime a, DateTime b) => a.year == b.year && a.month == b.month && a.day == b.day;

/// "Today", "Nov 27" or "Nov 27, 2025", in the phone's time zone.
String formatDay(AppLocalizations l, DateTime t) {
  final now = DateTime.now();
  if (_sameDay(t, now)) return l.today;
  return (t.year == now.year ? DateFormat.MMMd(l.localeName) : DateFormat.yMMMd(l.localeName)).format(t);
}

String formatClock(AppLocalizations l, DateTime t) => DateFormat.jm(l.localeName).format(t);

String formatTime(AppLocalizations l, DateTime t) {
  final clock = formatClock(l, t);
  return _sameDay(t, DateTime.now()) ? l.timeToday(clock) : l.timeOn(formatDay(l, t), clock);
}

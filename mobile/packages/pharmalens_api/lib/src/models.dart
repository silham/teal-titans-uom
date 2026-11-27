// Typed replies of the PharmaLens API, mirroring project/pharmalens/api/schemas.py.
//
// `contract` below lists, for each schema in docs/openapi.json, the fields this client reads and
// whether each may be null. test/contract_test.dart fails when the API document disagrees, so a
// server change cannot silently break the apps.
//
// A null list means "not known"; an empty list means "none recorded". Never collapse the two.

typedef Json = Map<String, dynamic>;

DateTime _time(Object? v) => DateTime.parse(v as String).toLocal();
DateTime? _timeOrNull(Object? v) => v == null ? null : _time(v);
List<String> _strings(Object? v) => (v as List).cast<String>();
List<T>? _listOrNull<T>(Object? v, T Function(Json) parse) =>
    v == null ? null : (v as List).map((e) => parse(e as Json)).toList();
List<T> _list<T>(Object? v, T Function(Json) parse) => (v as List).map((e) => parse(e as Json)).toList();

/// Field name -> may be null, per schema. Checked against docs/openapi.json.
const Map<String, Map<String, bool>> contract = {
  'Account': {'account_id': false, 'display_name': false, 'email': false, 'kind': false, 'patient_id': true},
  'TokenPair': {'access_token': false, 'refresh_token': false, 'expires_in': false, 'account': true},
  'StatusReply': {'status': false, 'message': true},
  'EntryCreated': {'entry_id': false},
  'Allergy': {'substance': false, 'allergy_class': true, 'reaction': true},
  'ActiveMedication': {'name': false, 'strength': true, 'dose': true, 'frequency': true},
  'Condition': {'name': false, 'note': true},
  'PatientContext': {
    'patient_id': false, 'name': true, 'age': true, 'sex': true, 'allergies': true, 'active_medications': true,
    'weight_kg': true, 'height_cm': true, 'blood_type': true, 'conditions': true,
  },
  'OwnEntry': {
    'entry_id': false, 'kind': false, 'body': false, 'source': false, 'origin': false, 'status': false,
    'current': false, 'own': false, 'created_at': false, 'valid_until': true, 'organisation_name': true,
    'author_name': true, 'ended_at': true, 'ended_by_role': true, 'end_reason': true, 'disputed_at': true,
    'dispute_note': true,
  },
  'DispensedItem': {'line_no': false, 'name': true, 'strength': true, 'dose': true, 'frequency': true, 'duration': true},
  'OwnDispense': {'dispense_id': false, 'organisation_name': false, 'created_at': false, 'items': false},
  'Profile': {'record': true, 'entries': false, 'dispensed': false, 'nic_masked': true, 'account': false},
  'PendingRequest': {
    'request_id': false, 'purpose': false, 'scope': false, 'duration_hours': false, 'created_at': false,
    'expires_at': false, 'organisation_name': false, 'organisation_kind': false, 'requester_name': false,
  },
  'ApprovalReply': {'grant_id': false, 'scope': false, 'duration_hours': false},
  'Grant': {
    'grant_id': false, 'purpose': false, 'scope': false, 'method': false, 'created_at': false, 'expires_at': false,
    'revoked_at': true, 'organisation_name': false, 'organisation_kind': false, 'live': false,
  },
  'AccessLogEntry': {'at': false, 'action': false, 'note': true, 'organisation_name': true, 'actor_name': true, 'actor_role': false},
  'Device': {'device_id': false, 'platform': false, 'has_push': false},
  'ShareCode': {'code': false, 'qr': false, 'expires_at': false},
  'ScannerPairing': {'access_token': false, 'refresh_token': false, 'device_id': false, 'member_name': false, 'organisation_name': true},
  'ScannerMe': {'device_id': false, 'member_name': false, 'organisation_name': false},
  'CaptureSessionRef': {'session_id': false, 'purpose': false, 'created_at': false, 'expires_at': false},
  'ScanSent': {'scan_id': false, 'delivered': false, 'message': false},
  'EPrescriptionLine': {
    'line_no': false, 'drug_name': false, 'strength': true, 'form': true, 'dose': true, 'frequency': true,
    'duration': true, 'as_needed': true,
  },
  'PatientEPrescription': {
    'e_prescription_id': false, 'doctor_name': false, 'clinic_name': false, 'issued_at': false, 'expires_at': false,
    'state': false, 'items': false, 'note': true, 'filled_at': true, 'filled_by_name': true, 'cancel_reason': true,
  },
  'EPrescriptionCode': {'code': false, 'display': false, 'qr': false, 'expires_at': false},
};

class Account {
  Account({required this.accountId, required this.displayName, required this.email, required this.kind, this.patientId});
  final String accountId, displayName, email, kind;
  final String? patientId;
  factory Account.fromJson(Json j) => Account(
      accountId: j['account_id'] as String, displayName: j['display_name'] as String, email: j['email'] as String,
      kind: j['kind'] as String, patientId: j['patient_id'] as String?);
}

class TokenPair {
  TokenPair({required this.accessToken, required this.refreshToken, required this.expiresIn, this.account});
  final String accessToken, refreshToken;
  final int expiresIn;
  final Account? account;
  factory TokenPair.fromJson(Json j) => TokenPair(
      accessToken: j['access_token'] as String, refreshToken: j['refresh_token'] as String,
      expiresIn: j['expires_in'] as int, account: j['account'] == null ? null : Account.fromJson(j['account'] as Json));
}

class StatusReply {
  StatusReply(this.status, this.message);
  final String status;
  final String? message;
  factory StatusReply.fromJson(Json j) => StatusReply(j['status'] as String, j['message'] as String?);
}

class Allergy {
  Allergy({required this.substance, this.allergyClass, this.reaction});
  final String substance;
  final String? allergyClass, reaction;
  factory Allergy.fromJson(Json j) =>
      Allergy(substance: j['substance'] as String, allergyClass: j['allergy_class'] as String?, reaction: j['reaction'] as String?);
}

class ActiveMedication {
  ActiveMedication({required this.name, this.strength, this.dose, this.frequency});
  final String name;
  final String? strength, dose, frequency;
  factory ActiveMedication.fromJson(Json j) => ActiveMedication(
      name: j['name'] as String, strength: j['strength'] as String?, dose: j['dose'] as String?,
      frequency: j['frequency'] as String?);
}

class Condition {
  Condition({required this.name, this.note});
  final String name;
  final String? note;
  factory Condition.fromJson(Json j) => Condition(name: j['name'] as String, note: j['note'] as String?);
}

/// The record as screening sees it. A null list is "not known"; an empty list is "none recorded".
class PatientContext {
  PatientContext({
    required this.patientId, this.name, this.age, this.sex, this.allergies, this.activeMedications,
    this.weightKg, this.heightCm, this.bloodType, this.conditions,
  });
  final String patientId;
  final String? name, sex, bloodType;
  final int? age;
  final double? weightKg, heightCm;
  final List<Allergy>? allergies;
  final List<ActiveMedication>? activeMedications;
  final List<Condition>? conditions;
  factory PatientContext.fromJson(Json j) => PatientContext(
        patientId: j['patient_id'] as String, name: j['name'] as String?, age: j['age'] as int?, sex: j['sex'] as String?,
        allergies: _listOrNull(j['allergies'], Allergy.fromJson),
        activeMedications: _listOrNull(j['active_medications'], ActiveMedication.fromJson),
        weightKg: (j['weight_kg'] as num?)?.toDouble(), heightCm: (j['height_cm'] as num?)?.toDouble(),
        bloodType: j['blood_type'] as String?, conditions: _listOrNull(j['conditions'], Condition.fromJson),
      );
}

enum EntryKind { allergy, medication, condition, vital, noKnownAllergies, noCurrentMedications }

const _kindNames = {
  'allergy': EntryKind.allergy, 'medication': EntryKind.medication, 'condition': EntryKind.condition,
  'vital': EntryKind.vital, 'no_known_allergies': EntryKind.noKnownAllergies,
  'no_current_medications': EntryKind.noCurrentMedications,
};

extension EntryKindWire on EntryKind {
  String get wire => _kindNames.entries.firstWhere((e) => e.value == this).key;
}

/// A record entry as its patient sees it: what it says, who added it, and what became of it.
class OwnEntry {
  OwnEntry({
    required this.entryId, required this.kind, required this.body, required this.source, required this.origin,
    required this.status, required this.current, required this.own, required this.createdAt, this.validUntil,
    this.organisationName, this.authorName, this.endedAt, this.endedByRole, this.endReason, this.disputedAt,
    this.disputeNote,
  });
  final String entryId, source, origin, status;
  final EntryKind kind;
  final Json body;
  final bool current, own;
  final DateTime createdAt;
  final DateTime? validUntil, endedAt, disputedAt;
  final String? organisationName, authorName, endedByRole, endReason, disputeNote;

  bool get disputed => disputedAt != null;

  factory OwnEntry.fromJson(Json j) => OwnEntry(
        entryId: j['entry_id'] as String, kind: _kindNames[j['kind']]!, body: (j['body'] as Json?) ?? {},
        source: j['source'] as String, origin: j['origin'] as String, status: j['status'] as String,
        current: j['current'] as bool, own: j['own'] as bool, createdAt: _time(j['created_at']),
        validUntil: _timeOrNull(j['valid_until']), organisationName: j['organisation_name'] as String?,
        authorName: j['author_name'] as String?, endedAt: _timeOrNull(j['ended_at']),
        endedByRole: j['ended_by_role'] as String?, endReason: j['end_reason'] as String?,
        disputedAt: _timeOrNull(j['disputed_at']), disputeNote: j['dispute_note'] as String?,
      );
}

class DispensedItem {
  DispensedItem({required this.lineNo, this.name, this.strength, this.dose, this.frequency, this.duration});
  final int lineNo;
  final String? name, strength, dose, frequency, duration;
  factory DispensedItem.fromJson(Json j) => DispensedItem(
      lineNo: j['line_no'] as int, name: j['name'] as String?, strength: j['strength'] as String?,
      dose: j['dose'] as String?, frequency: j['frequency'] as String?, duration: j['duration'] as String?);
}

class OwnDispense {
  OwnDispense({required this.dispenseId, required this.organisationName, required this.createdAt, required this.items});
  final String dispenseId, organisationName;
  final DateTime createdAt;
  final List<DispensedItem> items;
  factory OwnDispense.fromJson(Json j) => OwnDispense(
      dispenseId: j['dispense_id'] as String, organisationName: j['organisation_name'] as String,
      createdAt: _time(j['created_at']), items: _list(j['items'], DispensedItem.fromJson));
}

class Profile {
  Profile({this.record, required this.entries, required this.dispensed, this.nicMasked, required this.account});
  final PatientContext? record;
  final List<OwnEntry> entries;
  final List<OwnDispense> dispensed;
  final String? nicMasked;
  final Account account;
  factory Profile.fromJson(Json j) => Profile(
        record: j['record'] == null ? null : PatientContext.fromJson(j['record'] as Json),
        entries: _list(j['entries'], OwnEntry.fromJson), dispensed: _list(j['dispensed'], OwnDispense.fromJson),
        nicMasked: j['nic_masked'] as String?, account: Account.fromJson(j['account'] as Json),
      );
}

class PendingRequest {
  PendingRequest({
    required this.requestId, required this.purpose, required this.scope, required this.durationHours,
    required this.createdAt, required this.expiresAt, required this.organisationName,
    required this.organisationKind, required this.requesterName,
  });
  final String requestId, purpose, organisationName, organisationKind, requesterName;
  final List<String> scope;
  final int durationHours;
  final DateTime createdAt, expiresAt;
  factory PendingRequest.fromJson(Json j) => PendingRequest(
        requestId: j['request_id'] as String, purpose: j['purpose'] as String, scope: _strings(j['scope']),
        durationHours: j['duration_hours'] as int, createdAt: _time(j['created_at']), expiresAt: _time(j['expires_at']),
        organisationName: j['organisation_name'] as String, organisationKind: j['organisation_kind'] as String,
        requesterName: j['requester_name'] as String,
      );
}

class ApprovalReply {
  ApprovalReply({required this.grantId, required this.scope, required this.durationHours});
  final String grantId;
  final List<String> scope;
  final int durationHours;
  factory ApprovalReply.fromJson(Json j) => ApprovalReply(
      grantId: j['grant_id'] as String, scope: _strings(j['scope']), durationHours: j['duration_hours'] as int);
}

class Grant {
  Grant({
    required this.grantId, required this.purpose, required this.scope, required this.method, required this.createdAt,
    required this.expiresAt, this.revokedAt, required this.organisationName, required this.organisationKind,
    required this.live,
  });
  final String grantId, purpose, method, organisationName, organisationKind;
  final List<String> scope;
  final DateTime createdAt, expiresAt;
  final DateTime? revokedAt;
  final bool live;
  factory Grant.fromJson(Json j) => Grant(
        grantId: j['grant_id'] as String, purpose: j['purpose'] as String, scope: _strings(j['scope']),
        method: j['method'] as String, createdAt: _time(j['created_at']), expiresAt: _time(j['expires_at']),
        revokedAt: _timeOrNull(j['revoked_at']), organisationName: j['organisation_name'] as String,
        organisationKind: j['organisation_kind'] as String, live: j['live'] as bool,
      );
}

class AccessLogEntry {
  AccessLogEntry({required this.at, required this.action, this.note, this.organisationName, this.actorName, required this.actorRole});
  final DateTime at;
  final String action, actorRole;
  final String? note, organisationName, actorName;
  factory AccessLogEntry.fromJson(Json j) => AccessLogEntry(
      at: _time(j['at']), action: j['action'] as String, note: j['note'] as String?,
      organisationName: j['organisation_name'] as String?, actorName: j['actor_name'] as String?,
      actorRole: j['actor_role'] as String);
}

class Device {
  Device({required this.deviceId, required this.platform, required this.hasPush});
  final String deviceId, platform;
  final bool hasPush;
  factory Device.fromJson(Json j) =>
      Device(deviceId: j['device_id'] as String, platform: j['platform'] as String, hasPush: j['has_push'] as bool);
}

/// A one-time code for the patient to show at the pharmacy instead of their NIC.
class ShareCode {
  ShareCode({required this.code, required this.qr, required this.expiresAt});
  final String code, qr;
  final DateTime expiresAt;
  factory ShareCode.fromJson(Json j) =>
      ShareCode(code: j['code'] as String, qr: j['qr'] as String, expiresAt: _time(j['expires_at']));
}

// --- e-prescriptions -------------------------------------------------------------------

class EPrescriptionLine {
  EPrescriptionLine({required this.lineNo, required this.drugName, this.strength, this.form, this.dose, this.frequency,
      this.duration, this.asNeeded = false});
  final int lineNo;
  final String drugName;
  final String? strength, form, dose, frequency, duration;
  final bool asNeeded;
  factory EPrescriptionLine.fromJson(Json j) => EPrescriptionLine(
      lineNo: j['line_no'] as int, drugName: j['drug_name'] as String, strength: j['strength'] as String?,
      form: j['form'] as String?, dose: j['dose'] as String?, frequency: j['frequency'] as String?,
      duration: j['duration'] as String?, asNeeded: (j['as_needed'] as bool?) ?? false);

  /// "Amoxil 500 mg capsule" and "1, TDS, for 5 days".
  String get title => [drugName, strength, form].whereType<String>().join(' ');
  String get directions => [
        if (dose != null) dose!,
        if (frequency != null) frequency!,
        if (asNeeded) 'when needed',
        if (duration != null) 'for $duration',
      ].join(', ');
}

/// What a pharmacy can still do with an e-prescription.
enum EPrescriptionState {
  issued('Ready to fill'),
  filled('Filled'),
  cancelled('Cancelled'),
  expired('Expired');

  const EPrescriptionState(this.label);
  final String label;
  static EPrescriptionState parse(String wire) => values.byName(wire);
}

class PatientEPrescription {
  PatientEPrescription({required this.id, required this.doctorName, required this.clinicName, required this.issuedAt,
      required this.expiresAt, required this.state, required this.items, this.note, this.filledAt, this.filledByName,
      this.cancelReason});
  final String id, doctorName, clinicName;
  final DateTime issuedAt, expiresAt;
  final EPrescriptionState state;
  final List<EPrescriptionLine> items;
  final String? note, filledByName, cancelReason;
  final DateTime? filledAt;
  factory PatientEPrescription.fromJson(Json j) => PatientEPrescription(
      id: j['e_prescription_id'] as String, doctorName: j['doctor_name'] as String,
      clinicName: j['clinic_name'] as String, issuedAt: _time(j['issued_at']), expiresAt: _time(j['expires_at']),
      state: EPrescriptionState.parse(j['state'] as String), items: _list(j['items'], EPrescriptionLine.fromJson),
      note: j['note'] as String?, filledAt: _timeOrNull(j['filled_at']), filledByName: j['filled_by_name'] as String?,
      cancelReason: j['cancel_reason'] as String?);
}

/// A one-time code to show at the pharmacy for one e-prescription: as a QR code, or read out.
class EPrescriptionCode {
  EPrescriptionCode({required this.code, required this.display, required this.qr, required this.expiresAt});
  final String code, display, qr;
  final DateTime expiresAt;
  factory EPrescriptionCode.fromJson(Json j) => EPrescriptionCode(
      code: j['code'] as String, display: j['display'] as String, qr: j['qr'] as String,
      expiresAt: _time(j['expires_at']));
}

// --- the pharmacy scanner app ---------------------------------------------------------

class ScannerPairing {
  ScannerPairing({required this.deviceId, required this.memberName, this.organisationName});
  final String deviceId, memberName;
  final String? organisationName;
  factory ScannerPairing.fromJson(Json j) => ScannerPairing(
      deviceId: j['device_id'] as String, memberName: j['member_name'] as String,
      organisationName: j['organisation_name'] as String?);
}

class ScannerMe {
  ScannerMe({required this.deviceId, required this.memberName, required this.organisationName});
  final String deviceId, memberName, organisationName;
  factory ScannerMe.fromJson(Json j) => ScannerMe(
      deviceId: j['device_id'] as String, memberName: j['member_name'] as String,
      organisationName: j['organisation_name'] as String);
}

/// A web page at the desk waiting for this phone.
class CaptureSessionRef {
  CaptureSessionRef({required this.sessionId, required this.purpose, required this.createdAt, required this.expiresAt});
  final String sessionId, purpose; // purpose: prescription_image, patient_code or e_prescription
  final DateTime createdAt, expiresAt;
  factory CaptureSessionRef.fromJson(Json j) => CaptureSessionRef(
      sessionId: j['session_id'] as String, purpose: j['purpose'] as String,
      createdAt: _time(j['created_at']), expiresAt: _time(j['expires_at']));
}

class ScanSent {
  ScanSent({required this.scanId, required this.delivered, required this.message});
  final String scanId, delivered, message; // delivered: desk or tray
  factory ScanSent.fromJson(Json j) =>
      ScanSent(scanId: j['scan_id'] as String, delivered: j['delivered'] as String, message: j['message'] as String);
}

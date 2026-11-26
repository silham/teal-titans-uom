/// Push notifications for consent requests.
///
/// Not connected yet: Firebase Cloud Messaging needs the PharmaLens Firebase project and an Apple push key
/// (see docs/MOBILE.md). Until then the app registers the phone without a push token and checks for
/// requests every few seconds while it is open.
abstract class PushService {
  /// The token to send to the API, or null when push is not available.
  Future<String?> token();
}

class NoPush implements PushService {
  const NoPush();
  @override
  Future<String?> token() async => null;
}

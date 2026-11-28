import 'package:flutter/material.dart';
import 'package:pharmalens_api/pharmalens_api.dart';
import 'package:pharmalens_flutter/pharmalens_flutter.dart';

import '../app_state.dart';
import '../l10n.dart';
import '../widgets/activity_tile.dart';
import '../widgets/feedback.dart';
import '../widgets/request_card.dart';
import 'share_code.dart';

class _Summary {
  const _Summary({required this.name, required this.canSee, required this.activePrescriptions, required this.recent});
  final String name;
  final int canSee, activePrescriptions;
  final List<AccessLogEntry> recent;
}

Future<_Summary> _loadSummary(PharmaLensClient client) async {
  final profile = await client.profile();
  final grants = await client.grants();
  final prescriptions = await client.prescriptions();
  final log = await client.accessLog();
  return _Summary(
    name: profile.record?.name ?? profile.account.displayName,
    canSee: {for (final g in grants.where((g) => g.live)) g.organisationName}.length,
    activePrescriptions: prescriptions.where((p) => p.state == EPrescriptionState.issued).length,
    recent: ([...log]..sort((a, b) => b.at.compareTo(a.at))).take(3).toList(),
  );
}

/// What needs the patient's attention first: requests to answer, then the two things they do at a
/// pharmacy, then a summary.
class HomeTab extends StatefulWidget {
  const HomeTab({super.key});
  @override
  State<HomeTab> createState() => _HomeTabState();
}

class _HomeTabState extends State<HomeTab> {
  _Summary? _summary;
  bool _failed = false;
  Object? _loadedFor;
  int _latest = 0;

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    final state = AppScope.of(context);
    // Reload when something changed here, the tab is reopened, or the connection comes back.
    final key = (state.revision, state.opened(AppTab.home), state.pendingError == null);
    if (key != _loadedFor) {
      _loadedFor = key;
      _load();
    }
  }

  Future<void> _load() async {
    final mine = ++_latest;
    final state = AppScope.read(context);
    try {
      final summary = await _loadSummary(state.client);
      if (mounted && mine == _latest) {
        setState(() {
          _summary = summary;
          _failed = false;
        });
      }
    } on SignedOutException {
      state.signedOutByServer();
    } catch (_) {
      if (mounted && mine == _latest) setState(() => _failed = true);
    }
  }

  @override
  Widget build(BuildContext context) {
    final state = AppScope.of(context);
    final l = context.l10n;
    final summary = _summary;
    final offline = state.pendingError != null;
    final stats = [
      (Icons.shield_outlined, summary?.canSee, l.statAccess, () => state.openTab(AppTab.access)),
      (Icons.notifications_outlined, state.pendingChecked && !offline ? state.pending.length : null,
          l.statRequests, null),
      (Icons.medication_outlined, summary?.activePrescriptions, l.statPrescriptions,
          () => state.openTab(AppTab.prescriptions)),
    ];
    return Scaffold(
      appBar: AppBar(
        title: Row(children: [
          const BrandMark(size: 30),
          const SizedBox(width: Space.sm),
          Flexible(child: Text(l.appTitle)),
        ]),
      ),
      body: RefreshIndicator(
        onRefresh: () async {
          await state.refreshPending();
          await _load();
        },
        child: ListView(
          physics: const AlwaysScrollableScrollPhysics(),
          padding: const EdgeInsets.only(bottom: Space.xl),
          children: [
            PageHeader(
              icon: Icons.health_and_safety_outlined,
              title: summary == null ? l.homeTitle : l.homeGreeting(summary.name),
              subtitle: l.tagline,
            ),
            if (offline)
              Padding(
                padding: const EdgeInsets.symmetric(horizontal: Space.lg, vertical: Space.xs),
                child: Notice(l.homeOffline, warning: true, icon: Icons.cloud_off),
              ),
            for (final request in state.pending)
              _Arrive(key: ValueKey(request.requestId), child: RequestCard(request: request)),
            // "Nobody is asking" only when the last check actually got an answer.
            if (state.pending.isEmpty && state.pendingChecked && !offline)
              Card(
                child: ListTile(
                  contentPadding: const EdgeInsets.symmetric(horizontal: Space.lg, vertical: Space.sm),
                  leading: const IconTile(Icons.check),
                  title: Text(l.homeNoRequestsTitle),
                  subtitle: Text(l.homeNoRequestsBody),
                ),
              ),
            Padding(
              padding: const EdgeInsets.fromLTRB(Space.lg, Space.sm, Space.lg, Space.md),
              child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
                FilledButton.icon(
                  icon: const Icon(Icons.qr_code_2),
                  onPressed: () => Navigator.of(context)
                      .push(MaterialPageRoute<void>(builder: (_) => const ShareCodeScreen())),
                  label: Text(l.showMyCode),
                ),
                const SizedBox(height: Space.sm),
                OutlinedButton.icon(
                  icon: const Icon(Icons.receipt_long_outlined),
                  onPressed: () => state.openTab(AppTab.prescriptions),
                  label: Text(l.myPrescriptions),
                ),
              ]),
            ),
            Padding(
              padding: const EdgeInsets.symmetric(horizontal: Space.lg),
              child: _Stats(stats),
            ),
            if (_failed && !offline)
              Padding(
                padding: const EdgeInsets.fromLTRB(Space.lg, Space.sm, Space.lg, 0),
                child: Notice(l.summaryFailed, warning: true),
              ),
            if (summary != null && summary.recent.isNotEmpty) ...[
              SectionHeading(l.recentActivity,
                  action: TextButton(onPressed: () => state.openTab(AppTab.access), child: Text(l.seeAll))),
              Card(
                child: Column(children: [for (final e in summary.recent) ActivityTile(e, showDay: true)]),
              ),
            ],
          ],
        ),
      ),
    );
  }
}

typedef _Stat = (IconData icon, int? value, String label, VoidCallback? onTap);

/// The summary numbers side by side, or as rows when large text or a long word would not fit a column.
class _Stats extends StatelessWidget {
  const _Stats(this.stats);
  final List<_Stat> stats;

  /// True when no label would have to break inside a word in a column this wide.
  bool _wordsFit(BuildContext context, double width) => stats.every((stat) {
        final painter = TextPainter(
          text: TextSpan(text: stat.$3, style: Theme.of(context).textTheme.bodySmall),
          textDirection: Directionality.of(context),
          textScaler: MediaQuery.textScalerOf(context),
        )..layout();
        final longestWord = painter.minIntrinsicWidth;
        painter.dispose();
        return longestWord <= width;
      });

  @override
  Widget build(BuildContext context) => LayoutBuilder(builder: (context, box) {
        // Each column less the gaps between cards, the card's padding and its border.
        final column = (box.maxWidth - (stats.length - 1) * Space.sm) / stats.length - 2 * Space.md - 2;
        if (largeText(context) || !_wordsFit(context, column)) {
          return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            for (final (i, (icon, value, label, onTap)) in stats.indexed) ...[
              if (i > 0) const SizedBox(height: Space.sm),
              StatCard(icon: icon, value: value, label: label, onTap: onTap, horizontal: true),
            ],
          ]);
        }
        return IntrinsicHeight(
          child: Row(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            for (final (i, (icon, value, label, onTap)) in stats.indexed) ...[
              if (i > 0) const SizedBox(width: Space.sm),
              Expanded(child: StatCard(icon: icon, value: value, label: label, onTap: onTap)),
            ],
          ]),
        );
      });
}

/// A new request fades and slides in, so its arrival is noticed.
class _Arrive extends StatelessWidget {
  const _Arrive({super.key, required this.child});
  final Widget child;

  @override
  Widget build(BuildContext context) {
    if (MediaQuery.disableAnimationsOf(context)) return child;
    return TweenAnimationBuilder<double>(
      tween: Tween(begin: 0, end: 1),
      duration: const Duration(milliseconds: 350),
      curve: Curves.easeOut,
      builder: (context, t, child) =>
          Opacity(opacity: t, child: Transform.translate(offset: Offset(0, (1 - t) * 16), child: child)),
      child: child,
    );
  }
}

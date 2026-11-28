import 'package:flutter/material.dart';

import '../app_state.dart';
import '../l10n.dart';
import 'access.dart';
import 'account.dart';
import 'home_tab.dart';
import 'prescriptions.dart';
import 'record.dart';

/// The signed-in app: five tabs, with a banner when a request arrives while another tab is open.
class HomeScreen extends StatelessWidget {
  const HomeScreen({super.key});

  @override
  Widget build(BuildContext context) {
    final state = AppScope.of(context);
    final l = context.l10n;
    final waiting = state.pending.length;
    Widget bell(IconData icon) => Badge(
          isLabelVisible: waiting > 0,
          label: Text('$waiting', semanticsLabel: l.waitingRequests(waiting)),
          child: Icon(icon),
        );
    NavigationDestination tab(IconData icon, IconData selected, String label) =>
        NavigationDestination(icon: Icon(icon), selectedIcon: Icon(selected), label: label);
    return Scaffold(
      body: IndexedStack(index: state.tab.index, children: const [
        HomeTab(),
        PrescriptionsScreen(),
        RecordScreen(),
        AccessScreen(),
        AccountScreen(),
      ]),
      bottomNavigationBar: Column(mainAxisSize: MainAxisSize.min, children: [
        // Never take the patient away from what they are doing; tell them, and let them choose.
        if (waiting > 0 && state.tab != AppTab.home)
          Semantics(
            liveRegion: true,
            container: true,
            child: MaterialBanner(
              leading: const Icon(Icons.notifications_active_outlined),
              content: Text(l.requestTitle(state.pending.first.organisationName)),
              actions: [TextButton(onPressed: () => state.openTab(AppTab.home), child: Text(l.view))],
            ),
          ),
        NavigationBar(
          selectedIndex: state.tab.index,
          onDestinationSelected: (i) => state.openTab(AppTab.values[i]),
          destinations: [
            NavigationDestination(icon: bell(Icons.home_outlined), selectedIcon: bell(Icons.home), label: l.navHome),
            tab(Icons.receipt_long_outlined, Icons.receipt_long, l.navPrescriptions),
            tab(Icons.favorite_border, Icons.favorite, l.navRecord),
            tab(Icons.shield_outlined, Icons.shield, l.navAccess),
            tab(Icons.person_outline, Icons.person, l.navAccount),
          ],
        ),
      ]),
    );
  }
}

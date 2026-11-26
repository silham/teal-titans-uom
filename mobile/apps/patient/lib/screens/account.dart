import 'package:flutter/material.dart';
import 'package:pharmalens_api/pharmalens_api.dart';

import '../app_state.dart';
import 'home.dart';

class AccountScreen extends StatelessWidget {
  const AccountScreen({super.key});

  @override
  Widget build(BuildContext context) {
    final state = AppScope.of(context);
    return Scaffold(
      appBar: AppBar(title: const Text('Account')),
      body: Loader<Profile>(
        reloadOn: state.revision,
        load: state.client.profile,
        builder: (context, profile, reload) => ListView(children: [
          Card(
            child: Column(children: [
              ListTile(leading: const Icon(Icons.person_outline), title: Text(profile.account.displayName), subtitle: const Text('Name')),
              ListTile(leading: const Icon(Icons.mail_outline), title: Text(profile.account.email), subtitle: const Text('Email')),
              if (profile.nicMasked != null)
                ListTile(leading: const Icon(Icons.badge_outlined), title: Text(profile.nicMasked!), subtitle: const Text('NIC')),
            ]),
          ),
          const Card(
            child: ListTile(
              leading: Icon(Icons.notifications_off_outlined),
              title: Text('Notifications are not switched on yet'),
              subtitle: Text('While the app is open, new requests appear within a few seconds. You also get an email with a code.'),
            ),
          ),
          Padding(
            padding: const EdgeInsets.all(16),
            child: OutlinedButton.icon(
              icon: const Icon(Icons.logout),
              onPressed: () => state.signOut(),
              label: const Text('Sign out on this phone'),
            ),
          ),
          Padding(
            padding: const EdgeInsets.symmetric(horizontal: 16),
            child: Text('Prototype with synthetic data only. Not for clinical use.',
                textAlign: TextAlign.center, style: Theme.of(context).textTheme.bodySmall),
          ),
        ]),
      ),
    );
  }
}

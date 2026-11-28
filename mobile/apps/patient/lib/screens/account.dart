import 'package:flutter/material.dart';
import 'package:pharmalens_api/pharmalens_api.dart';
import 'package:pharmalens_flutter/pharmalens_flutter.dart';

import '../app_state.dart';
import '../l10n.dart';
import '../version.dart';
import '../widgets/feedback.dart';
import '../widgets/language_picker.dart';

class AccountScreen extends StatelessWidget {
  const AccountScreen({super.key});

  @override
  Widget build(BuildContext context) {
    final l = context.l10n;
    return Scaffold(
      appBar: AppBar(title: Text(l.accountTitle)),
      body: ListView(padding: const EdgeInsets.symmetric(vertical: Space.sm), children: [
        const _ProfileCard(),
        SectionCard(icon: Icons.translate, title: l.language, children: const [
          Padding(
            padding: EdgeInsets.symmetric(horizontal: Space.lg, vertical: Space.xs),
            child: Align(alignment: AlignmentDirectional.centerStart, child: LanguagePicker()),
          ),
        ]),
        Card(
          child: ListTile(
            contentPadding: const EdgeInsets.symmetric(horizontal: Space.lg, vertical: Space.sm),
            leading: const IconTile(Icons.notifications_off_outlined),
            title: Text(l.notificationsOffTitle),
            subtitle: Text(l.notificationsOffBody),
          ),
        ),
        SectionCard(icon: Icons.info_outline, title: l.about, children: [
          Padding(
            padding: const EdgeInsets.symmetric(horizontal: Space.lg, vertical: Space.sm),
            child: Notice(l.disclaimer, warning: true),
          ),
          ListTile(title: Text(l.version(appVersion))),
          ListTile(
            title: Text(l.licences),
            trailing: const Icon(Icons.chevron_right),
            onTap: () => showLicensePage(context: context, applicationName: l.appTitle, applicationVersion: appVersion),
          ),
        ]),
        const Padding(padding: EdgeInsets.all(Space.lg), child: _SignOutButton()),
      ]),
    );
  }
}

/// Name, email and masked NIC. It loads by itself, so the rest of the page works without a connection.
class _ProfileCard extends StatefulWidget {
  const _ProfileCard();
  @override
  State<_ProfileCard> createState() => _ProfileCardState();
}

class _ProfileCardState extends State<_ProfileCard> {
  Profile? _profile;
  Object? _error;
  Object? _loadedFor;

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    final state = AppScope.of(context);
    final key = (state.revision, state.opened(AppTab.account));
    if (key != _loadedFor) {
      _loadedFor = key;
      _load();
    }
  }

  Future<void> _load() async {
    final state = AppScope.read(context);
    try {
      final profile = await state.client.profile();
      if (mounted) {
        setState(() {
          _profile = profile;
          _error = null;
        });
      }
    } on SignedOutException {
      state.signedOutByServer();
    } catch (e) {
      if (mounted) setState(() => _error = e);
    }
  }

  @override
  Widget build(BuildContext context) {
    final l = context.l10n;
    final c = context.colors;
    final text = Theme.of(context).textTheme;
    final profile = _profile;
    if (profile == null) {
      return Card(
        child: Padding(
          padding: const EdgeInsets.all(Space.lg),
          child: _error == null
              ? Center(child: CircularProgressIndicator(semanticsLabel: l.loading))
              : Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
                  Notice(errorText(context, _error!), error: true),
                  const SizedBox(height: Space.sm),
                  OutlinedButton(
                    onPressed: () {
                      setState(() => _error = null);
                      _load();
                    },
                    child: Text(l.tryAgain),
                  ),
                ]),
        ),
      );
    }
    final name = profile.account.displayName.trim();
    Widget row(IconData icon, String label, String value) =>
        ListTile(leading: Icon(icon, color: c.muted), title: Text(value), subtitle: Text(label));
    return Card(
      child: Padding(
        padding: const EdgeInsets.symmetric(vertical: Space.md),
        child: Column(children: [
          ExcludeSemantics(
            child: CircleAvatar(
              radius: 32, backgroundColor: c.brandSoft, foregroundColor: c.onBrandSoft,
              child: Text(name.isEmpty ? '?' : name.characters.first.toUpperCase(), style: text.headlineMedium
                  ?.copyWith(color: c.onBrandSoft)),
            ),
          ),
          const SizedBox(height: Space.sm),
          row(Icons.person_outline, l.name, profile.account.displayName),
          row(Icons.mail_outline, l.emailLabel, profile.account.email),
          if (profile.nicMasked != null) row(Icons.badge_outlined, l.nic, profile.nicMasked!),
        ]),
      ),
    );
  }
}

class _SignOutButton extends StatefulWidget {
  const _SignOutButton();
  @override
  State<_SignOutButton> createState() => _SignOutButtonState();
}

class _SignOutButtonState extends State<_SignOutButton> {
  bool _busy = false;

  Future<void> _signOut() async {
    final l = context.l10n;
    final state = AppScope.read(context);
    final confirmed = await showDialog<bool>(
      context: context,
      builder: (context) => AlertDialog(
        scrollable: true,
        title: Text(l.signOutTitle),
        content: Text(l.signOutBody),
        actions: [
          TextButton(onPressed: () => Navigator.pop(context, false), child: Text(l.cancel)),
          FilledButton(onPressed: () => Navigator.pop(context, true), child: Text(l.signOutConfirm)),
        ],
      ),
    );
    if (confirmed != true || !mounted) return;
    setState(() => _busy = true);
    try {
      await state.signOut();
    } catch (e) {
      if (mounted) showError(context, e);
    }
    if (mounted) setState(() => _busy = false);
  }

  @override
  Widget build(BuildContext context) => OutlinedButton.icon(
        icon: const Icon(Icons.logout),
        onPressed: _busy ? null : _signOut,
        label: Text(context.l10n.signOut),
      );
}

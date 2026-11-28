import 'package:flutter/material.dart';
import 'package:pharmalens_flutter/pharmalens_flutter.dart';

import '../app_state.dart';
import '../l10n.dart';
import '../widgets/language_picker.dart';
import 'register.dart';

/// Three pages on a first run, explaining what the patient controls. It can be skipped.
class OnboardingScreen extends StatefulWidget {
  const OnboardingScreen({super.key});
  @override
  State<OnboardingScreen> createState() => _OnboardingScreenState();
}

class _OnboardingScreenState extends State<OnboardingScreen> {
  static const _count = 3;
  final _pages = PageController();
  int _page = 0;

  @override
  void dispose() {
    _pages.dispose();
    super.dispose();
  }

  void _next() {
    if (MediaQuery.disableAnimationsOf(context)) {
      _pages.jumpToPage(_page + 1);
    } else {
      _pages.nextPage(duration: const Duration(milliseconds: 300), curve: Curves.easeOut);
    }
  }

  Future<void> _createAccount() async {
    final navigator = Navigator.of(context);
    final state = AppScope.read(context);
    // Registration opens over the sign-in screen, which is where "back" should lead.
    navigator.push(MaterialPageRoute<void>(builder: (_) => const RegisterScreen()));
    await state.finishOnboarding();
  }

  @override
  Widget build(BuildContext context) {
    final l = context.l10n;
    final state = AppScope.read(context);
    final last = _page == _count - 1;
    final pages = [
      (Icons.shield_outlined, l.onboardDecideTitle, l.onboardDecideBody),
      (Icons.timer_off_outlined, l.onboardStopTitle, l.onboardStopBody),
      (Icons.qr_code_2, l.onboardCodesTitle, l.onboardCodesBody),
    ];
    return Scaffold(
      body: SafeArea(
        child: Column(children: [
          Padding(
            padding: const EdgeInsets.fromLTRB(Space.lg, Space.sm, Space.sm, 0),
            child: Row(children: [
              const BrandMark(size: 32),
              const SizedBox(width: Space.sm),
              Expanded(child: Text(l.appTitle, style: Theme.of(context).textTheme.titleLarge)),
              // Kept in place on the last page, where the buttons below do the same.
              Visibility(
                visible: !last, maintainSize: true, maintainAnimation: true, maintainState: true,
                child: TextButton(onPressed: state.finishOnboarding, child: Text(l.skip)),
              ),
            ]),
          ),
          Expanded(
            child: PageView(
              controller: _pages,
              onPageChanged: (page) => setState(() => _page = page),
              children: [
                for (final (i, (icon, title, body)) in pages.indexed)
                  _Page(icon: icon, title: title, body: body, footer: i == 0 ? const LanguagePicker(centred: true) : null),
              ],
            ),
          ),
          Semantics(
            label: l.pageOf(_page + 1, _count),
            child: Row(mainAxisAlignment: MainAxisAlignment.center, children: [
              for (var i = 0; i < _count; i++)
                AnimatedContainer(
                  duration: const Duration(milliseconds: 200),
                  margin: const EdgeInsets.all(Space.xs),
                  width: i == _page ? 24 : 8, height: 8,
                  decoration: BoxDecoration(
                      color: i == _page ? context.colors.brand : context.colors.lineStrong,
                      borderRadius: BorderRadius.circular(Radii.pill)),
                ),
            ]),
          ),
          Padding(
            padding: const EdgeInsets.all(Space.xl),
            child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
              if (!last)
                FilledButton(onPressed: _next, child: Text(l.next))
              else ...[
                FilledButton(onPressed: _createAccount, child: Text(l.createAccount)),
                const SizedBox(height: Space.md),
                OutlinedButton(onPressed: state.finishOnboarding, child: Text(l.haveAccount)),
              ],
            ]),
          ),
        ]),
      ),
    );
  }
}

class _Page extends StatelessWidget {
  const _Page({required this.icon, required this.title, required this.body, this.footer});
  final IconData icon;
  final String title, body;
  final Widget? footer;

  @override
  Widget build(BuildContext context) {
    final text = Theme.of(context).textTheme;
    final c = context.colors;
    return LayoutBuilder(
      builder: (context, box) => SingleChildScrollView(
        padding: const EdgeInsets.symmetric(horizontal: Space.xxl, vertical: Space.lg),
        child: ConstrainedBox(
          constraints: BoxConstraints(minHeight: (box.maxHeight - 2 * Space.lg).clamp(0, double.infinity)),
          child: Column(mainAxisAlignment: MainAxisAlignment.center, children: [
            // A picture made of the brand's shapes: an icon tile on two soft rings.
            ExcludeSemantics(
              child: Container(
                width: 180, height: 180,
                decoration: BoxDecoration(color: c.brandSoft.withValues(alpha: 0.5), shape: BoxShape.circle),
                alignment: Alignment.center,
                child: Container(
                  width: 132, height: 132,
                  decoration: BoxDecoration(color: c.brandSoft, shape: BoxShape.circle),
                  alignment: Alignment.center,
                  child: Container(
                    width: 84, height: 84,
                    decoration: BoxDecoration(
                      gradient: const LinearGradient(
                          begin: Alignment.topLeft, end: Alignment.bottomRight, colors: brandGradient),
                      borderRadius: BorderRadius.circular(24),
                    ),
                    child: Icon(icon, size: 44, color: Colors.white),
                  ),
                ),
              ),
            ),
            const SizedBox(height: Space.xxl),
            Semantics(header: true, child: Text(title, style: text.headlineMedium, textAlign: TextAlign.center)),
            const SizedBox(height: Space.md),
            Text(body, style: text.bodyLarge?.copyWith(color: c.muted), textAlign: TextAlign.center),
            if (footer != null) ...[const SizedBox(height: Space.xl), footer!],
          ]),
        ),
      ),
    );
  }
}

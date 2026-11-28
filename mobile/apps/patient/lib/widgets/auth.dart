import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:pharmalens_flutter/pharmalens_flutter.dart';

import '../l10n.dart';

/// The web sign-in page's brand panel: the name, the promise and what the patient can do.
class BrandPanel extends StatelessWidget {
  const BrandPanel({super.key});

  @override
  Widget build(BuildContext context) {
    final l = context.l10n;
    final text = Theme.of(context).textTheme;
    return AnnotatedRegion<SystemUiOverlayStyle>(
      value: SystemUiOverlayStyle.light,
      child: Container(
        decoration: const BoxDecoration(
          gradient: LinearGradient(
              begin: Alignment.topLeft, end: Alignment.bottomRight, colors: brandPanelGradient),
          borderRadius: BorderRadius.vertical(bottom: Radius.circular(28)),
        ),
        child: SafeArea(
          bottom: false,
          child: Padding(
            padding: const EdgeInsets.fromLTRB(Space.xl, Space.lg, Space.xl, Space.xl),
            child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
              Row(children: [
                const BrandMark(size: 36, background: Color(0x33FFFFFF)),
                const SizedBox(width: Space.md),
                Flexible(child: Text(l.appTitle, style: text.titleLarge?.copyWith(color: Colors.white))),
              ]),
              const SizedBox(height: Space.lg),
              Semantics(
                  header: true, child: Text(l.tagline, style: text.headlineMedium?.copyWith(color: Colors.white))),
              const SizedBox(height: Space.md),
              for (final tick in [l.tickDecide, l.tickStop, l.tickCodes])
                Padding(
                  padding: const EdgeInsets.only(bottom: Space.xs),
                  child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
                    const Icon(Icons.check_circle, size: 18, color: Colors.white),
                    const SizedBox(width: Space.sm),
                    Expanded(child: Text(tick, style: text.bodyMedium?.copyWith(color: Colors.white))),
                  ]),
                ),
            ]),
          ),
        ),
      ),
    );
  }
}

/// A password field with a button to show what was typed.
class PasswordField extends StatefulWidget {
  const PasswordField({super.key, required this.controller, required this.label, this.helper, this.validator,
      this.autofillHints = const [AutofillHints.password], this.textInputAction, this.onSubmitted});
  final TextEditingController controller;
  final String label;
  final String? helper;
  final FormFieldValidator<String>? validator;
  final Iterable<String> autofillHints;
  final TextInputAction? textInputAction;
  final ValueChanged<String>? onSubmitted;
  @override
  State<PasswordField> createState() => _PasswordFieldState();
}

class _PasswordFieldState extends State<PasswordField> {
  bool _hidden = true;

  @override
  Widget build(BuildContext context) {
    final l = context.l10n;
    return TextFormField(
      controller: widget.controller,
      obscureText: _hidden,
      autocorrect: false,
      enableSuggestions: false,
      autofillHints: widget.autofillHints,
      textInputAction: widget.textInputAction,
      onFieldSubmitted: widget.onSubmitted,
      validator: widget.validator,
      decoration: InputDecoration(
        labelText: widget.label,
        helperText: widget.helper,
        suffixIcon: IconButton(
          tooltip: _hidden ? l.showPassword : l.hidePassword,
          icon: Icon(_hidden ? Icons.visibility_outlined : Icons.visibility_off_outlined),
          onPressed: () => setState(() => _hidden = !_hidden),
        ),
      ),
    );
  }
}

/// Check every field, and bring the first one that is wrong into view.
bool validateAndShow(FormState form) {
  final invalid = form.validateGranularly();
  if (invalid.isEmpty) return true;
  Scrollable.ensureVisible(invalid.first.context, alignment: 0.1, duration: const Duration(milliseconds: 250));
  return false;
}

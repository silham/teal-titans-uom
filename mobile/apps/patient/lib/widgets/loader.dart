import 'package:flutter/material.dart';
import 'package:pharmalens_flutter/pharmalens_flutter.dart';

import '../l10n.dart';
import 'feedback.dart';

/// Load-on-open with pull-to-refresh, an error view and a retry, for the tabs. [builder] must return a
/// scrollable, so it can be pulled.
class Loader<T> extends StatefulWidget {
  const Loader({super.key, required this.load, required this.builder, this.reloadOn});
  final Future<T> Function() load;
  final Widget Function(BuildContext context, T data, Future<void> Function() reload) builder;
  final Object? reloadOn;
  @override
  State<Loader<T>> createState() => _LoaderState<T>();
}

class _LoaderState<T> extends State<Loader<T>> {
  T? _data;
  Object? _error;
  bool _loading = false;
  int _latest = 0; // only the newest load may set what is shown

  @override
  void initState() {
    super.initState();
    _reload();
  }

  @override
  void didUpdateWidget(Loader<T> old) {
    super.didUpdateWidget(old);
    if (old.reloadOn != widget.reloadOn) _reload();
  }

  Future<void> _reload() async {
    final mine = ++_latest;
    // Not setState: this can run during a build, and the next frame picks it up.
    _loading = true;
    if (mounted && _data != null) setState(() {});
    try {
      final data = await widget.load();
      if (mounted && mine == _latest) {
        setState(() {
          _data = data;
          _error = null;
          _loading = false;
        });
      }
    } catch (e) {
      if (mounted && mine == _latest) {
        setState(() {
          _error = e;
          _loading = false;
        });
      }
    }
  }

  @override
  Widget build(BuildContext context) {
    final data = _data;
    final error = _error;
    if (data == null) {
      if (_loading || error == null) {
        return Center(child: CircularProgressIndicator(semanticsLabel: context.l10n.loading));
      }
      return ErrorView(
        message: errorText(context, error), retryLabel: context.l10n.tryAgain, offline: isOffline(error),
        onRetry: () {
          setState(() => _error = null);
          _reload();
        },
      );
    }
    return Column(children: [
      SizedBox(height: 3, child: _loading ? const LinearProgressIndicator(minHeight: 3) : null),
      // What is on screen may be out of date: say so rather than show it as current.
      if (error != null && !_loading)
        Padding(
          padding: const EdgeInsets.fromLTRB(Space.lg, Space.sm, Space.lg, 0),
          child: Notice(context.l10n.refreshFailed, warning: true, icon: Icons.cloud_off),
        ),
      Expanded(child: RefreshIndicator(onRefresh: _reload, child: widget.builder(context, data, _reload))),
    ]);
  }
}

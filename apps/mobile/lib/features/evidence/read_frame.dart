import 'package:flutter/material.dart';
import 'package:onjeon_api/public_client.dart';
import 'package:onjeon_contracts/onjeon_contracts.dart';

import '../../design/tokens.g.dart';
import '../../states/frames.dart';
import '../../states/screen_state.dart';

class ReadIssue implements Exception {
  const ReadIssue(this.state, [this.detail]);
  final ScreenState state;
  final String? detail;
}

void requireCurrent(ResultState state) {
  if (state.inputFreshness != Freshness.fresh ||
      state.knowledgeFreshness != KnowledgeFreshness.fresh) {
    throw const ReadIssue(ScreenState.stale);
  }
  if (!state.reproducible || state.usageRestriction != UsageRestriction.none) {
    throw const ReadIssue(ScreenState.undecidable, '자료를 다시 확인하고 있어요.');
  }
}

/// Start the operation once, when the builder can attach an error handler.
/// This also handles fast failures between a button tap and the next frame.
class ReadRequest<T> {
  ReadRequest(this._start);
  final Future<T> Function() _start;
  late final Future<T> future = _start();
}

/// Do not carry the previous amount through a request, retry or release change.
class ReadFrame<T> extends StatelessWidget {
  const ReadFrame({
    super.key,
    required this.request,
    required this.retry,
    required this.builder,
  });

  final ReadRequest<T> request;
  final VoidCallback retry;
  final Widget Function(T) builder;

  @override
  Widget build(BuildContext context) => FutureBuilder<T>(
    future: request.future,
    builder: (_, snapshot) {
      if (snapshot.connectionState != ConnectionState.done) {
        return const LoadingFrame();
      }
      if (snapshot.hasData) return builder(snapshot.requireData);
      final issue = switch (snapshot.error) {
        ReadIssue issue => issue,
        PublicApiException(status: 404) => const ReadIssue(ScreenState.empty),
        _ => const ReadIssue(ScreenState.error),
      };
      final Widget content = switch (issue.state) {
        ScreenState.loading => const LoadingFrame(),
        ScreenState.empty => const Text(
          '표시할 자료가 없어요.',
          key: Key('state-empty'),
        ),
        ScreenState.partial => const Text(
          '근거를 확인할 수 없어 결과를 표시하지 않았어요.',
          key: Key('state-partial'),
        ),
        ScreenState.stale => const StaleFrame(
          child: Text('최신 약관을 다시 확인해 주세요.'),
        ),
        ScreenState.undecidable => UndecidableFrame(
          question: issue.detail ?? '조건을 더 확인해야 해요.',
        ),
        ScreenState.error => ErrorFrame(onRetry: retry),
        ScreenState.changed => const Text(
          '약관 판이 달라졌어요. 담보부터 다시 확인해 주세요.',
          key: Key('state-changed'),
        ),
      };
      return Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          content,
          if (issue.state != ScreenState.error) ...[
            const SizedBox(height: OnjeonSpace.md),
            TextButton(onPressed: retry, child: const Text('다시 확인하기')),
          ],
        ],
      );
    },
  );
}

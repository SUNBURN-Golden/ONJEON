import 'dart:async';
import 'package:flutter/material.dart';
import 'package:onjeon_api/onjeon_api.dart' show NeedAssessmentRequest;
import 'package:onjeon_api/public_client.dart';
import 'package:onjeon_contracts/onjeon_contracts.dart';
import '../../design/tokens.g.dart';
import '../coverage_detail/reading.dart';
import '../evidence/read_frame.dart';

enum ExampleSituation {
  covered('이미 보장이 있어요', {'covered': true}),
  funded('가입한 보험이 없고 직접 부담할 수 있어요', {'can_self_fund': true}),
  uncertain('보장 여부를 아직 몰라요', {}),
  shortfall('가입한 보험이 없고 직접 부담하기 어려워요', {'can_self_fund': false});

  const ExampleSituation(this.label, this.assumptions);
  final String label;
  final Map<String, bool> assumptions;
  PolicyHoldingsStatus get status => switch (this) {
    covered => PolicyHoldingsStatus.confirmed,
    uncertain => PolicyHoldingsStatus.unknown,
    _ => PolicyHoldingsStatus.noneDeclared,
  };
}

/// Coalesces slider changes and invalidates outstanding results immediately.
class LatestRequest<T> {
  Timer? _timer;
  int _version = 0;
  void submit(
    Future<T> Function() load,
    void Function(T) accept,
    VoidCallback failed,
  ) {
    cancel();
    final version = _version;
    _timer = Timer(const Duration(milliseconds: 250), () async {
      try {
        final result = await load();
        if (version == _version) accept(result);
      } catch (_) {
        if (version == _version) failed();
      }
    });
  }

  void cancel() {
    ++_version;
    _timer?.cancel();
  }
}

class NeedPanel extends StatefulWidget {
  const NeedPanel({super.key, required this.client, required this.coverage});
  final NeedReader client;
  final String coverage;
  @override
  State<NeedPanel> createState() => _NeedPanelState();
}

class _NeedPanelState extends State<NeedPanel> {
  final requests = LatestRequest<(PublicNeedResult, Reading)>();
  ExampleSituation example = ExampleSituation.uncertain;
  (PublicNeedResult, Reading)? answer;
  bool reviewing = false;
  bool failed = false;
  int budget = 0;
  @override
  void dispose() {
    requests.cancel();
    super.dispose();
  }

  void submit() {
    setState(() {
      answer = null;
      failed = false;
      reviewing = true;
    });
    final situation = example;
    final request = NeedAssessmentRequest(
      concerns: const ['accident'],
      explicitAssumptions: situation.assumptions,
      holdingsStatus: situation.status,
      idempotencyKey: 'design-${DateTime.now().microsecondsSinceEpoch}',
    );
    final client = widget.client;
    final coverage = widget.coverage;
    requests.submit(
      () async {
        final reading = await Reading.load(client, coverage);
        final result = await client.assess(request);
        requireCurrent(result.resultState);
        final facts = result.reasons.where(
          (reason) => reason.statementKind == 'fact',
        );
        if (result.releaseId != reading.detail.releaseId ||
            facts.isEmpty ||
            facts.any(
              (reason) =>
                  reason.assertionRefs.isEmpty ||
                  reason.evidence.isEmpty ||
                  !reason.evidence.every(reading.sources.containsKey),
            ) ||
            result.reasons.any(
              (reason) => switch (reason.statementKind) {
                'fact' => false,
                'user_assumption' => !situation.assumptions.containsKey(
                  reason.requestAssumptionKey,
                ),
                'unknown' => result.verdict != NeedVerdict.hold,
                _ => true,
              },
            )) {
          throw const FormatException('Unverified need result');
        }
        return (result, reading);
      },
      (value) => setState(() {
        answer = value;
        reviewing = false;
      }),
      () => setState(() {
        failed = true;
        reviewing = false;
      }),
    );
  }

  @override
  Widget build(BuildContext context) => Column(
    crossAxisAlignment: CrossAxisAlignment.start,
    children: [
      const Text('사고 정액 보장 · 모의 판단', style: OnjeonText.rowTitle),
      const Text('예시 상황을 선택해 보세요. 약관의 제외 사유가 있으면 지급되지 않아요.'),
      for (final value in ExampleSituation.values)
        ChoiceChip(
          key: Key('need-${value.name}'),
          label: Text(value.label),
          selected: value == example,
          onSelected: (_) {
            setState(() => example = value);
            submit();
          },
        ),
      const SizedBox(height: 12),
      if (reviewing) const LinearProgressIndicator(),
      if (failed)
        TextButton(onPressed: submit, child: const Text('근거 다시 확인하기')),
      if (answer case (final result, final reading)) ...[
        Text(
          result.verdict.screenKo!,
          key: const Key('need-verdict'),
          style: OnjeonText.rowTitle,
        ),
        Text('가정 · ${example.label}'),
        if (result.verdict == NeedVerdict.hold)
          const Text('현재 계약이 이 사고를 보장하는지 확인해 주세요.'),
        TextButton(
          onPressed: () => reading.sources.values.first.open(context),
          child: const Text('약관 근거 · 사고 지급 조건과 제외 사유'),
        ),
      ],
      const Divider(),
      Text('월 예산 예시 · $budget만 원'),
      Slider(
        min: 0,
        max: 30,
        divisions: 30,
        value: budget.toDouble(),
        onChanged: (v) {
          setState(() => budget = v.round());
          submit();
        },
      ),
      const Text('가격 확인 필요 · 월 보험료를 몰라 예산과 비교하지 않았어요.'),
    ],
  );
}

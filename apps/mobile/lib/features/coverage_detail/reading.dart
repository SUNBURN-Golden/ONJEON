import 'package:onjeon_api/onjeon_api.dart' show ScenarioRequest;
import 'package:onjeon_api/public_client.dart';
import 'package:onjeon_contracts/onjeon_contracts.dart';

import '../../states/screen_state.dart';
import '../evidence/read_frame.dart';
import '../evidence/source.dart';

class Reading {
  Reading._(this.detail, this.conditions, this.benefits, this.sources);
  final CoverageDetail detail;
  final List<ViewLine> conditions;
  final List<ViewLine> benefits;
  final Map<String, Source> sources;

  static Future<Reading> load(PublicReader client, String coverage) async {
    final detail = await client.coverage(coverage);
    if (detail.covId != coverage ||
        detail.releaseId.isEmpty ||
        !factual(detail.title)) {
      throw brokenSource;
    }
    requireCurrent(detail.resultState);
    if (detail.layers.isEmpty) throw const ReadIssue(ScreenState.empty);
    final conditions = detail.layers
        .where((l) => l.layer != 'what_is_covered')
        .expand((l) => l.lines)
        .toList();
    final benefits = detail.layers
        .where((l) => l.layer == 'what_is_covered')
        .expand((l) => l.lines)
        .toList();
    const requiredKinds = {
      'waiting',
      'exclusion',
      'reduction',
      'limit',
      'missing_inputs',
    };
    if (benefits.isEmpty ||
        !detail.layers
            .where((l) => l.layer == 'when_not_paid')
            .expand((l) => l.lines)
            .map((line) => line.kind)
            .toSet()
            .containsAll(requiredKinds)) {
      throw brokenSource;
    }
    if (detail.displayStatus != DisplayStatus.confirmed) {
      throw ReadIssue(ScreenState.undecidable, detail.displayStatus.screenKo);
    }
    final refs = <String>{};
    for (final line in [...conditions, ...benefits]) {
      if (!factual(line.line) ||
          line.refs.isEmpty ||
          line.displayStatus != DisplayStatus.confirmed ||
          (line.gaps?.isNotEmpty ?? false) ||
          line.dependency?.dependencyState == 'held') {
        throw brokenSource;
      }
      refs.addAll(line.refs);
      for (final value in line.values ?? const <ViewValue>[]) {
        if (!factual(value.text)) throw brokenSource;
        refs.add(value.source);
      }
      for (final amount in line.amounts ?? const <Amount>[]) {
        if (!_confirmed(amount) ||
            !amount.source!.startsWith('clause:') ||
            !line.refs.contains(amount.source)) {
          throw brokenSource;
        }
        refs.add(amount.source!);
      }
    }
    final sources = <String, Source>{};
    for (final ref in refs) {
      sources[ref] = await Source.load(
        client,
        ref,
        release: detail.releaseId,
        coverage: coverage,
      );
    }
    return Reading._(detail, conditions, benefits, sources);
  }

  Future<Outcome> evaluate(
    PublicReader client,
    bool accident,
    bool excluded,
  ) async {
    final result = await client.scenario(
      ScenarioRequest(
        covId: detail.covId,
        facts: {'accident': accident, 'excluded': excluded},
        assumptions: const {},
        idempotencyKey: 'mobile-${DateTime.now().microsecondsSinceEpoch}',
      ),
    );
    if (result.releaseId != detail.releaseId || result.covId != detail.covId) {
      throw const ReadIssue(ScreenState.changed);
    }
    requireCurrent(result.resultState);
    final evaluation = result.evaluation;
    if (evaluation == null ||
        result.blockedBy.isNotEmpty ||
        result.remainingGaps.isNotEmpty ||
        evaluation.missingInputs.isNotEmpty ||
        evaluation.payout.kind == Payout.undetermined) {
      throw const ReadIssue(
        ScreenState.undecidable,
        '사고 발생 여부와 제외 조건을 확인해 주세요.',
      );
    }
    if (evaluation.releaseId != detail.releaseId ||
        !evaluation.evidenceRefs.any(sources.containsKey)) {
      throw brokenSource;
    }
    if (evaluation.payout.kind == Payout.notPayable) {
      if (result.displayStatus != DisplayStatus.notApplicable) {
        throw ReadIssue(
          ScreenState.undecidable,
          result.displayStatus == DisplayStatus.confirmed
              ? null
              : result.displayStatus.screenKo,
        );
      }
      return Outcome(
        null,
        sources[evaluation.evidenceRefs.firstWhere(sources.containsKey)]!,
      );
    }
    final amounts = result.explain?.amounts;
    if (result.displayStatus != DisplayStatus.confirmed ||
        amounts == null ||
        amounts.length != 1 ||
        !_confirmed(amounts.single) ||
        !amounts.single.source!.startsWith('scenario:') ||
        evaluation.payout.amount?.kind != AmountKind.exact ||
        evaluation.payout.amount?.krw != amounts.single.krw) {
      throw brokenSource;
    }
    // scenario: is an amount source, not a clause evidence ref. Navigate
    // through the matching clause from the engine's pinned evidence set.
    final evidence =
        sources[evaluation.evidenceRefs.firstWhere(sources.containsKey)]!;
    if (!evaluation.evidenceRefs.contains(evidence.clause.ref)) {
      throw brokenSource;
    }
    return Outcome(amounts.single, evidence);
  }

  static bool _confirmed(Amount a) =>
      a.displayStatus == DisplayStatus.confirmed &&
      a.krw != null &&
      a.source != null &&
      a.evidenceKind == EvidenceKind.terms &&
      a.applicability == Applicability.applies;
}

class Outcome {
  const Outcome(this.amount, this.source);
  final Amount? amount;
  final Source source;
}

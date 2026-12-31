import 'package:flutter/material.dart';
import 'package:go_router/go_router.dart';
import 'package:onjeon_api/public_client.dart';
import 'package:onjeon_contracts/onjeon_contracts.dart';

import '../../app/routes.dart';
import '../../design/tokens.g.dart';
import '../compare/comparison.dart';
import '../evidence/read_frame.dart';
import '../evidence/source.dart';
import 'reading.dart';

/// Presentation only. Every number is an intact server-supplied amount.
String _won(Amount amount) =>
    '${amount.krw!.toString().replaceAllMapped(RegExp(r'(\d)(?=(\d{3})+$)'), (m) => '${m[1]},')}원';

class CoveragePanel extends StatefulWidget {
  const CoveragePanel({
    super.key,
    required this.client,
    required this.coverage,
    this.scenario = false,
  });
  final PublicReader client;
  final String coverage;
  final bool scenario;

  @override
  State<CoveragePanel> createState() => _CoveragePanelState();
}

class _CoveragePanelState extends State<CoveragePanel> {
  late ReadRequest<Reading> _reading = ReadRequest(_load);
  ReadRequest<Outcome>? _result;
  bool _accident = true;
  bool _excluded = false;

  Future<Reading> _load() => Reading.load(widget.client, widget.coverage);

  @override
  void didUpdateWidget(CoveragePanel oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (widget.client != oldWidget.client ||
        widget.coverage != oldWidget.coverage) {
      _result = null;
      _reading = ReadRequest(_load);
    }
  }

  void _reload() => setState(() {
    _reading = ReadRequest(_load);
    _result = null;
  });

  @override
  Widget build(BuildContext context) => ReadFrame<Reading>(
    request: _reading,
    retry: _reload,
    builder: (data) => Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Text(data.detail.title, style: OnjeonText.rowTitle),
        const SizedBox(height: OnjeonSpace.lg),
        Container(
          key: const Key('decisive-conditions'),
          padding: const EdgeInsets.all(OnjeonSpace.lg),
          width: double.infinity,
          decoration: BoxDecoration(
            color: OnjeonColors.segBg,
            borderRadius: BorderRadius.circular(OnjeonSpace.md),
          ),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Row(
                children: [
                  const Icon(
                    Icons.fact_check_outlined,
                    size: 20,
                    color: OnjeonColors.accentText,
                  ),
                  const SizedBox(width: OnjeonSpace.sm),
                  Expanded(
                    child: Semantics(
                      header: true,
                      child: const Text('확인할 조건', style: OnjeonText.rowTitle),
                    ),
                  ),
                ],
              ),
              ..._conditionRows(data),
            ],
          ),
        ),
        const SizedBox(height: OnjeonSpace.xl),
        if (widget.scenario) ...[
          const Text('예시 상황', style: OnjeonText.rowTitle),
          SwitchListTile(
            key: const Key('accident'),
            contentPadding: EdgeInsets.zero,
            title: const Text('사고가 발생했어요', style: OnjeonText.label),
            value: _accident,
            onChanged: (value) => setState(() {
              _accident = value;
              _result = null;
            }),
          ),
          SwitchListTile(
            key: const Key('excluded'),
            contentPadding: EdgeInsets.zero,
            title: const Text('제외 조건에 해당해요', style: OnjeonText.label),
            value: _excluded,
            onChanged: (value) => setState(() {
              _excluded = value;
              _result = null;
            }),
          ),
          const SizedBox(height: OnjeonSpace.md),
          _Action(
            label: '이 상황에서 확인하기',
            buttonKey: const Key('evaluate'),
            pressed: () => setState(() {
              _result = ReadRequest(
                () => data.evaluate(widget.client, _accident, _excluded),
              );
            }),
          ),
          if (_result != null) ...[
            const SizedBox(height: OnjeonSpace.lg),
            ReadFrame<Outcome>(
              request: _result!,
              retry: _reload,
              builder: (outcome) => _Result(outcome: outcome),
            ),
          ],
        ] else ...[
          Semantics(
            header: true,
            child: const Text('보장 내용', style: OnjeonText.rowTitle),
          ),
          for (final line in data.benefits) ...[
            const SizedBox(height: OnjeonSpace.md),
            _Line(line: line, reading: data),
          ],
          const SizedBox(height: OnjeonSpace.xl),
          _Action(
            label: '만약에 상황으로 보기',
            buttonKey: const Key('start-scenario'),
            pressed: () => context.go(AppPaths.whatIf),
          ),
          if (widget.client case final ComparisonReader comparison)
            TextButton(
              key: const Key('compare-coverages'),
              onPressed: () => Navigator.of(context, rootNavigator: true).push(
                MaterialPageRoute<void>(
                  builder: (_) => Comparison(client: comparison, reading: data),
                ),
              ),
              child: const Text('같은 상황으로 비교'),
            ),
        ],
      ],
    ),
  );
}

/// A group of plain statements from a single clause needs only one source
/// button. Keep every distinct reference, value and amount in its own row.
List<Widget> _conditionRows(Reading data) {
  final ref = data.conditions.first.refs.first;
  final shared =
      data.conditions.length > 1 &&
      data.conditions.every(
        (line) =>
            line.refs.length == 1 &&
            line.refs.single == ref &&
            (line.values?.isEmpty ?? true) &&
            (line.amounts?.isEmpty ?? true),
      );
  return [
    for (final line in data.conditions) ...[
      const Divider(height: OnjeonSpace.lg),
      if (shared)
        Text(line.line, style: OnjeonText.label)
      else
        _Line(line: line, reading: data),
    ],
    if (shared) _Citation(label: '위 조건의 출처 조항 보기', source: data.sources[ref]!),
  ];
}

class _Line extends StatelessWidget {
  const _Line({required this.line, required this.reading});
  final ViewLine line;
  final Reading reading;

  @override
  Widget build(BuildContext context) => Column(
    crossAxisAlignment: CrossAxisAlignment.start,
    children: [
      Text(line.line, style: OnjeonText.label),
      for (final value in line.values ?? const <ViewValue>[])
        _Citation(label: value.text, source: reading.sources[value.source]!),
      for (final amount in line.amounts ?? const <Amount>[])
        _Citation(
          label: _won(amount),
          source: reading.sources[amount.source!]!,
          isAmount: true,
        ),
      for (final ref in line.refs)
        _Citation(label: '출처 조항 보기', source: reading.sources[ref]!),
    ],
  );
}

class _Citation extends StatelessWidget {
  const _Citation({
    required this.label,
    required this.source,
    this.isAmount = false,
  });
  final String label;
  final Source source;
  final bool isAmount;

  @override
  Widget build(BuildContext context) {
    final article = RegExp(
      r'제\s*\d+조',
    ).firstMatch(source.clause.display)?.group(0);
    return TextButton(
      style: TextButton.styleFrom(
        padding: EdgeInsets.zero,
        alignment: Alignment.centerLeft,
      ),
      onPressed: () => source.open(context),
      child: Wrap(
        crossAxisAlignment: WrapCrossAlignment.center,
        spacing: OnjeonSpace.sm,
        children: [
          Text(
            label,
            key: isAmount ? const Key('coverage-amount') : null,
            style: isAmount
                ? OnjeonText.rowTitle
                : OnjeonText.caption.copyWith(color: OnjeonColors.accentText),
          ),
          if (article != null) Text(article, style: OnjeonText.caption),
          const Icon(Icons.arrow_forward_ios, size: 12),
        ],
      ),
    );
  }
}

class _Result extends StatelessWidget {
  const _Result({required this.outcome});
  final Outcome outcome;
  @override
  Widget build(BuildContext context) {
    final amount = outcome.amount;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Text(
          (amount == null ? Payout.notPayable : Payout.payable).screenKo!,
          style: OnjeonText.rowTitle,
        ),
        if (amount != null)
          TextButton(
            onPressed: () => outcome.source.open(context),
            style: TextButton.styleFrom(
              padding: EdgeInsets.zero,
              alignment: Alignment.centerLeft,
            ),
            child: Text(
              _won(amount),
              key: const Key('scenario-amount'),
              style: OnjeonText.figure,
            ),
          ),
        _Citation(label: '출처 조항 보기', source: outcome.source),
      ],
    );
  }
}

class _Action extends StatelessWidget {
  const _Action({
    required this.label,
    required this.buttonKey,
    required this.pressed,
  });
  final String label;
  final Key buttonKey;
  final VoidCallback pressed;
  @override
  Widget build(BuildContext context) => SizedBox(
    width: double.infinity,
    child: FilledButton(
      key: buttonKey,
      onPressed: pressed,
      style: FilledButton.styleFrom(
        backgroundColor: OnjeonColors.accentText,
        foregroundColor: Colors.white,
        padding: const EdgeInsets.all(OnjeonSpace.md),
        shape: RoundedRectangleBorder(
          borderRadius: BorderRadius.circular(OnjeonDimension.buttonRadius),
        ),
      ),
      child: Text(label, style: OnjeonText.button),
    ),
  );
}

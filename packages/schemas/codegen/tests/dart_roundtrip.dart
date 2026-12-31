// Round trip of every fixture through the generated Dart classes.
// Run by codegen/build_check.sh against a scratch copy of generated/dart:
//   dart run bin/roundtrip.dart <fixtures dir> <vocabulary.json>
import 'dart:convert';
import 'dart:io';

import 'package:onjeon_contracts/onjeon_contracts.dart';

Map<String, dynamic> Function(Map<String, dynamic>) codec(String type) {
  switch (type) {
    case 'Assertion':
      return (j) => Assertion.fromJson(j).toJson();
    case 'ReleaseManifest':
      return (j) => ReleaseManifest.fromJson(j).toJson();
    case 'DiscoveryManifest':
      return (j) => DiscoveryManifest.fromJson(j).toJson();
    case 'ExpectedDocument':
      return (j) => ExpectedDocument.fromJson(j).toJson();
    case 'EvaluationResult':
      return (j) => EvaluationResult.fromJson(j).toJson();
    case 'ScenarioResult':
      return (j) => ScenarioResult.fromJson(j).toJson();
    case 'PublicScenarioResult':
      return (j) => PublicScenarioResult.fromJson(j).toJson();
    case 'CoverageDetail':
      return (j) => CoverageDetail.fromJson(j).toJson();
    case 'CompareView':
      return (j) => CompareView.fromJson(j).toJson();
    case 'PlanView':
      return (j) => PlanView.fromJson(j).toJson();
    case 'EvidenceView':
      return (j) => EvidenceView.fromJson(j).toJson();
    case 'NeedResult':
      return (j) => NeedResult.fromJson(j).toJson();
    case 'PublicNeedResult':
      return (j) => PublicNeedResult.fromJson(j).toJson();
    case 'PremiumObservation':
      return (j) => PremiumObservation.fromJson(j).toJson();
    case 'ContractSnapshot':
      return (j) => ContractSnapshot.fromJson(j).toJson();
    case 'ErrorResponse':
      return (j) => ErrorResponse.fromJson(j).toJson();
    case 'CodeSet':
      return (j) => CodeSet.fromJson(j).toJson();
    case 'ParameterTable':
      return (j) => ParameterTable.fromJson(j).toJson();
    case 'RawAsset':
      return (j) => RawAsset.fromJson(j).toJson();
    case 'SourceObservation':
      return (j) => SourceObservation.fromJson(j).toJson();
    case 'DocumentSegment':
      return (j) => DocumentSegment.fromJson(j).toJson();
    case 'ClauseOccurrence':
      return (j) => ClauseOccurrence.fromJson(j).toJson();
    case 'TermsEdition':
      return (j) => TermsEdition.fromJson(j).toJson();
    case 'Rule':
      return (j) => Rule.fromJson(j).toJson();
  }
  throw StateError('no codec for $type');
}

bool same(Object? a, Object? b) {
  if (a is Map && b is Map) {
    return a.length == b.length &&
        a.keys.every((k) => b.containsKey(k) && same(a[k], b[k]));
  }
  if (a is List && b is List) {
    if (a.length != b.length) return false;
    for (var i = 0; i < a.length; i++) {
      if (!same(a[i], b[i])) return false;
    }
    return true;
  }
  return a == b;
}

void checkPublicAndPersonalBoundaries(String dir) {
  Map<String, dynamic> readFixture(String name) =>
      jsonDecode(File('$dir/$name.fixture.json').readAsStringSync())
          as Map<String, dynamic>;

  void rejects(void Function() decode, String label) {
    try {
      decode();
    } on FormatException {
      return;
    } on TypeError {
      return;
    }
    throw StateError('accepted $label');
  }

  final scenario = readFixture('ScenarioResult.blocked');
  final privateResult = ScenarioResult.fromJson(scenario).toJson();
  if (!same(scenario, privateResult)) {
    throw StateError('personal dependency did not round trip');
  }
  if (!same(PublicScenarioResult.fromJson(scenario).toJson(),
      readFixture('PublicScenarioResult.blocked'))) {
    throw StateError('public scenario retained the personal dependency');
  }
  scenario['dependency']['excluded_contracts'] = [readFixture('ContractSnapshot')['id']];
  final need = readFixture('PublicNeedResult');
  need['dependency']['excluded_contracts'] = scenario['dependency']['excluded_contracts'];
  if (!same(PublicNeedResult.fromJson(need).toJson(), readFixture('PublicNeedResult'))) {
    throw StateError('public need assessment retained excluded contracts');
  }
  final privateId = (scenario['dependency']['excluded_contracts'] as List).first as String;
  scenario['blocked_by'][0]['held_conclusions'] = [privateId];
  rejects(() => PublicScenarioResult.fromJson(scenario), 'private held conclusion');
  final evaluated = readFixture('PublicScenarioResult.evaluated');
  final evaluation = evaluated['evaluation'] as Map<String, dynamic>;
  evaluation['missing_inputs'] = ['payment_count'];
  evaluation['amount_issues'] = [{'code': 'zero_denominator', 'path': 'amount.then'}];
  final invalidText = 'amount check\nresult: context:${privateId.toUpperCase()}';
  for (final (field, invalid) in <(String, Object)>[
    ('evidence_refs', [privateId]),
    ('missing_inputs', [privateId]),
    ('amount_issues', [{'code': 'zero_denominator', 'path': privateId}]),
    ('trace', [{'path': privateId, 'op': 'input', 'result': 'unknown'}]),
    ('trace', [{'path': 'amount.then', 'op': privateId, 'result': 'unknown'}]),
    ('trace', [{'path': 'amount.then', 'op': 'input', 'result': invalidText}]),
  ]) {
    final body = {...evaluated, 'evaluation': {...evaluation, field: invalid}};
    rejects(() => PublicScenarioResult.fromJson(body), 'private evaluation ${field}');
    if (!same(ScenarioResult.fromJson(body).toJson(), body)) {
      throw StateError('personal evaluation changed');
    }
  }
  final parsed = PublicScenarioResult.fromJson(evaluated);
  if (!same(parsed.toJson(), evaluated)) {
    throw StateError('public evaluation changed');
  }
  parsed.evaluation!.trace.add(PublicTraceEntry(
    path: 'amount.then',
    op: 'input',
    result: invalidText,
  ));
  rejects(parsed.toJson, 'private trace at serialization');
  rejects(
    PublicDecisiveInput(input: privateId, whyItChangesVerdict: 'fixture').toJson,
    'private decisive input at serialization',
  );
  final coverage = readFixture('CoverageDetail');
  final line = coverage['layers'][1]['lines'][0] as Map<String, dynamic>;
  line['dependency']['excluded_contracts'] = scenario['dependency']['excluded_contracts'];
  final publicDetail = CoverageDetail.fromJson(coverage).toJson();
  if (!same(publicDetail, readFixture('CoverageDetail'))) {
    throw StateError('public coverage retained the personal dependency');
  }

  final manifest = readFixture('ReleaseManifest');
  final members = manifest['members'] as Map<String, dynamic>;
  for (final entry in members.entries.toList()) {
    if (entry.value is! List) continue;
    for (final namespace in ['CONTRACT', 'PERSON', 'UPLOAD', 'DEL', 'CONSENT', 'ASSUME']) {
      members[entry.key] = ['raw:$namespace:01ARZ3NDEKTSV4RRFFQ69G5FAV'];
      rejects(() => ReleaseManifest.fromJson(manifest), 'private ${entry.key} ID');
    }
    members[entry.key] = entry.value;
  }
  final decodedManifest = ReleaseManifest.fromJson(manifest);
  decodedManifest.members.nodes.add('person:01ARZ3NDEKTSV4RRFFQ69G5FAV');
  rejects(decodedManifest.toJson, 'private member at serialization');
  final validCriteria = members['criteria_release_ref'] as String;
  for (final invalid in ['person:01ARZ3NDEKTSV4RRFFQ69G5FAV', 'crel:20261001-', '$validCriteria\n']) {
    members['criteria_release_ref'] = invalid;
    rejects(() => ReleaseManifest.fromJson(manifest), 'invalid criteria release reference');
    final unchecked = ReleaseMembers(
      rawAssets: [],
      segments: [],
      termsEditions: [],
      termsLineages: [],
      clauses: [],
      nodes: [],
      assertions: [],
      conflicts: [],
      gaps: [],
      premiumObservations: [],
      criteriaReleaseRef: invalid,
    );
    rejects(unchecked.toJson, 'invalid criteria release reference at serialization');
  }
  members.remove('criteria_release_ref');
  if (!same(ReleaseManifest.fromJson(manifest).toJson(), manifest)) {
    throw StateError('manifest without a criteria reference did not round trip');
  }

  final premium = readFixture('PremiumObservation.raw');
  for (final (field, value) in <(String, Object)>[
    ('product_ref', privateId),
    ('comparison_basis_id', privateId),
    ('condition_sources', {'age': privateId}),
  ]) {
    rejects(() => PremiumObservation.fromJson({...premium, field: value}), 'private premium ${field}');
  }
  final decodedPremium = PremiumObservation.fromJson(readFixture('PremiumObservation.full'));
  decodedPremium.conditionSources!['age'] = privateId;
  rejects(decodedPremium.toJson, 'private premium condition source at serialization');
  for (final basis in ['contract_observed', 'quoted']) {
    premium['price_basis'] = basis;
    rejects(() => PremiumObservation.fromJson(premium), basis);
    if (PriceBasis.fromJson(basis).code != basis) {
      throw StateError('general price basis changed');
    }
  }
  final snapshot = readFixture('ContractSnapshot');
  for (final sensitivity in ['public_product', 'genetic_private']) {
    snapshot['sensitivity'] = sensitivity;
    rejects(() => ContractSnapshot.fromJson(snapshot), sensitivity);
    if (Sensitivity.fromJson(sensitivity).code != sensitivity) {
      throw StateError('general sensitivity changed');
    }
  }
  snapshot['sensitivity'] = 'private_health';
  ContractSnapshot.fromJson(snapshot);
  rejects(() => ContractSnapshot.fromJson({...snapshot, 'special_conditions': ['memo']}), 'unstructured condition');
  rejects(() => ContractSnapshot.fromJson({...snapshot, 'usage_counters': [{'kind': 'claim'}]}), 'counter without count');
  print('ok   public and personal wire boundaries');
}

void checkVocabulary(String path) {
  final vocab = jsonDecode(File(path).readAsStringSync()) as Map<String, dynamic>;
  final axes = (vocab['axes'] as List).cast<Map<String, dynamic>>();
  Iterable<Map<String, dynamic>> values(String id) =>
      (axes.singleWhere((axis) => axis['id'] == id)['values'] as List)
          .cast<Map<String, dynamic>>();

  void check(bool matches, String context) {
    if (!matches) throw StateError('Vocabulary differs for $context');
  }

  for (final value in values('display_status')) {
    final status = DisplayStatus.fromJson(value['code'] as String);
    check(status.toJson() == value['code'], status.code);
    check(status.screenKo == value['screen_ko'], status.code);
    check(
        same(status.deprecatedAliases, value['deprecated_aliases']), status.code);
    for (final alias in value['deprecated_aliases'] as List<dynamic>) {
      try {
        DisplayStatus.fromJson(alias as String);
        throw StateError('DisplayStatus accepted historical spelling $alias');
      } on FormatException {
        // Historical spellings cannot enter the wire model.
      }
    }
  }
  for (final value in values('host_access')) {
    final access = HostAccess.fromJson(value['code'] as String);
    check(access.mapsTo?.code == value['maps_to'], access.code);
    check(access.screenKo == value['screen_ko'], access.code);
    check(same(access.deprecatedAliases, value['deprecated_aliases']), access.code);
  }
  final groupLabels = {
    for (final value in values('diff_group')) value['code']: value['screen_ko'],
  };
  for (final value in values('diff_type')) {
    final diff = DiffType.fromJson(value['code'] as String);
    check(diff.group.code == value['group'], diff.code);
    check(diff.group.screenKo == groupLabels[value['group']], diff.code);
    check(diff.screenKo == value['screen_ko'], diff.code);
  }
  print('ok   vocabulary labels, aliases and typed mappings');
}

void rejects(void Function() decode, String message) {
  try {
    decode();
  } on FormatException catch (error) {
    if (error.message != message) rethrow;
    return;
  }
  throw StateError('Decoder accepted invalid data: $message');
}

void checkViewModels(String fixtures) {
  Map<String, dynamic> read(String name) =>
      jsonDecode(File('$fixtures/$name.fixture.json').readAsStringSync())
          as Map<String, dynamic>;

  const zero = {'display_status': 'confirmed', 'krw': 0, 'source': 'scenario:fixture',
    'evidence_kind': 'terms', 'applicability': 'applies'};
  const unknown = {'display_status': 'data_missing',
    'evidence_kind': 'summary', 'applicability': 'unverified'};
  if (!same(Amount.fromJson(zero).toJson(), zero) ||
      !same(Amount.fromJson(unknown).toJson(), unknown)) {
    throw StateError('Amount changed a confirmed zero or an unknown value');
  }
  rejects(() => Amount.fromJson({...zero, ...unknown}),
      'Amount.krw: forbidden in this state');
  rejects(() => Amount.fromJson({...unknown, 'display_status': 'confirmed'}),
      'Amount.krw: missing required field');

  final coverage = read('CoverageDetail');
  final line = coverage['layers'][0]['lines'][0] as Map<String, dynamic>;
  final refs = line['refs'];
  line['refs'] = [];
  rejects(() => CoverageDetail.fromJson(coverage), 'ViewLine.refs: invalid array length');
  line['refs'] = refs;

  final comparison = read('CompareView');
  final cell = comparison['axes'][0]['per_column'][0] as Map<String, dynamic>;
  for (final (label, parse, valid) in [
    ('Amount', Amount.fromJson, zero),
    ('CompareCell', CompareCell.fromJson, cell),
  ]) {
    for (final axis in ['evidence_kind', 'applicability']) {
      final missing = <String, dynamic>{...valid}..remove(axis);
      try {
        parse(missing);
        throw StateError('$label accepted missing $axis');
      } on TypeError {
        // Missing non-nullable enum fails at the generated string cast.
      }
      rejects(() => parse({...valid, axis: 'invented'}), 'unknown $axis: invented');
    }
    rejects(() => parse({...valid, 'evidence_kind': 'summary'}),
        '$label.applicability: invalid format');
  }
  final scenario = read('ScenarioResult.evaluated');
  for (final (parent, owner, parse, path) in [
    (line, line, () => CoverageDetail.fromJson(coverage), 'ViewLine'),
    (cell, cell, () => CompareView.fromJson(comparison), 'CompareCell'),
    (scenario, scenario['explain'] as Map<String, dynamic>,
      () => ScenarioResult.fromJson(scenario), 'ScenarioResult.explain'),
  ]) {
    parent['display_status'] = 'data_missing';
    owner['amounts'] = [zero];
    rejects(parse, '$path.amounts[0].krw: forbidden in this state');
    owner['amounts'] = [unknown];
    parse();
  }

  final plan = read('PlanView');
  final budget = plan['budget'] as Map<String, dynamic>;
  for (final key in ['value_man', 'min_man', 'max_man', 'step_man']) {
    budget[key] = 0;
    rejects(() => PlanView.fromJson(plan), 'Budget.$key: forbidden in this state');
    budget.remove(key);
  }
  budget['current_paid']['man'] = 0;
  rejects(() => PlanView.fromJson(plan), 'CurrentPaid.man: forbidden in this state');
  budget['current_paid'].remove('man');
  final decodedBudget = PlanView.fromJson(plan).budget;
  if (decodedBudget.valueKrw / 10000 != 15 ||
      decodedBudget.currentPaid!.krw / 10000 != 12) {
    throw StateError('Wrong budget or current payment display value');
  }
  final item = plan['diff']['groups'][0]['items'][1] as Map<String, dynamic>;
  for (final (key, malformed) in [('coverage_refs', 'cov:latest'), ('refs', 'unresolved')]) {
    final refs = item[key];
    item[key] = [];
    rejects(() => PlanView.fromJson(plan), 'DiffItem.$key: invalid array length');
    item[key] = [malformed];
    rejects(() => PlanView.fromJson(plan), 'DiffItem.$key[0]: invalid format');
    item[key] = refs;
  }
  for (final type in DiffType.values) {
    for (final group in DiffGroup.values) {
      final diff = {
        'groups': [
          {'group': group.code, 'items': [{...item, 'diff_type': type.code}]},
        ],
      };
      if (type.group == group) {
        if (!same(PlanDiff.fromJson(diff).toJson(), diff)) {
          throw StateError('PlanDiff changed a correctly grouped item');
        }
      } else {
        rejects(() => PlanDiff.fromJson(diff), 'PlanDiffGroup.items[0].diff_type: invalid format');
      }
    }
  }
  final diff = plan['diff'] as Map<String, dynamic>;
  final diffGroup = diff['groups'][0] as Map<String, dynamic>;
  final knownItem = diffGroup['items'][0] as Map<String, dynamic>;
  final originalAmounts = knownItem['amounts'];
  final originalItems = diffGroup['items'];
  diffGroup['group'] = 'cost_and_unknown';
  diffGroup['items'] = [knownItem];
  for (final type in ['unknown', 'price_basis_diff']) {
    knownItem['diff_type'] = type;
    for (final krw in [0, 1000000]) {
      knownItem['amounts'] = [{...zero, 'krw': krw}];
      rejects(() => PlanDiff.fromJson(diff), 'DiffItem.amounts[0].krw: forbidden in this state');
    }
    for (final amounts in [[], [unknown]]) {
      knownItem['amounts'] = amounts;
      PlanDiff.fromJson(diff);
    }
  }
  knownItem['diff_type'] = 'lose_amount';
  knownItem['amounts'] = originalAmounts;
  diffGroup['group'] = 'reduced';
  diffGroup['items'] = originalItems;
  final group = plan['groups'][0] as Map<String, dynamic>;
  final confirmed = group['price_line'] as Map<String, dynamic>;
  for (final key in ['krw', 'basis', 'as_of', 'candidates', 'premium_observation_ids']) {
    final value = confirmed.remove(key);
    rejects(() => PlanView.fromJson(plan), 'PriceLine.$key: missing required field');
    confirmed[key] = value;
  }
  final observations = confirmed['premium_observation_ids'] as List<dynamic>;
  final first = observations[0];
  final second = observations[1];
  rejects(() => PriceLine.fromJson({...confirmed, 'candidates': 1}),
      'PriceLine.candidates: below minimum');
  for (final (ids, error) in [
    ([first], ': invalid array length'),
    ([first, first], ': duplicate items'),
    ([first, 'premium:malformed'], '[1]: invalid format'),
    ([first, second, 'premium:01H8XGJWBWBAQ4Z4RN3XPQ3BDX'], ': invalid array length'),
  ]) {
    rejects(() => PriceLine.fromJson({...confirmed, 'premium_observation_ids': ids}),
        'PriceLine.premium_observation_ids$error');
  }
  rejects(() => PriceLine.fromJson({...confirmed, 'krw': [0]}),
      'PriceLine.premium_observation_ids: invalid array length');
  final reversed = {
    ...confirmed,
    'candidates': 2,
    'krw': (confirmed['krw'] as List<dynamic>).reversed.toList(),
    'premium_observation_ids': [second, first],
  };
  if (!same(PriceLine.fromJson(reversed).toJson(), reversed)) {
    throw StateError('PriceLine changed the price to observation mapping');
  }
  confirmed['krw'] = [0];
  confirmed['candidates'] = 0;
  rejects(() => PlanView.fromJson(plan), 'PriceLine.candidates: below minimum');
  confirmed['candidates'] = 1;
  confirmed['premium_observation_ids'] = [];
  rejects(() => PlanView.fromJson(plan), 'PriceLine.premium_observation_ids: invalid array length');
  confirmed['premium_observation_ids'] = ['premium:malformed'];
  rejects(() => PlanView.fromJson(plan), 'PriceLine.premium_observation_ids[0]: invalid format');
  confirmed['premium_observation_ids'] = [first];
  PlanView.fromJson(plan);
  confirmed['candidates'] = 2;
  confirmed['premium_observation_ids'] = observations;
  for (final (krw, man) in [
    ([21049], [0]),
    ([21049, 21050], [2.1049, 2.1]),
    ([21049], null),
  ]) {
    confirmed['krw'] = krw;
    confirmed['man'] = man;
    rejects(() => PlanView.fromJson(plan), 'PriceLine.man: forbidden in this state');
  }
  confirmed.remove('man');
  for (final krw in [[21049, 21050], [21050, 21049]]) {
    confirmed['krw'] = krw;
    final decoded = PlanView.fromJson(plan).groups.first.priceLine.krw!;
    if (!same(decoded, krw)) throw StateError('PriceLine changed candidate prices');
  }
  const maximum = 9007199254740991;
  plan['budget']['value_krw'] = maximum;
  confirmed['krw'] = [maximum - 1, maximum];
  final boundedPlan = PlanView.fromJson(plan).toJson();
  if (!same(boundedPlan, plan)) {
    throw StateError('PlanView changed whole-won amounts at the safe-integer boundary');
  }
  confirmed['krw'] = jsonDecode('[9007199254740992,9007199254740993]');
  rejects(() => PlanView.fromJson(plan), 'PriceLine.krw: integer outside the allowed range');
  confirmed['krw'] = [maximum - 1, maximum];
  plan['budget']['value_krw'] = maximum + 1;
  rejects(() => PlanView.fromJson(plan), 'Budget.value_krw: integer outside the allowed range');
  plan['budget']['value_krw'] = maximum;
  final unavailable = plan['groups'][1]['price_line'] as Map<String, dynamic>;
  final reason = unavailable.remove('price_unavailable_reason');
  rejects(() => PlanView.fromJson(plan), 'PriceLine.price_unavailable_reason: missing required field');
  unavailable['price_unavailable_reason'] = reason;
  unavailable['krw'] = [0];
  rejects(() => PlanView.fromJson(plan), 'PriceLine.krw: forbidden in this state');
  unavailable.remove('krw');
  unavailable['premium_observation_ids'] = [first];
  rejects(() => PlanView.fromJson(plan), 'PriceLine.premium_observation_ids: forbidden in this state');
  unavailable.remove('premium_observation_ids');
  unavailable['man'] = [0];
  rejects(() => PlanView.fromJson(plan), 'PriceLine.man: forbidden in this state');
  print('ok   view model amount states, paired price evidence, safe-integer bounds and diff grouping');
}

void main(List<String> args) {
  checkVocabulary(args[1]);
  checkPublicAndPersonalBoundaries(args.first);
  checkViewModels(args[0]);
  final dir = Directory(args.first);
  final files = dir
      .listSync()
      .whereType<File>()
      .where((f) => f.path.endsWith('.fixture.json'))
      .toList()
    ..sort((a, b) => a.path.compareTo(b.path));
  var failed = 0;
  for (final f in files) {
    final name = f.uri.pathSegments.last;
    final type = name.split('.').first;
    final original = jsonDecode(f.readAsStringSync()) as Map<String, dynamic>;
    final back = codec(type)(original);
    if (same(back, original)) {
      print('ok   $name');
    } else {
      print('FAIL $name: round trip changed the document');
      failed++;
    }
    if (type == 'ContractSnapshot') {
      final health = {...original, 'sensitivity': 'private_health'};
      if (!same(codec(type)(health), health)) {
        print('FAIL private_health: round trip changed the snapshot');
        failed++;
      }
      for (final label in ['public_product', 'genetic_private']) {
        try {
          ContractSnapshot.fromJson({...original, 'sensitivity': label});
          print('FAIL contract snapshot accepted $label');
          failed++;
        } on FormatException {
          print('ok   contract snapshot rejected $label');
        }
      }
    }
  }
  // unknown vocabulary values are errors, never defaults
  final bad = jsonDecode(
          File('${args.first}/Assertion.relation.fixture.json').readAsStringSync())
      as Map<String, dynamic>;
  bad['criticality'] = 'c9';
  try {
    Assertion.fromJson(bad);
    print('FAIL unknown criticality was accepted');
    failed++;
  } on FormatException {
    print('ok   unknown criticality rejected');
  }
  for (final (shape, field) in [
    ('payable', 'kind'),
    ('payable', 'effect'),
    ('undetermined', 'conditional_effect'),
  ]) {
    final name = 'EvaluationResult.$shape.fixture.json';
    final evaluation = jsonDecode(File('${dir.path}/$name').readAsStringSync())
        as Map<String, dynamic>;
    final effect = evaluation['contract_effect'] as Map<String, dynamic>;
    effect[field] = 'cancelled';
    try {
      EvaluationResult.fromJson(evaluation);
      print('FAIL unknown contract_effect.$field was accepted');
      failed++;
    } on FormatException {
      print('ok   unknown contract_effect.$field rejected');
    }
  }
  final missing = jsonDecode(
          File('${args.first}/Assertion.relation.fixture.json').readAsStringSync())
      as Map<String, dynamic>;
  missing.remove('evidence');
  try {
    Assertion.fromJson(missing);
    print('FAIL missing required field was accepted');
    failed++;
  } catch (_) {
    print('ok   missing required field rejected');
  }
  if (failed > 0) exit(1);
}

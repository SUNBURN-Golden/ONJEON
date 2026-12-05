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
  if (!same(scenario, privateResult) ||
      (privateResult['dependency']['excluded_contracts'] as List).isEmpty) {
    throw StateError('personal dependency did not round trip');
  }
  if (!same(PublicScenarioResult.fromJson(scenario).toJson(),
      readFixture('PublicScenarioResult.blocked'))) {
    throw StateError('public scenario retained the personal dependency');
  }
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
  final line = coverage['layers'][0]['lines'][0] as Map<String, dynamic>;
  line['dependency'] = scenario['dependency'];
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

void main(List<String> args) {
  checkVocabulary(args[1]);
  checkPublicAndPersonalBoundaries(args.first);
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

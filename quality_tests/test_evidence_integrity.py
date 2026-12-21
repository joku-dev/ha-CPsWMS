"""Negative tests prevent stale, tampered and failed tool output becoming evidence."""
import hashlib
import io
import json
import sys
import tarfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts/l1'))
from evidence import context, seal, sha, write
from report import (
    build_report,
    execution_ok,
    inspect_image,
    inspect_main_ruleset,
    junit,
    typed_evidence_manifest,
    verify_bundle,
)


@pytest.fixture
def main_ruleset_detail(tmp_path):
    write(tmp_path / 'rulesets.json', {'http_status': 200, 'data': [{'id': 42}]})
    write(tmp_path / 'rules.json', {'http_status': 403})
    return {
        'id': 42,
        'name': 'main protection',
        'target': 'branch',
        'enforcement': 'active',
        'bypass_actors': [],
        'conditions': {'ref_name': {'include': ['refs/heads/main'], 'exclude': []}},
        'rules': [
            {'type': 'deletion'},
            {'type': 'non_fast_forward'},
            {'type': 'pull_request', 'parameters': {'required_approving_review_count': 0}},
            {'type': 'required_status_checks', 'parameters': {'required_status_checks': [
                {'context': name} for name in (
                    'validate-ubuntu', 'validate-debian', 'DevSecOps Governance',
                    'Architecture Runtime Governance', 'L1 coverage report')]}},
        ],
    }


def test_main_ruleset_requires_controls_and_no_bypass(tmp_path, main_ruleset_detail):
    ruleset = main_ruleset_detail
    write(tmp_path / 'ruleset-details.json', [{'http_status': 200, 'data': ruleset}])
    result = inspect_main_ruleset(tmp_path)
    assert result['id'] == 42
    assert result['required_approvals'] == 0
    ruleset['bypass_actors'] = [{'actor_type': 'RepositoryRole', 'actor_id': 5}]
    write(tmp_path / 'ruleset-details.json', [{'http_status': 200, 'data': ruleset}])
    assert inspect_main_ruleset(tmp_path) is None


@pytest.mark.parametrize('value', [None, False, 0, '', {}, 'omitted'])
def test_unavailable_bypass_list_is_not_an_empty_list(tmp_path, main_ruleset_detail, value):
    if value == 'omitted':
        del main_ruleset_detail['bypass_actors']
    else:
        main_ruleset_detail['bypass_actors'] = value
    write(tmp_path / 'ruleset-details.json', [{'http_status': 200, 'data': main_ruleset_detail}])
    assert inspect_main_ruleset(tmp_path) is None


@pytest.mark.parametrize('selector, exclusion, effective_id, proven', [
    ('~DEFAULT_BRANCH', [], None, False),
    ('~DEFAULT_BRANCH', [], 41, False),
    ('~DEFAULT_BRANCH', [], 42, True),
    ('refs/heads/main', ['refs/heads/main'], 42, False),
    ('refs/heads/main', ['~ALL'], 42, False),
    ('refs/heads/main', ['refs/heads/m*'], None, False),
    ('refs/heads/main', ['refs/heads/other'], 42, True),
])
def test_main_selector_needs_matching_effective_rules(
        tmp_path, main_ruleset_detail, selector, exclusion, effective_id, proven):
    rule = main_ruleset_detail
    rule['conditions']['ref_name'] = {'include': [selector], 'exclude': exclusion}
    write(tmp_path / 'ruleset-details.json', [{'http_status': 200, 'data': rule}])
    if effective_id is not None:
        effective = [dict(entry, ruleset_id=effective_id) for entry in rule['rules']]
        write(tmp_path / 'rules.json', {'http_status': 200, 'data': effective})
    assert (inspect_main_ruleset(tmp_path) is not None) is proven


def test_ambiguous_details_and_wrong_target_never_prove_main(tmp_path, main_ruleset_detail):
    row = {'http_status': 200, 'data': main_ruleset_detail}
    write(tmp_path / 'ruleset-details.json', [row, row])
    assert inspect_main_ruleset(tmp_path) is None
    main_ruleset_detail['target'] = 'tag'
    write(tmp_path / 'ruleset-details.json', [row])
    assert inspect_main_ruleset(tmp_path) is None


def test_changed_raw_bytes_are_rejected(tmp_path):
    (tmp_path / 'raw.json').write_text('{"measured":true}')
    seal(tmp_path)
    (tmp_path / 'raw.json').write_text('{"measured":false}')
    with pytest.raises(ValueError, match='Changed/missing'):
        verify_bundle(tmp_path, context())


def test_stale_run_binding_is_rejected(tmp_path):
    (tmp_path / 'raw.json').write_text('{}')
    seal(tmp_path)
    wrong = {**context(), 'run_id': 'other-run'}
    with pytest.raises(ValueError, match='Context mismatch'):
        verify_bundle(tmp_path, wrong)


def test_unmanifested_evidence_is_rejected(tmp_path):
    seal(tmp_path)
    (tmp_path / 'added.json').write_text('{}')
    with pytest.raises(ValueError, match='Unmanifested'):
        verify_bundle(tmp_path, context())


def test_tool_crash_is_not_a_finding(tmp_path):
    write(tmp_path / 'bandit.execution.json', {'exit_code': 2})
    assert not execution_ok(tmp_path, 'bandit', (0, 1))


def test_skipped_tests_are_not_passes(tmp_path):
    path = tmp_path / 'junit.xml'
    path.write_text('<testsuite><testcase name="unexecuted"><skipped/></testcase></testsuite>')
    assert junit(path)[0]['status'] == 'skipped'


def test_empty_junit_is_not_evidence(tmp_path):
    path = tmp_path / 'junit.xml'
    path.write_text('<testsuite tests="0"/>')
    with pytest.raises(ValueError, match='Empty JUnit'):
        junit(path)


def test_missing_outputs_never_satisfy_controls(tmp_path):
    result = build_report(tmp_path, context())
    assert len(result['controls']) == 16
    assert all(row['coverage'] == 'gap' for row in result['controls'])
    assert result['official_compliance_result'] is False
    assert result['production_approval'] is False
    assert len(result['evidence_errors']) == 8


@pytest.fixture
def image_evidence(tmp_path):
    image_id = 'sha256:' + 'a' * 64
    archive_tag = 'l1-query-api:test'
    config = b'{"architecture":"amd64","os":"linux"}'
    image_id = 'sha256:' + hashlib.sha256(config).hexdigest()
    manifest = json.dumps([{'Config': 'blobs/sha256/' + image_id.removeprefix('sha256:'),
                            'RepoTags': [archive_tag], 'Layers': []}]).encode()
    with tarfile.open(tmp_path / 'image.tar', 'w') as archive:
        for name, content in [('manifest.json', manifest),
                              ('blobs/sha256/' + image_id.removeprefix('sha256:'), config)]:
            info = tarfile.TarInfo(name)
            info.size = len(content)
            archive.addfile(info, io.BytesIO(content))
    write(tmp_path / 'subject.json', {'service': 'query-api', 'image_id': image_id,
                                    'archive_config_digest': image_id, 'archive_tag': archive_tag,
                                    'archive_sha256': sha(tmp_path / 'image.tar')})
    write(tmp_path / 'sbom.cyclonedx.json', {'bomFormat': 'CycloneDX', 'components': [{'name': 'python'}], 'metadata': {'component': {'type': 'container', 'properties': [{'name': 'aquasecurity:trivy:ImageID', 'value': image_id}]}}})
    write(tmp_path / 'vulnerabilities.json', {'ArtifactID': 'sha256:' + 'b' * 64,
        'Metadata': {'ImageID': image_id}, 'Results': [{'Target': 'os', 'Class': 'os-pkgs'}]})
    for name in ('build', 'sbom', 'vulnerabilities', 'archive'):
        write(tmp_path / (name + '.execution.json'), {'exit_code': 0})
    return tmp_path


def test_trivy_070_binds_image_metadata_not_repository_artifact_id(image_evidence):
    assert inspect_image(image_evidence, 'query-api')['components'] == 1


def oci_image_evidence(directory, fault=None):
    """Explicitly synthetic containerd archive; no actual image/tool execution."""
    path = directory / 'image.tar'
    with tarfile.open(path) as archive:
        files = {member.name: archive.extractfile(member).read() for member in archive}
    subject = json.loads((directory / 'subject.json').read_text())
    config = subject['archive_config_digest']

    def blob(record):
        raw = json.dumps(record).encode()
        digest = hashlib.sha256(raw).hexdigest()
        files['blobs/sha256/' + digest] = raw
        return {'digest': 'sha256:' + digest, 'size': len(raw), 'mediaType': record['mediaType']}

    manifest = {'schemaVersion': 2, 'mediaType': 'application/vnd.oci.image.manifest.v1+json',
                'config': {'digest': config, 'size': len(files['blobs/sha256/' + config[7:]])}, 'layers': []}
    if fault == 'config':
        manifest['config']['digest'] = 'sha256:' + 'f' * 64
    if fault == 'layers':
        manifest['layers'] = [{'digest': 'sha256:' + 'f' * 64}]
    child = blob(manifest)
    if fault == 'hash':
        files['blobs/sha256/' + child['digest'][7:]] += b' '
    if fault == 'size':
        child['size'] += 1
    index = {'schemaVersion': 2, 'mediaType': 'application/vnd.oci.image.index.v1+json',
             'manifests': [child, {'annotations': {'vnd.docker.reference.type': 'attestation-manifest'}}]}
    root = blob(index)
    files['index.json'] = json.dumps({'schemaVersion': 2, 'manifests': [root]}).encode()
    with tarfile.open(path, 'w') as archive:
        for name, raw in files.items():
            info = tarfile.TarInfo(name)
            info.size = len(raw)
            archive.addfile(info, io.BytesIO(raw))
            if fault == 'duplicate' and name == 'blobs/sha256/' + child['digest'][7:]:
                archive.addfile(info, io.BytesIO(raw))
    subject['image_id'] = 'sha256:' + '9' * 64 if fault == 'unbound' else root['digest']
    subject['archive_sha256'] = sha(path)
    write(directory / 'subject.json', subject)
    sbom = json.loads((directory / 'sbom.cyclonedx.json').read_text())
    sbom['metadata']['component']['properties'][0]['value'] = subject['image_id']
    write(directory / 'sbom.cyclonedx.json', sbom)
    scan = json.loads((directory / 'vulnerabilities.json').read_text())
    scan['Metadata']['ImageID'] = subject['image_id']
    write(directory / 'vulnerabilities.json', scan)


def test_containerd_index_is_bound_to_the_actual_config_and_layers(image_evidence):
    oci_image_evidence(image_evidence)
    result = inspect_image(image_evidence, 'query-api')
    assert result['image_id'] != result['archive_config_digest']
    assert result['components'] == 1


@pytest.mark.parametrize('fault', ['config', 'layers', 'hash', 'size', 'duplicate', 'unbound'])
def test_invalid_oci_identity_chain_is_rejected(image_evidence, fault):
    oci_image_evidence(image_evidence, fault)
    with pytest.raises(ValueError):
        inspect_image(image_evidence, 'query-api')


def test_other_image_scan_is_rejected(image_evidence):
    write(image_evidence / 'vulnerabilities.json', {'ArtifactID': 'sha256:' + 'a' * 64,
        'Metadata': {'ImageID': 'sha256:' + 'c' * 64}, 'Results': [{'Target': 'os'}]})
    with pytest.raises(ValueError, match='another image'):
        inspect_image(image_evidence, 'query-api')


def test_archive_without_declared_transport_tag_is_rejected(image_evidence):
    subject = json.loads((image_evidence / 'subject.json').read_text())
    subject['archive_tag'] = 'l1-query-api:other'
    write(image_evidence / 'subject.json', subject)
    with pytest.raises(ValueError, match='transport identity'):
        inspect_image(image_evidence, 'query-api')


def test_empty_component_template_is_rejected(image_evidence):
    write(image_evidence / 'sbom.cyclonedx.json', {'bomFormat': 'CycloneDX', 'components': []})
    with pytest.raises(ValueError, match='no measured components'):
        inspect_image(image_evidence, 'query-api')


def test_partial_platform_capture_remains_explicit_gap(tmp_path):
    platform = tmp_path / 'platform'
    platform.mkdir()
    seal(platform)
    result = build_report(tmp_path, context())
    assert 'platform' in result['evidence_errors']
    assert result['controls'][1]['coverage'] == 'gap'


def test_typed_manifest_requires_and_binds_all_five_images(tmp_path):
    report = {
        'context': {key: context()[key] for key in ('repository', 'commit', 'run_id', 'attempt', 'event')},
        'evidence_errors': {},
        'images': {},
    }
    for service in ('ha-sync', 'semantic-enrichment', 'query-api', 'world-model-chat', 'neo4j'):
        subject = tmp_path / ('image-' + service) / 'subject.json'
        subject.parent.mkdir()
        write(subject, {'archive_sha256': service.replace('-', '0').ljust(64, '0')[:64]})
        write(subject.parent / 'sbom.cyclonedx.json', {'bomFormat': 'CycloneDX', 'components': [{'name': service}]})
        report['images'][service] = {'image_id': 'sha256:' + service.replace('-', '0').ljust(64, '0')[:64], 'components': 1}
    manifest = typed_evidence_manifest(report, tmp_path)
    assert manifest['profile'] == 'ha-cpswms-container-evidence-v2'
    assert manifest['enforcement'] == 'report-only'
    assert set(manifest['images']) == set(report['images'])
    assert manifest['images']['query-api']['artifact_name'] == 'l1-image-query-api'
    assert len(manifest['images']['query-api']['sbom_sha256']) == 64
    assert manifest['images']['query-api']['sbom_component_count'] == 1

    incomplete = {**report, 'images': dict(report['images'])}
    incomplete['images'].pop('neo4j')
    assert typed_evidence_manifest(incomplete, tmp_path) is None
    failed = {**report, 'evidence_errors': {'image-neo4j': 'failed'}}
    assert typed_evidence_manifest(failed, tmp_path) is None


def test_sbom_for_another_image_is_rejected(image_evidence):
    write(image_evidence / 'sbom.cyclonedx.json', {'bomFormat': 'CycloneDX',
        'components': [{'name': 'python'}], 'metadata': {'component': {'type': 'container',
        'properties': [{'name': 'aquasecurity:trivy:ImageID', 'value': 'sha256:' + 'c' * 64}]}}})
    with pytest.raises(ValueError, match='SBOM bound to another image'):
        inspect_image(image_evidence, 'query-api')

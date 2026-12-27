#!/usr/bin/env python

import os

import pytest

from scripts import check_duplicates

from .fold_block import Fold


def test_rosdep_duplicates():
    files = os.listdir('rosdep')
    files = [x for x in files if x.endswith('.yaml')]  # accept only files ending with .yaml
    files = [os.path.join('rosdep', x) for x in files]  # use relative path
    with Fold() as fold:
        print("Running 'scripts/check_duplicates.py' on all '*.yaml' in the 'rosdep' directory.")
        print(f'Checking duplicates rosdep file: {files}')
        assert check_duplicates.main(files), fold.get_message()


@pytest.fixture
def rosdep_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(
        check_duplicates, '__file__', str(tmp_path / 'scripts' / 'check_duplicates.py'))
    # An EOL distribution must not be loaded, so it has no file here.
    (tmp_path / 'index-v4.yaml').write_text(
        'type: index\nversion: 4\ndistributions:\n'
        '  sample:\n    distribution_status: active\n'
        '    distribution: [sample/distribution.yaml]\n'
        '  retired:\n    distribution_status: end-of-life\n'
        '    distribution: [retired/distribution.yaml]\n')
    (tmp_path / 'sample').mkdir()
    (tmp_path / 'sample' / 'distribution.yaml').write_text(
        'type: distribution\nversion: 2\n'
        'release_platforms:\n  ubuntu: [noble]\n  debian: [bookworm]\n'
        'repositories:\n  example:\n    release:\n'
        '      url: https://example.invalid/example.git\n'
        '      packages: [example_pkg]\n'
        '      tags: {release: "release/sample/{package}/{version}"}\n'
        '      version: 1.0.0-1\n')
    (tmp_path / 'rosdep').mkdir()
    return tmp_path / 'rosdep'


@pytest.mark.parametrize(('rule', 'target'), [
    ('ubuntu: {noble: [other]}', 'ubuntu, noble'),
    ('debian: {bookworm: [other]}', 'debian, bookworm'),
    ('ubuntu: {apt: {packages: [other]}}', 'ubuntu, noble'),
    ("ubuntu: {'*': [other], focal: null}", 'ubuntu, noble'),
    ("'*': {pip: {packages: [other]}}", 'ubuntu, noble'),
    ("ubuntu: {'*': [other], noble: null}", None),
    ('ubuntu: {jammy: [other]}', None),
    ('fedora: [other]', None),
])
def test_release_package_collision(rosdep_dir, capsys, rule, target):
    (rosdep_dir / 'base.yaml').write_text(f'example_pkg:\n  {rule}\n')
    assert check_duplicates.main([]) == (target is None)
    if target is not None:
        output = capsys.readouterr().out
        assert f'example_pkg ({target}) is multiply defined' in output
        assert 'sample/distribution.yaml' in output
        assert 'base.yaml' in output


def test_rosdep_file_collision(rosdep_dir, capsys):
    (rosdep_dir / 'base.yaml').write_text('tool:\n  ubuntu: [tool]\n')
    (rosdep_dir / 'python.yaml').write_text('tool:\n  ubuntu:\n    noble: [python3-tool]\n')
    assert not check_duplicates.main([])
    output = capsys.readouterr().out
    assert 'tool (ubuntu, noble) is multiply defined' in output
    assert 'base.yaml' in output and 'python.yaml' in output

# Copyright (c) 2026, Open Source Robotics Foundation, Inc.
#
# Redistribution and use in source and binary forms, with or without
# modification, are permitted provided that the following conditions are met:
#
# 1. Redistributions of source code must retain the above copyright notice, this
#    list of conditions and the following disclaimer.
#
# 2. Redistributions in binary form must reproduce the above copyright notice,
#    this list of conditions and the following disclaimer in the documentation
#    and/or other materials provided with the distribution.
#
# 3. Neither the name of the copyright holder nor the names of its
#    contributors may be used to endorse or promote products derived from
#    this software without specific prior written permission.
#
# THIS SOFTWARE IS PROVIDED BY THE COPYRIGHT HOLDERS AND CONTRIBUTORS "AS IS"
# AND ANY EXPRESS OR IMPLIED WARRANTIES, INCLUDING, BUT NOT LIMITED TO, THE
# IMPLIED WARRANTIES OF MERCHANTABILITY AND FITNESS FOR A PARTICULAR PURPOSE ARE
# DISCLAIMED. IN NO EVENT SHALL THE COPYRIGHT HOLDER OR CONTRIBUTORS BE LIABLE
# FOR ANY DIRECT, INDIRECT, INCIDENTAL, SPECIAL, EXEMPLARY, OR CONSEQUENTIAL
# DAMAGES (INCLUDING, BUT NOT LIMITED TO, PROCUREMENT OF SUBSTITUTE GOODS OR
# SERVICES; LOSS OF USE, DATA, OR PROFITS; OR BUSINESS INTERRUPTION) HOWEVER
# CAUSED AND ON ANY THEORY OF LIABILITY, WHETHER IN CONTRACT, STRICT LIABILITY,
# OR TORT (INCLUDING NEGLIGENCE OR OTHERWISE) ARISING IN ANY WAY OUT OF THE USE
# OF THIS SOFTWARE, EVEN IF ADVISED OF THE POSSIBILITY OF SUCH DAMAGE.

import os
import re
import subprocess
import tempfile
import unittest
from urllib.error import HTTPError
from urllib.request import urlopen

from catkin_pkg.package import parse_package_string
from debian import deb822
from rosdistro.release_repository_specification import ReleaseRepositorySpecification

from .common import (
    REPO_ROOT,
    get_changed_lines,
    get_changed_repositories,
)
from .fold_block import Fold

TARGET_DISTROS = (
    'lyrical',
    # Remove 'rolling' when Rolling no longer targets Ubuntu Resolute.
    'rolling',
)
TARGET_OS_CODENAME = 'resolute'

# Rosdep keys that accidentally mapped to Qt5 on Ubuntu Resolute in #54906
# (fixed in #55851 to fall through to Qt6).
QT_KEY_TO_QT5_DEB_PKG = {
    'libqtcore': 'libqt5core5t64',
    'libqtgui': 'libqt5gui5t64',
    'libqtopengl': 'libqt5opengl5t64',
    'libqtwidgets': 'libqt5widgets5t64',
    'qt-base-dev': 'qtbase5-dev',
    'qt-svg-dev': 'libqt5svg5-dev',
}

DEB_DEPENDENCY_FIELDS = (
    'Build-Depends',
    'Build-Depends-Indep',
    'Build-Depends-Arch',
    'Depends',
    'Pre-Depends',
    'Recommends',
    'Suggests',
)


def get_qt_keys(pkg_xml_str):
    """Return sorted Qt abstract rosdep keys that pkg_xml_str depends on."""
    pkg = parse_package_string(pkg_xml_str)
    deps = (
        pkg.build_depends
        + pkg.buildtool_depends
        + pkg.build_export_depends
        + pkg.buildtool_export_depends
        + pkg.exec_depends
        + pkg.test_depends
    )
    return sorted({
        dep.name for dep in deps
        if dep.name in QT_KEY_TO_QT5_DEB_PKG
    })


def parse_debian_control_dependencies(control_text):
    """Extract Debian package names from dependency fields of debian/control."""
    dep_names = set()
    for stanza in deb822.Deb822.iter_paragraphs(control_text.splitlines()):
        for field in DEB_DEPENDENCY_FIELDS:
            value = stanza.get(field)
            if not value:
                continue
            # Split comma-separated dependencies and pipe-separated alternatives (e.g. "foo, bar | baz").
            for item in re.split(r'[,|]', value):
                item = item.strip()
                # Skip empty trailing segments and dpkg substvars like ${shlibs:Depends} or ${misc:Depends}.
                if not item or item.startswith('${'):
                    continue
                match = re.match(r'^([A-Za-z0-9][A-Za-z0-9.+-]*)', item)
                if match:
                    dep_names.add(match.group(1))
    return dep_names


def find_qt5_control_violations(qt_keys, control_text):
    """Return list of (rosdep_key, qt5_deb_pkg) mismatches for a package."""
    if not qt_keys:
        return []
    deb_deps = parse_debian_control_dependencies(control_text)
    violations = []
    for qt_key in qt_keys:
        bad_deb_pkg = QT_KEY_TO_QT5_DEB_PKG[qt_key]
        if bad_deb_pkg in deb_deps:
            violations.append((qt_key, bad_deb_pkg))
    return violations


def _get_github_repo_path(release_repo):
    try:
        server, path = release_repo.get_url_parts()
    except RuntimeError:
        return None
    if server.endswith('github.com'):
        return path
    return None


def _fetch_github_file(release_repo, tag, rel_path):
    """Fetch rel_path at tag from raw.githubusercontent.com, returning None if unavailable."""
    github_path = _get_github_repo_path(release_repo)
    if not github_path:
        return None
    raw_url = f'https://raw.githubusercontent.com/{github_path}/refs/tags/{tag}/{rel_path}'
    try:
        with urlopen(raw_url, timeout=15) as resp:
            return resp.read().decode('utf-8', errors='replace')
    except HTTPError as e:
        if e.code == 404:
            return None
        raise


def _fetch_git_file(release_repo, tag, rel_path):
    """Fetch rel_path at tag from a git release repository, returning None if missing."""
    content = _fetch_github_file(release_repo, tag, rel_path)
    if content is not None:
        return content

    with tempfile.TemporaryDirectory() as tmpdir:
        res = subprocess.run(
            ['git', 'clone', '--depth', '1', '--branch', tag, release_repo.url, tmpdir],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            text=True,
        )
        if res.returncode != 0:
            raise RuntimeError(
                f"Failed to clone tag '{tag}' from '{release_repo.url}': {res.stderr.strip()}"
            )
        file_path = os.path.join(tmpdir, rel_path)
        if not os.path.exists(file_path):
            return None
        with open(file_path, 'r', encoding='utf-8', errors='replace') as f:
            return f.read()


def check_release_repo(dist_name, repo_name, release_data):
    """Check all packages in a bloomed release repository for Resolute Qt5 regressions."""
    errors = []
    release_repo = ReleaseRepositorySpecification(repo_name, release_data)
    if not release_repo.version or release_repo.type != 'git':
        return errors

    github_path = _get_github_repo_path(release_repo)
    for pkg_name in release_repo.package_names:
        release_tag = release_repo.get_release_tag(pkg_name)
        pkg_xml = _fetch_git_file(release_repo, release_tag, 'package.xml')
        if pkg_xml is None:
            raise RuntimeError(
                f"Could not fetch package.xml at '{release_tag}' from '{release_repo.url}'"
            )
        qt_keys = get_qt_keys(pkg_xml)
        if not qt_keys:
            continue

        deb_pkg = pkg_name.replace('_', '-')
        deb_tag = f'debian/ros-{dist_name}-{deb_pkg}_{release_repo.version}_{TARGET_OS_CODENAME}'
        control_text = _fetch_git_file(release_repo, deb_tag, 'debian/control')
        if control_text is None:
            raise RuntimeError(
                f"Could not find debian/control at tag '{deb_tag}' in '{release_repo.url}'"
            )

        violations = find_qt5_control_violations(qt_keys, control_text)
        if violations:
            control_loc = (
                f'https://github.com/{github_path}/blob/{deb_tag}/debian/control'
                if github_path else f'{release_repo.url} ({deb_tag}:debian/control)'
            )
            details = ', '.join(
                f"'{qt_key}' -> '{bad_deb}'" for qt_key, bad_deb in violations)
            errors.append(
                f"Package '{pkg_name}' in '{dist_name}' ({repo_name} {release_repo.version}) "
                f'depends on Qt6 abstract rosdep key(s) resolved to Qt5 package(s) on Ubuntu '
                f'{TARGET_OS_CODENAME} ({details}) in {control_loc}. '
                f'Please run `rosdep update` and then rerun `bloom-release`.'
            )
    return errors


def check_changed_bloom_releases(repo_root=REPO_ROOT):
    """Check release entries modified in lyrical/rolling distribution.yaml."""
    target_files = [f'{d}/distribution.yaml' for d in TARGET_DISTROS]
    changed_lines = get_changed_lines(target_files, repo_root)
    if not changed_lines:
        return []

    errors = []
    for dist_name in TARGET_DISTROS:
        rel_path = f'{dist_name}/distribution.yaml'
        lines = changed_lines.get(rel_path)
        if not lines:
            continue

        abs_path = os.path.join(repo_root, rel_path)
        for repo_name, (full_repo, isolated_repo) in get_changed_repositories(abs_path, lines).items():
            if not isinstance(isolated_repo, dict) or 'release' not in isolated_repo:
                continue
            release_data = full_repo.get('release') or {}
            if not release_data.get('version'):
                continue
            with Fold():
                print(f"Checking Qt Resolute bloom metadata for '{dist_name}/{repo_name}' ({release_data['version']})")
                errors.extend(check_release_repo(dist_name, repo_name, release_data))

    return errors


class TestQtResoluteBloomPr55851(unittest.TestCase):

    def test_changed_lyrical_and_rolling_releases_pr55851(self):
        errors = check_changed_bloom_releases(REPO_ROOT)
        self.assertEqual(errors, [], '\n'.join(errors))

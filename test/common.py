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
# IMPLIED WARRANTIES OF MERCHANTABILITY AND FITNESS FOR A PARTICULAR PURPOSE
# ARE DISCLAIMED. IN NO EVENT SHALL THE COPYRIGHT HOLDER OR CONTRIBUTORS BE LIABLE
# FOR ANY DIRECT, INDIRECT, INCIDENTAL, SPECIAL, EXEMPLARY, OR CONSEQUENTIAL
# DAMAGES (INCLUDING, BUT NOT LIMITED TO, PROCUREMENT OF SUBSTITUTE GOODS OR
# SERVICES; LOSS OF USE, DATA, OR PROFITS; OR BUSINESS INTERRUPTION) HOWEVER
# CAUSED AND ON ANY THEORY OF LIABILITY, WHETHER IN CONTRACT, STRICT LIABILITY,
# OR TORT (INCLUDING NEGLIGENCE OR OTHERWISE) ARISING IN ANY WAY OUT OF THE USE
# OF THIS SOFTWARE, EVEN IF ADVISED OF THE POSSIBILITY OF SUCH DAMAGE.

from io import StringIO
import os
import subprocess
import sys

import unidiff
import yaml

REPO_ROOT = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
INDEX_YAML = os.path.join(REPO_ROOT, 'index.yaml')
INDEX_V4_YAML = os.path.join(REPO_ROOT, 'index-v4.yaml')

UPSTREAM_NAME = 'unittest_upstream_comparison'
DIFF_BRANCH = 'master'
DIFF_REPO = 'https://github.com/ros/rosdistro.git'


def get_base_ref(repo_root=REPO_ROOT):
    """Determine the git base ref to diff against (matching CI setup)."""
    cmd = ['git', '-C', repo_root, 'config', '--get', f'remote.{UPSTREAM_NAME}.url']
    try:
        remote_url = subprocess.check_output(cmd).decode('utf-8').strip()
        if remote_url != DIFF_REPO:
            raise RuntimeError(
                f'{UPSTREAM_NAME} remote url [{remote_url}] is different than {DIFF_REPO}')
        return f'{UPSTREAM_NAME}/{DIFF_BRANCH}'
    except subprocess.CalledProcessError:
        print(
            f'WARNING: No remote {UPSTREAM_NAME} detected, falling back to origin/master.',
            file=sys.stderr,
        )
        return 'origin/master'


def detect_lines(diffstr):
    """Take a diff string and return a dict of files with line numbers changed."""
    resultant_lines = {}
    io = StringIO(diffstr)
    udiff = unidiff.PatchSet(io)
    for file in udiff:
        target_lines = []
        for hunk in file:
            target_lines += range(hunk.target_start,
                                  hunk.target_start + hunk.target_length)
        resultant_lines[file.path] = target_lines
    return resultant_lines


def get_changed_lines(paths=None, repo_root=REPO_ROOT):
    """Return {abs_path: [changed_line_numbers]} for git diff against the base ref."""
    base_ref = get_base_ref(repo_root)
    cmd = ['git', '-C', repo_root, 'diff', '--unified=0', base_ref]
    if paths:
        rel_paths = [os.path.relpath(p, repo_root) if os.path.isabs(p) else p for p in paths]
        cmd.extend(['--'] + rel_paths)
    print(f"Detecting changed lines with '{' '.join(cmd)}'")
    diff = subprocess.check_output(cmd).decode('utf-8')
    return {
        os.path.normpath(os.path.join(repo_root, rel_path)): lines
        for rel_path, lines in detect_lines(diff).items()
    }


def get_changed_repositories(path, lines):
    """Return {repo_name: (full_repo, isolated_repo)} for changed lines in distribution.yaml."""
    from .rosdep_repo_check.yaml import (
        AnnotatedSafeLoader,
        isolate_yaml_snippets_from_line_numbers,
    )

    with open(path, 'r', encoding='utf-8') as f:
        data = yaml.load(f, Loader=AnnotatedSafeLoader)
    repos = (data or {}).get('repositories') or {}
    isolated = isolate_yaml_snippets_from_line_numbers(repos, lines)
    return {
        name: (repos[name], isolated_repo)
        for name, isolated_repo in isolated.items()
        if isinstance(repos.get(name), dict)
    }

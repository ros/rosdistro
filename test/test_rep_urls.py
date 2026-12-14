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

from pathlib import Path

from .common import REPO_ROOT

FILES_TO_CHECK = [
    '*/distribution.yaml',
]


def test_distribution_yaml_no_legacy_rep_urls():
    repo_root = Path(REPO_ROOT)
    files_to_check = sorted({
        path
        for pattern in FILES_TO_CHECK
        for path in repo_root.glob(pattern)
    })
    assert files_to_check, f'Found no files matching {FILES_TO_CHECK} under {repo_root}'

    offending_lines = []
    for path in files_to_check:
        with path.open('r', encoding='utf-8') as f:
            for line_num, line in enumerate(f, start=1):
                if 'ros.org/reps' in line:
                    rel_path = path.relative_to(repo_root)
                    offending_lines.append(f'  {rel_path}:{line_num}: {line.rstrip()}')

    assert not offending_lines, (
        "Use 'https://reps.openrobotics.org/' when linking to REPs:\n"
        + '\n'.join(offending_lines)
    )

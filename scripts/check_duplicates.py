#!/usr/bin/env python
# Copyright (c) 2017, Open Source Robotics Foundation
# All rights reserved.
#
# Redistribution and use in source and binary forms, with or without
# modification, are permitted provided that the following conditions are met:
#
#     * Redistributions of source code must retain the above copyright
#       notice, this list of conditions and the following disclaimer.
#     * Redistributions in binary form must reproduce the above copyright
#       notice, this list of conditions and the following disclaimer in the
#       documentation and/or other materials provided with the distribution.
#     * Neither the name of the Willow Garage, Inc. nor the names of its
#       contributors may be used to endorse or promote products derived from
#       this software without specific prior written permission.
#
# THIS SOFTWARE IS PROVIDED BY THE COPYRIGHT HOLDERS AND CONTRIBUTORS "AS IS"
# AND ANY EXPRESS OR IMPLIED WARRANTIES, INCLUDING, BUT NOT LIMITED TO, THE
# IMPLIED WARRANTIES OF MERCHANTABILITY AND FITNESS FOR A PARTICULAR PURPOSE
# ARE DISCLAIMED. IN NO EVENT SHALL THE COPYRIGHT OWNER OR CONTRIBUTORS BE
# LIABLE FOR ANY DIRECT, INDIRECT, INCIDENTAL, SPECIAL, EXEMPLARY, OR
# CONSEQUENTIAL DAMAGES (INCLUDING, BUT NOT LIMITED TO, PROCUREMENT OF
# SUBSTITUTE GOODS OR SERVICES; LOSS OF USE, DATA, OR PROFITS; OR BUSINESS
# INTERRUPTION) HOWEVER CAUSED AND ON ANY THEORY OF LIABILITY, WHETHER IN
# CONTRACT, STRICT LIABILITY, OR TORT (INCLUDING NEGLIGENCE OR OTHERWISE)
# ARISING IN ANY WAY OUT OF THE USE OF THIS SOFTWARE, EVEN IF ADVISED OF THE
# POSSIBILITY OF SUCH DAMAGE.

import argparse
import os
import sys
from collections import Counter
from pathlib import Path

import yaml
from rosdep2 import create_default_installer_context
from rosdep2.lookup import ResolutionError, RosdepDefinition
from rosdep2.sources_list import CachedDataSource, DataSourceMatcher
from rosdistro import get_distribution_file, get_index


def get_targets(basedir):
    # Check release packages and rosdep rules from the same checkout.
    index = get_index((basedir / 'index-v4.yaml').as_uri())
    for distro, metadata in index.distributions.items():
        if metadata['distribution_status'] == 'end-of-life':
            continue
        distribution = get_distribution_file(index, distro)
        for os_name, codenames in distribution.release_platforms.items():
            for os_codename in codenames:
                yield os_name, os_codename, distribution

    # Keep the original rosdep-only checks without loading EOL releases.
    yield 'ubuntu', 'trusty', None
    yield 'ubuntu', 'xenial', None
    yield 'osx', 'homebrew', None


def create_default_sources(basedir):
    sources = []
    for filename in os.listdir(os.path.join(basedir, 'rosdep')):
        if not filename.endswith('yaml'):
            continue
        filepath = os.path.join(basedir, 'rosdep', filename)
        with open(filepath) as f:
            content = f.read()
        rosdep_data = yaml.safe_load(content)
        tag = 'osx' if 'osx-' in filepath else ''
        sources.append(CachedDataSource('yaml', Path(filepath).as_uri(), [tag], rosdep_data))
    return sources


def check_duplicates(sources, os_name, os_codename, distribution=None):
    context = create_default_installer_context()
    installers = context.get_os_installer_keys(os_name)
    if os_name == 'osx' and os_codename == 'homebrew':
        # MacPorts rules do not conflict with Homebrew rules.
        installers = [key for key in installers if key != 'macports']
    default = context.get_default_os_installer_key(os_name)

    # The same ROS package can be released in multiple distributions.
    # Start a fresh comparison for each distribution and release platform.
    origins = {}
    if distribution is not None:
        origins = dict.fromkeys(
            distribution.release_packages, distribution.name + '/distribution.yaml')

    # Compare sources before rosdep merges same-name rules into one view.
    counts = Counter(key for source in sources for key in source.rosdep_data)
    has_duplicates = False
    for source in sources:
        for dep_name, dep_data in source.rosdep_data.items():
            if counts[dep_name] == 1 and dep_name not in origins:
                continue
            try:
                RosdepDefinition(dep_name, dep_data).get_rule_for_platform(
                    os_name, os_codename, installers, default)
            except ResolutionError:
                continue
            if dep_name in origins:
                print(f'{dep_name} ({os_name}, {os_codename}) is multiply defined in\n'
                      f'\t{origins[dep_name]} and\n\t{source.url}\n')
                has_duplicates = True
            origins[dep_name] = source.url
    return not has_duplicates


def main(infile):
    basedir = Path(__file__).resolve().parents[1]
    sources = create_default_sources(basedir)

    print('default sources')
    for source in sources:
        print(f'- {source.url}')

    # replace with infile
    for filename in infile:
        filepath = os.path.join(os.getcwd(), filename)
        with open(filepath) as f:
            content = f.read()
        rosdep_data = yaml.safe_load(content)
        # osx-homebrew uses osx tag
        tag = 'osx' if 'osx-' in filepath else ''
        model = CachedDataSource('yaml', Path(filepath).as_uri(), [tag], rosdep_data)
        # add sources if not exists
        if not [x for x in sources if os.path.basename(filename) == os.path.basename(x.url)]:
            sources.append(model)
        else:
            # remove files with same filename
            sources = [model if os.path.basename(filename) == os.path.basename(x.url) else x for x in sources]

    ret = True
    for os_name, os_codename, distribution in get_targets(basedir):
        distro = distribution.name if distribution is not None else ''
        matcher = DataSourceMatcher([distro, os_name, os_codename])
        print(f'checking with {matcher.tags}')
        ret &= check_duplicates([x for x in sources if matcher.matches(x)],
                                os_name, os_codename, distribution)
    return ret


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description='Checks whether rosdep files contain duplicate ROS rules')
    parser.add_argument('infiles', nargs='*', help='input rosdep YAML file')
    args = parser.parse_args()
    if not main(args.infiles):
        sys.exit(1)

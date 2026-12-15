"""Unpack CWTools from its VS Code extension file, so that run_cwtools.py can use it without VS Code.

You do this once, and again when you want a newer version. See docs/cwtools.md for where to download the .vsix file.

Usage:
  python setup_cwtools.py DOWNLOADED_FILE.vsix cwtools

The second argument is the folder to make. Nothing is installed and nothing is downloaded: a .vsix is a zip file, and
this takes three things out of it: the program for your system, the Stellaris rules, and the list of settings.
"""
import argparse
import io
import json
import os
import stat
import sys
import zipfile

from stellaris_files import use_utf8_output

SYSTEMS = {'win32': 'win-x64', 'linux': 'linux-x64', 'darwin': 'osx-x64'}


def main():
    use_utf8_output()
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('vsix')
    ap.add_argument('out')
    a = ap.parse_args()
    if sys.platform not in SYSTEMS:
        sys.exit(f'CWTools has no program for this system ({sys.platform})')
    if os.path.exists(a.out):
        sys.exit(f'{a.out} exists already. Delete or rename it first.')
    program = f'extension/bin/server/{SYSTEMS[sys.platform]}/'
    with zipfile.ZipFile(a.vsix) as z:
        names = z.namelist()
        inside = [n for n in names if n.startswith(program) and not n.endswith('/')]
        if not inside or 'extension/rules/stellaris-rules.zip' not in names:
            sys.exit(f'{a.vsix} does not hold {program} and extension/rules/stellaris-rules.zip. Is it the extension '
                     'named in docs/cwtools.md?')
        contents = {'server/' + n[len(program):]: z.read(n) for n in inside}
        contents['package.json'] = z.read('extension/package.json')
        with zipfile.ZipFile(io.BytesIO(z.read('extension/rules/stellaris-rules.zip'))) as rules:
            for n in rules.namelist():
                if not n.endswith(('/', '\\')):
                    contents['rules/stellaris/config/' + n.replace('\\', '/')] = rules.read(n)
    base = os.path.realpath(a.out)
    for name, data in contents.items():
        path = os.path.realpath(os.path.join(base, name))
        if not path.startswith(base + os.sep):
            sys.exit(f'unsafe path in the file: {name}')
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, 'wb') as f:
            f.write(data)
    for name in ('CWTools Server', 'createdump'):                     # Linux and Mac: allow it to run
        path = os.path.join(base, 'server', name)
        if os.path.isfile(path):
            os.chmod(path, os.stat(path).st_mode | stat.S_IXUSR)
    info = json.loads(contents['package.json'].decode('utf-8'))
    print(f'{info.get("name")} {info.get("version")} unpacked to {a.out}')


if __name__ == '__main__':
    main()

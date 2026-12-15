"""Last checks before you upload a mod, and the version number in both descriptor files.

A mod has two descriptors: descriptor.mod inside its folder, and <name>.mod beside it in the game's mod folder.
It is easy to raise the version in one and forget the other.

Usage:
  python release.py --version 1.2 --game snapshots/4.6.0.zip MOD_FOLDER LAUNCHER_FILE
  python release.py --version 1.2 --game snapshots/4.6.0.zip ".../Stellaris/mod/my_mod" ".../Stellaris/mod/my_mod.mod"

Runs lint.py and effect_depth.py. If either finds an error, nothing is changed. Otherwise it writes the new version
into both files; everything else in them stays as it is.

It does not upload anything. It does not run check_names.py or CWTools: run those yourself before this.
"""
import argparse
import glob
import os
import re
import sys

from effect_depth import LIMIT, chains
from lint import lint
from stellaris_files import Mod, Snapshot, count, read, use_utf8_output

VERSION_LINE = re.compile(rb'(?m)^(\s*version\s*=\s*")[^"\r\n]*(")')


def main():
    use_utf8_output()
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--version', required=True)
    ap.add_argument('--game', help='snapshot of the game version the mod is for')
    ap.add_argument('mod')
    ap.add_argument('launcher_file')
    a = ap.parse_args()
    if '"' in a.version:
        sys.exit('the version may not hold a quotation mark')

    mod, game = Mod(a.mod), Snapshot(a.game) if a.game else None
    errors, _ = lint(mod, game)
    errors += [f'scripted effects {len(c)} deep, the limit is {LIMIT}: ' + ' > '.join(c)
               for c in chains(mod, game) if len(c) > LIMIT]
    descriptors = {}
    for path in (os.path.join(mod.root, 'descriptor.mod'), a.launcher_file):
        if not os.path.isfile(path):
            errors.append(f'file not found: {path}')
            continue
        with open(path, 'rb') as f:
            descriptors[path] = f.read()
        if len(VERSION_LINE.findall(descriptors[path])) != 1:
            errors.append(f'{path}: expected one line version="..."')
    if errors:
        for line in errors:
            print('ERROR', line)
        sys.exit(f'{count(len(errors), "error")}: nothing was changed')

    for path, data in descriptors.items():
        with open(path, 'wb') as f:
            f.write(VERSION_LINE.sub(lambda m: m.group(1) + a.version.encode() + m.group(2), data))
        print(f'version {a.version} written to {path}')
    for path in glob.glob(os.path.join(glob.escape(mod.root), 'README*')):
        if a.version not in read(path):
            print(f'note: {os.path.basename(path)} does not mention version {a.version}')
    if game and 'supported_version' in mod.descriptor:
        print(f'supported_version is "{mod.descriptor["supported_version"]}", your snapshot is {game.version}')


if __name__ == '__main__':
    main()

"""Does a file in your mod delete things from the game?

If your mod has a file with the same path and name as a vanilla file, the game reads yours INSTEAD of vanilla's.
Everything Paradox added to that file since you copied it is then missing from the game. This tool lists it.

Usage:
  python check_whole_files.py --new snapshots/4.6.0.zip [--old snapshots/4.5.4.zip] MOD_FOLDER [MOD_FOLDER ...]

With --old, it separates what is new in this version from what your copy already left out before (maybe on purpose).

Not reported: an object your copy still has, but in an old form. check_update.py reports that.

Exit code: 1 if a file leaves out something that is new in the game (without --old: anything), otherwise 0.
"""
import argparse
import os
import sys

from stellaris_files import Mod, Snapshot, blocks, objects, read, use_utf8_output


def names_in(path, rel):
    """Names of the objects in a file. @variables count only where they are global: elsewhere no other file sees them."""
    everything = blocks(read(path))
    single = [word for word, body in everything if body is None and word != 'namespace'
              and (not word.startswith('@') or rel.startswith('common/scripted_variables/'))]
    return list(dict.fromkeys([name for name, _ in objects(read(path))] + single))


def main():
    use_utf8_output()
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--new', required=True, help='snapshot of the game version you want to support')
    ap.add_argument('--old', help='snapshot of the version the mod was made for')
    ap.add_argument('mods', nargs='+')
    a = ap.parse_args()
    new, old = Snapshot(a.new), Snapshot(a.old) if a.old else None
    bad = 0
    for path in a.mods:
        mod, count = Mod(path), 0
        print(f'{mod.name}: files that replace a vanilla file of {new.version}')
        for file, rel, _ in mod.scripts:
            now = os.path.join(new.root, rel)
            before = os.path.join(old.root, rel) if old else None
            if not os.path.isfile(now):
                if before and os.path.isfile(before):
                    print(f'  {rel}: vanilla no longer has this file, so your copy now ADDS its content to the game')
                    count, bad = count + 1, bad + 1
                continue
            count += 1
            mine = set(names_in(file, rel))
            missing = [n for n in names_in(now, rel) if n not in mine]
            known = set(names_in(before, rel)) if before and os.path.isfile(before) else set()
            added = [n for n in missing if n not in known]
            earlier = [n for n in missing if n in known]
            bad += bool(added)
            if not missing:
                print(f'  {rel}: ok, nothing left out')
            if added:
                print(f'  {rel}: DELETES {len(added)}' + (' new' if old else '') + f' from the game: {", ".join(added)}')
            if earlier:
                print(f'  {rel}: also left out in {old.version} already: {", ".join(earlier)}')
        if not count:
            print('  none')
    sys.exit(1 if bad else 0)


if __name__ == '__main__':
    main()

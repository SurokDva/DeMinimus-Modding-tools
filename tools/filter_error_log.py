"""Show only the error.log entries that come from mods.

Vanilla alone writes hundreds of lines to error.log. This tool hides every entry that names only vanilla files.

Usage:
  python filter_error_log.py --game snapshots/4.6.0.zip ERROR_LOG
  python filter_error_log.py --game snapshots/4.6.0.zip --mod MOD_FOLDER ERROR_LOG

The log is in Documents/Paradox Interactive/Stellaris/logs/error.log. The game starts a new one at every launch, so run
this after you have loaded a game with the mod, and before you start the game again.

With --mod, only entries that name a file of that mod are shown. Use it when other mods are active, and always when
your mod replaces whole vanilla files: those have vanilla names, so without --mod they count as vanilla.

Not shown: an error that names no file at all, or only a vanilla file that your mod upsets from outside.

Exit code: 1 if there are entries to read, otherwise 0. The "already exists" notices do not count: the game writes one
for every vanilla object a mod overrides on purpose.
"""
import argparse
import collections
import re
import sys

from stellaris_files import Mod, Snapshot, use_utf8_output

FILE_NAME = re.compile(r"((?:common|events|gfx|interface|localisation|localisation_synced|map|prescripted_countries|flags|"
                       r"music|sound|fonts)/[\w./~ '()+-]+?\.(?:txt|yml|gui|gfx|asset|dds|shader)"
                       r"|(?:common|events)/[\w/~'()+-]+(?=\s+line:))")                 # script files without an ending
TIME = re.compile(r'^\[\d\d:\d\d:\d\d\]')


def entries(path):
    """An entry starts at a line with a [time] and runs to the next one."""
    entry = ''
    with open(path, encoding='utf-8', errors='replace') as f:
        for line in f:
            if TIME.match(line):
                if entry:
                    yield entry
                entry = line
            elif entry:
                entry += line
    if entry:
        yield entry


def main():
    use_utf8_output()
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--game', required=True, help='snapshot of the game version that wrote the log')
    ap.add_argument('--mod', help='show only entries that name a file of this mod')
    ap.add_argument('log')
    a = ap.parse_args()
    vanilla = Snapshot(a.game).all_files
    if not vanilla:
        sys.exit('this snapshot has no file list (game_files_manifest.tsv); make it again with make_snapshot.py')
    mine = Mod(a.mod).files if a.mod else None

    total, notices, shown, example = 0, collections.Counter(), collections.Counter(), {}
    for entry in entries(a.log):
        total += 1
        files = sorted({f.strip() for f in FILE_NAME.findall(entry.replace('\\', '/'))})
        files = [f for f in files if (f.lower() in mine if mine is not None else f.lower() not in vanilla)]
        if not files:
            continue
        if 'already exists' in entry:
            notices[files[0]] += 1
            continue
        first = TIME.sub('', entry.split('\n')[0]).strip()
        key = (tuple(files), re.sub(r'\d+', 'N', first))             # the same message with other numbers counts as one
        shown[key] += 1
        example.setdefault(key, entry.strip())

    for key, count in shown.most_common():
        print(f'{count} x  {", ".join(key[0])}')
        text = example[key]
        print('    ' + text[:700].replace('\n', '\n    ') + (' ...' if len(text) > 700 else '') + '\n')
    print(f'{total} entries in the log; {sum(shown.values())} to read, of {len(shown)} kinds; '
          f'{sum(notices.values())} "already exists" notices for {len(notices)} files (normal for overrides)')
    sys.exit(1 if shown else 0)


if __name__ == '__main__':
    main()

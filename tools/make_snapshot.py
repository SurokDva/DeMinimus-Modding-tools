"""Save one game version's script files, so that you can compare them with the next version.

A patch overwrites the installed files, and the game rewrites its script documentation. Make a snapshot of the
version you have NOW, before Steam updates it. Make another one after the update.

Usage:
  python make_snapshot.py --game "C:/Program Files (x86)/Steam/steamapps/common/Stellaris"

Options:
  --game FOLDER   the Stellaris install folder (the one with stellaris.exe)
  --docs FOLDER   the script documentation; default: Documents/Paradox Interactive/Stellaris/logs/script_documentation
  --out FOLDER    where to write the snapshot; default: the folder "snapshots" in the current folder
  --label TEXT    added to the file name, for example "beta": a beta and its release often share one version number

Writes snapshots/<version>.zip with:
  common/, events/, localisation/english/, prescripted_countries/   all files
  interface/, gfx/                                                  text files only (no pictures, models or sounds)
  script_documentation/                                             the game's lists of triggers, effects, modifiers, scopes
  game_files_manifest.tsv                                           name and size of every file of the game

The game folder is only read. Keep the snapshots to yourself: they hold Paradox's files.
"""
import argparse
import datetime
import json
import os
import re
import sys
import zipfile

from stellaris_files import use_utf8_output

WHOLE_FOLDERS = ['common', 'events', 'localisation/english', 'prescripted_countries', 'unchecked_defines']
TEXT_ONLY = {'interface': ('.gui', '.gfx', '.txt'), 'gfx': ('.gfx', '.asset', '.txt')}
SINGLE_FILES = ['launcher-settings.json', 'checksum_manifest.txt']


def default_docs():
    """Documents/Paradox Interactive/Stellaris on Windows, ~/.local/share/... on Linux; None if neither exists."""
    home = os.path.expanduser('~')
    for base in (os.path.join(home, 'Documents'), os.path.join(home, 'OneDrive', 'Documents'),
                 os.path.join(home, '.local', 'share')):
        folder = os.path.join(base, 'Paradox Interactive', 'Stellaris', 'logs', 'script_documentation')
        if os.path.isdir(folder):
            return folder
    return None


def walk(folder):
    for root, dirs, files in os.walk(folder):
        dirs.sort()
        for name in sorted(files):
            yield os.path.join(root, name)


def documentation(docs, game):
    """(list of log files, message). The logs must be newer than the game program, or they describe an older version."""
    if not docs or not os.path.isdir(docs):
        return [], 'NOT INCLUDED: folder not found. Start the game once to the main menu, or pass --docs.'
    logs = [p for p in walk(docs) if p.endswith('.log')]
    if not logs:
        return [], f'NOT INCLUDED: no .log files in {docs}'
    program = next((p for p in (os.path.join(game, n) for n in ('stellaris.exe', 'stellaris')) if os.path.isfile(p)), None)
    if program and min(map(os.path.getmtime, logs)) < os.path.getmtime(program):
        return [], ('NOT INCLUDED: the logs are older than the game program. Start the game, open the console, '
                    'type script_docs, then run this again.')
    return logs, f'{len(logs)} logs'


def main():
    use_utf8_output()
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--game', required=True)
    ap.add_argument('--docs')
    ap.add_argument('--out', default='snapshots')
    ap.add_argument('--label', default='')
    a = ap.parse_args()

    settings = os.path.join(a.game, 'launcher-settings.json')
    if not os.path.isfile(settings):
        sys.exit(f'launcher-settings.json not found in {a.game}: is this the Stellaris install folder?')
    with open(settings, encoding='utf-8-sig') as f:
        version = json.load(f).get('rawVersion', '').lstrip('vV')
    if not re.match(r'^\d[\w.-]*$', version):
        sys.exit(f'could not read the game version from {settings}')
    if a.label and not re.match(r'^[\w.-]+$', a.label):
        sys.exit('--label may hold letters, digits, dots, hyphens and underscores only')

    target = os.path.join(a.out, version + ('_' + a.label if a.label else '') + '.zip')
    if os.path.exists(target):
        sys.exit(f'{target} exists already. Rename or delete it first, or pass --label.')

    print(f'game version {version}')
    files = []                                                        # (path on disk, name in the snapshot)
    for folder in WHOLE_FOLDERS + list(TEXT_ONLY):
        source = os.path.join(a.game, *folder.split('/'))
        endings = TEXT_ONLY.get(folder)
        found = [p for p in walk(source) if not endings or p.lower().endswith(endings)]
        print(f'  {folder:24} {len(found):6} files' + (' (text only)' if endings else ''))
        files += [(p, os.path.relpath(p, a.game).replace('\\', '/')) for p in found]
    if not files:
        sys.exit('no script files found; nothing written')
    files += [(os.path.join(a.game, n), n) for n in SINGLE_FILES if os.path.isfile(os.path.join(a.game, n))]
    logs, message = documentation(a.docs or default_docs(), a.game)
    print(f'  {"script_documentation":24} {message}')
    files += [(p, 'script_documentation/' + os.path.basename(p)) for p in logs]

    manifest = ['path\tbytes']
    for path in walk(a.game):
        manifest.append(os.path.relpath(path, a.game).replace('\\', '/') + '\t' + str(os.path.getsize(path)))

    os.makedirs(a.out, exist_ok=True)
    unfinished = target + '.tmp'                                      # a run that fails leaves no half snapshot
    with zipfile.ZipFile(unfinished, 'w', zipfile.ZIP_DEFLATED) as z:
        for path, name in files:
            z.write(path, name)
        z.writestr('game_files_manifest.tsv', '\n'.join(manifest) + '\n')
        z.writestr('snapshot_info.txt', f'Stellaris {version} {a.label}\nmade {datetime.date.today()}\n'
                                        f'files: {len(files)}\nscript_documentation: {message}\n')
    os.replace(unfinished, target)
    print(f'\nwrote {target} ({os.path.getsize(target) / 1e6:.1f} MB, {len(files)} files)')
    if not logs:
        print('WARNING: without the script documentation the tools cannot check triggers, effects and modifiers.')


if __name__ == '__main__':
    main()

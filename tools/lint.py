"""Quick check of a mod folder for the most common typing mistakes. Takes a second; run it after every edit.

Finds:
  - braces that do not match, with the line
  - events the mod fires under its own namespace but does not define
  - @variables and script values (value:name) that are not defined
  - script files whose name does not end in .txt

Usage:
  python lint.py MOD_FOLDER [--game snapshots/4.6.0.zip]

Without --game it cannot know whether a name comes from vanilla. It then lists the variables and values your mod does
not define itself as notes, not as errors.

Exit code: 1 if there are errors, otherwise 0.
"""
import argparse
import re
import sys

from stellaris_files import Mod, Snapshot, count, events_named, line_at, read, tokens_of, use_utf8_output


def brace_problem(text):
    """'line N: ...' for the first brace mistake, or None"""
    open_at = []
    for word, start, _ in tokens_of(text):
        if word == '{':
            open_at.append(start)
        elif word == '}':
            if not open_at:
                return f'line {line_at(text, start)}: a closing brace too many'
            open_at.pop()
    if open_at:
        return f'line {line_at(text, open_at[0])}: the block that starts here is never closed'
    return None


def lint(mod, game=None):
    """(errors, notes)"""
    errors, notes = [], []
    values = set(mod.objects.get('common/script_values', {}))
    variables = set(mod.own_variables)
    if game:
        values |= set(game.objects.get('common/script_values', {}))
        variables |= game.variables
    for path, rel, text in mod.scripts:
        if not rel.endswith('.txt'):
            notes.append(f'{rel}: the name does not end in .txt. The game seems to read such files, but CWTools does not: '
                         'rename it')
        problem = brace_problem(read(path))
        if problem:
            errors.append(f'{rel}, {problem}')
        for event, start in events_named(text):
            if event.split('.')[0] in mod.namespaces and event not in mod.events:
                errors.append(f'{rel}, line {line_at(text, start)}: event {event} does not exist')
        for what, pattern, known in (('variable', r'(?<![\w$])(@[A-Za-z_]\w*)', variables),
                                     ('script value', r'\bvalue:(\w+)', values)):
            for m in re.finditer(pattern, text):
                if m.group(1) not in known:
                    line = f'{rel}, line {line_at(text, m.start())}: {what} {m.group(1)} is not defined'
                    if game:
                        errors.append(line)
                    else:
                        notes.append(line + ' in this mod')
    return errors, notes


def main():
    use_utf8_output()
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--game', help='snapshot of the game version the mod is for')
    ap.add_argument('mod')
    a = ap.parse_args()
    mod = Mod(a.mod)
    errors, notes = lint(mod, Snapshot(a.game) if a.game else None)
    for line in errors:
        print('ERROR', line)
    for line in notes:
        print('note ', line)
    if any('not defined' in line for line in notes):
        print('Undefined names are fine if vanilla defines the name. Pass --game to check that.')
    print(f'{mod.name}: {count(len(mod.scripts), "script file")}, {count(len(errors), "error")}')
    sys.exit(1 if errors else 0)


if __name__ == '__main__':
    main()

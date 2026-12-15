"""Which names does a mod use that neither the mod nor the game defines?

Catches typing mistakes and leftovers: a scripted trigger you renamed, an inline script you deleted, an event that
never existed.

Usage:
  python check_names.py --game snapshots/4.6.0.zip MOD_FOLDER [MOD_FOLDER ...]

Pass several mods if they are played together and use each other's names.

Checked:
  - name = yes / name = no      triggers, effects, scripted triggers and effects
  - value:name                  script values
  - @name                       variables
  - inline_script               the path
  - events that are fired, by an effect or an on_action
  - modifiers that are added    static and opinion modifiers
  - on_actions that are fired

Not checked: names used in any other way, for example a trigger with a block ( my_trigger = { ... } ). CWTools covers
more; see docs/cwtools.md.

Exit code: 1 if a name is not found, otherwise 0.
"""
import argparse
import os
import re
import sys

from stellaris_files import Mod, Snapshot, count, line_at, use_utf8_output


def names(folders, *where):
    return {name for f in folders for w in where for name in f.objects.get(w, {})}


USES = {
    'trigger or effect': r'(?<![\w$.:@])([a-z][a-z0-9_]*)\s*=\s*(?:yes|no)\b',
    'script value': r'\bvalue:(\w+)',
    'variable': r'(?<![\w$])(@[A-Za-z_]\w*)',
    'event': r'\b\w*event\s*=\s*\{\s*id\s*=\s*"?([A-Za-z_][\w-]*\.\d+)',
    'modifier': r'\b(?:\w+_)?modifier\s*=\s*\{\s*(?:who\s*=\s*\S+\s+)?modifier\s*=\s*"?(\w+)"?(?![\w$])',
    'on_action': r'\bon_action\s*=\s*"?(\w+)',
}
EVENT_IN_ON_ACTION = r'(?<![\w.])([A-Za-z_][\w-]*\.\d+)\b'


def unknown_names(mods, game):
    """{(kind, name): 'mod: file, line'} with the first place of each"""
    every = mods + [game]
    known = {
        'trigger or effect': names(every, 'common/scripted_triggers', 'common/scripted_effects')
        | game.docs.get('trigger', set()) | game.docs.get('effect', set())
        | set().union(*game.fields.values()),                 # settings such as hide_window: vanilla uses the word itself
        'script value': names(every, 'common/script_values'),
        'variable': game.variables.union(*(m.own_variables for m in mods)),
        'event': set().union(*(f.events for f in every)),
        'modifier': names(every, 'common/static_modifiers', 'common/opinion_modifiers'),
        'on_action': names(every, 'common/on_actions'),
    }
    inline_scripts = set().union(*(f.inline_scripts for f in every))
    out = {}
    for mod in mods:
        for _, rel, text in mod.scripts:
            patterns = list(USES.items())
            if rel.startswith('common/on_actions/'):
                patterns.append(('event', EVENT_IN_ON_ACTION))
            for kind, pattern in patterns:
                for m in re.finditer(pattern, text):
                    if m.group(1) not in known[kind]:
                        place = f'{os.path.basename(mod.root)}: {rel}, line {line_at(text, m.start(1))}'
                        out.setdefault((kind, m.group(1)), place)
        for name, places in mod.inline_scripts_used.items():
            if name not in inline_scripts:
                out.setdefault(('inline script', name), f'{os.path.basename(mod.root)}: {places[0]}')
    return out


def main():
    use_utf8_output()
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--game', required=True, help='snapshot of the game version the mod is for')
    ap.add_argument('mods', nargs='+')
    a = ap.parse_args()
    game = Snapshot(a.game)
    if not game.docs:
        print('WARNING: this snapshot has no script documentation, so many valid triggers and effects will be listed.')
    found = unknown_names([Mod(m) for m in a.mods], game)
    for (kind, name), place in sorted(found.items()):
        print(f'{kind} {name}: not defined in the mod or in {game.version}\n    first used in {place}')
    print(count(len(found), 'unknown name'))
    sys.exit(1 if found else 0)


if __name__ == '__main__':
    main()

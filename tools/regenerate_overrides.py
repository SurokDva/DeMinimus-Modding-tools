"""Rebuild your copies of vanilla objects from the current game files, with your edits applied again.

Many mods copy a vanilla object (a building, a job, a technology) to change a line or two. After a patch the copy is
out of date, and copying it again by hand is slow and easy to get wrong. Write your edits down once, in a recipe, and
let this tool make the copy.

Usage:
  python regenerate_overrides.py --game snapshots/4.6.0.zip RECIPE.json MOD_FOLDER
  python regenerate_overrides.py --game snapshots/4.6.0.zip RECIPE.json MOD_FOLDER --check

With --check nothing is written; it says whether the file in your mod is what the recipe would make.
Tip: first run --check with a snapshot of the OLD version. If it says "same", the recipe is right, and you can trust it
with the new version.

A recipe (JSON):
  {
    "output": "common/buildings/zz_my_mod_buildings.txt",
    "comment": "My Mod: temples and offices are built less often by the AI.",
    "objects": [
      {
        "file": "common/buildings/08_unity_buildings.txt",
        "names": ["building_temple", "building_bureaucratic_1"],
        "edits": [
          {"find": "ai_weight_coefficient = @static_jobs_ai_weight_coefficient", "replace": "ai_weight_coefficient = 0.5"},
          {"find": "potential = {", "insert_after": "is_ai = yes"},
          {"insert_at_end": "additional_ai_weight = 50"}
        ]
      }
    ]
  }

Each edit has "find" with one of "replace", "insert_after" or "insert_before"; or only "insert_at_end".
"insert_at_end" stops if the object already has that setting: Paradox may have added it. For settings that may stand in
an object several times, such as triggered_planet_modifier, add "repeat": true to the edit.
"find" must occur exactly once in every object named, whatever the spacing. If it does not, Paradox changed that
part: the tool stops and writes nothing, and you decide what your edit should be now.

@variables that vanilla defines at the top of the source file are copied into your file too, because they are not
visible outside the file they stand in.
"""
import argparse
import json
import os
import re
import sys

from stellaris_files import Snapshot, block_positions, count, inner_value, read, strip_comments, use_utf8_output


def fail(message):
    sys.exit('STOPPED, nothing written: ' + message)


def flexible(text):
    """A pattern for `text` that allows any spacing between its words"""
    return re.compile(r'\s+'.join(map(re.escape, text.split())))


def indented(text, like):
    return '\n'.join(like + line if line else line for line in text.split('\n'))


def apply_edit(name, body, edit):
    if 'insert_at_end' in edit:
        word = edit['insert_at_end'].split()[0]
        if inner_value(body, (word.lower(),)) is not None and not edit.get('repeat'):
            fail(f'{name}: you insert {word}, but vanilla has it already. Use "find" and "replace" to change it, or add '
                 '"repeat": true to this edit if the object may hold it twice')
        return body[:-1].rstrip() + '\n' + indented(edit['insert_at_end'], '\t') + '\n}'
    if 'find' not in edit:
        fail(f'{name}: an edit needs "find" or "insert_at_end": {edit}')
    found = list(flexible(edit['find']).finditer(body))
    if len(found) != 1:
        fail(f'{name}: expected to find this once, found it {len(found)} times:\n    {edit["find"]}')
    start, end = found[0].span()
    indent = re.match(r'[ \t]*', body[body.rfind('\n', 0, start) + 1:]).group(0)
    if 'replace' in edit:
        return body[:start] + edit['replace'] + body[end:]
    if 'insert_after' in edit:
        deeper = indent + ('\t' if edit['find'].rstrip().endswith('{') else '')
        return body[:end] + '\n' + indented(edit['insert_after'], deeper) + body[end:]
    if 'insert_before' in edit:
        return body[:start] + indented(edit['insert_before'], indent).lstrip() + '\n' + indent + body[start:]
    fail(f'{name}: an edit with "find" needs "replace", "insert_after" or "insert_before": {edit}')


def build(recipe, game):
    parts, local = [], {}
    for entry in recipe['objects']:
        path = os.path.join(game.root, *entry['file'].split('/'))
        if not os.path.isfile(path):
            fail(f'{entry["file"]} does not exist in {game.version}')
        text = read(path).replace('\r', '')
        positions = block_positions(text)
        file_variables = dict(re.findall(r'^(@\w+)\s*=\s*([^\n]+?)\s*$', strip_comments(text), re.M))
        for name in entry['names']:
            found = [(s, e) for word, s, e in positions if word == name and e]
            if len(found) != 1:
                fail(f'{name}: expected one definition in {entry["file"]}, found {len(found)}')
            body = text[slice(*found[0])]
            for edit in entry['edits']:
                body = apply_edit(name, body, edit)
            if strip_comments(body).count('{') != strip_comments(body).count('}'):
                fail(f'{name}: braces do not match after your edits')
            for variable in re.findall(r'(?<![\w$])@\w+', strip_comments(body)):
                if variable in file_variables:
                    if local.setdefault(variable, file_variables[variable]) != file_variables[variable]:
                        fail(f'{variable} has different values in two source files; split the recipe into two outputs')
            parts.append(body)
    head = ['# ' + line for line in recipe.get('comment', '').split('\n') if line]
    head += [f'# Made by regenerate_overrides.py from Stellaris {game.version}. Do not edit: change the recipe instead.']
    if local:
        head += ['', '# from the top of the vanilla file'] + [f'{k} = {v}' for k, v in sorted(local.items())]
    return '\n'.join(head) + '\n\n' + '\n\n'.join(parts) + '\n', len(parts)


def main():
    use_utf8_output()
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--game', required=True, help='snapshot of the game version to copy from')
    ap.add_argument('--check', action='store_true', help='write nothing, only compare')
    ap.add_argument('recipe')
    ap.add_argument('mod')
    a = ap.parse_args()
    recipe = json.loads(read(a.recipe))
    text, number = build(recipe, Snapshot(a.game))
    target = os.path.join(a.mod, *recipe['output'].split('/'))
    if a.check:
        def content(t):                                    # the comment at the top names the game version
            return strip_comments(t).split()
        same = os.path.isfile(target) and content(read(target)) == content(text)
        print(f'{"same" if same else "DIFFERENT"}: {recipe["output"]} ({count(number, "object")}; comments and spacing ignored)')
        sys.exit(0 if same else 1)
    if not os.path.isdir(a.mod):
        fail(f'mod folder not found: {a.mod}')
    os.makedirs(os.path.dirname(target), exist_ok=True)
    with open(target, 'w', encoding='utf-8', newline='\n') as f:
        f.write(text)
    print(f'wrote {target} ({count(number, "object")})')


if __name__ == '__main__':
    main()

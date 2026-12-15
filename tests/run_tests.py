"""Do the tools work on this computer? Runs each of them on the invented game and the broken mod in examples/.

Usage:  python tests/run_tests.py

Needs neither Stellaris nor CWTools, writes only to a temporary folder, and takes a few seconds.
Not tested here: running CWTools itself.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
TOOLS = os.path.join(HERE, '..', 'tools')
sys.dont_write_bytecode = True
sys.path.insert(0, TOOLS)
import inline_scripted  # noqa: E402
import setup_cwtools  # noqa: E402


class Tools(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.dir = os.path.join(self.temporary.name, 'examples')
        shutil.copytree(os.path.join(HERE, '..', 'examples'), self.dir)

    def run_tool(self, tool, *arguments):
        """(exit code, everything printed)"""
        r = subprocess.run([sys.executable, '-B', os.path.join(TOOLS, tool), *arguments], cwd=self.dir,
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        return r.returncode, r.stdout.decode('utf-8', 'replace')

    def edit(self, file, old, new):
        path = os.path.join(self.dir, *file.split('/'))
        with open(path, encoding='utf-8') as f:
            text = f.read()
        self.assertIn(old, text)
        with open(path, 'w', encoding='utf-8', newline='\n') as f:
            f.write(text.replace(old, new))

    def repair(self):
        self.edit('broken_mod/events/bakery_events.txt', 'bakery_wants_bred', 'bakery_wants_bread')
        self.edit('broken_mod/events/bakery_events.txt', 'bakery.2', 'bread.1')
        self.edit('broken_mod/common/scripted_effects/bakery_effects.txt', '@bakery_gift', '5')
        self.edit('broken_mod/common/scripted_effects/bakery_effects.txt', 'bakery_step_1 = { bakery_step_2', 'bakery_step_1 = { bakery_step_3')

    # --- check_update.py
    def test_update_finds_every_break(self):
        code, text = self.run_tool('check_update.py', '--old', 'game_1.0', '--new', 'game_1.1', 'broken_mod')
        self.assertEqual(code, 1, text)
        self.assertIn('building_bakery (3 lines)', text)
        self.assertIn('gone: is_hungry (was: trigger), used at common/scripted_triggers/bakery_triggers.txt:3', text)
        self.assertIn('raise it for 1.1.0', text)
        self.assertNotIn('building_mill', text)

    def test_update_finds_every_kind_of_change(self):
        """One change of each kind: what the old and the new game hold, what the mod holds, and what must be reported"""
        kinds = [
            # file, in the old game, in the new game, in the mod ('' or None: no such file), expected line
            ('common/on_actions/x.txt', 'on_bake = { events = { bread.1 } }', '', 'on_bake = { events = { bread.1 } }',
             'gone: on_action on_bake'),
            ('common/defines/00_x.txt', 'NBread = {\n\tLOAVES = 3\n}', 'NBread = {\n\tLOAVES = 4\n}', None, None),
            ('common/defines/zz_mine.txt', None, None, 'NBread = {\n\tLOAVES = 9\n}', 'NBread.LOAVES (3 -> 4)'),
            ('common/inline_scripts/x/old.txt', 'a = 1', '', None, None),
            ('common/edicts/mine.txt', None, None, 'my_edict = {\n\tinline_script = { script = x/old }\n\ticon = GFX_bread\n'
             '\tcost = @yeast\n\tentity = "oven_entity"\n}', 'gone: inline script x/old'),
            ('common/scripted_variables/y.txt', '@yeast = 1', '', None, 'gone: @yeast (was: scripted variable)'),
            ('interface/x.gfx', 'spriteType = { name = "GFX_bread" textureFile = "gfx/b.dds" }', '', None, 'gone: sprite GFX_bread'),
            ('gfx/x.asset', 'entity = { name = "oven_entity" }', '', None, 'gone: entity oven_entity'),
            ('common/decisions/v.txt', 'decision_eat = { cost = 1 }', 'decision_eat = { cost = 1 }\ndecision_mine = { cost = 2 }',
             None, None),
            ('common/decisions/mine.txt', None, None, 'decision_mine = { cost = 3 }',
             'name clash: the new game version now has its own decision_mine'),
            ('localisation/english/v_l_english.yml', 'l_english:\n bread_name:0 "Bread"', 'l_english:\n bread_name:0 "Loaf"',
             None, None),
            ('localisation/english/replace/mine_l_english.yml', None, None, 'l_english:\n bread_name:0 "Baguette"',
             'replaced text bread_name: Paradox changed the original'),
            ('common/special_projects/v.txt', 'special_project = { key = "P_1" cost = 1 }\nspecial_project = { key = "P_2" cost = 1 }',
             'special_project = { key = "P_1" cost = 9 }\nspecial_project = { key = "P_2" cost = 1 }', None, None),
            ('common/special_projects/mine.txt', None, None, 'special_project = { key = "P_1" cost = 5 }',
             'changed by Paradox: P_1 (2 lines)'),
            ('events/v2.txt', 'country_event = { id = bread.7 title = a }', 'country_event = { id = bread.7 title = b }', None, None),
            ('events/mine2.txt', None, None, 'country_event = { id = bread.7 title = c }', 'changed by Paradox: bread.7 (2 lines)'),
        ]
        for file, *contents, _ in kinds:
            for folder, text in zip(('game_1.0', 'game_1.1', 'broken_mod'), contents):
                if text:
                    path = os.path.join(self.dir, folder, *file.split('/'))
                    os.makedirs(os.path.dirname(path), exist_ok=True)
                    with open(path, 'w', encoding='utf-8') as f:
                        f.write(text + '\n')
        _, text = self.run_tool('check_update.py', '--old', 'game_1.0', '--new', 'game_1.1', 'broken_mod')
        for *_, expected in kinds:
            if expected:
                with self.subTest(expected):
                    self.assertIn(expected, text)
        self.assertNotIn('P_2', text)

    def test_update_is_quiet_without_changes(self):
        code, text = self.run_tool('check_update.py', '--old', 'game_1.0', '--new', 'game_1.0', 'broken_mod')
        self.assertEqual(code, 0, text)
        self.assertIn('NO BREAK FOUND', text)

    # --- check_whole_files.py
    def test_whole_file(self):
        code, text = self.run_tool('check_whole_files.py', '--old', 'game_1.0', '--new', 'game_1.1', 'broken_mod')
        self.assertEqual(code, 1, text)
        self.assertIn('DELETES 1 new from the game: tech_sourdough', text)
        self.assertEqual(self.run_tool('check_whole_files.py', '--new', 'game_1.0', 'broken_mod')[0], 0)

    # --- regenerate_overrides.py
    def test_recipe(self):
        check = ('--check', 'recipe.json', 'broken_mod')
        self.assertEqual(self.run_tool('regenerate_overrides.py', '--game', 'game_1.0', *check)[0], 0)
        self.assertEqual(self.run_tool('regenerate_overrides.py', '--game', 'game_1.1', *check)[0], 1)
        code, text = self.run_tool('regenerate_overrides.py', '--game', 'game_1.1', 'recipe.json', 'broken_mod')
        self.assertEqual(code, 0, text)
        with open(os.path.join(self.dir, 'broken_mod', 'common', 'buildings', 'zz_better_bakeries.txt'), encoding='utf-8') as f:
            made = f.read()
        for part in ('base_buildtime = 240', 'weight = 50', 'fresh_bread', '@bakery_jobs = 200'):
            self.assertIn(part, made)
        self.assertNotIn('@bakery_cost =', made)                       # global in vanilla: not copied

    def test_recipe_stops_when_vanilla_changed(self):
        for old, new, message in (
                ('weight = 10', 'weight = 12', 'found it 0 times'),
                ('{"find": "ai_weight = { weight = 10 }", "replace": "ai_weight = { weight = 50 }"}',
                 '{"insert_at_end": "category = food"}', 'vanilla has it already')):
            with self.subTest(message):
                shutil.copy(os.path.join(HERE, '..', 'examples', 'recipe.json'), self.dir)
                self.edit('recipe.json', old, new)
                code, text = self.run_tool('regenerate_overrides.py', '--game', 'game_1.1', 'recipe.json', 'broken_mod')
                self.assertNotEqual(code, 0)
                self.assertIn(message, text)
                self.assertIn('nothing written', text)

    # --- lint.py, check_names.py, effect_depth.py
    def test_lint(self):
        code, text = self.run_tool('lint.py', '--game', 'game_1.0', 'broken_mod')
        self.assertEqual(code, 1)
        self.assertIn('bakery_events.txt, line 12: event bakery.2 does not exist', text)
        self.assertIn('bakery_effects.txt, line 6: variable @bakery_gift', text)
        self.assertNotIn('@bakery_cost', text)
        self.edit('broken_mod/events/bakery_events.txt', '\tid = bakery.1', '\tid = bakery.1 }')
        self.assertIn('a closing brace too many', self.run_tool('lint.py', 'broken_mod')[1])
        self.edit('broken_mod/events/bakery_events.txt', '\tid = bakery.1 }', '\tid = bakery.1 {')
        self.assertIn('line 3: the block that starts here is never closed', self.run_tool('lint.py', 'broken_mod')[1])

    def test_events(self):
        """What defines an event, what fires one, and what only looks like one"""
        def add(file, text):
            path = os.path.join(self.dir, *file.split('/'))
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, 'a', encoding='utf-8') as f:
                f.write(text)
        self.repair()
        # Vanilla makes some events with an inline script that gets the id as a parameter. Version 1.1 drops this one.
        add('game_1.0/events/bread_events.txt', '\ninline_script = {\n\tscript = events/gift\n\tEVENT_ID = bread.50\n}\n')
        add('broken_mod/events/more_events.txt', '''namespace = bakery
namespace = oven
country_event = {
	id = oven.1
	hide_window = yes
	is_triggered_only = yes
	title = oven.71
	immediate = {
		country_event = { id = bread.50 }
		create_point_of_interest = { id = oven.72 }
		remove_country_flag = oven.73
		ship_event = { days = 5 id = oven.81 }
		# country_event = { id = oven.74 }
	}
}
''')
        add('broken_mod/common/on_actions/x.txt', 'on_bake = { events = { oven.1 oven.82 } random_events = { 5 = oven.83 } }\n')
        add('broken_mod/common/anomalies/x.txt', 'oven_anomaly = {\n\ton_success = oven.84\n}\n')
        names = self.run_tool('check_names.py', '--game', 'game_1.0', 'broken_mod')[1]
        lint = self.run_tool('lint.py', '--game', 'game_1.0', 'broken_mod')[1]
        for text, missing in ((names, ('oven.81', 'oven.82', 'oven.83')), (lint, ('oven.81', 'oven.82', 'oven.83', 'oven.84'))):
            for event in missing:
                self.assertIn(event, text)
            for fine in ('oven.1 ', 'oven.1:', 'oven.71', 'oven.72', 'oven.73', 'oven.74', 'bread.50'):
                self.assertNotIn(fine, text)
        self.assertIn('more_events.txt, line 12: event oven.81', lint)
        _, text = self.run_tool('check_update.py', '--old', 'game_1.0', '--new', 'game_1.1', 'broken_mod')
        self.assertIn('gone: bread.50 (was: event), used at events/more_events.txt:9', text)

    def test_files_without_txt(self):
        """The game reads common/script_values/more as well; it does not read more.bak"""
        def add(file, text):
            path = os.path.join(self.dir, *file.split('/'))
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, 'w', encoding='utf-8') as f:
                f.write(text)
        self.repair()
        add('broken_mod/common/script_values/more', 'bread_wanted = { base = 1 }\n')
        add('broken_mod/common/script_values/old.bak', 'bread_unwanted = { base = 1 }\n')
        add('broken_mod/common/inline_scripts/bits/oven', 'a = 1\n')
        add('broken_mod/common/scripted_triggers/extra', 'oven_is_hot = {\n\tis_ai = yes\n\tis_hungry = yes\n}\n')
        add('broken_mod/common/edicts/x.txt', 'hot_edict = {\n\tinline_script = bits/oven\n\tcost = value:bread_wanted\n'
            '\tupkeep = value:bread_unwanted\n\tpotential = { oven_is_hot = yes }\n}\n')
        add('LICENSE', 'not a script: {')
        names = self.run_tool('check_names.py', '--game', 'game_1.0', 'broken_mod')[1]
        self.assertIn('bread_unwanted', names)
        self.assertIn('1 unknown name\n', names.replace('\r', ''))
        lint = self.run_tool('lint.py', '--game', 'game_1.0', 'broken_mod')[1]
        self.assertIn('1 error\n', lint.replace('\r', ''))
        self.assertIn('note  common/script_values/more: the name does not end in .txt', lint)
        self.assertNotIn('--game', lint)
        update = self.run_tool('check_update.py', '--old', 'game_1.0', '--new', 'game_1.1', 'broken_mod')[1]
        self.assertIn('common/scripted_triggers/extra:3', update)
        # CWTools skips such files, so the working copy gives them the ending; reports name your real file
        copy = os.path.join(self.temporary.name, 'copy')
        inline_scripted.make_copy(os.path.join(self.dir, 'broken_mod'), copy)
        self.assertTrue(os.path.isfile(os.path.join(copy, 'common', 'script_values', 'more.txt')))
        self.assertFalse(os.path.exists(os.path.join(copy, 'common', 'script_values', 'old.bak.txt')))
        self.assertFalse(os.path.exists(os.path.join(copy, 'common', 'scripted_triggers', 'extra.txt')))
        self.assertEqual(inline_scripted.name_in_mod(os.path.join(self.dir, 'broken_mod'), 'common/script_values/more.txt'),
                         'common/script_values/more')
        self.assertEqual(inline_scripted.name_in_mod(os.path.join(self.dir, 'broken_mod'), 'common/edicts/x.txt'), 'common/edicts/x.txt')
        with open(os.path.join(copy, 'common', 'edicts', 'x.txt'), encoding='utf-8') as f:
            self.assertIn('# @begin oven_is_hot common/scripted_triggers/extra:1', f.read())
        # and the log names them without an ending
        add('error.log', '[12:00:05][x.cpp:1]: Something is wrong in file: common/script_values/more line: 1\n')
        self.assertIn('1 to read', self.run_tool('filter_error_log.py', '--game', 'game_1.1', 'error.log')[1])
        self.assertIn('1 to read', self.run_tool('filter_error_log.py', '--game', 'game_1.1', '--mod', 'broken_mod', 'error.log')[1])

    def test_names(self):
        code, text = self.run_tool('check_names.py', '--game', 'game_1.0', 'broken_mod')
        self.assertEqual(code, 1)
        for name in ('bakery_wants_bred', 'bakery.2', '@bakery_gift'):
            self.assertIn(name, text)
        self.assertIn('3 unknown names', text)                         # and nothing else

    def test_depth(self):
        code, text = self.run_tool('effect_depth.py', 'broken_mod')
        self.assertEqual(code, 1)
        self.assertIn('1 TOO DEEP', text)

    # --- release.py
    def test_release(self):
        arguments = ('--version', '0.2', '--game', 'game_1.0', 'broken_mod', 'broken_mod.mod')
        code, text = self.run_tool('release.py', *arguments)
        self.assertEqual(code, 1)
        self.assertIn('nothing was changed', text)

        def descriptors():
            for file in ('broken_mod/descriptor.mod', 'broken_mod.mod'):
                with open(os.path.join(self.dir, file), encoding='utf-8') as f:
                    yield f.read()
        before = list(descriptors())
        self.assertTrue(all('version="0.1"' in t for t in before))
        self.repair()
        code, text = self.run_tool('release.py', *arguments)
        self.assertEqual(code, 0, text)
        self.assertEqual(list(descriptors()), [t.replace('\nversion="0.1"', '\nversion="0.2"') for t in before])
        self.assertEqual(self.run_tool('check_names.py', '--game', 'game_1.0', 'broken_mod')[0], 0)

    # --- filter_error_log.py
    def test_error_log(self):
        code, text = self.run_tool('filter_error_log.py', '--game', 'game_1.1', 'error.log')
        self.assertEqual(code, 1)
        self.assertIn('4 entries in the log; 1 to read', text)
        self.assertIn('2 to read', self.run_tool('filter_error_log.py', '--game', 'game_1.1', '--mod', 'broken_mod', 'error.log')[1])

    # --- make_snapshot.py
    def test_snapshot(self):
        docs = os.path.join('game_1.0', 'script_documentation')
        code, text = self.run_tool('make_snapshot.py', '--game', 'game_1.0', '--docs', docs)
        self.assertEqual(code, 0, text)
        made = os.path.join('snapshots', '1.0.0.zip')
        with zipfile.ZipFile(os.path.join(self.dir, made)) as z:
            self.assertIn('script_documentation/triggers.log', z.namelist())
            self.assertIn('common/buildings/00_buildings.txt', z.namelist())
        self.assertIn('exists already', self.run_tool('make_snapshot.py', '--game', 'game_1.0', '--docs', docs)[1])
        for _ in range(2):                                             # the second time it is unpacked already
            code, text = self.run_tool('check_update.py', '--old', made, '--new', 'game_1.1', 'broken_mod')
            self.assertIn('gone: is_hungry', text)

    def test_snapshot_leaves_out_old_documentation(self):
        program = os.path.join(self.dir, 'game_1.0', 'stellaris.exe')
        with open(program, 'w') as f:
            f.write('newer than the logs')
        later = os.path.getmtime(os.path.join(self.dir, 'game_1.0', 'script_documentation', 'effects.log')) + 1000
        os.utime(program, (later, later))
        _, text = self.run_tool('make_snapshot.py', '--game', 'game_1.0', '--docs', os.path.join('game_1.0', 'script_documentation'))
        self.assertIn('older than the game program', text)
        self.assertIn('WARNING', text)

    # --- the parts around CWTools
    def test_working_copy_keeps_line_numbers(self):
        copy = os.path.join(self.temporary.name, 'copy')
        inline_scripted.make_copy(os.path.join(self.dir, 'broken_mod'), copy)
        path = os.path.join(copy, 'events', 'bakery_events.txt')
        with open(path, encoding='utf-8') as f:
            lines = f.read().split('\n')
        deepest = next(i for i, line in enumerate(lines, 1) if 'add_bread' in line)
        self.assertEqual(inline_scripted.original_place(path, deepest),
                         ('bakery_step_5', 'common/scripted_effects/bakery_effects.txt', 6))
        after = next(i for i, line in enumerate(lines, 1) if 'bakery.2' in line)
        self.assertGreater(after, 12)
        self.assertEqual(inline_scripted.original_place(path, after), (None, None, 12))
        self.assertEqual(inline_scripted.never_called(os.path.join(self.dir, 'broken_mod')), ['bakery_wants_bread'])

    def test_cwtools_setup(self):
        vsix, rules = os.path.join(self.dir, 'x.vsix'), os.path.join(self.dir, 'rules.zip')
        with zipfile.ZipFile(rules, 'w') as z:
            z.writestr('common/buildings.cwt', 'rule')
        with zipfile.ZipFile(vsix, 'w') as z:
            z.writestr(f'extension/bin/server/{setup_cwtools.SYSTEMS[sys.platform]}/CWTools Server.exe', 'program')
            z.writestr('extension/package.json', json.dumps({'name': 'x', 'version': '1'}))
            z.write(rules, 'extension/rules/stellaris-rules.zip')
        code, text = self.run_tool('setup_cwtools.py', 'x.vsix', 'cwtools')
        self.assertEqual(code, 0, text)
        for file in ('server/CWTools Server.exe', 'rules/stellaris/config/common/buildings.cwt', 'package.json'):
            self.assertTrue(os.path.isfile(os.path.join(self.dir, 'cwtools', file)), file)


if __name__ == '__main__':
    unittest.main()

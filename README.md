# DeMinimus Modding Tools

Small command-line tools for **Stellaris** modders. They answer two questions:

1. A patch came out. **What did it break in my mod?**
2. I am about to upload. **Did I make a silly mistake?**

They read your mod and the game's script files and print a report. They need only Python, with nothing else to install
(CWTools is optional). You start them yourself; nothing runs in the background and nothing is uploaded.

By DeMinimus, Claude-assisted.

## Which tool do I need?

| When | Tool | What it tells you |
|---|---|---|
| **Before a patch** | `make_snapshot.py` | Nothing yet: it saves the current game files, so that you can compare later |
| **After a patch** | `check_update.py` | Names your mod uses that are gone, and vanilla copies in your mod that are out of date |
| | `check_whole_files.py` | New vanilla content that your mod deletes, because it replaces a whole file |
| | `regenerate_overrides.py` | Makes your copies of vanilla objects again from the new files, with your edits |
| **Before an upload** | `lint.py` | Braces that do not match, events, variables and script values that do not exist |
| | `check_names.py` | Names that neither your mod nor the game defines |
| | `run_cwtools.py` | Syntax and scope errors, found by CWTools (needs a download: [docs/cwtools.md](docs/cwtools.md)) |
| | `effect_depth.py` | Scripted effects that call each other too deeply for the game |
| | `release.py` | Runs `lint.py` and `effect_depth.py`, then writes the new version into both descriptor files |
| **After loading the game** | `filter_error_log.py` | Only the `error.log` entries that come from mods |

If you only try two, take `make_snapshot.py` and `check_update.py`.

## Setting up (once)

1. Install Python 3.9 or newer from [python.org](https://www.python.org/downloads/). On Windows, tick **Add python.exe to
   PATH** in the installer.
2. On this page, choose **Code > Download ZIP** and unpack it, for example to `C:\stellaris-tools`.
3. Open a terminal in that folder. On Windows 11: right-click the folder, **Open in Terminal**.
4. Check that everything works: `python tests/run_tests.py`. It should end with `OK`. It does not need Stellaris.

Every tool explains itself with `--help`, for example `python tools/check_update.py --help`.

## Try it without the game

The folder `examples` holds an invented miniature game in two versions, and a mod that is broken on purpose:

```
cd examples
python ../tools/check_update.py --old game_1.0 --new game_1.1 --diff broken_mod
python ../tools/lint.py --game game_1.0 broken_mod
```

The first command reports, among other things:

```
## Better Bakeries: UPDATE NEEDED

- supported_version is "1.0.*": raise it for 1.1.0, or the launcher marks the mod as out of date

**Fix these**

- common/buildings/zz_better_bakeries.txt holds 1 out-of-date copy; changed by Paradox: building_bakery (3 lines)
- gone: is_hungry (was: trigger), used at common/scripted_triggers/bakery_triggers.txt:3
```

## When a patch comes

The paths below are examples. Put paths that contain spaces in quotation marks.

**1. Before Steam updates the game**, save the version you have. Steam overwrites the old files, and the game rewrites its
script documentation.

```
python tools/make_snapshot.py --game "C:/Program Files (x86)/Steam/steamapps/common/Stellaris"
```

This writes `snapshots/4.5.4.zip` (about 15 MB; the name is the game version). Is a beta coming with the same version
number as its release? Add `--label beta`.

**2. After the update**, start the game once to the main menu, quit, and run the same command again. You now also have
`snapshots/4.6.0.zip`. If it says that the script documentation is older than the game, start the game, open the console,
type `script_docs`, and run it once more.

**3. Check your mod:**

```
python tools/check_update.py --old snapshots/4.5.4.zip --new snapshots/4.6.0.zip --diff "C:/path/to/my_mod"
python tools/check_whole_files.py --old snapshots/4.5.4.zip --new snapshots/4.6.0.zip "C:/path/to/my_mod"
```

Read the report like this:

- **Fix these** is what is broken or out of date.
  - `gone: some_trigger`: Paradox removed or renamed it. The report names the file and line in your mod. Look in the patch
    notes or the new script documentation for what replaced it.
  - `out-of-date copy`: your mod holds an old version of a vanilla object. The game does not complain about this, so it is
    easy to miss: your mod silently undoes what Paradox changed. `--diff` shows what that was.
- **Read these** is not broken as far as the tool can see. Skim it for things your mod depends on. Some lines are noise,
  because common words such as `default` are also names of vanilla objects.

**4. Renew your copies.** By hand, or with a recipe (next section).

**5. Raise `supported_version`** in both descriptor files, then go through the checks before an upload.

## Renewing copies of vanilla objects with a recipe

Say your mod copies a vanilla building to change one line. Instead of copying it again after every patch, write down the
change once:

```json
{
  "output": "common/buildings/zz_my_mod_buildings.txt",
  "comment": "My Mod: the AI builds temples less often.",
  "objects": [
    {
      "file": "common/buildings/08_unity_buildings.txt",
      "names": ["building_temple"],
      "edits": [
        {"find": "ai_weight_coefficient = @static_jobs_ai_weight_coefficient", "replace": "ai_weight_coefficient = 0.5"}
      ]
    }
  ]
}
```

```
python tools/regenerate_overrides.py --game snapshots/4.5.4.zip --check my_recipe.json "C:/path/to/my_mod"
python tools/regenerate_overrides.py --game snapshots/4.6.0.zip my_recipe.json "C:/path/to/my_mod"
```

The first line changes nothing: it checks that the recipe, used on the **old** version, gives the file you have now. If it
says `same`, the recipe is right. The second line then writes the file from the **new** version.

If Paradox changed the very line you edit, the tool stops and says so instead of guessing. `examples/recipe.json` is a
working recipe, and `--help` lists all kinds of edits.

The tool **overwrites** the file named in `output`. Keep a backup of your mod, or use git.

## Before an upload

```
python tools/lint.py --game snapshots/4.6.0.zip "C:/path/to/my_mod"
python tools/check_names.py --game snapshots/4.6.0.zip "C:/path/to/my_mod"
python tools/run_cwtools.py --game snapshots/4.6.0.zip --cwtools cwtools "C:/path/to/my_mod"
```

Then load the game with your mod, play a little, quit, and look at the log:

```
python tools/filter_error_log.py --game snapshots/4.6.0.zip "C:/Users/YOU/Documents/Paradox Interactive/Stellaris/logs/error.log"
```

If your mod replaces whole vanilla files, add `--mod "C:/path/to/my_mod"`: those files have vanilla names, and without
`--mod` their errors are hidden.

When all is well, set the version number in both descriptor files at once:

```
python tools/release.py --version 1.2 --game snapshots/4.6.0.zip "C:/path/to/mod/my_mod" "C:/path/to/mod/my_mod.mod"
```

Then upload with the Paradox launcher as usual.

## What these tools cannot do

- **They do not see changed behaviour.** If a trigger keeps its name but now works differently, every check passes. Read
  the patch notes, load the game and test.
- **They do not fix anything by themselves**, apart from what you write in a recipe.
- They compare names and text, not meaning. Expect an occasional false alarm, and do not take a clean report as proof.
- Names built from parameters (`$NAME$`) are skipped.
- Localisation is only checked for vanilla texts you replace (`localisation/replace`), in English.

## How far this has been tested

- Used on: Windows 11, Python 3.15, Stellaris 4.5.4, 4.6.0 and 4.6.2. The code is written for Python 3.9 and newer and for
  Linux and macOS too, but **has not been run there**.
- Example: for 4.5.4 to 4.6.0, it found no removed names in five published mods, and out-of-date copies in two of them: 2 of 7
  copied objects in one mod, 49 of 288 in the other.
- CWTools: see [docs/cwtools.md](docs/cwtools.md) for the versions used.

Found a mistake? Please open an issue with the command, what it printed, and what you expected.

## Automation

Every check ends with exit code 0 if it found nothing to fix, and with another code if it did, so you can chain them in a
script or run them in a CI service such as GitHub Actions. (`check_update.py` ends with 0 for the verdict REVIEW.) One warning: **never put a snapshot in a public repository.** It
holds Paradox's files. The `.gitignore` here leaves the `snapshots` folder out. `lint.py` and `effect_depth.py` also run
without a snapshot.

## Files

```
tools/      the tools; stellaris_files.py and inline_scripted.py are shared parts, not tools
examples/   an invented game in two versions, a broken mod, a recipe and an error log
tests/      run_tests.py runs the tools on the examples
docs/       how to set up CWTools
```

## Credits

- [CWTools](https://github.com/cwtools/cwtools) by tboby and contributors, and the
  [Stellaris Language Server](https://github.com/Aa728848/cwtools-vscode) built on it. They are not included here.
- Stellaris is a game by Paradox Interactive. This project is not connected with Paradox, and includes none of its files.

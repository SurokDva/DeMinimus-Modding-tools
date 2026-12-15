# CWTools from the command line

[CWTools](https://github.com/cwtools/cwtools) knows the rules of Stellaris script: which trigger takes which values, and in
which scope it works. Most people use it inside the editor VS Code. `run_cwtools.py` runs the same program without the
editor, and adds three things:

- **It checks inside your scripted effects and triggers.** CWTools checks scopes ("this works on a planet, not on a
  country") in events, but not inside scripted effects and triggers, because it cannot know from where they are called. The
  tool makes a working copy in which their content stands at the place of the call, and reports the line in your real file.
- **It sets aside known false alarms**, so that you see only what needs reading.
- **It notices when CWTools did not load the game.** CWTools then still reports things, but checks no scopes of triggers
  and effects, and does not say so clearly.

## Setting up (once)

1. Open the [releases of the Stellaris Language Server](https://github.com/Aa728848/cwtools-vscode/releases), a version of
   CWTools that its maintainers keep up to date with new Stellaris versions. Under **Assets**, download the file that ends in
   `.vsix` (about 150 MB). You do not need VS Code.
2. In the folder of these tools, run:

   ```
   python tools/setup_cwtools.py "C:/Users/YOU/Downloads/foreverskywalker-stellaris-cwtools-3.5.0.vsix" cwtools
   ```

   This unpacks the parts that are needed into a folder `cwtools`. Nothing is installed. To update later, delete that folder
   and do the same with a newer file.
3. Make a snapshot of your game version if you have none: see the main [README](../README.md).

Download the file only from that page: it holds a program that will run on your computer.

## Checking a mod

```
python tools/run_cwtools.py --game snapshots/4.6.0.zip --cwtools cwtools "C:/path/to/my_mod"
```

A run takes one to three minutes. The first run with a new snapshot takes longer and writes a cache of about 330 MB into the
`cwtools` folder.

This is the result for a mod with mistakes put in on purpose:

```
TO READ: 4
  common/scripted_effects/planted_effects.txt, line 3 (in planted_effect)
      CW247: Trigger/Effect/Modifier set_planet_flag used in wrong scope. In Country but expect Planet, Ship, Colony, Carrier
  common/scripted_triggers/planted_triggers.txt, line 6 (in planted_bad)
      CW247: Trigger/Effect/Modifier is_capital used in wrong scope. In Country but expect Planet, Ship, Colony, Carrier
  events/planted_events.txt, line 10
      CW247: Trigger/Effect/Modifier is_colonizable used in wrong scope. In Country but expect Planet, Ship, Colony, Carrier
  events/planted_events.txt, line 14
      CW262: no_such_effect is unexpected in immediate
```

- **CW247** means wrong scope. These are nearly always real mistakes. If the line is inside a scripted effect or trigger, the
  mistake may be in the place that calls it.
- **... is unexpected in ...** means that the name is unknown or does not belong there: a typing mistake, or something too new
  for the rules.
- **NOT CHECKED** lists scripted effects and triggers that nothing in your mod calls. If you override one of vanilla's, it is
  listed here as well.

The raw output is in `cwtools_out/<mod>/`.

## Your own list of false alarms

The rules are written by volunteers and can lag behind the game. Before you dismiss a finding, look for the same usage in the
vanilla files of your snapshot. If vanilla does it too, put the message in a file of your own, with the reason:

```json
[
  {
    "message": "got flag_set_by_the_other_mod\\b",
    "reason": "this flag is set by another mod; we only read it"
  }
]
```

and add `--known my_known.json` to the command. `message` is a regular expression that is searched for in the text of the
finding. Keep it narrow, or it will hide real mistakes. Scope errors (CW247) are never hidden. The list that comes with the
tools is `tools/cwtools_known.json`.

## Versions used

On Windows, with Stellaris 4.6.2:

| Extension | `setup_cwtools.py` | `run_cwtools.py` |
|---|---|---|
| 2.34.0 (rules for 4.5.2) | works | works |
| 3.5.0 (rules for 4.6.0) | not tried with this file | works |
| newer | not tried | not tried |

If a newer version does not work, try 3.5.0, and please open an issue.

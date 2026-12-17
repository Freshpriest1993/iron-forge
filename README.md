# Iron Forge

**ROTWORKS Software · Hearts of Iron IV development kit · Windows beta 0.1.16**

Trace an error from a game log to the line that triggered it. Browse a focus tree, compare definitions across mods, and preview localization fixes before changing a file.

![Iron Forge showing an unresolved lighthouse prerequisite and the source of Expand the Docks](docs/focus-tree.png)

## Run from source

Use Windows x64 and Python 3.14 for the tested desktop configuration. Run these commands in PowerShell from the extracted repository root.

```powershell
py -3.14 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[desktop]"
.\.venv\Scripts\python.exe -m ironforge.desktop
```

No game installation is needed for the included examples. To inspect your own mod, select its root folder in **Project → Repair Center**.

## Find a missing prerequisite in two minutes

1. Open **Project → Repair Center → Select mod project** and choose [examples/harbor](examples/harbor).
2. In **Project health**, choose **Not found locally**. The example deliberately references `HBR_missing`. Select **Inspect ID** to see the reference.
3. Open **Focus tree** and choose **Review next**. The red lighthouse card shows where the missing prerequisite is used. Click **Expand the Docks** to compare the translated description with its script.
4. Try **Save workspace**. Reopen the file to rescan the project and restore the source order, language, focus selection and zoom.

Harbor is a synthetic inspection fixture. It is intentionally incomplete and is not intended for gameplay.

## Investigate an error log

![Log diagnostics for the included synthetic game-date fixture](docs/dashboard.png)

Open [game_dates.txt](tests/fixtures/game_dates.txt). Expect eight records across seven groups. Select the first group and move between its two occurrences. **Review this error** follows one occurrence to its reported location. The engine source line and the mod content line can be different.

For a terminal-only audit, Python 3.10 or later can run the following commands from the source tree without the desktop dependencies.

```powershell
python -m ironforge audit tests\fixtures\normal.txt
python -m ironforge audit tests\fixtures\mixed.txt --format json
```

The desktop list and text export hide three exact MDCW diagnostics across all projects. JSON preserves the original records and flags those exclusions. See [diagnostic details](docs/diagnostics.md).

## Inspect a playset

- **References** indexes literal focus and event IDs across the folders you supply. Use **Dependencies** to inspect missing targets, duplicate definitions and possible cycles. Check **Coverage** for expressions the scanner could not resolve.
- **Focus tree** supports dragging the canvas, zooming, and searching by ID or translated name. Focus positions are read-only. The map draws links within one file and skips conditional offsets.
- **Asset sources** can fill in missing names, descriptions and graphics. Put the parent mod above the base game, then select **Load focus assets**. The selected project takes priority. **Asset origins** shows the source of each component. Preview order does not reproduce every game load-order rule.

## Review repairs

Work on a backed-up local mod with a root `descriptor.mod`. Use **Findings and repairs** to inspect a proposed change or export a patch. Eligible single-file repairs normalize missing or repeated UTF-8 byte order marks on supported localization files. Batch mode is limited to the exact double-signature case.

Approved edits create byte backups in `.rotworks/`. Keep that folder for **History** and rollback. A changed file or damaged backup can stop recovery. Review any interrupted operation before continuing. Always test changes in game.

## Privacy and feedback

Workspace files contain local paths. Logs and reports can include usernames, file locations and excerpts from private projects. Remove identifying details before sharing. For bug reports, include your Windows version, the app version, steps to reproduce and a small synthetic example.

[Release notes](CHANGELOG.md) · [Development and packaging](docs/development.md) · [MIT license](LICENSE)

Iron Forge is an independent community tool. Hearts of Iron IV belongs to its respective rights holders. This source distribution includes no game installation, mod assets or third-party binaries.

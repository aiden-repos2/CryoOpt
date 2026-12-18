CryoOpt for Windows x64

First launch

1. Extract the entire ZIP to a short, writable path on your PC.
2. Open the extracted CryoOpt folder and double-click CryoOpt.exe.
   Keep _internal beside the executable. You can make a desktop shortcut.
   You do not need Python or a separate installer.

This alpha is unsigned. If a managed PC blocks it, contact your IT team.

Try an example

Open Examples\First slice.json and run the analysis. The synthetic 4 K
stage has a heat load of 4 mW and a reserve of 1 mW (20%).
In Examples\Compare scenarios.json, select total-a-reference and
total-b-payload-plus to compare two cases on the same capacity basis.
Save your projects outside this folder. Keep backups and check results
independently before using them for engineering decisions.

Updating

Quit CryoOpt and extract the next version into a new folder. Keep the
previous copy until you have checked your saved projects in the new one.

Licenses and source

See LICENSE.txt and _internal\cryoopt-notices\INDEX.md. Additional Windows
notices and file inventories are in _internal\cryoopt-notices\native-windows.
The shared Qt, PySide6 and Shiboken libraries are provided under LGPLv3.
You may modify or replace these libraries and reverse engineer the app
to debug those changes. The optional Qt sources ZIP contains the upstream
source archives and REPLACING-QT.md. You do not need it to run CryoOpt.

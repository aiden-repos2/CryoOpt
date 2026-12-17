# Windows trial

This trial prepares CryoOpt's CLI and desktop on Windows using the same
calculation code as the macOS application. Use
Windows 11 on an Intel or AMD 64-bit computer with 64-bit Python 3.12 or 3.13
and the Python launcher installed from
[python.org](https://www.python.org/downloads/windows/). Windows ARM and other
Python versions are outside this trial. A Windows VM can provide evidence for
its recorded OS and CPU; an ARM VM does not establish native x64 compatibility.

## Run the automatic checks

1. Open the root of the source checkout in a writable directory.
2. Double-click `Run-Windows-Trial.cmd`. Alternatively, open a terminal in that
   folder and run `Run-Windows-Trial.cmd` in Command Prompt or
   `.\Run-Windows-Trial.cmd` in PowerShell.
3. Wait while it creates a private Python environment, downloads the existing
   CryoOpt dependencies, and runs the checks. Desktop windows open during the
   automatic check; let that check finish before interacting with them.
4. Read the final status and the printed results-folder path. The command
   window waits for a keypress so that this path stays visible.

The default folder is a new `CryoOpt-...` directory beneath your
Windows temporary directory. No administrator account, virtual-environment
activation or PowerShell policy change is needed. The environment installs an
editable copy of the trial source so the desktop can access its supplied notice
files. Keep the results folder in place while using this installation.

The automatic checks cover the six CLI commands, Python/CLI agreement, saved
optimization reopening, CSV/PNG/SVG exports, the actual desktop, offline charts,
report/PDF output, project saving and local draft handling. They record their
own outputs and stop at a failed step. A completed automatic check leaves the
manual checklist blank.

To select a results location, Python version, or narrower check:

```powershell
py -3.13 -m tools.windows.run_trial --output ".\CryoOpt test"
py -3.12 -m tools.windows.run_trial --cli-only
```

Use a new results folder on each attempt. If installation or a check fails,
inspect `trial.json` and `logs`. The logs distinguish a
dependency download problem from a failed calculation or desktop check. If no
trial folder was created, read the text shown in the command window.

## Try the application manually

After the automatic checks pass, double-click `launch-desktop.cmd` inside the
results folder. The same folder contains `cryoopt.cmd` for CLI use and
`manual-checklist.txt` for your observations. Record your Windows version, CPU,
display scaling and Python version with the checklist.

Start with the extracted `examples/first_slice/project.json`:

1. Use File → Open, validate, and analyze. The synthetic 4 K stage should need
   0.004 W of cooling against 0.005 W capacity, leaving 20 percent reserve.
2. In System Builder, find the fixed payload heat source and change its power
   from 0.00104 W to 0.00304 W. Validate and analyze again. Total demand should
   become 0.006 W and exceed the supplied capacity. Check the requirements and
   stage tables as well as the headline status.
3. Save As to a new filename containing a space and a non-ASCII letter, such
   as `Test é.json`. Quit normally, reopen that file through File → Open, and
   confirm that the edited load remains. Keep the original example unchanged.
4. Open `examples/golden/gld_010/project.json` and compare
   `total-a-reference` with `total-b-payload-plus`, using the former as baseline.
   Inspect the exact result table and an interactive chart.
5. Compose a report, export a PDF, and open it. Check that values and labels
   are readable. Test the keyboard and your usual display scaling.
6. Make an unsaved edit in a disposable project, allow its recovery copy to
   finish, quit without saving, and inspect recovery on the next launch.
   Cancel once, then explicitly recover that test edit.

For optimization, use the supplied
[cable-count walkthrough](../../examples/optimization/README.md) with the
results folder's `environment\Scripts\python.exe` and `cryoopt.cmd`. Open the
saved study through File → Open saved optimization. The supplied example
should select two cables, with a 50 K load of 0.001224 W. Confirm that its
candidate details survive closing and reopening.

Report each item as Pass, Fail or Not tried, with the step and message where
you got stuck. Screenshots help with missing labels, display scaling or file
dialogs. Use fictional inputs for the trial.

## Optional standalone executable

For the first build, clone the repository in a writable directory. A fresh
checkout applies the line endings required by the notices and reference
projects. On GitHub, select **Code → HTTPS** and copy the clone URL.
Run these commands in PowerShell and paste the URL when prompted.

```powershell
$url = Read-Host 'CryoOpt HTTPS clone URL'
git clone $url CryoOpt
cd CryoOpt
```

For an existing clean checkout on `main`, use `git pull --ff-only origin main`
after checking `git status --short --branch`. Preserve any local edits first.
If Git previously converted notice files to Windows line endings, use a new
clone in a separate folder. Then build in a new, short, writable path.

```powershell
.\Run-Windows-Trial.cmd --build-bundle --output "$HOME\CryoTrial1"
```

In Command Prompt, use `Run-Windows-Trial.cmd --build-bundle
--output "%USERPROFILE%\CryoTrial1"`. Use a new folder for each attempt.
The runner reads the revision from Git before copying the source. The
project's trial ZIP includes it in `SOURCE_REVISION.txt`. GitHub's automatic
source ZIP lacks this file, so use a clone for the build.

The runner checks the editable source, builds a wheel and installs it by
name from that attempt's wheel folder. This keeps the build path out of the
application's Python metadata. The standalone build selects the PySide6 and
Plotly versions covered by the notice manifests.
The executable is `build\dist\CryoOpt\CryoOpt.exe` beneath that attempt's
results folder. Keep the entire `CryoOpt` directory together. The command also
runs the frozen application smoke and interrupted-session recovery checks.
The unsigned diagnostic build opens a console alongside the desktop app.
Use the console to read any messages during launch.
Before distributing it, review its native libraries, notices and matching
sources on Windows. The Mac release covers a different set of binaries.

If a step fails, reproduce it with the synthetic examples and add a focused
test that fails for the same reason. Fix the cause and rerun that test and
the full trial in a new directory. Follow [the development checks](../../CONTRIBUTING.md).
Keep logs, trial folders and binaries out of Git. On a branch created from
current `main`, stage only the fix and tests with `git add --patch` and add
new files by name. Review `git diff --cached`, commit with a short description
of the behavior fixed, and use `git push -u origin HEAD`. Open a pull request
against `main` so the Mac checkout can pull the fix after merge.

PyInstaller must run on Windows to produce a Windows executable; the macOS
bundle cannot be converted into one. See the
[PyInstaller manual](https://pyinstaller.org/en/stable/index.html).

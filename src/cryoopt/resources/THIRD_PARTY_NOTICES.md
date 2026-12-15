# CryoOpt third-party notices

This installation uses the dependencies installed in your Python environment.
For the data shipped with CryoOpt, open [DATA_NOTICES.md](DATA_NOTICES.md) in
this folder.

The desktop uses PySide6 and Shiboken6 for Qt, Plotly for interactive charts
and ReportLab for PDF output. NumPy, SciPy, Matplotlib, Pint and Pydantic
support calculations, static figures, units and input validation.

Run the following commands with the Python interpreter you used to install
CryoOpt. They list the installed versions, locations and files. Look for the
license and notice files that came with each package.

    python -m pip show -f PySide6 PySide6_Essentials PySide6_Addons shiboken6
    python -m pip show -f plotly reportlab numpy scipy matplotlib pint pydantic

A desktop bundle can also include native libraries and Qt WebEngine resources.
For a bundle, use the notices supplied with that build. This list does not
cover all transitive dependencies or establish redistribution clearance.

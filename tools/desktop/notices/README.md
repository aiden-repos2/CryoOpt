# Supplemental Qt for Python runtime notices

The seven payloads listed in `manifest.json` are unmodified upstream files from
PySide/Shiboken 6.11.2. The manifest lists the source URL and checksum of each file. They supplement the
installed wheels, which lack standalone license-text entries in their records.
They do not change CryoOpt's BSD license or the dependencies' license declarations.

The set contains LGPLv3 and the GPLv3 text it incorporates, the actual generated
binding copyright declaration, and two Python-derived runtime attributions with
their exact referenced license sources. `bufferprocs_py37.h` is retained whole
because the upstream attribution names it as the license file; it is notice
data, not a header compiled by CryoOpt.

The build copies from its hashed source snapshot without network access. Only
the exact four 6.11.2 distribution versions receive this shared set. Other
versions are recorded as `version_not_collected`, not assigned older texts.
The existing `license_files` and `license_text_missing` fields continue to
describe wheel-provided files only; `supplemental_notices` records these separate
upstream copies, their sources and the remaining gaps.

This set remains **partial**. The generated-binding notice does not enumerate
all handwritten PySide/Shiboken copyrights. Qt module, embedded third-party and
Chromium notices must correspond to the actual rebuilt binaries. Copying these
files does not establish that the complete bundle or its source-distribution
obligations have been checked.

With `--pyside-source-archive`, the build additionally accepts only the pinned
official 6.11.2 source tarball, checks these seven files against its members,
and copies six more license texts into a separate `pyside-source/` notice folder.
That folder records archive identity and source paths but does not identify the
wheel binaries' actual source or establish complete notice coverage.

"""Frozen launcher; diagnostic mode writes only beneath an explicit output path."""

import sys

from cryoopt.gui.app import main

if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "--measurement-check":
        from tools.desktop.measurement_check import main as measurement_main

        raise SystemExit(measurement_main(sys.argv[2:]))
    if len(sys.argv) > 1 and sys.argv[1] == "--bundle-smoke":
        from tools.desktop.smoke_runtime import main as smoke_main

        raise SystemExit(smoke_main(sys.argv[2:]))
    if len(sys.argv) > 1 and sys.argv[1] == "--bundle-recovery-check":
        from tools.desktop.recovery_runtime import main as recovery_main

        raise SystemExit(recovery_main(sys.argv[2:]))
    raise SystemExit(main())

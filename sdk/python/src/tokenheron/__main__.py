"""`python -m tokenheron join <code>` joins your company and connects the AI tools it finds; `undo` puts everything back; `connect <tool>` counts one tool you already use; `check` tests your setup; `login` saves your address and key (typed hidden); `add-to-app` adds the startup lines to your own app after asking; `run app.py` counts an app's AI calls without changing it. Older names (init, doctor, capture-otlp) still work. Generated: do not edit by hand."""

import sys

from .autocapture import main

_FIRST = sys.argv[1:2]
if _FIRST in (["sample-usage"], ["capture-otlp"]):
    from .capture_otlp import main as capture_main

    sys.exit(capture_main(sys.argv[2:]))
if _FIRST == ["connect"]:
    from .connect import main as connect_main

    sys.exit(connect_main(sys.argv[2:]))
if _FIRST in (["join"], ["undo"]):
    from .join_app import main as join_main

    sys.exit(join_main(sys.argv[1:]))
if _FIRST in (["init"], ["add-to-app"], ["doctor"], ["check"], ["login"]):
    from .init_app import main as init_main

    sys.exit(init_main(sys.argv[1:]))
if _FIRST == ["run"] or not _FIRST:
    sys.exit(main())
print("Join your company: python -m tokenheron join <code>")
print("More help: python -m tokenheron join --help   (also: connect, check, login, undo, run)")
sys.exit(2)

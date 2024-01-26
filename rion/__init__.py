import sys
from datetime import datetime

from rion.errors import Errors
from rion.rion import Rion

def handler() -> None:
    """
    Manages the command line arguments and distributes them to appropriate commands.
    """
    # Start time measurement
    start = datetime.now()

    # Load Error Object
    errorx = Errors(start)

    if len(sys.argv) >= 2:
        # Extract command and flags from the arguments
        loader = sys.argv[1]
        flags = sys.argv[2:]

        # Create Rion Object
        riox = Rion(flags, start)

        # Print Version
        print("Version:", riox.__version__)

        # Debug information
        print("loader:", loader)
        print("flags: ", flags)

        # Command mapping
        command_functions = {
            "install": riox.install,
            "update": riox.update,
            "upgrade": riox.upgrade,
            "version": riox.version,
            "remove": riox.remove,
            "search": riox.search,
            "installer": riox.installer,
            "uninstall": riox.uninstall,
            "login": riox.login,
            "server": riox.server,
            "venv": riox.manage_venv,
            "info": riox.info,
        }

        # Execute the command if it exists
        if loader in command_functions:
            command_functions[loader]()
        else:
            errorx.error_message("no command was found")

    # End Time Management
    diff = datetime.now() - start
    print(f"run: {diff.total_seconds()}s")

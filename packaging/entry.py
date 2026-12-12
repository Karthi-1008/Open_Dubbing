"""Entry point that PyInstaller freezes into OpenDubbing.exe."""
import multiprocessing
import sys

from open_dubbing.__main__ import main

if __name__ == "__main__":
    multiprocessing.freeze_support()
    sys.exit(main())

#!/usr/bin/env python3
"""Windowless Windows 11 entry point for ImagiPanel (launches cleanly via pythonw.exe)."""

import sys

sys.dont_write_bytecode = True

from imagipanel import main

if __name__ == "__main__":
    sys.exit(main())

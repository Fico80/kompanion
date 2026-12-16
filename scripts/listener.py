#!/usr/bin/env python3
"""Kompanion voice listener — entry point started by run.sh.

The code lives in scripts/voice/ (one module per job: stt, tts, hud, wakeword, …).
"""
from voice.app import main

if __name__ == "__main__":
    main()

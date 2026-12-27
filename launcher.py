"""Скрипт-обёртка для сборки exe (PyInstaller запускает его как __main__, без пакета)."""
from yambuddy.__main__ import main

if __name__ == "__main__":
    main()

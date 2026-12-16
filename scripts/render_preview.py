"""Run after pip install -e .; no Home Assistant or hardware needed."""
from lares_display.main import main

if __name__ == "__main__":
    raise SystemExit(main(["--demo", "--preview"]))

from pathlib import Path

# When this code was loaded. streamlit_app.py compares it with the files on disk to spot an update.
STAMP = max(f.stat().st_mtime_ns for f in Path(__file__).parent.glob("*.py"))

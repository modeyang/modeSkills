# Gotcha: os.path.gettime does not exist (2026-05-19)

## Symptom
execute_code raises:
```
AttributeError: module 'posixpath' has no attribute 'gettime'. Did you mean: 'getatime'?
```

## Root Cause
`os.path.gettime()` is not a valid os.path function. The correct functions are:
- `os.path.getmtime(path)` → modification time (Unix mtime)
- `os.path.getatime(path)` → access time
- `os.path.getctime(path)` → on macOS: creation time; on Linux: metadata change time

## Correct Usage
```python
from datetime import datetime
import os

fpath = "/path/to/file.md"
mtime = datetime.fromtimestamp(os.path.getmtime(fpath))  # ✅ correct
```

## Context
This error appeared when scanning Signal files for B+ tier content in a cron job, where the code tried to use `os.path.gettime()` to sort files by modification date.

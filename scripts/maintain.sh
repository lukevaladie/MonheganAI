#!/bin/sh
# Run both independent tasks and tell Render if either needs attention.
status=0
python backend/manage.py maintain_publications || status=$?
python backend/manage.py gitgc --delete || status=$?
exit "$status"

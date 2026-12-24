#!/bin/bash
set -eu
mountpoint -q /scratch || exit 1
TMPDIR=$(mktemp -d /scratch/tmp/rmax-100/job.XXXXXXXX)
export TMPDIR
trap 'python3 -c "import shutil, os; shutil.rmtree(os.environ[\"TMPDIR\"])"' EXIT
python3 lab.py tools shared hybrid shared hybrid tools hybrid tools shared

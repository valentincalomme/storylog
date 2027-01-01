# Shows how a missing event breaks the story, and fails a CI job.

Output site/assets/recordings/report-strict.gif

Require storylog

Source .config/recording.tape
Set Height 570

Hide
Type `repo=$PWD && cd $(mktemp -d) && cp -r $repo/examples/* $repo/tests/usage/ci_example/pyproject.toml . && export PYTHONPATH=. && python -m shop > shop.log && clear`
Enter
Wait
Show

Sleep 500ms
Type "grep -v payment.authorized shop.log > broken.log"
Sleep 300ms
Enter
Wait+Screen /broken/
Sleep 1s

Type `storylog report broken.log --flow checkout --top 2 --strict; echo "exit code $?"`
Sleep 300ms
Enter
Wait+Screen /exit code 1/
Sleep 7s

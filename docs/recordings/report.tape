# Shows that every case of a flow in the log of the example shop follows the rules.

Output site/assets/recordings/report.gif

Require storylog

Source .config/recording.tape
Set Height 340

Hide
Type `repo=$PWD && cd $(mktemp -d) && cp -r $repo/examples/* $repo/tests/usage/ci_example/pyproject.toml . && export PYTHONPATH=. && python -m shop > shop.log && clear`
Enter
Wait
Show

Sleep 500ms
Type "storylog report shop.log --flow checkout"
Sleep 300ms
Enter
Wait+Screen /payment\.authorization\.exhausted/
Sleep 6s

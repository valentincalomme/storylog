# Exports the log of the example shop for process mining tools.

Output site/assets/recordings/export.gif

Require storylog

Source .config/recording.tape
Set Height 370

Hide
Type `repo=$PWD && cd $(mktemp -d) && cp -r $repo/examples/* $repo/tests/usage/ci_example/pyproject.toml . && export PYTHONPATH=. && python -m shop > shop.log && clear`
Enter
Wait
Show

Sleep 500ms
Type "storylog export shop.log --format ocel -o shop.jsonocel && ls -sh shop.jsonocel"
Sleep 300ms
Enter
Wait+Screen /\d shop\.jsonocel|K shop\.jsonocel/
Sleep 2s

Type "storylog export shop.log --format csv --case order_id | cut -d, -f1-3 | head -6"
Sleep 300ms
Enter
Wait+Screen /order\.placed/
Sleep 6s

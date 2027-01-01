# Changes the taxonomy of the example shop, and brings its catalog up to date.

Output site/assets/recordings/catalog.gif

Require storylog

Source .config/recording.tape
Set Height 330

Hide
Type `repo=$PWD && cd $(mktemp -d) && cp -r $repo/examples/* $repo/tests/usage/ci_example/pyproject.toml . && export PYTHONPATH=. && python -m shop > shop.log && storylog catalog -o events.md && clear`
Enter
Wait
Show

Sleep 500ms
Type "perl -pi -e s/order.placed/order.confirmed/ shop/telemetry/events/orders.py"
Sleep 300ms
Enter
Wait+Screen /orders.py/
Sleep 1s

Type "storylog catalog --check --output events.md"
Sleep 300ms
Enter
Wait+Screen /update it with/
Sleep 3s

Type "storylog catalog --output events.md"
Sleep 300ms
Enter
Wait+Screen /wrote/
Sleep 1s

Type "storylog catalog --check --output events.md"
Sleep 300ms
Enter
Wait+Screen /is up to date/
Sleep 5s

# Checks the quick start after someone logs a plain string, and again after the fix.

Output site/assets/recordings/check.gif

Require storylog

Source .config/recording.tape
Set Height 400

Hide
Type `repo=$PWD && cd $(mktemp -d) && cp -r $repo/tests/usage/quickstart/myapp . && export PYTHONPATH=. && perl -pi -e 's/OrderPlaced.*?\)/"order placed"/' myapp/orders.py && clear`
Enter
Wait
Show

Sleep 500ms
Type "storylog check myapp --taxonomy myapp.events"
Sleep 300ms
Enter
Wait+Screen /1 errors, 1 warnings/
Sleep 5s

Type `perl -pi -e 's/"order placed"/OrderPlaced(order_id=order_id)/' myapp/orders.py`
Sleep 300ms
Enter
Wait+Screen /orders.py/
Sleep 1s

Type "storylog check myapp --taxonomy myapp.events"
Sleep 300ms
Enter
Wait+Screen /0 errors, 0 warnings/
Sleep 5s

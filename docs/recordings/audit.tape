# Lists the plain strings that a shop without storylog logs.

Output site/assets/recordings/audit.gif

Require storylog

Source .config/recording.tape
Set Height 330

Hide
Type `repo=$PWD && cd $(mktemp -d) && cp -r $repo/tests/usage/adopting/oldshop . && export PYTHONPATH=. && clear`
Enter
Wait
Show

Sleep 500ms
Type "storylog audit oldshop"
Sleep 300ms
Enter
Wait+Screen /5 plain-string calls/
Sleep 6s

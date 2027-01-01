# Installs the agent skills in a project, and checks that they are current.

Output site/assets/recordings/skills.gif

Require storylog

Source .config/recording.tape
Set Height 360

Hide
Type `repo=$PWD && cd $(mktemp -d) && cp $repo/tests/usage/ci_example/pyproject.toml . && clear`
Enter
Wait
Show

Sleep 500ms
Type "storylog skills check"
Sleep 300ms
Enter
Wait+Screen /no storylog skills/
Sleep 2s

Type "storylog skills install"
Sleep 300ms
Enter
Wait+Screen /installed .*storylog-design/
Sleep 2s

Type "storylog skills check"
Sleep 300ms
Enter
Wait+Screen /match storylog/
Sleep 5s

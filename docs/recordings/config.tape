# Shows that a typo in the settings is an error, and which settings are in effect after it is fixed.

Output site/assets/recordings/config.gif

Require storylog

Source .config/recording.tape
Set Height 420

Hide
Type `cd $(mktemp -d) && printf '[report]\ngranularty = "step"\n' > storylog.toml && clear`
Enter
Wait
Show

Sleep 500ms
Type "cat storylog.toml"
Sleep 300ms
Enter
Wait+Screen /granularty/
Sleep 1s

Type "storylog config"
Sleep 300ms
Enter
Wait+Screen /unknown keys: granularty/
Sleep 3s

Type "perl -pi -e s/granularty/granularity/ storylog.toml"
Sleep 300ms
Enter
Wait+Screen /perl/
Sleep 1s

Type "storylog config | grep -A 3 report"
Sleep 300ms
Enter
Wait+Screen /strict = false/
Sleep 5s

# deterministic dark OLED CLI hero capture for raspi-provision.
# run via `make media` (builds target/release/raspi-provision first).

Set Shell "bash"
Set Width 1280
Set Height 800
Set FontSize 18
Set Padding 28
Set WindowBar Colorful
Set BorderRadius 14
Set Margin 0
Set Framerate 30
Set TypingSpeed 1ms
Set Theme { "name": "khimaros-oled", "black": "#09090b", "red": "#f87171", "green": "#4ade80", "yellow": "#fbbf24", "blue": "#60a5fa", "magenta": "#c084fc", "cyan": "#22d3ee", "white": "#ececee", "brightBlack": "#52525b", "brightRed": "#fca5a5", "brightGreen": "#86efac", "brightYellow": "#fde68a", "brightBlue": "#93c5fd", "brightMagenta": "#d8b4fe", "brightCyan": "#67e8f9", "brightWhite": "#ffffff", "background": "#09090b", "foreground": "#ececee", "selection": "#232329", "cursor": "#ececee" }

Hide
Type 'export PATH="$PWD/target/release:$PATH"'
Enter
Type 'DEMO_DIR=$(mktemp -d); trap "rm -rf $DEMO_DIR" EXIT; cd "$DEMO_DIR"'
Enter
Type 'export PS1="\[\e[32m\]$\[\e[0m\] "'
Enter
Type "clear"
Enter
Sleep 200ms
Show

Type "raspi-provision --version"
Enter
Sleep 200ms

Type "raspi-provision init my-appliance"
Enter
Sleep 200ms

Type "find my-appliance -mindepth 1 -maxdepth 2 | sort"
Enter
Sleep 200ms

Type "grep -E '^#(CUSTOM_HOSTNAME|OVERLAY|BAKE_DEPENDS|ADDRESS)=' my-appliance/customize.env"
Enter
Sleep 200ms

Type "raspi-provision image --help"
Enter
Sleep 400ms

Screenshot docs/media/hero.png
Sleep 100ms

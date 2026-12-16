# Command Examples

These examples show the kinds of commands Kompanion can parse. English and German are supported for the main workflows.

## Apps and Windows

```text
open Firefox
open Firefox left
open Firefox on workspace 2
open Firefox left and Discord right
open Firefox on workspace 2 and Spotify on workspace 3
open Firefox on the left monitor and Spotify on the right monitor
open folder Downloads left
move Firefox to the right
move the active window to workspace 3
move it back
close Firefox
close all windows
```

German examples:

```text
öffne Firefox links
öffne Ordner Downloads rechts
verschiebe Firefox auf Arbeitsfläche 2
mach es rechts
schiebe es zurück
schließe alle Fenster
```

## Command Sequences

Use a single opening verb for an app list. Give each new action its own verb when mixing commands. A sequence can contain more than two actions.

```text
öffne Firefox und Discord
schließe Terminal und öffne WhatsApp
schließe Terminal, öffne WhatsApp und stell die Lautstärke auf 30 Prozent
stell die Lautstärke auf 30 Prozent und danach stell die Helligkeit auf 60 Prozent
close Terminal and then open WhatsApp
```

The assistant executes the steps in order and reports the result without an added pause after the last step. It asks before starting if a step is unclear. A confirmation or file selection pauses the sequence until you answer. If a step fails during execution, the assistant stops and reports the steps already completed.

An ordinary “und” inside dictated text is part of the text. To continue after dictation, say “nächster Befehl” or “next command”. In a typed command, you can also use a semicolon followed by the next command.

## Audio and Media

```text
volume 50
volume up 20%
volume down
mute
unmute
Spotify quieter
next song
pause music
play music
resume
```

## Spotify

```text
play playlist Chill
play the song Around the World by Daft Punk
what is playing
skip
previous
```

## Brightness

```text
brightness up 30%
brightness down
set brightness to 70
brighter
dimmer
Helligkeit erhöhen
Helligkeit auf 50
```

## Calendar

```text
what do I have today
what do I have tomorrow
what do I have the day after tomorrow
show my events this week
create event dentist tomorrow at 3 pm
schedule meeting next Monday at 10:30 am
```

German examples:

```text
was steht heute an
was habe ich morgen
erstelle Termin Zahnarzt morgen um 15 Uhr
```

## Tasks and Timers

```text
remind me tomorrow to pay the bill
add task submit documents
show my tasks
mark task 2 as done
timer 10 minutes
remind me in 30 minutes to call back
set a timer for 5 minutes
timer in two hours
```

## Notes and Clipboard

```text
note: idea for a KDE assistant feature
make a note: buy milk
write down: call the office
what did I note about Project Phoenix
summarize my notes from last week
translate this
summarize this
explain this
improve this text
```

German examples:

```text
Notiz: Idee für neues Feature
notiere: Milch kaufen
was habe ich über Projekt Phoenix notiert
```

## Files and System

```text
find the PDF from last week
find photos from today
search for documents in Downloads
open folder Downloads
open file invoice May
how much RAM am I using
system status
battery status
CPU usage
uptime
IP address
```

## Weather

```text
how is the weather
weather today
will it rain tomorrow
is it sunny
forecast for this week
```

German examples:

```text
wie ist das Wetter heute
wird es morgen regnen
Wettervorhersage
schneit es
```

## Web Search

```text
search for mechanical keyboard reviews
find best Linux terminal emulators
look up KDE Plasma tips
```

## Local Voice Session Commands

```text
stop listening
wait a moment
what did you hear
do that again
```

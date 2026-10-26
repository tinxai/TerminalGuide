-- Deck path and one-based slide number are argv data, never interpolated code.
on run argv
    if (count of argv) is not 2 then error "Expected a deck path and slide number."
    set deckPath to item 1 of argv
    set targetSlide to (item 2 of argv) as integer
    tell application "Microsoft PowerPoint"
        activate
        open POSIX file deckPath
        delay 1
        go to slide (view of active window) number targetSlide
    end tell
end run

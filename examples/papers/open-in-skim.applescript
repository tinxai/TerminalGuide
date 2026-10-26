-- File path and one-based page number are argv data, never interpolated code.
on run argv
    if (count of argv) is not 2 then error "Expected a PDF path and page number."
    set pdfPath to item 1 of argv
    set targetPage to (item 2 of argv) as integer
    set pdfFile to POSIX file pdfPath
    tell application "Skim"
        open pdfFile
        set targetDocument to first document whose path is pdfPath
        tell targetDocument
            set current page to page targetPage
        end tell
        activate
    end tell
end run

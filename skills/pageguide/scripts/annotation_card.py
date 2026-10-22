"""Shared rounded annotation card design for single-file and workspace panes."""

CHROME_ROWS = 5


def card_height(lines):
    return len(lines) + CHROME_ROWS


def draw_annotation_card(put, row, col, width, number, label, lines, border,
                         body_attr=0, button_attr=0, copied=False):
    """Draw the same numbered bubble and COPY control in either code viewer."""
    inner = width - 2
    badges = '①②③④⑤⑥⑦⑧⑨'
    badge = badges[number-1] if 1 <= number <= len(badges) else f'({number})'
    def bar(y, value, attr=0):
        put(y,col,'│',attr=border,width=1)
        put(y,col+1,value[:inner].ljust(inner),attr=attr,width=inner)
        put(y,col+width-1,'│',attr=border,width=1)
    put(row,col,'╭'+'─'*inner+'╮',attr=border,width=width)
    bar(row+1,f' {badge}  {label.upper()}',border)
    bar(row+2,'')
    for offset,line in enumerate(lines,3):
        bar(row+offset,'  '+line,body_attr)
    bottom = row+card_height(lines)-1
    copy_row = bottom-1
    # ASCII action labels preserve main's fix for terminal symbol fonts.
    label = '[ COPIED ]' if copied else '[ COPY ]'
    bar(copy_row,label.center(inner),border|button_attr)
    put(bottom,col,'╰'+'─'*inner+'╯',attr=border,width=width)
    return dict(x=col,y=row,width=width,height=card_height(lines),copy_row=copy_row)

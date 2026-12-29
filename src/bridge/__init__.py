"""Lets a window in another process (the Avalonia front end) stand where the Tk window stood.

The controller stays app.main.Desk. The two processes talk in lines of JSON over standard input and output: no port is
opened, nobody else can connect, and this process ends as soon as the front end is gone. See docs/FRONTEND.md.
"""
PROTOCOL = 1

"""Gmail and Google Calendar (ABDOH_EPIC_13.md, stories 177 to 179): the sign-in (auth.py),
the mail (gmail.py) and the calendar (calendar.py). Plain HTTPS with httpx: no Google client
library. Nothing of the mail or the calendar is kept on disk: Google is asked when it's needed.
"""
